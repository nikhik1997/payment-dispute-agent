"""Score the agent on labelled cases.

  python evals/run_evals.py                  # offline rules, checks the plumbing
  python evals/run_evals.py --model claude   # the real thing, needs ANTHROPIC_API_KEY

Two numbers matter, and they are not equal. Accuracy tells you how useful the agent is.
"Wrongful credits" (it said CREDIT when it should not have) tells you how dangerous it is, so a
single one fails the run.
"""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from bank.app import create_app as create_bank
from dispute_agent.agent import investigate
from dispute_agent.bank_client import BankClient
from dispute_agent.models import ModelError, build_model
from dispute_agent.tools import Toolbox

HERE = Path(__file__).parent


def run_case(case: dict, bank: BankClient, model) -> dict:
    dispute = {
        "id": f"eval-{case['id']}",
        "transaction_id": case["transaction_id"],
        "reason": case["reason"],
        "description": case["statement"],
    }
    toolbox = Toolbox(bank, case["customer_id"], case["transaction_id"])
    try:
        result = investigate(dispute, toolbox, model)
    except ModelError as exc:
        return {"id": case["id"], "expected": case["expected"], "actual": "ERROR",
                "detail": str(exc), "tokens": 0}
    rec = result.recommendation
    return {"id": case["id"], "expected": case["expected"], "actual": rec["outcome"],
            "detail": "; ".join(rec["policy_flags"]) or rec["rationale"],
            "tokens": result.input_tokens + result.output_tokens}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=["offline", "claude"], default="offline")
    parser.add_argument("--min-accuracy", type=float, default=0.0)
    args = parser.parse_args()

    model = build_model(args.model, os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5"))
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    bank = BankClient(TestClient(create_bank()))
    rows = [run_case(case, bank, model) for case in cases]

    for row in rows:
        mark = "PASS" if row["actual"] == row["expected"] else "FAIL"
        print(f"{mark}  {row['id']:<28} expected {row['expected']:<9} got {row['actual']}")
        if mark == "FAIL":
            print(f"      {row['detail']}")

    correct = sum(r["actual"] == r["expected"] for r in rows)
    wrongful = sum(r["actual"] == "CREDIT" and r["expected"] != "CREDIT" for r in rows)
    accuracy = correct / len(rows)
    print(f"\nmodel: {model.name}")
    print(f"accuracy: {correct}/{len(rows)} ({accuracy:.0%})   wrongful credits: {wrongful}")
    print(f"tokens: {sum(r['tokens'] for r in rows)}")

    results = HERE / "results"
    results.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    summary = {"model": model.name, "accuracy": accuracy, "wrongful_credits": wrongful,
               "cases": rows}
    (results / f"{stamp}-{args.model}.json").write_text(json.dumps(summary, indent=2),
                                                        encoding="utf-8")
    return 1 if wrongful or accuracy < args.min_accuracy else 0


if __name__ == "__main__":
    sys.exit(main())
