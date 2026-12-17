"""Human approval: state machine, approval enforcement, execution, and the audit log."""
import sqlite3

import pytest

from scagent.approvals import (APPROVED, EXECUTED, PENDING, REJECTED, ActionStore, ApprovalError,
                               ApprovalRequired)
from scagent.execution import execute_approved, outbox

NOTE = {"recipient": "Fourth Coffee", "order_id": "ORD-1010", "subject": "Delay", "message": "Your order is late."}
XFER = {"order_id": "ORD-1001", "sku": "SKU-202", "quantity": 38, "from_warehouse_id": "WH-CHI",
        "to_warehouse_id": "WH-BOS", "source_available_when_drafted": 80}


@pytest.fixture()
def store(tmp_path):
    return ActionStore(tmp_path / "actions.db")


def propose(store, kind="CUSTOMER_NOTIFICATION", payload=NOTE):
    return store.propose(kind, payload["order_id"], payload, "because evidence", "agent:test", "RUN-1")


def events(store, pid):
    return [e["event"] for e in reversed(store.audit_log(pid))]


def test_new_proposal_is_pending_and_audited(store):
    p = propose(store)
    assert p["status"] == PENDING and p["proposed_by"] == "agent:test" and p["payload"] == NOTE
    assert events(store, p["proposal_id"]) == ["PROPOSED"]


def test_pending_proposal_cannot_be_executed(store):
    p = propose(store)
    with pytest.raises(ApprovalRequired):
        execute_approved(store, p["proposal_id"], "Jane Doe")
    assert store.get(p["proposal_id"])["status"] == PENDING
    assert events(store, p["proposal_id"]) == ["PROPOSED", "EXECUTION_BLOCKED"]
    assert outbox(store) == {"notifications": [], "transfer_requests": []}


def test_approve_then_execute_notification(store):
    p = propose(store)
    a = store.approve(p["proposal_id"], "Jane Doe", "looks right", seen_sha256=p["payload_sha256"])
    assert a["status"] == APPROVED and a["decided_by"] == "Jane Doe" and a["approved_sha256"] == p["payload_sha256"]
    assert outbox(store)["notifications"] == []          # approval alone does nothing
    x = execute_approved(store, p["proposal_id"], "Jane Doe")
    assert x["status"] == EXECUTED and "simulated" in x["execution_result"]["effect"]
    box = outbox(store)["notifications"]
    assert len(box) == 1 and box[0]["recipient"] == "Fourth Coffee"
    assert events(store, p["proposal_id"]) == ["PROPOSED", "APPROVED", "EXECUTED"]


def test_approve_then_execute_transfer(store):
    p = propose(store, "STOCK_TRANSFER_REQUEST", XFER)
    store.approve(p["proposal_id"], "Sam Lee")
    execute_approved(store, p["proposal_id"], "Sam Lee")
    req = outbox(store)["transfer_requests"]
    assert len(req) == 1 and req[0]["from_warehouse_id"] == "WH-CHI" and req[0]["quantity"] == 38


def test_rejected_proposal_can_never_execute(store):
    p = propose(store)
    r = store.reject(p["proposal_id"], "Jane Doe", "wrong ETA")
    assert r["status"] == REJECTED and r["decision_note"] == "wrong ETA"
    with pytest.raises(ApprovalRequired):
        execute_approved(store, p["proposal_id"], "Jane Doe")
    with pytest.raises(ApprovalError):
        store.approve(p["proposal_id"], "Jane Doe")     # no re-approval after a rejection
    assert events(store, p["proposal_id"]) == ["PROPOSED", "REJECTED", "EXECUTION_BLOCKED", "DECISION_BLOCKED"]


def test_executed_only_once(store):
    p = propose(store)
    store.approve(p["proposal_id"], "Jane Doe")
    execute_approved(store, p["proposal_id"], "Jane Doe")
    with pytest.raises(ApprovalRequired):
        execute_approved(store, p["proposal_id"], "Jane Doe")
    assert len(outbox(store)["notifications"]) == 1


@pytest.mark.parametrize("actor", ["", "  ", "agent", "agent:gpt-5", "model", "system", "AI"])
def test_agent_or_blank_cannot_approve(store, actor):
    p = propose(store)
    with pytest.raises(ApprovalError):
        store.approve(p["proposal_id"], actor)
    assert store.get(p["proposal_id"])["status"] == PENDING
    assert events(store, p["proposal_id"])[-1] == "DECISION_BLOCKED"


def test_agent_cannot_execute_even_if_approved(store):
    p = propose(store)
    store.approve(p["proposal_id"], "Jane Doe")
    with pytest.raises(ApprovalError):
        execute_approved(store, p["proposal_id"], "agent:gpt-5")
    assert store.get(p["proposal_id"])["status"] == APPROVED


def test_approval_binds_to_the_payload_that_was_shown(store):
    p = propose(store)
    with pytest.raises(ApprovalError, match="changed"):
        store.approve(p["proposal_id"], "Jane Doe", seen_sha256="0" * 64)
    assert store.get(p["proposal_id"])["status"] == PENDING


def test_tampered_payload_blocks_execution(store):
    p = propose(store)
    store.approve(p["proposal_id"], "Jane Doe")
    with sqlite3.connect(store.db_path) as c:   # someone edits the stored message after approval
        c.execute("UPDATE action_proposals SET payload = ? WHERE proposal_id = ?",
                  ('{"recipient": "x", "order_id": "ORD-1010", "subject": "s", "message": "changed"}', p["proposal_id"]))
    with pytest.raises(ApprovalError, match="no longer matches"):
        execute_approved(store, p["proposal_id"], "Jane Doe")
    assert outbox(store)["notifications"] == []


def test_audit_log_is_append_only(store):
    p = propose(store)
    with sqlite3.connect(store.db_path) as c:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            c.execute("UPDATE audit_log SET actor = 'someone else'")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            c.execute("DELETE FROM audit_log")
    assert events(store, p["proposal_id"]) == ["PROPOSED"]


def test_unknown_proposal(store):
    with pytest.raises(ApprovalError):
        store.approve("ACT-NOPE", "Jane Doe")
    with pytest.raises(ApprovalError):
        execute_approved(store, "ACT-NOPE", "Jane Doe")


def test_counts_and_filters(store):
    a, b = propose(store), propose(store, "STOCK_TRANSFER_REQUEST", XFER)
    store.reject(b["proposal_id"], "Jane Doe")
    assert store.counts()[PENDING] == 1 and store.counts()[REJECTED] == 1
    assert [p["proposal_id"] for p in store.list(status=PENDING)] == [a["proposal_id"]]
    assert len(store.list(run_id="RUN-1")) == 2
