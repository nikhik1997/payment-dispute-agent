"""Two interchangeable "brains" for the agent loop.

ClaudeModel calls the Claude API. OfflineModel is a rule-based stand-in, so the project runs with
no API key and tests are repeatable. OfflineModel is NOT AI: never quote its score as AI accuracy.
"""

import json
from dataclasses import dataclass
from typing import Any, Protocol

from dispute_agent.tools import SUBMIT


class ModelError(Exception):
    """The model could not give a usable answer."""


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class Turn:
    content: list  # the assistant message exactly as produced, sent back on the next turn
    tool_calls: list[ToolCall]
    input_tokens: int = 0
    output_tokens: int = 0


class Model(Protocol):
    name: str

    def next_turn(self, system: str, messages: list[dict], tools: list[dict]) -> Turn: ...


class ClaudeModel:
    def __init__(self, model: str, client=None):
        import anthropic

        self._errors = anthropic.AnthropicError
        self._client = client or anthropic.Anthropic(timeout=60.0, max_retries=2)
        self.name = model

    def next_turn(self, system, messages, tools) -> Turn:
        try:
            reply = self._client.messages.create(
                model=self.name, max_tokens=4096, system=system, messages=messages, tools=tools)
        except self._errors as exc:
            raise ModelError(f"Claude API call failed: {type(exc).__name__}") from exc
        if reply.stop_reason not in ("tool_use", "end_turn"):
            raise ModelError(f"Claude stopped early: {reply.stop_reason}")
        calls = [ToolCall(b.id, b.name, b.input) for b in reply.content if b.type == "tool_use"]
        return Turn(reply.content, calls, reply.usage.input_tokens, reply.usage.output_tokens)


class OfflineModel:
    """Follows a fixed script per dispute reason, through the same loop and tools as Claude."""

    name = "offline-rules"
    PLAN = {
        "NOT_RECEIVED": ["get_transaction", "get_customer_history", "get_shipment"],
        "DUPLICATE": ["get_transaction", "get_customer_history", "find_possible_duplicates"],
        "FRAUD": ["get_transaction", "get_customer_history"],
    }

    def next_turn(self, system, messages, tools) -> Turn:
        reason = json.loads(messages[0]["content"])["reason"]
        results = self._results(messages)
        for name in self.PLAN[reason]:
            if name not in results:
                return self._call(name, {})
        outcome, why = self._judge(reason, results)
        evidence = [r["evidence_id"] for r in results.values() if "evidence_id" in r]
        return self._call(
            SUBMIT, {"outcome": outcome, "rationale": why, "evidence_ids": evidence})

    @staticmethod
    def _results(messages) -> dict[str, dict]:
        # The call id is "offline-<tool name>", so results map straight back to tools.
        return {
            block["tool_use_id"].removeprefix("offline-"): json.loads(block["content"])
            for message in messages[1:] if message["role"] == "user"
            for block in message["content"]
        }

    @staticmethod
    def _judge(reason, results) -> tuple[str, str]:
        if any("error" in r for r in results.values()):
            return "ESCALATE", "Some evidence could not be retrieved, so a person should look."
        txn, customer = results["get_transaction"], results["get_customer_history"]
        if reason == "NOT_RECEIVED":
            shipment = results["get_shipment"]
            if shipment["status"] == "LOST":
                return "CREDIT", "The carrier reports the parcel as lost."
            if shipment["status"] == "DELIVERED" and shipment["signed_for"]:
                return "DENY", "The parcel was delivered and signed for."
        if reason == "DUPLICATE":
            if results["find_possible_duplicates"]["matches"]:
                return "CREDIT", "A matching charge was taken at almost the same time."
            return "DENY", "No matching charge was found."
        if reason == "FRAUD":
            if txn["channel"] == "ONLINE" and txn["country"] != customer["home_country"]:
                return "CREDIT", "An online charge from outside the customer's home country."
        return "ESCALATE", "The evidence is not clear enough to decide."

    @staticmethod
    def _call(name, arguments) -> Turn:
        call = ToolCall(f"offline-{name}", name, arguments)
        block = {"type": "tool_use", "id": call.id, "name": name, "input": arguments}
        return Turn([block], [call])


def build_model(kind: str, claude_model: str) -> Model:
    if kind == "offline":
        return OfflineModel()
    if kind == "claude":
        return ClaudeModel(claude_model)
    raise ValueError("AGENT_MODEL must be 'offline' or 'claude'")
