"""SQLite storage. The database, not the Python code, enforces the rules that must never break.

Every status change and its audit entry are written in one database transaction, so the audit
trail cannot disagree with the dispute.
"""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS disputes (
  id             TEXT PRIMARY KEY,
  customer_id    TEXT NOT NULL,
  transaction_id TEXT NOT NULL UNIQUE,            -- one dispute per transaction
  amount_cents   INTEGER NOT NULL CHECK (amount_cents > 0),
  reason         TEXT NOT NULL CHECK (reason IN ('NOT_RECEIVED','DUPLICATE','FRAUD')),
  description    TEXT NOT NULL,
  status         TEXT NOT NULL CHECK (status IN
    ('OPEN','INVESTIGATING','AWAITING_REVIEW','NEEDS_MANUAL','CREDIT_PENDING','CREDITED','DENIED')),
  attempt        INTEGER NOT NULL DEFAULT 0,      -- which investigation run owns this row
  recommendation TEXT,                            -- JSON
  decided_by     TEXT,
  decision_note  TEXT,
  credit_id      TEXT,
  updated_at     TEXT NOT NULL,
  -- No dispute is ever paid or denied without a named human.
  CHECK (status NOT IN ('CREDIT_PENDING','CREDITED','DENIED') OR decided_by IS NOT NULL),
  CHECK (status <> 'CREDITED' OR credit_id IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS audit (
  seq        INTEGER PRIMARY KEY AUTOINCREMENT,
  dispute_id TEXT NOT NULL REFERENCES disputes(id),
  at         TEXT NOT NULL,
  actor      TEXT NOT NULL,
  event      TEXT NOT NULL,
  detail     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_by_dispute ON audit(dispute_id, seq);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END;
"""

STALE_INVESTIGATION = timedelta(minutes=5)


class Conflict(Exception):
    """The dispute is not in a state that allows this change."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Store:
    def __init__(self, path: str):
        self.path = path
        with self._tx() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _tx(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:  # commits on success, rolls back on any exception
                yield db
        finally:
            db.close()

    def create(self, *, customer_id, transaction_id, amount_cents, reason, description, actor):
        dispute_id = f"D-{uuid.uuid4().hex[:12]}"
        try:
            with self._tx() as db:
                db.execute(
                    "INSERT INTO disputes (id, customer_id, transaction_id, amount_cents, reason,"
                    " description, status, updated_at) VALUES (?,?,?,?,?,?,'OPEN',?)",
                    (dispute_id, customer_id, transaction_id, amount_cents, reason,
                     description, _now()),
                )
                self._audit(db, dispute_id, actor, "dispute_opened", {"reason": reason})
        except sqlite3.IntegrityError as exc:
            if "disputes.transaction_id" in str(exc):
                raise Conflict("a dispute already exists for this transaction") from exc
            raise
        return self.get(dispute_id)

    def get(self, dispute_id: str) -> dict | None:
        with self._tx() as db:
            row = db.execute("SELECT * FROM disputes WHERE id = ?", (dispute_id,)).fetchone()
        if row is None:
            return None
        dispute = dict(row)
        if dispute["recommendation"]:
            dispute["recommendation"] = json.loads(dispute["recommendation"])
        return dispute

    def claim_for_investigation(self, dispute_id: str, actor: str) -> int:
        """Take ownership and return the attempt number.

        A run that died mid-way leaves INVESTIGATING behind, so it can be reclaimed once stale.
        The attempt number stops the old run from writing its result afterwards.
        """
        stale_before = (datetime.now(UTC) - STALE_INVESTIGATION).isoformat()
        with self._tx() as db:
            row = db.execute(
                "UPDATE disputes SET status='INVESTIGATING', attempt=attempt+1, updated_at=?"
                " WHERE id=? AND (status IN ('OPEN','NEEDS_MANUAL')"
                " OR (status='INVESTIGATING' AND updated_at < ?)) RETURNING attempt",
                (_now(), dispute_id, stale_before),
            ).fetchone()
            if row is None:
                raise Conflict("dispute cannot be investigated in its current status")
            attempt = row["attempt"]
            self._audit(db, dispute_id, actor, "investigation_started", {"attempt": attempt})
        return attempt

    def finish_investigation(self, dispute_id, attempt, *, status, recommendation, detail):
        encoded = json.dumps(recommendation) if recommendation else None
        self._change(
            dispute_id, "status='INVESTIGATING' AND attempt=?", (attempt,),
            {"status": status, "recommendation": encoded},
            actor="agent", event="investigation_finished", detail={"status": status, **detail},
        )

    def record_decision(self, dispute_id, *, credit: bool, actor, note, detail):
        self._change(
            dispute_id, "status IN ('AWAITING_REVIEW','NEEDS_MANUAL')", (),
            {"status": "CREDIT_PENDING" if credit else "DENIED",
             "decided_by": actor, "decision_note": note},
            actor=actor, event="human_decision", detail=detail,
        )

    def record_credit(self, dispute_id, credit_id, actor):
        self._change(
            dispute_id, "status='CREDIT_PENDING'", (),
            {"status": "CREDITED", "credit_id": credit_id},
            actor=actor, event="credit_issued", detail={"credit_id": credit_id},
        )

    def audit(self, dispute_id, actor, event, detail) -> None:
        with self._tx() as db:
            self._audit(db, dispute_id, actor, event, detail)

    def audit_trail(self, dispute_id: str) -> list[dict]:
        with self._tx() as db:
            rows = db.execute(
                "SELECT at, actor, event, detail FROM audit WHERE dispute_id=? ORDER BY seq",
                (dispute_id,),
            ).fetchall()
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]

    def _change(self, dispute_id, guard, guard_args, values, *, actor, event, detail):
        """Compare-and-set: the UPDATE only matches if the dispute is still in the right state."""
        columns = ", ".join(f"{name}=?" for name in values)  # names come from this file only
        with self._tx() as db:
            changed = db.execute(
                f"UPDATE disputes SET {columns}, updated_at=? WHERE id=? AND {guard}",
                (*values.values(), _now(), dispute_id, *guard_args),
            ).rowcount
            if changed != 1:
                raise Conflict("dispute changed or is not in a state that allows this")
            self._audit(db, dispute_id, actor, event, detail)

    @staticmethod
    def _audit(db, dispute_id, actor, event, detail) -> None:
        db.execute(
            "INSERT INTO audit (dispute_id, at, actor, event, detail) VALUES (?,?,?,?,?)",
            (dispute_id, _now(), actor, event, json.dumps(detail)),
        )
