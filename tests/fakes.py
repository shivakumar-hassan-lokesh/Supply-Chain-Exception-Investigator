"""TEST DOUBLES ONLY. These are NOT the working agent.

The real agent's decisions come from a language model (scagent/providers/).
These scripted providers exist so the loop, validation, limits, and verifier
can be tested deterministically and offline. Their output must never be
presented as a real model run.
"""
from __future__ import annotations

import json
import re
from typing import Callable

from scagent.providers.base import ModelTurn, ToolCall, ToolResult


class ScriptedProvider:
    """Calls `policy(history, request)` each turn. `history` is a list of
    (name, arguments, result_envelope) for every tool call answered so far."""

    name = "test-double"
    model = "scripted-policy"

    def __init__(self, policy: Callable[[list, str], ModelTurn]):
        self.policy = policy
        self.history: list[tuple[str, dict, dict]] = []
        self.request = ""
        self._pending: dict[str, tuple[str, dict]] = {}
        self.user_messages: list[str] = []

    def start(self, system_prompt, user_message, tools):
        self.request = user_message
        self.tool_names = [t["name"] for t in tools]

    def step(self) -> ModelTurn:
        turn = self.policy(self.history, self.request)
        for c in turn.tool_calls:
            self._pending[c.id] = (c.name, c.arguments)
        return turn

    def add_tool_results(self, results: list[ToolResult]):
        for r in results:
            name, args = self._pending.pop(r.call_id)
            self.history.append((name, args, json.loads(r.content)))

    def add_user_message(self, text):
        self.user_messages.append(text)


_counter = {"n": 0}


def tc(name, args=None, parse_error=None) -> ToolCall:
    _counter["n"] += 1
    return ToolCall(id=f"call_{_counter['n']}", name=name, arguments=args, parse_error=parse_error)


def turn(text="", *calls) -> ModelTurn:
    return ModelTurn(text=text, tool_calls=list(calls), stop_reason="tool_use" if calls else "end_turn")


def act(*names) -> list[dict]:
    return [{"action": n, "details": f"{n.lower().replace('_', ' ')} (test double)"} for n in names]


def report(**overrides) -> dict:
    base = {
        "order_id": "ORD-1005", "issue_type": "NO_EXCEPTION", "summary": "s", "evidence": [],
        "cause_category": "NOT_APPLICABLE", "likely_cause": "n/a", "cause_status": "not_applicable",
        "uncertainties": [], "recommended_actions": act("NO_ACTION_NEEDED"),
        "recommendation": "none", "recommended_source_warehouse": None,
        "missing_information": [], "investigation_complete": True,
    }
    base.update(overrides)
    return base


