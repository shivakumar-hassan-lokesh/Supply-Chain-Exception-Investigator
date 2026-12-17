"""Human approval: the store of proposed actions, their state machine, and the audit log.

Three stages are kept in three separate modules on purpose:

    drafting.py   the AGENT prepares a proposal          -> status PENDING_APPROVAL
    approvals.py  a HUMAN approves or rejects it          -> APPROVED / REJECTED
    execution.py  an APPROVED proposal is carried out     -> EXECUTED

The agent has no tool that reaches approve(), reject() or execution. A proposal can
only move along these edges, and every move (and every refused move) is written to an
append-only audit log:

    PENDING_APPROVAL --approve--> APPROVED --execute--> EXECUTED
    PENDING_APPROVAL --reject---> REJECTED

The approver signs a hash of the exact payload they saw. Execution re-checks that hash,
so a proposal cannot be changed between approval and execution.

The store is its own SQLite file (ACTIONS_DB_PATH, default data/actions.db). The
fictional supply-chain database stays read-only for every tool.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

PENDING, APPROVED, REJECTED, EXECUTED = "PENDING_APPROVAL", "APPROVED", "REJECTED", "EXECUTED"
STATUSES = (PENDING, APPROVED, REJECTED, EXECUTED)
KINDS = ("CUSTOMER_NOTIFICATION", "STOCK_TRANSFER_REQUEST")
# Names that may never approve: the agent, and anything that looks like it.
NON_HUMAN_ACTORS = {"", "agent", "model", "system", "assistant", "llm", "ai"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS action_proposals (
    proposal_id     TEXT PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('CUSTOMER_NOTIFICATION', 'STOCK_TRANSFER_REQUEST')),
    order_id        TEXT NOT NULL,
    payload         TEXT NOT NULL,              -- JSON shown to the approver, verbatim
    payload_sha256  TEXT NOT NULL,
    rationale       TEXT NOT NULL,              -- the agent's stated reason, with evidence
    status          TEXT NOT NULL CHECK (status IN ('PENDING_APPROVAL', 'APPROVED', 'REJECTED', 'EXECUTED')),
    proposed_by     TEXT NOT NULL,              -- 'agent:<model>'
    run_id          TEXT,                       -- the investigation that drafted it
    created_at      TEXT NOT NULL,
    decided_by      TEXT,
    decided_at      TEXT,
    decision_note   TEXT,
    approved_sha256 TEXT,                       -- hash the approver signed
    executed_by     TEXT,
    executed_at     TEXT,
    execution_result TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    entry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    at          TEXT NOT NULL,
    proposal_id TEXT,
    event       TEXT NOT NULL,   -- PROPOSED, APPROVED, REJECTED, EXECUTED, EXECUTION_BLOCKED, DECISION_BLOCKED
    actor       TEXT NOT NULL,
    details     TEXT NOT NULL    -- JSON
);
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
-- Effects of executed actions. Execution is SIMULATED: these tables are the outbox that a
-- real email service / warehouse system would read. Nothing leaves this computer.
CREATE TABLE IF NOT EXISTS notification_outbox (
    outbox_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL UNIQUE REFERENCES action_proposals(proposal_id),
    order_id    TEXT NOT NULL,
    recipient   TEXT NOT NULL,
    subject     TEXT NOT NULL,
    message     TEXT NOT NULL,
    queued_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transfer_requests (
    request_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id       TEXT NOT NULL UNIQUE REFERENCES action_proposals(proposal_id),
    order_id          TEXT NOT NULL,
    sku               TEXT NOT NULL,
    quantity          INTEGER NOT NULL,
    from_warehouse_id TEXT NOT NULL,
    to_warehouse_id   TEXT NOT NULL,
    submitted_at      TEXT NOT NULL
);
"""


class ApprovalError(Exception):
    """A requested transition is not allowed (wrong status, non-human approver, ...)."""


