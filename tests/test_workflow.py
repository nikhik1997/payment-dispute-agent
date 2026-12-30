"""The promises the customer cares about, tested through the real API and mock bank."""

import sqlite3

import pytest
from conftest import ANALYST, REVIEWER, SENIOR, StubModel

CREDIT = {"outcome": "CREDIT", "note": "ok"}
DENY = {"outcome": "DENY", "note": "no"}


def ledger(bank_http):
    return bank_http.get("/ledger/credits").json()


def test_happy_path_pays_the_bank_amount_once(api, bank_http, open_dispute):
    path = open_dispute(api)
    review = api.post(f"{path}/investigate", headers=ANALYST).json()
    assert review["status"] == "AWAITING_REVIEW"
    assert review["recommendation"]["outcome"] == "CREDIT"
    assert ledger(bank_http) == []  # a recommendation alone never pays

    done = api.post(f"{path}/decision", headers=REVIEWER, json=CREDIT).json()
    assert (done["status"], done["decided_by"]) == ("CREDITED", "ravi")
    assert [c["amount_cents"] for c in ledger(bank_http)] == [8420]


def test_second_decision_is_refused(api, bank_http, open_dispute):
    path = open_dispute(api)
    api.post(f"{path}/investigate", headers=ANALYST)
    api.post(f"{path}/decision", headers=REVIEWER, json=DENY)
    assert api.post(f"{path}/decision", headers=REVIEWER, json=CREDIT).status_code == 409
    assert ledger(bank_http) == []


def test_cannot_decide_before_investigation(api, open_dispute):
    path = open_dispute(api)
    assert api.post(f"{path}/decision", headers=REVIEWER, json=CREDIT).status_code == 409


def test_roles(api, open_dispute):
    path = open_dispute(api, "CUS5", "T1010")  # $1,850
    assert api.get(path).status_code == 401
    api.post(f"{path}/investigate", headers=ANALYST)
    assert api.post(f"{path}/decision", headers=ANALYST, json=CREDIT).status_code == 403
    assert api.post(f"{path}/decision", headers=REVIEWER, json=CREDIT).status_code == 403
    done = api.post(f"{path}/decision", headers=SENIOR, json=CREDIT)
    assert done.json()["status"] == "CREDITED"


def test_ledger_outage_then_retry_pays_once(api, bank_http, open_dispute):
    path = open_dispute(api)
    api.post(f"{path}/investigate", headers=ANALYST)
    bank_http.post("/_sim/fail-next/1")
    stuck = api.post(f"{path}/decision", headers=REVIEWER, json=CREDIT).json()
    assert stuck["status"] == "CREDIT_PENDING"
    assert api.post(f"{path}/retry-credit", headers=REVIEWER).json()["status"] == "CREDITED"
    assert api.post(f"{path}/retry-credit", headers=REVIEWER).status_code == 409
    assert len(ledger(bank_http)) == 1


def test_crash_after_bank_paid_does_not_pay_twice(api, bank_http, open_dispute, tmp_path):
    path = open_dispute(api)
    api.post(f"{path}/investigate", headers=ANALYST)
    first = api.post(f"{path}/decision", headers=REVIEWER, json=CREDIT).json()
    # Rewind our side only, as if we died before saving the bank's answer.
    with sqlite3.connect(tmp_path / "test.db") as db:
        db.execute("UPDATE disputes SET status='CREDIT_PENDING', credit_id=NULL")
    again = api.post(f"{path}/retry-credit", headers=REVIEWER).json()
    assert again["credit_id"] == first["credit_id"]
    assert len(ledger(bank_http)) == 1


@pytest.mark.parametrize("model", [
    StubModel([]),  # stops without an answer
    StubModel([("get_transaction", {})]),  # loops forever
])
def test_broken_model_goes_to_a_person(make_api, open_dispute, model):
    api = make_api(model)
    path = open_dispute(api)
    result = api.post(f"{path}/investigate", headers=ANALYST).json()
    assert (result["status"], result["recommendation"]) == ("NEEDS_MANUAL", None)
    assert api.post(f"{path}/decision", headers=REVIEWER, json=DENY).json()["status"] == "DENIED"


def test_someone_elses_transaction_looks_missing(api):
    body = {"customer_id": "CUS2", "transaction_id": "T1001", "reason": "FRAUD",
            "description": "x"}
    assert api.post("/disputes", headers=ANALYST, json=body).status_code == 404


def test_one_dispute_per_transaction(api, open_dispute):
    open_dispute(api)
    body = {"customer_id": "CUS1", "transaction_id": "T1001", "reason": "FRAUD",
            "description": "x"}
    assert api.post("/disputes", headers=ANALYST, json=body).status_code == 409


def test_database_enforces_the_rules_itself(api, open_dispute, tmp_path):
    open_dispute(api)
    with sqlite3.connect(tmp_path / "test.db") as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE disputes SET status='DENIED'")  # no human named
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM audit")
