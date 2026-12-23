"""Write-back to Delta: row conversion, SQL parameters, the background writer, and quiet Claude fallback."""
import os
import re
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agents  # noqa: E402
import data  # noqa: E402
import store  # noqa: E402

T = date(2026, 12, 23)


class FakeConn:
    def __init__(self, log):
        self.log = log

    def cursor(self):
        log = self.log

        class Cur:
            description = [("x",)]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def execute(self, q, params=None):
                log.append((q, params or {}))

            def fetchall(self):
                return []
        return Cur()


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.m = agents.Master(data.seed(T))
        self.appts = agents.generate_week(self.m, T)
        agents.EligibilityAgent(self.m, agents.HealthPlanAgent(self.m, T)).run_batch(self.appts, T)

    def test_appointment_round_trip(self):
        for a in self.appts:
            self.assertEqual(store.appointment_from_row(store.appointment_row(a)), a)

    def test_every_placeholder_has_a_parameter(self):
        rows = [store.appointment_row(a) for a in self.appts[:3]]
        sql = store.upsert_sql("c.s.appointments", "appointments", 3)
        params = store.upsert_params("appointments", rows)
        self.assertEqual(set(re.findall(r":(r\d+_\w+)", sql)), set(params))
        self.assertTrue(sql.startswith("MERGE INTO c.s.appointments"))

    def test_writer_batches_under_parameter_limit(self):
        log = []
        s = store.WarehouseStore("c", "s", "w", connect=lambda: FakeConn(log))
        s.save("appointments", [store.appointment_row(a) for a in self.appts])
        s.log("Test", "hello")
        s.flush(10)
        self.assertEqual(s.last_error, "")
        self.assertTrue(all(len(p) <= 250 for _, p in log))
        self.assertEqual(sum(len(p) // len(store.SCHEMA["appointments"][1]) for q, p in log if "appointments" in q), len(self.appts))
        self.assertTrue(any("agent_actions" in q for q, _ in log))

    def test_write_errors_are_reported_not_raised(self):
        def boom():
            raise RuntimeError("no MODIFY permission")
        s = store.WarehouseStore("c", "s", "w", connect=boom)
        s.save("claims", [{"claim_id": "CLM1"}])
        s.flush(10)
        self.assertIn("no MODIFY permission", s.last_error)

    def test_null_store_without_warehouse(self):
        os.environ.pop("DATABRICKS_WAREHOUSE_ID", None)
        s = store.from_env()
        self.assertFalse(s.enabled)
        self.assertIsNone(s.load_all())


class QuietFallbackTest(unittest.TestCase):
    def test_claude_error_uses_rules_without_warning(self):
        class Broken:
            class beta:
                class messages:
                    @staticmethod
                    def create(**kw):
                        raise RuntimeError("credit balance too low")
            messages = beta.messages
        m = agents.Master(data.seed(T))
        out = agents.code_note(data.VISIT_NOTES["99214"], "99214", m, True, client=Broken())
        self.assertEqual(out["warnings"], [])
        self.assertIn("Rules", out["source"])
        self.assertIn("credit balance too low", agents.LAST_CLAUDE_ERROR)


if __name__ == "__main__":
    unittest.main()
