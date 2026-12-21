"""Unit tests for the Visit Ready Streamlit demo: the rules, the ROI and the agents (with a scripted model)."""

import os
import sys
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import agents  # noqa: E402
import core  # noqa: E402


def text(t):
    return NS(type="text", text=t)


def call(name, args, i):
    return NS(type="tool_use", id=f"tu_{i}", name=name, input=args)


class ScriptedClient:
    """Stands in for anthropic.Anthropic: returns scripted responses and records each request."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})
        content = self.script.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return NS(content=content, stop_reason=stop)


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.s = core.fresh("2026-12-21")

    def test_summary_matches_web_demo(self):
        self.assertEqual(core.summary(self.s), {"window": "Next 2 weeks", "visits": 12, "ready": 4, "waiting": 1, "needsPerson": 7})
        self.assertEqual(core.summary(self.s, "next_week")["visits"], 4)

    def test_rule_codes(self):
        codes = {c["visitId"]: [x["code"] for x in c["codes"]] for c in core.visits(self.s)}
        self.assertEqual(codes["A-103"], ["COV2"])
        self.assertEqual(codes["A-104"], ["COV3"])
        self.assertEqual(codes["A-106"], ["COV1"])
        self.assertEqual(codes["A-102"], ["PA2", "EST1"])
        self.assertEqual(codes["A-109"], ["PA1", "EST1"])
        self.assertEqual(codes["A-110"], ["PA3"])
        self.assertEqual(codes["A-111"], ["PA4", "EST1"])

    def test_prior_auth_flow(self):
        core.draft_prior_auth(self.s, "A-109")
        core.submit_prior_auth(self.s, "A-109")
        self.assertEqual([x["code"] for x in self.s["checks"]["A-109"]["codes"]], ["PA3", "EST1"])
        core.record_decision(self.s, "A-109", True)
        core.send_estimate(self.s, "A-109")
        self.assertEqual(self.s["checks"]["A-109"]["status"], "ready")

    def test_outage_and_threshold(self):
        self.s["settings"]["simulateOutage"] = True
        core.run_clearance(self.s)
        self.assertEqual(core.summary(self.s)["needsPerson"], 12)

    def test_plan_check_and_roi(self):
        self.assertEqual(core.check_service("PPO_GOLD", "29881", 200)["patientCost"], 640.0)
        self.assertFalse(core.check_service("HMO_SILVER", "97110")["covered"])
        r = core.roi(core.default_roi(), core.auto_cleared_share(self.s))
        self.assertEqual((r["totalSavings"], r["roiMultiple"]), (177280, 3.0))


class AgentsTest(unittest.TestCase):
    def test_three_agents_hand_off_and_queue(self):
        s, pending, log = core.fresh("2026-12-21"), [], []
        client = ScriptedClient([
            [call("ask_health_plan_agent", {"question": "What does Patient I pay for A-109?", "planId": "PPO_GOLD", "cpt": "29881", "deductibleRemaining": 200}, 1)],
            [call("check_service", {"planId": "PPO_GOLD", "cpt": "29881", "deductibleRemaining": 200}, 2)],
            [text("Covered; patient pays $640.")],
            [call("request_cost_estimate", {"visitId": "A-109"}, 3)],
            [text("Patient I pays $640. Next step: confirm the estimate.")],
        ])
        history = []
        answer = agents.VisitReadyAgents(s, pending, log, core.default_roi(), client=client).ask(history, "What will Patient I pay?")
        self.assertIn("$640", answer)
        plan_prompt = client.requests[1]["messages"][0]["content"]
        self.assertNotIn("Patient I", plan_prompt)
        self.assertNotIn("A-109", plan_prompt)
        self.assertEqual(pending, [{"kind": "send_estimate", "visitId": "A-109", "by": "Clearance agent"}])
        self.assertNotIn("A-109", s["estimates"])  # nothing goes out before a person confirms
        self.assertEqual(len(history), 6)  # question, then 2 rounds of tool use, then the answer
        self.assertEqual(history[-1]["role"], "assistant")
        self.assertTrue(any("patient identifiers removed" in t for _, t in log))

    def test_prior_auth_agent_drafts_but_does_not_submit(self):
        s, pending, log = core.fresh("2026-12-21"), [], []
        client = ScriptedClient([
            [call("ask_prior_auth_agent", {"request": "Draft and submit the PA for A-109"}, 1)],
            [call("draft_prior_auth", {"visitId": "A-109"}, 2), call("request_submit_prior_auth", {"visitId": "A-109"}, 3)],
            [text("Drafted; waiting for staff to confirm.")],
            [text("Draft ready. Confirm the submission in the app.")],
        ])
        agents.VisitReadyAgents(s, pending, log, core.default_roi(), client=client).ask([], "PA for Patient I")
        self.assertEqual(s["pa"]["A-109"]["status"], "draft")
        self.assertEqual(pending[0]["kind"], "submit_pa")
        results = client.requests[2]["messages"][-1]["content"]
        self.assertEqual(len(results), 2)  # both tool results in one message

    def test_tool_errors_go_back_to_the_model(self):
        s = core.fresh("2026-12-21")
        client = ScriptedClient([[call("get_visit_check", {"visitId": "Z-1"}, 1)], [text("No such visit.")]])
        agents.VisitReadyAgents(s, [], [], core.default_roi(), client=client).ask([], "Check Z-1")
        result = client.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(result["is_error"])


if __name__ == "__main__":
    unittest.main()
