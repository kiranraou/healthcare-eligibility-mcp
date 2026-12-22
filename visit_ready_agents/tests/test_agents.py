import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agents  # noqa: E402
import data  # noqa: E402

TODAY = date(2026, 12, 22)


def run(approved=frozenset()):
    return {r["appt"]["appt_id"]: r for r in agents.clear_all(data.seed(TODAY), "0000", "9999", 300, set(approved), TODAY)}


class AgentsTest(unittest.TestCase):
    def test_routes(self):
        routes = {k: v["route"] for k, v in run().items()}
        self.assertEqual(routes, {"A-101": "ready", "A-102": "person", "A-103": "person", "A-104": "person",
                                  "A-105": "person", "A-106": "approval", "A-107": "ready", "A-108": "approval",
                                  "A-109": "approval", "A-110": "ready", "A-111": "person", "A-112": "ready"})

    def test_plan_agent_never_gets_patient_name(self):
        for r in run().values():
            for m in r["messages"]:
                if m["to"] == "health_plan":
                    self.assertEqual(set(m["request"]), {"member_id", "cpt", "service_date", "auth_number"})

    def test_costs(self):
        r = run()
        self.assertEqual(r["A-101"]["patient_cost"], 25.0)   # copay
        self.assertEqual(r["A-109"]["patient_cost"], 590.0)  # 500 deductible + 20% of 450

    def test_late_prior_auth_goes_to_person(self):
        self.assertIn("Already late", run()["A-102"]["reasons"][0])

    def test_approval_moves_to_waiting(self):
        r = run({"A-108:submit_prior_auth", "A-109:submit_prior_auth", "A-109:send_estimate"})
        self.assertEqual(r["A-108"]["route"], "waiting")
        self.assertEqual(r["A-109"]["route"], "waiting")

    def test_load_falls_back_without_warehouse(self):
        os.environ.pop("DATABRICKS_WAREHOUSE_ID", None)
        master, source = data.load()
        self.assertIn("Built-in", source)
        self.assertEqual(len(master["appointments"]), 12)

    def test_staff_note_uses_facts_only(self):
        class Block:
            type, text = "text", "Check plan. Call patient."

        class Resp:
            stop_reason, content = "end_turn", [Block()]

        class Client:
            class beta:
                class messages:
                    @staticmethod
                    def create(**kw):
                        Client.sent = kw
                        return Resp()

        note = agents.staff_note(run()["A-102"], Client())
        self.assertEqual(note, "Check plan. Call patient.")
        self.assertNotIn("Patient B", str(Client.sent["messages"]))


if __name__ == "__main__":
    unittest.main()
