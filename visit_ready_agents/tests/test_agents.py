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


def journey(i, booked=None):
    s = data.SCENARIOS[i]
    e = agents.EligibilityAgent(M, agents.HealthPlanAgent(M)).verify(s["member_id"], s["first"], s["last"], s["payer_id"], s["cpt"], "2026-12-23")
    b = agents.SchedulingAgent(M).book(s["cpt"], e, "2026-12-23", booked if booked is not None else set(), T)
    return s, e, b


def appt_for(s, b):
    return {**b["appointment"], "appt_id": "A-201", "member_id": s["member_id"], "first": s["first"], "last": s["last"],
            "patient": "X", "cpt": s["cpt"]}


class X12Test(unittest.TestCase):
    def test_270_round_trip(self):
        t = x12.build_270("M-001", "ASHA", "RAO", "Cedar Health Plan", "CEDAR01", "98", "2026-12-23", "TR1")
        self.assertEqual(x12.parse_270(t), {"payer_id": "CEDAR01", "last": "RAO", "first": "ASHA", "member_id": "M-001",
                                            "service_date": "2026-12-23", "service_type": "98", "trace": "TR1"})
        self.assertIn("ST*270*0001*005010X279A1~", t)

    def test_se_counts_segments(self):
        t = x12.build_270("M-001", "A", "B", "P", "CEDAR01", "98", "2026-12-23", "TR1")
        st_to_se = t[t.index("ST*"):t.index("GE*")].strip().split("\n")
        self.assertEqual(st_to_se[-1], f"SE*{len(st_to_se)}*0001~")


class JourneyTest(unittest.TestCase):
    def test_office_visit(self):
        s, e, b = journey(0)
        p = e["parsed"]
        self.assertTrue(p["active"] and p["covered"])
        self.assertFalse(p["auth_required"])
        self.assertEqual((p["copay"], p["deductible_remaining"]), (25.0, 0.0))
        self.assertEqual(b["appointment"]["doctor"], "Dr. Meera Iyer")

    def test_mri_needs_auth_and_waits_for_turnaround(self):
        s, e, b = journey(1)
        self.assertTrue(e["parsed"]["auth_required"])
        self.assertGreaterEqual(b["appointment"]["date"], "2026-12-27")  # 5-day decision time
        a = appt_for(s, b)
        self.assertEqual(len(agents.PriorAuthAgent(M).request(a, e, T)["documents"]), 3)

    def test_not_booked_cases(self):
        self.assertIn("not active", journey(3)[2]["reason"])
        self.assertIn("AAA*75", journey(4)[2]["reason"])
        self.assertIn("not covered", journey(5)[2]["reason"])

    def test_no_double_booking(self):
        booked = set()
        s, e, b1 = journey(0, booked)
        a = b1["appointment"]
        booked.add((a["doctor_id"], a["date"], a["time"]))
        b2 = journey(0, booked)[2]["appointment"]
        self.assertNotEqual((b2["date"], b2["time"]), (a["date"], a["time"]))


class CodingBillingTest(unittest.TestCase):
    def test_rules_coding_and_claim(self):
        s, e, b = journey(2)
        c = agents.code_note(s["note"], s["cpt"], M, use_claude=False)
        self.assertEqual([d["code"] for d in c["diagnoses"]], ["M17.11", "I10"])
        self.assertEqual([p["cpt"] for p in c["procedures"]], ["99214", "20610"])
        claim = agents.build_claim(appt_for(s, b), c, e, M, 1)
        self.assertEqual((claim["total_charge"], claim["patient_total"]), (270.0, 145.0))  # $25 copay + $120 to deductible
        self.assertEqual(agents.claim_hold(claim, []), "")
        self.assertIn("HI*ABK:M1711*ABF:I10~", x12.build_837p(claim))

    def test_symptom_dropped_when_diagnosis_present(self):
        s, e, b = journey(0)
        self.assertEqual([d["code"] for d in agents.code_note(s["note"], s["cpt"], M, False)["diagnoses"]], ["J20.9"])

    def test_claim_held_until_auth_approved(self):
        s, e, b = journey(1)
        claim = agents.build_claim(appt_for(s, b), agents.code_note(s["note"], s["cpt"], M, False), e, M, 1)
        self.assertIn("prior authorization", agents.claim_hold(claim, [{"appt_id": "A-201", "status": "Pending approval"}]))
        self.assertEqual(agents.claim_hold(claim, [{"appt_id": "A-201", "status": "Approved"}]), "")

    def test_claude_codes_are_validated(self):
        reply = {"diagnoses": [{"code": "J20.9", "evidence": "acute bronchitis"}, {"code": "Z99.99", "evidence": "x"}],
                 "procedures": [{"cpt": "99213", "units": 1, "evidence": "visit"}, {"cpt": "12345", "units": 1}]}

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
        self.assertEqual([p["cpt"] for p in c["procedures"]], ["99213"])
        self.assertEqual(len(c["warnings"]), 2)

    def test_claude_failure_falls_back_to_rules(self):
        class Client:
            class beta:
                class messages:
                    @staticmethod
                    def create(**kw):
                        raise RuntimeError("down")

        c = agents.code_note(data.SCENARIOS[0]["note"], "99213", M, True, Client())
        self.assertIn("Rules", c["source"])
        self.assertTrue(c["warnings"])


class LoadTest(unittest.TestCase):
    def test_fallback_without_warehouse(self):
        os.environ.pop("DATABRICKS_WAREHOUSE_ID", None)
        tables, src = data.load()
        self.assertIn("Built-in", src)
        self.assertEqual(set(tables), set(data.TABLES))


if __name__ == "__main__":
    unittest.main()
