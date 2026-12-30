"""Harbor Trust's rules (invented for this project), applied AFTER the model answers.

The model proposes, this code checks. The rules only ever make an outcome more cautious: they
can turn CREDIT or DENY into ESCALATE, and never the other way round.
"""

from datetime import UTC, datetime, timedelta

DISPUTE_WINDOW = timedelta(days=120)
MAX_RECENT_DISPUTES = 3
SENIOR_REVIEW_CENTS = 100_000  # $1,000

REQUIRED_EVIDENCE = {
    "NOT_RECEIVED": "shipment",
    "DUPLICATE": "duplicates",
    "FRAUD": "customer",
}


def check(dispute: dict, proposal: dict, evidence: dict[str, dict]) -> dict:
    """Return the recommendation shown to the reviewer, with every rule that fired."""
    flags: list[str] = []
    txn_id = dispute["transaction_id"]
    cited = set(proposal["evidence_ids"])

    if not cited:
        flags.append("no evidence cited")
    if unknown := sorted(cited - evidence.keys()):
        flags.append(f"cites evidence that was never retrieved: {', '.join(unknown)}")

    needed = f"{REQUIRED_EVIDENCE[dispute['reason']]}:{txn_id}"
    if proposal["outcome"] != "ESCALATE" and needed not in cited:
        flags.append(f"missing required evidence: {needed}")

    if proposal["outcome"] == "CREDIT":
        transaction = evidence.get(f"transaction:{txn_id}")
        customer = evidence.get(f"customer:{txn_id}")
        if transaction is None or customer is None:
            flags.append("credit proposed without checking the transaction and customer history")
        else:
            age = datetime.now(UTC) - datetime.fromisoformat(transaction["occurred_at"])
            if age > DISPUTE_WINDOW:
                flags.append("transaction is outside the 120-day dispute window")
            if customer["disputes_last_12_months"] >= MAX_RECENT_DISPUTES:
                flags.append("customer has 3 or more disputes in the last 12 months")

    return {
        "outcome": "ESCALATE" if flags else proposal["outcome"],
        "model_outcome": proposal["outcome"],
        "rationale": proposal["rationale"],
        "evidence_ids": sorted(cited & evidence.keys()),
        "policy_flags": flags,
    }


def may_approve_credit(role: str, amount_cents: int) -> bool:
    if amount_cents >= SENIOR_REVIEW_CENTS:
        return role == "senior_reviewer"
    return role in ("reviewer", "senior_reviewer")