class ApprovalRequired(ApprovalError):
    """Execution was attempted on a proposal that a human has not approved."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def payload_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _is_human(actor: str | None) -> bool:
    a = (actor or "").strip().lower()
    return bool(a) and a not in NON_HUMAN_ACTORS and not a.startswith("agent")


class ActionStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        """A connection in autocommit mode; transitions use explicit BEGIN IMMEDIATE ... COMMIT.
        Closing without COMMIT (e.g. after an unexpected error) rolls the transaction back."""
        conn = sqlite3.connect(self.db_path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    # ------------------------------------------------------------------ audit
    @staticmethod
    def _audit(conn, proposal_id, event, actor, **details) -> None:
        conn.execute("INSERT INTO audit_log (at, proposal_id, event, actor, details) VALUES (?, ?, ?, ?, ?)",
                     (_now(), proposal_id, event, actor or "?", json.dumps(details, default=str)))

    def audit_log(self, proposal_id: str | None = None, limit: int = 500) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM audit_log WHERE (? IS NULL OR proposal_id = ?) "
                             "ORDER BY entry_id DESC LIMIT ?", (proposal_id, proposal_id, limit)).fetchall()
        return [{**dict(r), "details": json.loads(r["details"])} for r in rows]

    # ------------------------------------------------------------------ drafting (called by drafting.py)
    def propose(self, kind: str, order_id: str, payload: dict, rationale: str,
                proposed_by: str, run_id: str | None = None) -> dict:
        if kind not in KINDS:
            raise ApprovalError(f"unknown proposal kind {kind!r}")
        pid = "ACT-" + uuid.uuid4().hex[:8].upper()
        digest = payload_hash(payload)
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT INTO action_proposals (proposal_id, kind, order_id, payload, payload_sha256, rationale, "
                      "status, proposed_by, run_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (pid, kind, order_id, json.dumps(payload), digest, rationale, PENDING, proposed_by, run_id, _now()))
            self._audit(c, pid, "PROPOSED", proposed_by, kind=kind, order_id=order_id, payload=payload,
                        payload_sha256=digest, run_id=run_id)
            c.execute("COMMIT")
        return self.get(pid)

    # ------------------------------------------------------------------ reading
    def get(self, proposal_id: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM action_proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
        return self._row(r) if r else None

    def list(self, status: str | None = None, run_id: str | None = None, limit: int = 200) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM action_proposals WHERE (? IS NULL OR status = ?) "
                             "AND (? IS NULL OR run_id = ?) ORDER BY created_at DESC, rowid DESC LIMIT ?",
                             (status, status, run_id, run_id, limit)).fetchall()
        return [self._row(r) for r in rows]

    def counts(self) -> dict:
        with self._conn() as c:
            rows = c.execute("SELECT status, COUNT(*) AS n FROM action_proposals GROUP BY status").fetchall()
        return {s: 0 for s in STATUSES} | {r["status"]: r["n"] for r in rows}

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        d["execution_result"] = json.loads(d["execution_result"]) if d.get("execution_result") else None
        return d

    # ------------------------------------------------------------------ human decisions
    def approve(self, proposal_id: str, approver: str, note: str = "", seen_sha256: str | None = None) -> dict:
        return self._decide(proposal_id, approver, note, APPROVED, seen_sha256)

    def reject(self, proposal_id: str, approver: str, note: str = "") -> dict:
        return self._decide(proposal_id, approver, note, REJECTED, None)

    def _decide(self, proposal_id, approver, note, new_status, seen_sha256) -> dict:
        event = "APPROVED" if new_status == APPROVED else "REJECTED"
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT status, payload_sha256 FROM action_proposals WHERE proposal_id = ?",
                            (proposal_id,)).fetchone()
            problem = None
            if row is None:
                problem = "no such proposal"
            elif not _is_human(approver):
                problem = f"'{approver}' is not a human approver; the agent can never approve its own proposals"
            elif row["status"] != PENDING:
                problem = f"proposal is {row['status']}, only PENDING_APPROVAL can be {event.lower()}"
            elif new_status == APPROVED and seen_sha256 and seen_sha256 != row["payload_sha256"]:
                problem = "the proposal changed after it was displayed; review it again"
            if problem:
                self._audit(c, proposal_id, "DECISION_BLOCKED", approver, attempted=event, reason=problem)
                c.execute("COMMIT")
                raise ApprovalError(problem)
            c.execute("UPDATE action_proposals SET status = ?, decided_by = ?, decided_at = ?, decision_note = ?, "
                      "approved_sha256 = ? WHERE proposal_id = ? AND status = ?",
                      (new_status, approver.strip(), _now(), note or "",
                       row["payload_sha256"] if new_status == APPROVED else None, proposal_id, PENDING))
            self._audit(c, proposal_id, event, approver.strip(), note=note or "",
                        payload_sha256=row["payload_sha256"])
            c.execute("COMMIT")
        return self.get(proposal_id)

    # ------------------------------------------------------------------ execution (called by execution.py)
    def _claim_for_execution(self, conn, proposal_id: str, actor: str) -> sqlite3.Row:
        """Inside an open transaction: return the row if it may be executed, else audit + raise."""
        row = conn.execute("SELECT * FROM action_proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
        problem, exc = None, ApprovalError
        if row is None:
            problem = "no such proposal"
        elif row["status"] != APPROVED:
            problem, exc = f"proposal is {row['status']}; only an APPROVED proposal can be executed", ApprovalRequired
        elif not _is_human(actor):
            problem = f"'{actor}' cannot execute actions; a person must trigger execution"
        elif row["approved_sha256"] != payload_hash(json.loads(row["payload"])):
            problem = "payload no longer matches what the approver signed"
        if problem:
            self._audit(conn, proposal_id, "EXECUTION_BLOCKED", actor, reason=problem)
            conn.execute("COMMIT")
            raise exc(problem)
        return row

    def _mark_executed(self, conn, proposal_id: str, actor: str, result: dict) -> None:
        cur = conn.execute("UPDATE action_proposals SET status = ?, executed_by = ?, executed_at = ?, "
                           "execution_result = ? WHERE proposal_id = ? AND status = ?",
                           (EXECUTED, actor.strip(), _now(), json.dumps(result), proposal_id, APPROVED))
        if cur.rowcount != 1:  # pragma: no cover - guarded by BEGIN IMMEDIATE
            raise ApprovalError("proposal changed state during execution")
        self._audit(conn, proposal_id, "EXECUTED", actor.strip(), result=result)
