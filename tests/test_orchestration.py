import asyncio
import unittest

from personal_agent.orchestration import (
    Action, IntegrationRegistry, PersonalHubOrchestrator,
)


class OrchestratorTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_catalog_does_not_claim_session_connectors_are_local(self):
        registry = IntegrationRegistry()
        github = registry.get("github")
        self.assertIsNotNone(github)
        self.assertEqual(github.execution_surface, "chatgpt_session_only")
        self.assertFalse(github.local_adapter_configured)
        result = await PersonalHubOrchestrator(registry).execute([
            Action("a1", "github", "read", {"path": "README.md"})
        ])
        self.assertEqual(result[0].status, "unavailable")
        self.assertEqual(result[0].reason, "local_adapter_not_configured")

    async def test_unknown_provider_is_not_routed(self):
        result = await PersonalHubOrchestrator().execute([
            Action("a1", "unknown", "read")
        ])
        self.assertEqual(result[0].status, "unavailable")
        self.assertEqual(result[0].reason, "unknown_provider")

    async def test_reads_can_run_in_parallel(self):
        registry = IntegrationRegistry()
        active = 0
        peak = 0
        lock = asyncio.Lock()

        async def reader(payload):
            nonlocal active, peak
            async with lock:
                active += 1
                peak = max(peak, active)
            await asyncio.sleep(0.02)
            async with lock:
                active -= 1
            return payload["n"]

        registry.register_adapter("github", reader)
        runner = PersonalHubOrchestrator(registry, max_parallel_reads=3)
        results = await runner.execute([
            Action(f"r{i}", "github", "read", {"n": i}) for i in range(6)
        ])
        self.assertEqual(peak, 3)
        self.assertEqual([x.result for x in results], list(range(6)))

    async def test_writes_are_serialized_and_keep_plan_order(self):
        registry = IntegrationRegistry()
        active = 0
        peak = 0
        seen = []

        async def writer(payload):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.005)
            seen.append(payload["n"])
            active -= 1
            return True

        registry.register_adapter("github", writer)
        runner = PersonalHubOrchestrator(registry)
        actions = [Action(f"w{i}", "github", "write", {"n": i}) for i in range(4)]
        results = await runner.execute(actions)
        self.assertEqual(peak, 1)
        self.assertEqual(seen, [0, 1, 2, 3])
        self.assertTrue(all(x.status == "success" for x in results))

    async def test_sensitive_actions_require_external_approval(self):
        registry = IntegrationRegistry()
        calls = []

        async def adapter(payload):
            calls.append(payload)
            return "ok"

        registry.register_adapter("github", adapter)
        runner = PersonalHubOrchestrator(registry)
        action = Action("publish-1", "github", "publish", {"repo": "demo"})
        blocked = await runner.execute([action])
        self.assertEqual(blocked[0].status, "approval_required")
        self.assertEqual(calls, [])
        allowed = await runner.execute([action], approved_action_ids={"publish-1"})
        self.assertEqual(allowed[0].status, "success")
        self.assertEqual(len(calls), 1)

    async def test_adapter_errors_do_not_expose_exception_text(self):
        registry = IntegrationRegistry()

        async def broken(_payload):
            raise RuntimeError("secret token value must not escape")

        registry.register_adapter("github", broken)
        result = await PersonalHubOrchestrator(registry).execute([
            Action("a1", "github", "read")
        ])
        self.assertEqual(result[0].status, "error")
        self.assertNotIn("secret token", result[0].reason)

    async def test_invalid_operation_is_rejected(self):
        result = await PersonalHubOrchestrator().execute([
            Action("a1", "github", "shell", {"cmd": "id"})
        ])
        self.assertEqual(result[0].status, "rejected")
        self.assertEqual(result[0].reason, "unsupported_operation")

    async def test_all_duplicate_action_ids_are_rejected(self):
        registry = IntegrationRegistry()
        calls = []

        async def adapter(payload):
            calls.append(payload)
            return True

        registry.register_adapter("github", adapter)
        runner = PersonalHubOrchestrator(registry)
        result = await runner.execute([
            Action("same", "github", "publish", {"x": 1}),
            Action("same", "github", "delete", {"x": 2}),
        ], approved_action_ids={"same"})
        self.assertTrue(all(x.status == "rejected" for x in result))
        self.assertTrue(all(x.reason == "duplicate_action_id" for x in result))
        self.assertEqual(calls, [])

    async def test_malformed_operation_and_action_id_are_rejected(self):
        result = await PersonalHubOrchestrator().execute([
            Action("a1", "github", [], {}),
            Action(None, "github", "read", {}),
        ])
        self.assertEqual(result[0].reason, "unsupported_operation")
        self.assertEqual(result[1].reason, "invalid_action_id")


if __name__ == "__main__":
    unittest.main()
