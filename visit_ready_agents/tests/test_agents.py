import json
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agents  # noqa: E402
import data  # noqa: E402
import x12  # noqa: E402

T = date(2026, 12, 22)
M = agents.Master(data.seed(T))


def week():
    appts = agents.generate_week(M, T)
    el = agents.EligibilityAgent(M, agents.HealthPlanAgent(M, T))
    return appts, el, el.run_batch(appts, T)


def by_patient(appts, pid):
    return next(a for a in appts if a["patient_id"] == pid)


class X12Test(unittest.TestCase):
    def test_batch_270_round_trip(self):
        reqs = [{"trace": f"T{i}", "member_id": f"M-00{i}", "first": "A", "last": "B", "dob": "1980-01-02",
                 "service_date": "2026-12-23", "service_type": "98"} for i in range(1, 4)]
        t = x12.build_270(reqs, "Cedar Health Plan", "CEDAR01", "B1")
        p = x12.parse_270(t)
        self.assertEqual(p["payer_id"], "CEDAR01")
        self.assertEqual([s["trace"] for s in p["subscribers"]], ["T1", "T2", "T3"])
        self.assertEqual(p["subscribers"][0]["dob"], "1980-01-02")

    def test_se_counts_segments(self):
        t = x12.build_270([{"trace": "T", "member_id": "M-001", "first": "A", "last": "B", "dob": "1980-01-02",
                            "service_date": "2026-12-23", "service_type": "98"}], "P", "CEDAR01", "B1")
        body = t[t.index("ST*"):t.index("GE*")].strip().split("\n")
        self.assertEqual(body[-1], f"SE*{len(body)}*0001~")


class EligibilityTest(unittest.TestCase):
    def test_only_next_7_days_are_batched_one_file_per_payer(self):
        appts, el, batches = week()
        self.assertEqual(sum(b["sent"] for b in batches), sum(agents.in_window(a["date"], T) for a in appts))
        self.assertEqual(len({b["payer_id"] for b in batches}), len(batches))
        self.assertIsNone(by_patient(appts, "P-006")["elig"])  # booked 9 days out: waits for the window

    def test_rejection_codes(self):
        appts, _, _ = week()
        self.assertEqual(by_patient(appts, "P-007")["elig"]["reject_code"], "73")
        self.assertEqual(by_patient(appts, "P-008")["elig"]["reject_code"], "71")
        self.assertEqual(by_patient(appts, "P-009")["elig"]["reject_code"], "72")
        self.assertEqual(by_patient(appts, "P-010")["elig"]["reject_code"], "75")
        self.assertEqual(by_patient(appts, "P-003")["bucket"], "inactive")
        self.assertEqual(by_patient(appts, "P-004")["bucket"], "not_covered")
        self.assertEqual(by_patient(appts, "P-002")["elig_status"], "Active, prior auth required")

    def test_payer_refuses_dates_outside_window(self):
        req = {"trace": "T", "member_id": "M-001", "first": "ASHA", "last": "RAO", "dob": "1984-03-12",
               "service_date": "2027-01-20", "service_type": "98"}
        block = agents.HealthPlanAgent(M, T).decide(req, "CEDAR01")
        self.assertIn("AAA*Y**62*C~", block)


class ProviderNetworkTest(unittest.TestCase):
    def test_270_carries_each_booked_doctors_npi(self):
        appts, _, batches = week()
        for b in batches:
            parsed = x12.parse_270(b["x270"])
            sent = {s["trace"]: s["provider"]["npi"] for s in parsed["subscribers"]}
            for a in appts:
                if a["appt_id"] in b["appt_ids"]:
                    self.assertEqual(sent[a["trace"]], a["npi"])

    def test_scheduling_books_pcp_on_file_not_a_network_guess(self):
        a = by_patient(agents.generate_week(M, T), "P-011")
        self.assertEqual(a["doctor_id"], "D-05")  # PCP the patient gave at registration

    def test_271_returns_network_status_and_hmo_pcp(self):
        appts, _, _ = week()
        hmo = by_patient(appts, "P-002")
        self.assertTrue(hmo["elig"]["in_network"])
        self.assertEqual(hmo["elig"]["pcp_name"], "Meera Iyer")
        self.assertEqual(by_patient(appts, "P-001")["elig"]["pcp_npi"], "")  # PPO: no assigned PCP
        out = by_patient(appts, "P-011")
        self.assertEqual(out["bucket"], "out_of_network")
        self.assertFalse(out["elig"]["in_network"])

    def test_out_of_network_fix_rebooks_with_plan_pcp(self):
        appts, el, _ = week()
        a = by_patient(appts, "P-011")
        item = agents.TriageAgent(M).triage(a)
        self.assertEqual(item["route"], agents.ROUTE_FIX)
        self.assertEqual(item["fix"]["doctor_id"], "D-01")
        booked = {(x["doctor_id"], x["date"], x["time"]) for x in appts}
        agents.apply_fix(M, a, item["fix"], booked, T)
        self.assertEqual(a["npi"], "1000000011")
        self.assertIn((a["doctor_id"], a["date"], a["time"]), booked)
        el.check_one(a)
        self.assertEqual(a["bucket"], "active")


