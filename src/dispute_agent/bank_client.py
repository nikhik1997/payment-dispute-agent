"""The only code that talks to the bank."""

import httpx
import time


class NotFound(Exception):
    """The bank answered: this record does not exist. Retrying will not help."""


class BankUnavailable(Exception):
    """Timeout, connection failure or 5xx. The same request may work later."""


class BankRejected(Exception):
    """The bank understood the request and refused it. Retrying will not help."""


class BankClient:
    def __init__(self, http):
        self._http = http

    @classmethod
    def connect(cls, base_url: str) -> "BankClient":
        return cls(httpx.Client(base_url=base_url, timeout=5.0))

    def get_transaction(self, transaction_id: str) -> dict:
        return self._get(f"/cards/transactions/{transaction_id}")

    def list_transactions(self, customer_id: str) -> list[dict]:
        return self._get(f"/cards/customers/{customer_id}/transactions")

    def get_customer(self, customer_id: str) -> dict:
        return self._get(f"/crm/customers/{customer_id}")

    def get_shipment(self, transaction_id: str) -> dict:
        return self._get(f"/shipping/shipments/{transaction_id}")

    def issue_credit(self, *, transaction_id: str, amount_cents: int, idempotency_key: str) -> dict:
        return self._send(
            "POST", "/ledger/credits",
            json={"transaction_id": transaction_id, "amount_cents": amount_cents},
            headers={"Idempotency-Key": idempotency_key},
        )

    def _get(self, path: str):
        for attempt in range(3):  # attempt is 0, 1, 2
            try:
                return self._send("GET", path)
            except BankUnavailable:
                # TODO 1: if this was the last attempt, re-raise the error
                # TODO 2: otherwise wait, a little longer each time
                pass

    def _send(self, method: str, path: str, **kwargs):
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.TransportError as exc:
            raise BankUnavailable(f"{method} failed: {type(exc).__name__}") from exc
        if response.status_code == 404:
            raise NotFound(path)
        if response.status_code >= 500:
            raise BankUnavailable(f"{method} returned {response.status_code}")
        if response.status_code >= 400:
            raise BankRejected(f"{method} returned {response.status_code}: {response.text[:200]}")
        return response.json()
