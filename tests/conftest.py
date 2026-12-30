import pytest
from fastapi.testclient import TestClient

from bank.app import create_app as create_bank
from dispute_agent.api import create_app
from dispute_agent.bank_client import BankClient
from dispute_agent.config import Settings, parse_api_keys
from dispute_agent.models import OfflineModel, ToolCall, Turn

ANALYST = {"X-API-Key": "a"}
REVIEWER = {"X-API-Key": "r"}
SENIOR = {"X-API-Key": "s"}


class StubModel:
    """Plays back fixed turns: each turn is a list of (tool name, input). Repeats the last one."""

    name = "stub"

    def __init__(self, *turns):
        self.turns = list(turns)
        self.seen = []

    def next_turn(self, system, messages, tools):
        self.seen.append(list(messages))
        calls = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        return Turn([{"type": "text", "text": "stub"}],
                    [ToolCall(f"c{i}", name, args) for i, (name, args) in enumerate(calls)])


@pytest.fixture
def bank_http():
    return TestClient(create_bank())


@pytest.fixture
def bank(bank_http):
    return BankClient(bank_http)


@pytest.fixture
def make_api(bank, tmp_path):
    def make(model=None):
        settings = Settings(
            bank_url="unused",
            database_path=str(tmp_path / "test.db"),
            api_keys=parse_api_keys("a:analyst:asha,r:reviewer:ravi,s:senior_reviewer:maria"),
            agent_model="offline",
            claude_model="unused",
        )
        return TestClient(create_app(settings, bank, model or OfflineModel()))

    return make


@pytest.fixture
def api(make_api):
    return make_api()


@pytest.fixture
def open_dispute():
    def open_(api, customer="CUS1", transaction="T1001", reason="NOT_RECEIVED"):
        reply = api.post("/disputes", headers=ANALYST, json={
            "customer_id": customer, "transaction_id": transaction,
            "reason": reason, "description": "It never arrived."})
        assert reply.status_code == 201, reply.text
        return f"/disputes/{reply.json()['id']}"

    return open_
