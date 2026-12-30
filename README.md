# Payment dispute agent

An AI agent that investigates card disputes for a bank. It collects evidence from three separate
bank systems, recommends an outcome with citations, and hands the decision to a human reviewer.

> **This is a portfolio project.** Harbor Trust is a fictional bank, all data is synthetic, and the
> dispute rules are invented. It is not legal or compliance guidance.

## What it does

```mermaid
flowchart LR
  A[Analyst opens dispute] --> B[Agent gathers evidence]
  B <--> C[(Cards / CRM / Shipping)]
  B --> D[Policy checks in code]
  D --> E{Human reviewer}
  E -->|credit| F[(Ledger)]
  E -->|deny| G[Closed]
  B -->|anything breaks| E
```

- **The agent cannot move money.** Its tools are read-only. Only a reviewer's decision pays a credit.
- **It cannot invent proof.** Code checks every citation against what was really retrieved.
- **It cannot pay twice.** Each credit carries an idempotency key, so retries are safe.
- **It fails towards a person.** If the model or a bank system breaks, the dispute goes to manual
  review.
- **Every step is on record** in an append-only audit trail.

## Run it

Needs Python 3.11 or newer. No API key required.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

python demo.py                   # both services, two disputes, end to end
pytest                           # tests
python evals/run_evals.py        # score the agent on labelled cases
```

To click through it yourself, copy `.env.example` to `.env`, then use two terminals:

```bash
uvicorn bank.app:app --port 8001
uvicorn dispute_agent.api:from_env --factory --env-file .env --port 8000
```

Open http://127.0.0.1:8000/docs and authorize with `demo-analyst` or `demo-reviewer`.

### Use Claude instead of the offline rules

```bash
export ANTHROPIC_API_KEY=...     # Windows PowerShell: $env:ANTHROPIC_API_KEY="..."
python evals/run_evals.py --model claude
```

This calls a paid API. By default the project uses `offline`, a rule-based stand-in that exercises
the same loop and tools. **Its score says nothing about AI quality.**

## Results

| Model | Cases | Accuracy | Wrongful credits |
|---|---|---|---|
| offline rules (plumbing check) | 11 | 82% | 0 |
| Claude | _run it and fill this in_ | | |

The two offline misses are the duplicate-charge cases, which wait on a tool that is not built yet.

## Where things are

| Path | What it holds |
|---|---|
| `src/dispute_agent/agent.py` | The agent loop. Start here |
| `src/dispute_agent/tools.py` | What the agent may do |
| `src/dispute_agent/policy.py` | Rules applied after the model answers |
| `src/dispute_agent/store.py` | Database, state changes, audit trail |
| `src/bank/` | Mock bank systems |
| `evals/` | Labelled cases and scoring |
| `docs/` | Discovery brief, decisions, runbook |

## Known limits

- SQLite and one process. Postgres, Kafka and Temporal come in later milestones.
- Investigations run inside the HTTP request, so a slow model means a slow response.
- API keys stand in for the bank's real single sign-on.
- 11 eval cases are enough to catch breakage, not enough to claim an accuracy figure.