def reactive_policy(history, request) -> ModelTurn:
    """A rule-based stand-in for the model that reacts to tool results.

    It makes the same kinds of decisions we want the LLM to make, so the loop and
    verifier can be exercised end to end without an API key.
    """
    m = re.search(r"ORD-\d{4}", request)
    if m is None:  # no order named: ask instead of guessing
        return turn("", tc("submit_report", report(
            order_id="UNKNOWN", issue_type="NEEDS_CLARIFICATION", summary="The request does not name an order.",
            recommended_actions=act("REQUEST_CLARIFICATION"), recommendation="Ask for the order number.",
            missing_information=["order number"], investigation_complete=False)))
    order_id = m.group(0)
    done = {(n, json.dumps(a, sort_keys=True)): r for n, a, r in history}

    def get(name, **a):
        return done.get((name, json.dumps(a, sort_keys=True)))

    def submit(**fields):
        return turn("", tc("submit_report", report(order_id=order_id, **fields)))

    order = get("get_order_details", order_id=order_id)
    if order is None:
        return turn("First I'll look up the order.", tc("get_order_details", {"order_id": order_id}))
    if not order["ok"]:
        if order["error"]["code"] == "NOT_FOUND":
            return submit(issue_type="ORDER_NOT_FOUND", summary=f"{order_id} does not exist.",
                          evidence=[f"get_order_details: NOT_FOUND for {order_id}"], likely_cause="unknown",
                          cause_status="unknown", recommended_actions=act("VERIFY_ORDER_ID"),
                          recommendation="Confirm the order ID with the customer.",
                          missing_information=["order record"])
        return submit(issue_type="INCONCLUSIVE", summary="Order lookup failed.", cause_category="UNKNOWN",
                      likely_cause="unknown", cause_status="unknown", recommended_actions=act("RETRY_LATER"),
                      recommendation="Retry later.", missing_information=["order details"],
                      investigation_complete=False)

    od = order["data"]
    ev = [f"get_order_details: {order_id} status {od['fulfillment_status']}, promised {od['promised_delivery_date']}"]

    if od["fulfillment_status"] in ("SHIPPED", "DELIVERED"):
        ship = get("get_shipment_status", order_id=order_id)
        if ship is None:
            return turn("The order has shipped, so I'll check tracking.", tc("get_shipment_status", {"order_id": order_id}))
        if not ship["ok"]:
            missing = ship["error"]["code"] == "NOT_FOUND"
            return submit(issue_type="MISSING_DATA" if missing else "INCONCLUSIVE",
                          summary=f"Shipment data unavailable ({ship['error']['code']}).",
                          evidence=ev + [f"get_shipment_status: {ship['error']['code']}"],
                          cause_category="MISSING_SHIPMENT_RECORD" if missing else "UNKNOWN",
                          likely_cause="unknown", cause_status="unknown", uncertainties=["carrier status unknown"],
                          recommended_actions=act("ESCALATE_TO_WAREHOUSE") if missing else act("RETRY_LATER", "CONTACT_CARRIER"),
                          recommendation="Obtain shipment records before concluding.",
                          missing_information=["shipment status and tracking events"], investigation_complete=False)
        s = ship["data"]["shipments"][0]
        ev.append(f"get_shipment_status: {s['shipment_id']} status {s['status']}, ETA {s['current_estimated_delivery_date']}")
        if s["is_delivered"] and "never arrived" in request:
            return submit(issue_type="INCONCLUSIVE", summary="Carrier shows delivered; customer disputes it.", evidence=ev,
                          cause_category="UNKNOWN", likely_cause="unknown", cause_status="unknown",
                          uncertainties=["carrier delivery scan vs. customer report"],
                          recommended_actions=act("CONTACT_CARRIER", "ESCALATE_TO_HUMAN"),
                          recommendation="Ask the carrier for proof of delivery.", investigation_complete=False,
                          missing_information=["proof of delivery"])
        if not (s["is_overdue"] or s["eta_after_promised_date"]):
            if not s["is_delivered"]:
                alerts = get("get_carrier_alerts", carrier=s["carrier"])
                if alerts is None:
                    return turn("On time per tracking; checking carrier alerts too.",
                                tc("get_carrier_alerts", {"carrier": s["carrier"]}))
                held = [a for a in (alerts["data"]["alerts"] if alerts["ok"] else [])
                        if a["active_on_investigation_date"] and any(
                            e["location"] == a["location"] and a["start_date"] <= e["event_date"] <= a["end_date"]
                            for e in s["events"])]
                if held:
                    return submit(issue_type="INCONCLUSIVE", summary="Tracking and a carrier alert disagree.",
                                  evidence=ev + [f"get_carrier_alerts: {held[0]['alert_id']} at {held[0]['location']}"],
                                  cause_category="UNKNOWN", likely_cause="unknown", cause_status="unknown",
                                  uncertainties=[f"tracking shows movement but {held[0]['alert_id']} says freight is held"],
                                  recommended_actions=act("CONTACT_CARRIER"), recommendation="Ask the carrier to confirm.",
                                  investigation_complete=False, missing_information=["carrier confirmation"])
            return submit(evidence=ev, summary="On track.", recommendation="No action needed.")
        if s["recorded_delay_reason"]:
            return submit(issue_type="DELAYED_DELIVERY", summary="Carrier-reported delay.", evidence=ev,
                          cause_category="CARRIER_REPORTED_DELAY", likely_cause=s["recorded_delay_reason"],
                          cause_status="confirmed", recommended_actions=act("NOTIFY_CUSTOMER"),
                          recommendation="Notify the customer of the revised ETA.")
        if s["dispatched_late"] and (s["days_since_last_event"] or 0) >= 3:
            alerts = get("get_carrier_alerts", carrier=s["carrier"])
            if alerts is None:
                return turn("Late dispatch, and tracking has stalled; checking alerts.",
                            tc("get_carrier_alerts", {"carrier": s["carrier"]}))
            matching = [a for a in alerts["data"]["alerts"] if a["location"] == s["last_event_location"]] if alerts["ok"] else []
            if matching:
                ev += [f"get_shipment_status: dispatched {s['dispatch_date']} vs ship-by {s['ship_by_date']}",
                       f"get_carrier_alerts: {matching[0]['alert_id']} at {matching[0]['location']}"]
                return submit(issue_type="DELAYED_DELIVERY", summary="Late dispatch and a hub backlog.", evidence=ev,
                              cause_category="LATE_DISPATCH", contributing_causes=["CARRIER_SERVICE_DISRUPTION"],
                              likely_cause="Late dispatch, then held in a hub backlog", cause_status="suspected",
                              recommended_actions=act("ESCALATE_TO_WAREHOUSE", "CONTACT_CARRIER"),
                              recommendation="Escalate the dispatch and ask the carrier for an ETA.")
        if s["dispatched_late"]:
            ev.append(f"get_shipment_status: dispatched {s['dispatch_date']} vs ship-by {s['ship_by_date']}")
            return submit(issue_type="DELAYED_DELIVERY", summary="Warehouse dispatched late.", evidence=ev,
                          cause_category="LATE_DISPATCH", likely_cause="Late dispatch", cause_status="confirmed",
                          recommended_actions=act("ESCALATE_TO_WAREHOUSE", "NOTIFY_CUSTOMER"),
                          recommendation="Escalate the late dispatch to the warehouse.")
        alerts = get("get_carrier_alerts", carrier=s["carrier"])
        if alerts is None:
            return turn("No reason recorded; checking carrier alerts.", tc("get_carrier_alerts", {"carrier": s["carrier"]}))
        matching = [a for a in alerts["data"]["alerts"] if a["location"] == s["last_event_location"]] if alerts["ok"] else []
        if matching:
            ev.append(f"get_carrier_alerts: {matching[0]['alert_id']} at {matching[0]['location']}")
            return submit(issue_type="DELAYED_DELIVERY", summary="Carrier service disruption.", evidence=ev,
                          cause_category="CARRIER_SERVICE_DISRUPTION", likely_cause=matching[0]["description"],
                          cause_status="suspected", recommended_actions=act("CONTACT_CARRIER", "NOTIFY_CUSTOMER"),
                          recommendation="Ask the carrier to confirm status.", investigation_complete=False)
        return submit(issue_type="DELAYED_DELIVERY", summary="Overdue with stalled tracking.", evidence=ev,
                      cause_category="TRACKING_STALLED", likely_cause="unknown", cause_status="unknown",
                      recommended_actions=act("CONTACT_CARRIER"), recommendation="Request a carrier trace.",
                      missing_information=["carrier explanation for the delay"])

    # Pending (or partially shipped): check every remaining line item at the order's warehouse.
    wh = od["fulfillment_warehouse_id"]
    partial = od["fulfillment_status"] == "PARTIALLY_SHIPPED"
    items = [{**i, "quantity": i.get("quantity_remaining", i["quantity"])} for i in od["items"]
             if i.get("quantity_remaining", i["quantity"]) > 0]
    unchecked = [i for i in items if get("check_inventory", sku=i["sku"], warehouse_id=wh) is None]
    if unchecked:
        return turn("Order not shipped; checking stock for each item.",
                    *[tc("check_inventory", {"sku": i["sku"], "warehouse_id": wh}) for i in unchecked])
    shorts = []
    if any(not get("check_inventory", sku=i["sku"], warehouse_id=wh)["ok"] for i in items):
        return submit(issue_type="INCONCLUSIVE", summary="Inventory system unavailable.", evidence=ev,
                      cause_category="UNKNOWN", likely_cause="unknown", cause_status="unknown",
                      recommended_actions=act("RETRY_LATER", "ESCALATE_TO_WAREHOUSE"),
                      recommendation="Retry once inventory data is available.",
                      missing_information=["stock levels"], investigation_complete=False)
    for i in items:
        inv = get("check_inventory", sku=i["sku"], warehouse_id=wh)["data"]
        ev.append(f"check_inventory: {i['sku']} at {wh} available {inv['available']} vs needed {i['quantity']}")
        if inv["available"] < i["quantity"]:
            shorts.append((i["sku"], i["quantity"] - inv["available"]))
    if not shorts:
        return submit(evidence=ev, summary="Stock is sufficient.", recommendation="No action needed.")
    pending_alt = [(sku, q) for sku, q in shorts
                   if get("find_alternative_stock", sku=sku, required_quantity=q, exclude_warehouse_id=wh) is None]
    if pending_alt:
        sku, q = pending_alt[0]
        return turn(f"{sku} is short by {q}; checking other warehouses.",
                    tc("find_alternative_stock", {"sku": sku, "required_quantity": q, "exclude_warehouse_id": wh}))
    source, uncovered = None, False
    for sku, q in shorts:
        alt = get("find_alternative_stock", sku=sku, required_quantity=q, exclude_warehouse_id=wh)["data"]
        ev.append(f"find_alternative_stock: {sku} sufficient at {alt['warehouses_with_sufficient_stock']}")
        if alt["warehouses_with_sufficient_stock"] and source is None:
            source = alt["warehouses_with_sufficient_stock"][0]
        uncovered |= not alt["warehouses_with_sufficient_stock"]
    actions = (["TRANSFER_STOCK"] if source else []) + (["EXPEDITE_REPLENISHMENT"] if uncovered else [])
    if od["is_past_promised_date"]:
        actions.append("NOTIFY_CUSTOMER")
    return submit(issue_type="PARTIAL_SHIPMENT" if partial else "INSUFFICIENT_INVENTORY", summary="Stock shortage.", evidence=ev,
                  cause_category="STOCK_SHORTAGE", likely_cause="Available stock below ordered quantity",
                  cause_status="confirmed", recommended_actions=act(*actions),
                  recommendation=f"Transfer from {source}." if source else "Expedite replenishment.",
                  recommended_source_warehouse=source)


