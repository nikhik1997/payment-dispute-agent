"""Guardrails: what happens when the model misbehaves."""

import json
from types import SimpleNamespace

import anthropic
import httpx
import httpx2  # the HTTP library inside the Claude SDK
import pytest
from conftest import StubModel

from dispute_agent.agent import investigate
from dispute_agent.bank_client import BankClient, BankUnavailable
from dispute_agent.config import parse_api_keys
from dispute_agent.models import ClaudeModel, ModelError
from dispute_agent.tools import SUBMIT, Toolbox

ALL_TOOLS = [("get_transaction", {}), ("get_customer_history", {}), ("get_shipment", {})]


def dispute(transaction="T1001"):
    return {"id": "D-1", "transaction_id": transaction, "reason": "NOT_RECEIVED",
            "description": "It never arrived."}


def submit(*evidence, outcome="CREDIT"):
    return (SUBMIT, {"outcome": outcome, "rationale": "because", "evidence_ids": list(evidence)})


def cite(transaction):
    return [f"{kind}:{transaction}" for kind in ("transaction", "customer", "shipment")]


def test_invented_evidence_is_escalated(bank):
    # The worst case: a fooled model approves at once and makes up its proof.
    model = StubModel([submit(*cite("T1001"))])
    rec = investigate(dispute(), Toolbox(bank, "CUS1", "T1001"), model).recommendation
    assert (rec["model_outcome"], rec["outcome"]) == ("CREDIT", "ESCALATE")
    assert rec["evidence_ids"] == []


@pytest.mark.parametrize(("customer", "transaction", "flag"), [
    ("CUS1", "T1008", "120-day"),
    ("CUS4", "T1009", "3 or more disputes"),
])
def test_policy_overrides_a_confident_model(bank, customer, transaction, flag):
    model = StubModel(ALL_TOOLS, [submit(*cite(transaction))])
    toolbox = Toolbox(bank, customer, transaction)
    rec = investigate(dispute(transaction), toolbox, model).recommendation
    assert rec["outcome"] == "ESCALATE"
    assert flag in " ".join(rec["policy_flags"])


def test_model_can_fix_an_invalid_submission(bank):
    bad = (SUBMIT, {"outcome": "PAY_NOW", "rationale": "x", "evidence_ids": []})
    model = StubModel(ALL_TOOLS, [bad], [submit(*cite("T1001"))])
    result = investigate(dispute(), Toolbox(bank, "CUS1", "T1001"), model)
    assert result.recommendation["outcome"] == "CREDIT"
    assert "outcome must be" in model.seen[-1][-1]["content"][0]["content"]


def test_model_never_sees_the_customer_name(bank):
    model = StubModel(ALL_TOOLS, [submit(*cite("T1001"))])
    investigate(dispute(), Toolbox(bank, "CUS1", "T1001"), model)
    assert "Demo Person" not in json.dumps(model.seen[-1])


def test_unknown_tool_is_an_error_not_a_crash(bank):
    assert "error" in Toolbox(bank, "CUS1", "T1001").run("issue_credit")


def fake_claude(**reply):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5)
    create = lambda **_: SimpleNamespace(usage=usage, **reply)  # noqa: E731
    return ClaudeModel("m", client=SimpleNamespace(messages=SimpleNamespace(create=create)))


def test_claude_adapter_reads_tool_calls():
    block = SimpleNamespace(type="tool_use", id="t1", name="get_transaction", input={})
    turn = fake_claude(content=[block], stop_reason="tool_use").next_turn("", [], [])
    assert (turn.tool_calls[0].name, turn.input_tokens) == ("get_transaction", 10)


def test_claude_adapter_rejects_cut_off_answers():
    with pytest.raises(ModelError, match="max_tokens"):
        fake_claude(content=[], stop_reason="max_tokens").next_turn("", [], [])


def test_full_loop_through_the_real_claude_sdk(bank):
    """Only the network is faked, so this catches a wrong parameter or message format."""
    requests = []
    replies = [ALL_TOOLS, [submit(*cite("T1001"))]]

    def answer(request):
        requests.append(json.loads(request.content))
        calls = replies[len(requests) - 1]
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
            "stop_reason": "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 20},
            "content": [{"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": args}
                        for i, (name, args) in enumerate(calls)]})

    client = anthropic.Anthropic(
        api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(answer)))
    toolbox = Toolbox(bank, "CUS1", "T1001")
    result = investigate(dispute(), toolbox, ClaudeModel("m", client=client))

    assert result.recommendation["outcome"] == "CREDIT"
    assert result.input_tokens == 200
    asked, answered = requests[1]["messages"][1:]
    assert [b["id"] for b in asked["content"]] == [b["tool_use_id"] for b in answered["content"]]


def test_network_failure_is_bank_unavailable():
    def refuse(request):
        raise httpx.ConnectError("refused")

    http = httpx.Client(base_url="http://bank", transport=httpx.MockTransport(refuse))
    with pytest.raises(BankUnavailable):
        BankClient(http).get_transaction("T1001")


@pytest.mark.parametrize("raw", ["", "key-only", "k:admin:bob"])
def test_bad_api_keys_stop_startup(raw):
    with pytest.raises(ValueError):
        parse_api_keys(raw)
