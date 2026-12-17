"""Execution of APPROVED actions only.

This is the third, separate stage (drafting -> approval -> execution). Nothing here is
reachable from the agent: it is called by the web page or the CLI when a person clicks
"Execute" on a proposal that a person already approved.

Execution is SIMULATED for this project: an approved customer notification is queued in
`notification_outbox` and an approved transfer is filed in `transfer_requests` (both in
the actions database). No email is sent and no inventory changes; a real deployment would
plug its email service or warehouse system in here.
"""
from __future__ import annotations

import json

from .approvals import ActionStore, ApprovalRequired, _now  # noqa: F401  (re-exported for callers)


def execute_approved(store: ActionStore, proposal_id: str, actor: str) -> dict:
    """Carry out one approved proposal. Raises ApprovalRequired if it is not APPROVED."""
    with store._conn() as c:
        c.execute("BEGIN IMMEDIATE")
        row = store._claim_for_execution(c, proposal_id, actor)   # audits + raises if not allowed
        payload = json.loads(row["payload"])
        if row["kind"] == "CUSTOMER_NOTIFICATION":
            cur = c.execute("INSERT INTO notification_outbox (proposal_id, order_id, recipient, subject, message, queued_at) "
                            "VALUES (?, ?, ?, ?, ?, ?)", (proposal_id, row["order_id"], payload["recipient"],
                                                          payload["subject"], payload["message"], _now()))
            result = {"effect": "notification queued in outbox (simulated, not sent)", "outbox_id": cur.lastrowid}
        else:
            cur = c.execute("INSERT INTO transfer_requests (proposal_id, order_id, sku, quantity, from_warehouse_id, "
                            "to_warehouse_id, submitted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (proposal_id, row["order_id"], payload["sku"], payload["quantity"],
                             payload["from_warehouse_id"], payload["to_warehouse_id"], _now()))
            result = {"effect": "transfer request filed (simulated; inventory unchanged)", "request_id": cur.lastrowid}
        store._mark_executed(c, proposal_id, actor, result)
        c.execute("COMMIT")
    return store.get(proposal_id)


def outbox(store: ActionStore) -> dict:
    with store._conn() as c:
        return {"notifications": [dict(r) for r in c.execute("SELECT * FROM notification_outbox ORDER BY outbox_id DESC")],
                "transfer_requests": [dict(r) for r in c.execute("SELECT * FROM transfer_requests ORDER BY request_id DESC")]}
