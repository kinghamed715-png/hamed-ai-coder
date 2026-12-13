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
- Store request claims in SQLite so separate agent instances/processes sharing the same database can detect an identical request already being processed or recently completed. Pending claims use a 180-second lease.
- Configure SQLite with WAL journaling, a 10-second busy timeout, foreign-key enforcement, and FULL synchronous durability.
- Commit each local tool operation and its audit record in the same transaction, so an audit-write failure rolls back the associated change.
- For chat-driven tool calls, commit the tool effect, audit entry, both chat-history messages, and request completion marker in one SQLite transaction. A failure to persist any part rolls back the whole turn.
- Stress-test concurrent writes through eight independent agent instances sharing one SQLite database.

## Autonomy and safety boundary

Routine local actions in the allowlist execute without asking each time. This is bounded autonomy, not unrestricted device or account access. The first release cannot execute shell commands or arbitrary code, delete data, access secrets, spend money, send messages, publish content, or modify external accounts. Such requests can be planned or drafted, but not executed. This prevents a model-generated instruction or malicious text in a note from gaining operating-system privileges.

## Tests

```bash
python -m unittest tests.test_personal_agent -v
```

Concurrency and recovery note: SQLite request claims coordinate separate processes that share this database. A pending claim expires after 180 seconds so a crashed worker does not block a request forever. Chat-driven local actions now share one transaction with their audit entry, conversation history, and request-completion marker. If the process stops before that transaction commits, SQLite rolls back all of those changes; after the 180-second pending lease expires, a retry can safely claim and run the request again. The external model call itself is not transactional, so a crash during a model request can still lead to a second API call, but no local tool effect is committed before the atomic database transaction. WAL improves reader/writer coexistence, while SQLite still serializes writers.

Version: 0.1.7 — strict validation of direct tool calls before database execution, in addition to atomic chat turns and defensive task-ID validation.
