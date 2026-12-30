"""HTTP API. Analysts open and investigate disputes; reviewers decide them.

Start it with:  uvicorn dispute_agent.api:from_env --factory --env-file .env --port 8000
"""

import logging
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from dispute_agent import logs, policy
from dispute_agent.agent import investigate
from dispute_agent.bank_client import BankClient, BankRejected, BankUnavailable, NotFound
from dispute_agent.config import Principal, Settings
from dispute_agent.logs import log
from dispute_agent.models import Model, ModelError, build_model
from dispute_agent.store import Conflict, Store
from dispute_agent.tools import Toolbox


class NewDispute(BaseModel):
    customer_id: str = Field(pattern=r"^CUS\d{1,10}$")
    transaction_id: str = Field(pattern=r"^T\d{1,10}$")
    reason: Literal["NOT_RECEIVED", "DUPLICATE", "FRAUD"]
    description: str = Field(min_length=1, max_length=2000)


class Decision(BaseModel):
    outcome: Literal["CREDIT", "DENY"]
    note: str = Field(min_length=1, max_length=1000)


def create_app(settings: Settings, bank: BankClient, model: Model) -> FastAPI:
    logs.configure()
    store = Store(settings.database_path)
    app = FastAPI(title="Payment dispute agent", version="0.1.0")
    api_key = APIKeyHeader(name="X-API-Key", auto_error=False)

    def current_user(key: Annotated[str | None, Security(api_key)]) -> Principal:
        principal = settings.api_keys.get(key or "")
        if principal is None:
            raise HTTPException(401, "missing or unknown API key")
        return principal

    def reviewer(user: Annotated[Principal, Depends(current_user)]) -> Principal:
        if user.role not in ("reviewer", "senior_reviewer"):
            raise HTTPException(403, "only reviewers can decide disputes")
        return user

    AnyUser = Annotated[Principal, Depends(current_user)]
    Reviewer = Annotated[Principal, Depends(reviewer)]

    def load(dispute_id: str) -> dict:
        dispute = store.get(dispute_id)
        if dispute is None:
            raise HTTPException(404, "dispute not found")
        return dispute

    def pay(dispute: dict, actor: str) -> None:
        """Safe to call again: the key is the same every time, so the bank pays at most once."""
        try:
            credit = bank.issue_credit(
                transaction_id=dispute["transaction_id"],
                amount_cents=dispute["amount_cents"],
                idempotency_key=f"dispute-{dispute['id']}",
            )
        except (BankUnavailable, BankRejected, NotFound) as exc:
            log("credit_failed", logging.ERROR, dispute_id=dispute["id"], cause=str(exc))
            store.audit(dispute["id"], actor, "credit_failed", {"cause": type(exc).__name__})
            return  # stays CREDIT_PENDING, visible to the caller and retryable
        try:
            store.record_credit(dispute["id"], credit["credit_id"], actor)
        except Conflict:
            return  # a parallel retry recorded this same credit first
        log("credit_issued", dispute_id=dispute["id"], credit_id=credit["credit_id"])

    @app.post("/disputes", status_code=201)
    def open_dispute(body: NewDispute, user: AnyUser):
        try:
            transaction = bank.get_transaction(body.transaction_id)
        except NotFound:
            transaction = None
        except BankUnavailable as exc:
            raise HTTPException(503, "the bank is unavailable, try again shortly") from exc
        # Same answer for "missing" and "not yours", so ids cannot be probed.
        if transaction is None or transaction["customer_id"] != body.customer_id:
            raise HTTPException(404, "transaction not found for this customer")
        try:
            dispute = store.create(
                **body.model_dump(), amount_cents=transaction["amount_cents"], actor=user.name)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        log("dispute_opened", dispute_id=dispute["id"], reason=body.reason)
        return dispute

    @app.post("/disputes/{dispute_id}/investigate")
    def run_investigation(dispute_id: str, user: AnyUser):
        dispute = load(dispute_id)
        try:
            attempt = store.claim_for_investigation(dispute_id, user.name)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

        toolbox = Toolbox(bank, dispute["customer_id"], dispute["transaction_id"])
        try:
            result = investigate(dispute, toolbox, model)
        except Exception as exc:
            # The one deliberate catch-all: whatever broke, the dispute must reach a person.
            expected = isinstance(exc, ModelError | BankUnavailable | BankRejected)
            log("investigation_failed", logging.ERROR, exc_info=not expected,
                dispute_id=dispute_id, cause=f"{type(exc).__name__}: {exc}")
            status, recommendation = "NEEDS_MANUAL", None
            detail = {"model": model.name, "cause": type(exc).__name__}
        else:
            status, recommendation = "AWAITING_REVIEW", result.recommendation
            detail = {
                "model": model.name,
                "outcome": recommendation["outcome"],
                "policy_flags": recommendation["policy_flags"],
                "steps": result.steps,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
            }
        try:
            store.finish_investigation(
                dispute_id, attempt, status=status, recommendation=recommendation, detail=detail)
        except Conflict as exc:
            raise HTTPException(409, "a newer investigation took over") from exc
        log("investigation_finished", dispute_id=dispute_id, status=status, **detail)
        return load(dispute_id)

    @app.post("/disputes/{dispute_id}/decision")
    def decide(dispute_id: str, body: Decision, user: Reviewer):
        dispute = load(dispute_id)
        credit = body.outcome == "CREDIT"
        if credit and not policy.may_approve_credit(user.role, dispute["amount_cents"]):
            raise HTTPException(403, "credits of $1,000 or more need a senior reviewer")
        recommended = (dispute["recommendation"] or {}).get("outcome")
        detail = {"outcome": body.outcome, "recommended": recommended}
        try:
            store.record_decision(
                dispute_id, credit=credit, actor=user.name, note=body.note, detail=detail)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        log("human_decision", dispute_id=dispute_id, reviewer=user.name, **detail)
        if credit:
            pay(dispute, user.name)
        return load(dispute_id)

    @app.post("/disputes/{dispute_id}/retry-credit")
    def retry_credit(dispute_id: str, user: Reviewer):
        """Finish a credit that a human already approved but the bank could not pay."""
        dispute = load(dispute_id)
        if dispute["status"] != "CREDIT_PENDING":
            raise HTTPException(409, "no approved credit is waiting")
        pay(dispute, user.name)
        return load(dispute_id)

    @app.get("/disputes/{dispute_id}")
    def get_dispute(dispute_id: str, user: AnyUser):
        return load(dispute_id)

    @app.get("/disputes/{dispute_id}/audit")
    def get_audit(dispute_id: str, user: AnyUser):
        load(dispute_id)
        return store.audit_trail(dispute_id)

    @app.get("/healthz")
    def healthz():
        store.get("health-check")  # proves the database answers
        return {"status": "ok", "model": model.name}

    return app


def from_env() -> FastAPI:
    settings = Settings.from_env()
    return create_app(
        settings,
        BankClient.connect(settings.bank_url),
        build_model(settings.agent_model, settings.claude_model),
    )
