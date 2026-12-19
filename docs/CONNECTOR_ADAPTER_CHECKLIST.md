# Local connector adapter readiness checklist

A provider may be marked locally available only after all applicable checks
have evidence and tests.

- [ ] User explicitly connects the provider for the local HAMED AI agent.
- [ ] OAuth/API flow is provider-supported and uses least-privilege scopes.
- [ ] Tokens are stored outside the repository in OS-protected local storage.
- [ ] Tokens, authorization headers, personal records, and raw provider errors
      are excluded from logs and user-facing exception text.
- [ ] Requests use TLS, bounded timeouts, and response-size limits.
- [ ] Retry policy handles rate limits and transient errors without duplicating
      non-idempotent writes.
- [ ] Idempotency keys or a durable request ledger protect retried writes.
- [ ] Read and write capabilities are separated.
- [ ] Destructive, financial, messaging, publishing, permission, deployment,
      production, and account-change actions require trusted user approval.
- [ ] Adapter results are schema-validated and appended to the personal audit
      trail.
- [ ] Unit tests cover success, denial, timeout, malformed responses, rate
      limits, replay, and secret redaction.
- [ ] Integration tests run against a sandbox/test account before activation.

A ChatGPT-session connector is not evidence that the local adapter is ready.
