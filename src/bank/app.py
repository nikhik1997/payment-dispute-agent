"""Mock bank: three "legacy systems" (cards, CRM, shipping) plus the ledger that pays credits.

This stands in for the customer's environment. It is unauthenticated, so run it on localhost only.
The agent only relies on the contract in docs/bank-openapi.json, not on this code.
"""

import threading

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from bank import data


class CreditRequest(BaseModel):
    transaction_id: str
    amount_cents: int = Field(gt=0)


def create_app() -> FastAPI:
    app = FastAPI(title="Harbor Trust mock bank", version="1.0")
    transactions = data.transactions()
    credits_by_key: dict[str, dict] = {}
    credited_transactions: set[str] = set()
    lock = threading.Lock()
    app.state.fail_next = 0

    @app.middleware("http")
    async def simulate_outage(request: Request, call_next):
        if not request.url.path.startswith("/_sim") and app.state.fail_next > 0:
            app.state.fail_next -= 1
            return JSONResponse({"detail": "simulated outage"}, status_code=503)
        return await call_next(request)

    @app.post("/_sim/fail-next/{count}", tags=["simulation"])
    def fail_next(count: int):
        """Make the next N calls return 503, so you can watch the agent handle an outage."""
        app.state.fail_next = count
        return {"fail_next": count}

    @app.get("/cards/transactions/{transaction_id}", tags=["cards"])
    def get_transaction(transaction_id: str):
        if transaction_id not in transactions:
            raise HTTPException(404, "transaction not found")
        return transactions[transaction_id]

    @app.get("/cards/customers/{customer_id}/transactions", tags=["cards"])
    def list_transactions(customer_id: str):
        return [t for t in transactions.values() if t["customer_id"] == customer_id]

    @app.get("/crm/customers/{customer_id}", tags=["crm"])
    def get_customer(customer_id: str):
        if customer_id not in data.CUSTOMERS:
            raise HTTPException(404, "customer not found")
        return {"id": customer_id, **data.CUSTOMERS[customer_id]}

    @app.get("/shipping/shipments/{transaction_id}", tags=["shipping"])
    def get_shipment(transaction_id: str):
        if transaction_id not in data.SHIPMENTS:
            raise HTTPException(404, "no shipment for this transaction")
        return {"transaction_id": transaction_id, **data.SHIPMENTS[transaction_id]}

    @app.post("/ledger/credits", status_code=201, tags=["ledger"])
    def issue_credit(body: CreditRequest, idempotency_key: str = Header(min_length=1)):
        """Pay a credit. Same key + same body returns the first result; it never pays twice."""
        with lock:
            previous = credits_by_key.get(idempotency_key)
            if previous:
                same = (previous["transaction_id"], previous["amount_cents"]) == (
                    body.transaction_id, body.amount_cents)
                if not same:
                    raise HTTPException(422, "idempotency key reused with a different body")
                return previous
            txn = transactions.get(body.transaction_id)
            if txn is None:
                raise HTTPException(404, "transaction not found")
            if body.amount_cents > txn["amount_cents"]:
                raise HTTPException(422, "credit exceeds the original transaction")
            if body.transaction_id in credited_transactions:
                raise HTTPException(409, "transaction already credited")
            credit = {"credit_id": f"CR{len(credits_by_key) + 1:04d}", **body.model_dump()}
            credits_by_key[idempotency_key] = credit
            credited_transactions.add(body.transaction_id)
            return credit

    @app.get("/ledger/credits", tags=["ledger"])
    def list_credits():
        return list(credits_by_key.values())

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    return app


app = create_app()
