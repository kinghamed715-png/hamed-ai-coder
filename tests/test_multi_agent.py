import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import multi_agent as ma


class MultiAgentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "agents.sqlite3"
        self.db_patch = patch.object(ma, "DB_PATH", self.db_path)
        self.db_patch.start()

    async def asyncTearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_plan_rejects_unknown_agents_and_deduplicates(self):
        plan = ma._parse_plan(
            '{"goal":"test","agent_ids":["engineer","unknown","engineer","critic"]}',
            "request",
        )
        self.assertEqual(plan["agent_ids"], ["engineer", "critic"])

    def test_invalid_plan_uses_safe_default(self):
        plan = ma._parse_plan("not-json", "request")
        self.assertEqual(plan["agent_ids"], list(ma.AGENTS))

    async def test_parallel_execution_and_database_persistence(self):
        active = 0
        peak = 0
        lock = asyncio.Lock()

        async def fake_model(messages, temperature=0.2):
            nonlocal active, peak
            async with lock:
                active += 1
                peak = max(peak, active)
            await asyncio.sleep(0.02)
            async with lock:
                active -= 1
            return "mock response"

        async def fake_plan(_):
            return {
                "goal": "test goal",
                "agent_ids": ["researcher", "engineer", "critic"],
                "shared_context": "",
            }

        with patch.object(ma, "MAX_PARALLEL", 2), \
             patch.object(ma, "_plan", fake_plan), \
             patch.object(ma, "_call_model", fake_model):
            result = await ma.run_team_task("run a test")

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["successful_agents"], 3)
        self.assertLessEqual(peak, 2)
        history = ma.get_recent_runs()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["run_id"], result["run_id"])
        self.assertEqual(history[0]["status"], "completed")

    async def test_empty_and_oversized_requests_are_rejected(self):
        with self.assertRaises(ValueError):
            await ma.run_team_task("   ")
        with self.assertRaises(ValueError):
            await ma.run_team_task("x" * 20001)


if __name__ == "__main__":
    unittest.main()
