"""These fail until you do the exercises in LEARN.md. Run them with:  pytest -m exercise"""

import httpx
import pytest

from dispute_agent.bank_client import BankClient, BankUnavailable, NotFound
from dispute_agent.tools import Toolbox

pytestmark = pytest.mark.exercise


# Exercise 1
def test_finds_the_double_charge(bank):
    result = Toolbox(bank, "CUS2", "T1003").run("find_possible_duplicates")
    assert result["evidence_id"] == "duplicates:T1003"
    assert [m["id"] for m in result["matches"]] == ["T1004"]


def test_a_monthly_subscription_is_not_a_duplicate(bank):
    assert Toolbox(bank, "CUS2", "T1005").run("find_possible_duplicates")["matches"] == []


# Exercise 2
def client_answering(*statuses):
    calls = []

    def answer(request):
        calls.append(request.method)
        return httpx.Response(statuses[min(len(calls), len(statuses)) - 1], json={"ok": True})

    http = httpx.Client(base_url="http://bank", transport=httpx.MockTransport(answer))
    return BankClient(http), calls


def test_read_survives_two_outages():
    client, calls = client_answering(503, 503, 200)
    assert client.get_transaction("T1001") == {"ok": True}
    assert len(calls) == 3


def test_read_gives_up_after_three_attempts():
    client, calls = client_answering(503)
    with pytest.raises(BankUnavailable):
        client.get_transaction("T1001")
    assert len(calls) == 3


def test_missing_record_is_not_retried():
    client, calls = client_answering(404)
    with pytest.raises(NotFound):
        client.get_transaction("T1001")
    assert len(calls) == 1