def with_drafting(policy):
    """Wrap a policy so that, before submitting, it drafts the actions it recommends
    (a notification for NOTIFY_CUSTOMER, a transfer request for TRANSFER_STOCK), like the
    real model is told to. Skips drafting when the tools are not offered."""
    def wrapped(history, request):
        t = policy(history, request)
        sub_calls = [c for c in t.tool_calls if c.name == "submit_report"]
        if not sub_calls:
            return t
        rep = sub_calls[0].arguments
        names = [a["action"] for a in rep["recommended_actions"]]
        tried = {n for n, _a, _r in history}
        if any(r.get("error", {}).get("code") == "UNKNOWN_TOOL" for _n, _a, r in history):
            return t
        calls = []
        if "NOTIFY_CUSTOMER" in names and "draft_customer_notification" not in tried:
            calls.append(tc("draft_customer_notification", {
                "order_id": rep["order_id"], "subject": f"Update on your order {rep['order_id']}",
                "message": f"Your order {rep['order_id']} is delayed. We will update you as soon as we know more.",
                "rationale": "test double: notification backing NOTIFY_CUSTOMER"}))
        if "TRANSFER_STOCK" in names and "create_stock_transfer_request" not in tried:
            short = next((x for n, a, x in history if n == "find_alternative_stock" and x["ok"]
                          and rep["recommended_source_warehouse"] in x["data"]["warehouses_with_sufficient_stock"]), None)
            if short:
                calls.append(tc("create_stock_transfer_request", {
                    "order_id": rep["order_id"], "sku": short["data"]["sku"],
                    "quantity": short["data"]["required_quantity"],
                    "from_warehouse_id": rep["recommended_source_warehouse"],
                    "rationale": "test double: transfer backing TRANSFER_STOCK"}))
        return turn("Preparing the recommended actions for approval.", *calls) if calls else t
    return wrapped
