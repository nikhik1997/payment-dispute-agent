# Learn by building

The project runs as it is. The parts below are left for you, because they are the ones an
interviewer will ask you to explain.

## First, read the code in this order
1. `agent.py`: the loop. Model picks a tool, we run it, we send the result back, repeat.
2. `tools.py`: what the model is told, and what it can really do.
3. `policy.py`: why we do not simply trust the answer.
4. `models.py`: how Claude and the offline stand-in fit the same slot.
5. `api.py`, from `run_investigation` down to `decide`.

**Check yourself:** without looking, draw what happens between "analyst clicks investigate" and
"credit paid".

## Exercise 1: give the agent a new tool
**File:** `tools.py`, `_possible_duplicates`

Find other charges with the same merchant and amount within 24 hours. Watch for the trap in the data:
a monthly subscription has the same merchant and amount, but is not a duplicate.

```bash
pytest -m exercise -k "double or subscription"
python evals/run_evals.py        # goes from 9/11 to 11/11
```

**Interview question:** how did you know the new tool made the agent better?

## Exercise 2: survive a flaky bank
**File:** `bank_client.py`, `_get`

Retry reads up to three times, waiting longer each time.

```bash
pytest -m exercise -k "read or missing"
```

**Interview question:** you retry GETs freely. What has to be true before you may retry the POST
that pays a credit?

## Exercise 3: measure the real model
**Files:** `evals/cases.json`, `README.md`

1. Run `python evals/run_evals.py --model claude` and read every failure.
2. Add at least 10 cases of your own. Include two new prompt injections and one dispute where the
   records contradict each other. New transactions go in `src/bank/data.py`.
3. Improve the system prompt or a tool description, then run it again.
4. Put the before and after numbers in the README, with the date and model name.

**Interview question:** tell me about a time the model was wrong. What did you change?

## When all exercises pass
Delete `addopts` from `pyproject.toml`, so the exercise tests run with the rest, and update the
README results.

## Next milestones
| | You build | You can then talk about |
|---|---|---|
| **2** | Postgres in Docker, and a background worker so investigations stop blocking the HTTP request | Moving a prototype towards production |
| **3** | Temporal (Python SDK) for the approval flow; Kafka with retries and a dead-letter topic | Long-running work and failure handling |
| **4** | A small reviewer screen, a cloud deployment and a 3-minute demo video | Getting real people to use it |
