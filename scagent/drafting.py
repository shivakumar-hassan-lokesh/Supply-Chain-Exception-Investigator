"""Drafting tools: the agent PREPARES an action; it never performs one.

Each tool checks the draft against the (read-only) supply-chain database, then stores
it as a proposal with status PENDING_APPROVAL (see approvals.py). The tool result tells
the model plainly that nothing was sent or moved. There is no tool to approve, reject
or execute: those happen only through the web page or CLI, by a person.

Fields the model could get wrong are derived from the database instead of trusted:
the notification recipient is the order's customer, and the transfer destination is
the order's own fulfillment warehouse.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from .approvals import ActionStore
from .tools import NotFound

MAX_SUBJECT, MAX_MESSAGE, MAX_RATIONALE = 120, 1500, 600


class DraftRejected(Exception):
    """The draft is inconsistent with the data (reported to the model as INVALID_ARGUMENT)."""


@dataclass
class DraftContext:
    store: ActionStore
    run_id: str
    proposed_by: str  # "agent:<model>"


def _order(conn, order_id):
    row = conn.execute("SELECT order_id, customer_name, warehouse_id, fulfillment_status FROM orders "
                       "WHERE order_id = ?", (order_id,)).fetchone()
    if row is None:
        raise NotFound(f"No order with order_id '{order_id}' exists.")
    return row


def _text(value: str, name: str, limit: int) -> str:
    value = (value or "").strip()
    if not value:
        raise DraftRejected(f"'{name}' must not be empty")
    if len(value) > limit:
        raise DraftRejected(f"'{name}' is limited to {limit} characters")
    return value


def _pending(proposal: dict, what: str) -> dict:
    return {
        "proposal_id": proposal["proposal_id"],
        "status": proposal["status"],
        "kind": proposal["kind"],
        "payload": proposal["payload"],
        "note": f"{what} was DRAFTED ONLY. It is waiting for a human to approve or reject it. Nothing was "
                "sent or changed, and you cannot approve or execute it. In your report, say it is "
                "pending approval; never say it was done.",
    }


def draft_customer_notification(conn: sqlite3.Connection, today: date, ctx: DraftContext,
                                order_id: str, subject: str, message: str, rationale: str) -> dict:
    order = _order(conn, order_id)
    payload = {
        "recipient": order["customer_name"],          # from the database, not from the model
        "order_id": order_id,
        "subject": _text(subject, "subject", MAX_SUBJECT),
        "message": _text(message, "message", MAX_MESSAGE),
    }
    proposal = ctx.store.propose("CUSTOMER_NOTIFICATION", order_id, payload,
                                 _text(rationale, "rationale", MAX_RATIONALE), ctx.proposed_by, ctx.run_id)
    return _pending(proposal, "The customer notification")


def create_stock_transfer_request(conn: sqlite3.Connection, today: date, ctx: DraftContext,
                                  order_id: str, sku: str, quantity: int, from_warehouse_id: str,
                                  rationale: str) -> dict:
    order = _order(conn, order_id)
    to_wh = order["warehouse_id"]
    if order["fulfillment_status"] not in ("PENDING_FULFILLMENT", "PARTIALLY_SHIPPED"):
        raise DraftRejected(f"{order_id} is {order['fulfillment_status']}; stock transfers only help orders "
                            "that are still waiting to ship")
    item = conn.execute("SELECT quantity FROM order_items WHERE order_id = ? AND sku = ?", (order_id, sku)).fetchone()
    if item is None:
        raise DraftRejected(f"{sku} is not a line item of {order_id}")
    if quantity > item["quantity"]:
        raise DraftRejected(f"quantity {quantity} exceeds the {item['quantity']} units of {sku} ordered on {order_id}")
    if from_warehouse_id == to_wh:
        raise DraftRejected(f"{from_warehouse_id} is the order's own warehouse; choose another source")
    src = conn.execute("SELECT on_hand - reserved AS available FROM inventory WHERE sku = ? AND warehouse_id = ?",
                       (sku, from_warehouse_id)).fetchone()
    if conn.execute("SELECT 1 FROM warehouses WHERE warehouse_id = ?", (from_warehouse_id,)).fetchone() is None:
        raise NotFound(f"No warehouse with warehouse_id '{from_warehouse_id}' exists.")
    available = src["available"] if src else 0
    if available < quantity:
        raise DraftRejected(f"{from_warehouse_id} has only {available} available units of {sku}; it cannot "
                            f"supply {quantity}")
    payload = {"order_id": order_id, "sku": sku, "quantity": quantity,
               "from_warehouse_id": from_warehouse_id, "to_warehouse_id": to_wh,
               "source_available_when_drafted": available}
    proposal = ctx.store.propose("STOCK_TRANSFER_REQUEST", order_id, payload,
                                 _text(rationale, "rationale", MAX_RATIONALE), ctx.proposed_by, ctx.run_id)
    return _pending(proposal, "The stock transfer request")
