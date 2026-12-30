"""What the agent is allowed to do. Every tool is read-only: there is no tool that moves money.

A Toolbox is built for ONE dispute. The tools take no ids from the model, so the model cannot
ask for another customer's records, even if a customer's message tells it to.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta


from dispute_agent.bank_client import BankClient, NotFound


def _tool(name: str, description: str) -> dict:
    return {
        "name": name,
        "description": description,
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    }


SUBMIT = "submit_recommendation"

TOOL_SPECS = [
    _tool("get_transaction", "Get the disputed card transaction: amount, merchant, date, channel."),
    _tool("get_customer_history", "Get the customer's tenure, home country and recent disputes."),
    _tool("get_shipment", "Get delivery status for the disputed purchase. Use for NOT_RECEIVED."),
    _tool("find_possible_duplicates",
          "Find other charges that look like the same purchase taken twice. Use for DUPLICATE."),
    {
        "name": SUBMIT,
        "description": "Finish the investigation. Call this once, after gathering evidence.",
        "input_schema": {
            "type": "object",
            "properties": {
                "outcome": {"type": "string", "enum": ["CREDIT", "DENY", "ESCALATE"]},
                "rationale": {
                    "type": "string",
                    "description": "Two or three plain sentences for the human reviewer.",
                },
                "evidence_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The evidence_id of every tool result that supports this.",
                },
            },
            "required": ["outcome", "rationale", "evidence_ids"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class Toolbox:
    bank: BankClient
    customer_id: str
    transaction_id: str
    evidence: dict[str, dict] = field(default_factory=dict)  # everything really retrieved

    def run(self, name: str) -> dict:
        tool = {
            "get_transaction": self._transaction,
            "get_customer_history": self._customer_history,
            "get_shipment": self._shipment,
            "find_possible_duplicates": self._possible_duplicates,
        }.get(name)
        if tool is None:
            return {"error": f"unknown tool: {name}"}
        try:
            kind, result = tool()
        except NotFound:
            return {"error": "no record found"}
        except NotImplementedError as exc:
            return {"error": f"tool not available: {exc}"}
        evidence_id = f"{kind}:{self.transaction_id}"
        self.evidence[evidence_id] = result
        return {"evidence_id": evidence_id, **result}

    def _transaction(self):
        return "transaction", self.bank.get_transaction(self.transaction_id)

    def _customer_history(self):
        record = self.bank.get_customer(self.customer_id)
        # Data minimisation: the model does not need the customer's name, so it never sees it.
        wanted = ("home_country", "tenure_months", "disputes_last_12_months")
        return "customer", {key: record[key] for key in wanted}

    def _shipment(self):
        return "shipment", self.bank.get_shipment(self.transaction_id)

    def _possible_duplicates(self):
        disputed = self.bank.get_transaction(self.transaction_id)
        disputed_at = datetime.fromisoformat(disputed["occurred_at"])
        matches = []
        for txn in self.bank.list_transactions(self.customer_id):
            if txn["id"] == disputed["id"]:
                continue  # the disputed charge itself
            if txn["merchant"] != disputed["merchant"]:
                continue
            if txn["amount_cents"] != disputed["amount_cents"]:
                continue
            gap = abs(datetime.fromisoformat(txn["occurred_at"]) - disputed_at)
            if gap > timedelta(hours=24):
                continue  # for example, a monthly subscription
            matches.append(txn)
        return "duplicates", {"matches": matches}
