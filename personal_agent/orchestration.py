"""Safe orchestration primitives for the HAMED AI personal hub.

Only explicitly registered local adapters can execute. ChatGPT-host connectors
are catalogued as session-only capabilities, not callable from this process.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping

Adapter = Callable[[Mapping[str, Any]], Awaitable[Any]]
SENSITIVE_OPERATIONS = frozenset({
    "delete", "payment", "purchase", "send", "publish", "permission", "deploy",
    "production", "transfer", "refund", "account_change",
})
ALLOWED_OPERATIONS = frozenset({"read", "write", *SENSITIVE_OPERATIONS})


@dataclass(frozen=True)
class Integration:
    provider: str
    domains: tuple[str, ...]
    execution_surface: str = "chatgpt_session_only"
    local_adapter_configured: bool = False
    note: str = ""


DEFAULT_INTEGRATIONS = (
    Integration("github", ("repositories", "issues", "pull_requests", "actions"),
                note="Read/write adapter must be separately authenticated."),
    Integration("supabase", ("database", "auth", "storage", "functions"),
                note="No project is assumed; configure project-scoped credentials."),
    Integration("figma", ("design_files", "comments", "components")),
    Integration("canva", ("designs", "documents", "media")),
    Integration("data", ("analytics", "reports", "dashboards")),
    Integration("automations", ("schedules", "reminders", "monitoring")),
    Integration("malwarebytes", ("url_reputation", "threat_checks")),
    Integration("ajaxx_data_scrubber", ("privacy_exposure", "data_brokers")),
    Integration("files", ("conversation_files", "library_files")),
)


@dataclass(frozen=True)
class Action:
    action_id: str
    provider: str
    operation: str
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ActionResult:
    action_id: str
    provider: str
    status: str
    result: Any = None
    reason: str = ""


class IntegrationRegistry:
    """Catalog plus explicit local adapter registration."""

    def __init__(self, integrations: tuple[Integration, ...] = DEFAULT_INTEGRATIONS):
        self._integrations = {item.provider: item for item in integrations}
        self._adapters: dict[str, Adapter] = {}

    def list_integrations(self) -> tuple[Integration, ...]:
        return tuple(self._integrations[key] for key in sorted(self._integrations))

    def get(self, provider: str) -> Integration | None:
        return self._integrations.get(provider)

    def register_adapter(self, provider: str, adapter: Adapter) -> None:
        if provider not in self._integrations:
            raise ValueError("Unknown integration provider.")
        if not callable(adapter):
            raise TypeError("Adapter must be callable.")
        self._adapters[provider] = adapter

    def adapter_for(self, provider: str) -> Adapter | None:
        return self._adapters.get(provider)


class PersonalHubOrchestrator:
    """Parallelize independent reads; serialize writes; gate sensitive actions."""

    def __init__(self, registry: IntegrationRegistry | None = None,
                 max_parallel_reads: int = 4):
        if isinstance(max_parallel_reads, bool) or not isinstance(max_parallel_reads, int):
            raise TypeError("max_parallel_reads must be an integer.")
        if not 1 <= max_parallel_reads <= 16:
            raise ValueError("max_parallel_reads must be between 1 and 16.")
        self.registry = registry or IntegrationRegistry()
        self._read_limit = asyncio.Semaphore(max_parallel_reads)
        self._write_lock = asyncio.Lock()

    @staticmethod
    def _validate(action: Action) -> str | None:
        if not isinstance(action, Action):
            return "invalid_action_type"
        if not isinstance(action.action_id, str) or not action.action_id.strip() or len(action.action_id) > 128:
            return "invalid_action_id"
        if not isinstance(action.provider, str) or not action.provider.strip():
            return "invalid_provider"
        if not isinstance(action.operation, str) or action.operation not in ALLOWED_OPERATIONS:
            return "unsupported_operation"
        if not isinstance(action.payload, Mapping):
            return "invalid_payload"
        return None

    async def _invoke(self, action: Action, adapter: Adapter) -> ActionResult:
        try:
            value = await adapter(dict(action.payload))
            return ActionResult(action.action_id, action.provider, "success", value)
        except Exception as exc:
            return ActionResult(action.action_id, action.provider, "error",
                                reason=f"adapter_error:{type(exc).__name__}")

    async def execute(self, actions: list[Action] | tuple[Action, ...],
                      approved_action_ids: set[str] | frozenset[str] = frozenset()
                      ) -> list[ActionResult]:
        if not isinstance(actions, (list, tuple)):
            raise TypeError("actions must be a list or tuple.")
        if len(actions) > 100:
            raise ValueError("A plan may contain at most 100 actions.")
        if not isinstance(approved_action_ids, (set, frozenset)) or any(
                not isinstance(item, str) for item in approved_action_ids):
            raise TypeError("approved_action_ids must be a set of strings.")

        results: list[ActionResult | None] = [None] * len(actions)
        reads: list[tuple[int, Action, Adapter]] = []
        writes: list[tuple[int, Action, Adapter]] = []
        valid_ids = [
            action.action_id for action in actions
            if isinstance(action, Action)
            and isinstance(action.action_id, str)
            and action.action_id.strip()
            and len(action.action_id) <= 128
        ]
        duplicate_ids = {item for item in valid_ids if valid_ids.count(item) > 1}

        for index, action in enumerate(actions):
            invalid = self._validate(action)
            if invalid:
                results[index] = ActionResult(
                    getattr(action, "action_id", "unknown"),
                    getattr(action, "provider", "unknown"), "rejected", reason=invalid)
                continue
            if action.action_id in duplicate_ids:
                results[index] = ActionResult(
                    action.action_id, action.provider, "rejected",
                    reason="duplicate_action_id")
                continue
            if self.registry.get(action.provider) is None:
                results[index] = ActionResult(action.action_id, action.provider,
                                              "unavailable", reason="unknown_provider")
                continue
            adapter = self.registry.adapter_for(action.provider)
            if adapter is None:
                results[index] = ActionResult(
                    action.action_id, action.provider, "unavailable",
                    reason="local_adapter_not_configured")
                continue
            if action.operation in SENSITIVE_OPERATIONS and action.action_id not in approved_action_ids:
                results[index] = ActionResult(
                    action.action_id, action.provider, "approval_required",
                    reason="explicit_user_approval_required")
                continue
            (reads if action.operation == "read" else writes).append(
                (index, action, adapter))

        async def run_read(index: int, action: Action, adapter: Adapter) -> None:
            async with self._read_limit:
                results[index] = await self._invoke(action, adapter)

        await asyncio.gather(*(run_read(i, a, adapter) for i, a, adapter in reads))
        async with self._write_lock:
            for index, action, adapter in writes:
                results[index] = await self._invoke(action, adapter)
        return [item for item in results if item is not None]
