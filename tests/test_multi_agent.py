import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import multi_agent as ma
from core.repository_intelligence import collect_repository_context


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

    async def test_synthesis_retries_once_after_failure(self):
        calls = 0

        async def fake_model(messages, temperature=0.2):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("temporary synthesis failure")
            return "valid response"

        async def fake_plan(_):
            return {"goal": "test", "agent_ids": ["researcher"], "shared_context": ""}

        with patch.object(ma, "_plan", fake_plan), patch.object(ma, "_call_model", fake_model):
            result = await ma.run_team_task("retry synthesis")

        self.assertEqual(calls, 3)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["synthesis_status"], "success")
        self.assertEqual(result["synthesis_attempts"], 2)

    async def test_failed_synthesis_is_reported_as_warning(self):
        calls = 0

        async def fake_model(messages, temperature=0.2):
            nonlocal calls
            calls += 1
            if calls > 1:
                raise RuntimeError("synthesis unavailable")
            return "agent output"

        async def fake_plan(_):
            return {"goal": "test", "agent_ids": ["researcher"], "shared_context": ""}

        with patch.object(ma, "_plan", fake_plan), patch.object(ma, "_call_model", fake_model):
            result = await ma.run_team_task("synthesis failure")

        self.assertEqual(result["successful_agents"], 1)
        self.assertEqual(result["status"], "completed_with_warnings")
        self.assertEqual(result["synthesis_status"], "failed_after_2_attempts")
        self.assertIn("agent output", result["report"])
        self.assertEqual(result["synthesis_attempts"], 2)


    async def test_repository_evidence_is_passed_to_agents(self):
        captured_messages = []

        async def fake_model(messages, temperature=0.2):
            captured_messages.append(messages[-1]["content"])
            return "evidence-based output"

        async def fake_plan(_):
            return {"goal": "inspect repository", "agent_ids": ["engineer"], "shared_context": ""}

        repository_data = {
            "available": True,
            "file_count": 2,
            "included_files": ["README.md", "core/sample.py"],
            "tree": "README.md\ncore/sample.py",
            "evidence": "===== FILE: core/sample.py =====\nprint('hello')",
            "warning": "test scan",
        }

        with patch.object(ma, "_plan", fake_plan), \
             patch.object(ma, "_call_model", fake_model), \
             patch.object(ma, "collect_repository_context", return_value=repository_data):
            result = await ma.run_team_task("inspect this repository")

        self.assertIn("core/sample.py", captured_messages[0])
        self.assertIn("print('hello')", captured_messages[0])
        self.assertEqual(result["repository_context"]["file_count"], 2)
        self.assertEqual(result["repository_context"]["included_files"], ["README.md", "core/sample.py"])

    def test_repository_scan_excludes_secrets_and_redacts_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "core").mkdir()
            (root / "memory").mkdir()
            (root / "README.md").write_text("# Project\\nSafe documentation", encoding="utf-8")
            (root / "core" / "sample.py").write_text(
                'API_KEY = "very-secret-value"\\nprint("safe")', encoding="utf-8"
            )
            (root / ".env").write_text("AI_API_KEY=do-not-read", encoding="utf-8")
            (root / "memory" / "private.py").write_text("private data", encoding="utf-8")

            result = collect_repository_context(root)

            self.assertTrue(result["available"])
            self.assertIn("README.md", result["included_files"])
            self.assertIn("core/sample.py", result["included_files"])
            self.assertNotIn(".env", result["tree"])
            self.assertNotIn("memory/private.py", result["tree"])
            self.assertNotIn("very-secret-value", result["evidence"])
            self.assertNotIn("do-not-read", result["evidence"])
            self.assertIn("[REDACTED]", result["evidence"])


if __name__ == "__main__":
    unittest.main()