class TriageTest(unittest.TestCase):
    def test_routes(self):
        appts, el, _ = week()
        tri = agents.TriageAgent(M)
        self.assertEqual(tri.triage(by_patient(appts, "P-007"))["fix"], {"first": "PRIYA", "last": "NAIR"})
        self.assertEqual(tri.triage(by_patient(appts, "P-008"))["fix"], {"dob": "1975-12-03"})
        self.assertEqual(tri.triage(by_patient(appts, "P-009"))["fix"], {"member_id": "M-009"})
        self.assertEqual(tri.triage(by_patient(appts, "P-010"))["route"], agents.ROUTE_PORTAL)
        self.assertEqual(tri.triage(by_patient(appts, "P-003"))["route"], agents.ROUTE_DESK)

    def test_fix_and_resend_turns_active(self):
        appts, el, _ = week()
        tri = agents.TriageAgent(M)
        for pid in ("P-007", "P-008", "P-009"):
            a = by_patient(appts, pid)
            a.update(tri.triage(a)["fix"])
            el.check_one(a)
            self.assertEqual(a["bucket"], "active", pid)
            self.assertEqual(a["checked_via"], "Real-time 270")

    def test_prior_auth_queued_for_mri(self):
        appts, _, _ = week()
        req = agents.PriorAuthAgent(M).request(by_patient(appts, "P-002"), T)
        self.assertEqual(len(req["documents"]), 3)

    def test_bulk_batch_scales(self):
        big = agents.Master(data.seed(T, extra_people=300))
        appts = agents.simulate_bulk(big, 3000, T)
        batches = agents.EligibilityAgent(big, agents.HealthPlanAgent(big, T)).run_batch(appts, T)
        self.assertEqual(sum(b["sent"] for b in batches), 3000)
        self.assertTrue(all(a["elig"] for a in appts))


class CodingBillingTest(unittest.TestCase):
    def test_injection_visit_claim(self):
        appts, _, _ = week()
        a = by_patient(appts, "P-005")
        c = agents.code_note(data.VISIT_NOTES["99214"], "99214", M, use_claude=False)
        self.assertEqual([d["code"] for d in c["diagnoses"]], ["M17.11", "I10"])
        self.assertEqual([p["cpt"] for p in c["procedures"]], ["99214", "20610"])
        claim = agents.build_claim(a, c, M, 1)
        self.assertEqual((claim["total_charge"], claim["patient_total"]), (270.0, 145.0))
        self.assertIn("HI*ABK:M1711*ABF:I10~", x12.build_837p(claim))

    def test_claim_held_until_auth(self):
        appts, _, _ = week()
        a = by_patient(appts, "P-002")
        claim = agents.build_claim(a, agents.code_note(data.VISIT_NOTES["73721"], "73721", M, False), M, 1)
        self.assertIn("prior authorization", agents.claim_hold(claim, [{"appt_id": a["appt_id"], "status": "Pending approval"}]))
        self.assertEqual(agents.claim_hold(claim, [{"appt_id": a["appt_id"], "status": "Approved"}]), "")

    def test_claude_codes_are_validated(self):
        reply = {"diagnoses": [{"code": "J20.9", "evidence": "x"}, {"code": "Z99.99"}], "procedures": [{"cpt": "99213"}, {"cpt": "12345"}]}

        class Block:
            type, text = "text", json.dumps(reply)

        class Resp:
            stop_reason, content = "end_turn", [Block()]

        class Client:
            class beta:
                class messages:
                    create = staticmethod(lambda **kw: Resp())

        c = agents.code_note("note", "99213", M, True, Client())
        self.assertEqual([d["code"] for d in c["diagnoses"]], ["J20.9"])
        self.assertEqual(len(c["warnings"]), 2)


class LoadTest(unittest.TestCase):
    def test_fallback_without_warehouse(self):
        os.environ.pop("DATABRICKS_WAREHOUSE_ID", None)
        tables, src = data.load()
        self.assertIn("Built-in", src)
        self.assertEqual(set(tables), set(data.TABLES))


if __name__ == "__main__":
    unittest.main()
