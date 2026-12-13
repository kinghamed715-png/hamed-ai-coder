# HAMED AI — Personal Agent

An independent personal assistant, separate from SINC_STORE. The first release runs locally in Termux and uses the existing Groq-compatible API credentials from the project's `.env` file.

## Start

From `~/hamed-ai-coder`:

```bash
python -m personal_agent.cli
```

Required environment variables (reuse the existing project configuration):

- `AI_API_KEY`: API key for the configured Groq-compatible endpoint.
- `AI_MODEL`: optional; defaults to `openai/gpt-oss-120b`.

The agent loads the project's root `.env` automatically when `python-dotenv` is installed. Install it with `python -m pip install python-dotenv` if it is not already available. The agent stores its SQLite database under `personal_agent/data/`.

## Initial capabilities

- Create, list, and complete personal tasks.
- Save and list personal notes.
- Report open/completed task and note counts.
- Keep a local conversation history and append-only action audit records.
- Select one allowlisted tool per model turn and report its result.
- Reject oversized user messages and oversized model/API responses before processing.
- Parse both numeric and HTTP-date `Retry-After` headers and temporarily cool down after HTTP 429.
- Keep raw network exception details out of user-facing messages.
- Avoid repeating an identical recent request within the local 30-second guard; concurrent turns are serialized within one running process.
- Configure SQLite with WAL journaling, a 10-second busy timeout, foreign-key enforcement, and FULL synchronous durability.
- Commit each local tool operation and its audit record in the same transaction, so an audit-write failure rolls back the associated change.

## Autonomy and safety boundary

Routine local actions in the allowlist execute without asking each time. This is bounded autonomy, not unrestricted device or account access. The first release cannot execute shell commands or arbitrary code, delete data, access secrets, spend money, send messages, publish content, or modify external accounts. Such requests can be planned or drafted, but not executed. This prevents a model-generated instruction or malicious text in a note from gaining operating-system privileges.

## Tests

```bash
python -m unittest tests.test_personal_agent -v
```

Concurrency note: the chat lock and 30-second duplicate guard protect a single running process. They do not yet provide cross-process idempotency if multiple CLI/API workers share the same database. WAL improves reader/writer coexistence but SQLite still serializes writers.

Version: 0.1.2 — transactional audit, safer SQLite configuration, and process-local concurrent-turn protection.
