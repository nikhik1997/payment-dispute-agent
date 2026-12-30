# Runbook

Every log line is JSON and carries `dispute_id`. For one dispute, start with
`GET /disputes/{id}/audit`.

| You see | It means | Do this |
|---|---|---|
| Status `NEEDS_MANUAL` | The model or a bank system failed during the investigation | Check `cause` in the log line `investigation_failed`. Call `/investigate` again, or let a reviewer decide without it |
| Status `CREDIT_PENDING` | A reviewer approved, but the ledger has not confirmed payment | Call `/retry-credit`. This cannot pay twice |
| `CREDIT_PENDING` after retries, cause `BankRejected` | The ledger refuses the credit, for example because it was already credited elsewhere | Do not keep retrying. Compare with `GET /ledger/credits` and give it to a person |
| Status `INVESTIGATING` for over 5 minutes | The process died part-way | Call `/investigate` again. The old run can no longer save its result |
| Many `NEEDS_MANUAL` with cause `ModelError` | The model provider is down, or the key is wrong | Check the key and the provider status. Reviewers can carry on without the agent |
| `API_KEYS is empty` at startup | No configuration | Copy `.env.example` to `.env` and pass `--env-file .env` |

**Turn the AI off:** set `AGENT_MODEL=offline` and restart. Disputes, decisions and credits keep
working.

**Practise an outage:** `POST http://127.0.0.1:8001/_sim/fail-next/3` makes the bank's next three
calls fail.
