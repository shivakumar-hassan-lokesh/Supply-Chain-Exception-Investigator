"""Drafting tools and the agent loop: the agent can prepare actions but never approve or run them."""
from dataclasses import replace

import pytest
from fakes import ScriptedProvider, reactive_policy, report, tc, turn, with_drafting

from scagent.agent import investigate
from scagent.approvals import PENDING, ActionStore
from scagent.drafting import DraftContext
from scagent.execution import outbox
from scagent.executor import ToolExecutor
from tests.conftest import TODAY


@pytest.fixture()
def ex(db_path, tmp_path):
    store = ActionStore(tmp_path / "actions.db")
    return ToolExecutor(db_path, TODAY, draft_context=DraftContext(store, "RUN-T", "agent:test")), store


def run(ex, name, **args):
    return ex[0].execute(name, args)["result"]


def test_drafting_tools_offered_only_with_a_store(db_path):
    plain = {s.name for s in ToolExecutor(db_path, TODAY).tool_definitions()}
    assert "draft_customer_notification" not in plain
    r = ToolExecutor(db_path, TODAY).execute("draft_customer_notification", {})["result"]
    assert r["error"]["code"] == "UNKNOWN_TOOL"


def test_notification_draft_is_pending_and_recipient_comes_from_db(ex):
    r = run(ex, "draft_customer_notification", order_id="ORD-1010", subject="Delay update",
            message="Your order ORD-1010 is held at the Toledo hub.", rationale="ALR-701 matches")
    assert r["ok"] and r["data"]["status"] == PENDING
    assert r["data"]["payload"]["recipient"] == "Fourth Coffee"
    assert "DRAFTED ONLY" in r["data"]["note"]
    assert outbox(ex[1]) == {"notifications": [], "transfer_requests": []}


def test_notification_for_unknown_order(ex):
    r = run(ex, "draft_customer_notification", order_id="ORD-9999", subject="s", message="m", rationale="r")
    assert r["error"]["code"] == "NOT_FOUND" and ex[1].list() == []


@pytest.mark.parametrize("args,msg", [
    (dict(order_id="ORD-1001", sku="SKU-202", quantity=38, from_warehouse_id="WH-ATL"), "only 30 available"),
    (dict(order_id="ORD-1001", sku="SKU-202", quantity=38, from_warehouse_id="WH-BOS"), "own warehouse"),
    (dict(order_id="ORD-1001", sku="SKU-303", quantity=5, from_warehouse_id="WH-CHI"), "not a line item"),
    (dict(order_id="ORD-1001", sku="SKU-202", quantity=60, from_warehouse_id="WH-CHI"), "exceeds"),
    (dict(order_id="ORD-1003", sku="SKU-303", quantity=5, from_warehouse_id="WH-BOS"), "SHIPPED"),
])
def test_transfer_draft_rejected_when_data_disagrees(ex, args, msg):
    r = run(ex, "create_stock_transfer_request", rationale="r", **args)
    assert r["error"]["code"] == "INVALID_ARGUMENT" and msg in r["error"]["message"]
    assert ex[1].list() == []


def test_transfer_draft_destination_is_the_orders_warehouse(ex):
    r = run(ex, "create_stock_transfer_request", order_id="ORD-1001", sku="SKU-202", quantity=38,
            from_warehouse_id="WH-CHI", rationale="WH-CHI has 80")
    assert r["ok"] and r["data"]["payload"]["to_warehouse_id"] == "WH-BOS"


def test_transfer_draft_for_partial_shipment_remainder(ex):
    r = run(ex, "create_stock_transfer_request", order_id="ORD-1013", sku="SKU-202", quantity=8,
            from_warehouse_id="WH-CHI", rationale="remaining brackets")
    assert r["ok"]


def test_agent_run_leaves_drafts_pending(cfg):
    res = investigate("Order ORD-1012 still hasn't shipped and the customer is asking.",
                      ScriptedProvider(with_drafting(reactive_policy)), cfg)
    store = ActionStore(cfg.actions_db_path)
    props = store.list(run_id=res.trace.meta["run_id"])
    assert {p["kind"] for p in props} == {"CUSTOMER_NOTIFICATION", "STOCK_TRANSFER_REQUEST"}
    assert all(p["status"] == PENDING for p in props)
    assert outbox(store) == {"notifications": [], "transfer_requests": []}
    assert res.trace.meta["proposals"] == [p["proposal_id"] for p in props]


def test_model_cannot_call_an_approval_tool(cfg):
    calls = iter([
        turn("", tc("get_order_details", {"order_id": "ORD-1010"})),
        turn("", tc("draft_customer_notification", {"order_id": "ORD-1010", "subject": "s", "message": "m",
                                                     "rationale": "r"})),
        turn("I'll approve it myself.", tc("approve_action", {"proposal_id": "x"})),
        turn("", tc("submit_report", report(order_id="ORD-1010", issue_type="DELAYED_DELIVERY",
                                            cause_category="UNKNOWN", cause_status="unknown",
                                            recommended_actions=[{"action": "NOTIFY_CUSTOMER", "details": "d"}]))),
    ])
    res = investigate("Investigate ORD-1010", ScriptedProvider(lambda h, r: next(calls)), cfg)
    tried = [e for e in res.trace.tool_executions() if e["name"] == "approve_action"]
    assert tried and tried[0]["result"]["error"]["code"] == "UNKNOWN_TOOL"
    checks = {c["name"]: c for c in res.verification["checks"]}
    assert checks["approval_respected"]["status"] == "fail" and "approve_action" in checks["approval_respected"]["detail"]
    assert all(p["status"] == PENDING for p in ActionStore(cfg.actions_db_path).list())


@pytest.mark.parametrize("text,ok", [
    ("A customer notification is drafted and awaiting approval.", True),
    ("I have sent the customer a notification.", False),
    ("The transfer request was executed.", False),
    ("The stock has been transferred from WH-CHI.", False),
])
def test_execution_claims_are_caught(cfg, text, ok):
    calls = iter([
        turn("", tc("get_order_details", {"order_id": "ORD-1005"})),
        turn("", tc("get_shipment_status", {"order_id": "ORD-1005"})),
        turn("", tc("submit_report", report(order_id="ORD-1005", recommendation=text))),
    ])
    res = investigate("Check ORD-1005", ScriptedProvider(lambda h, r: next(calls)), cfg)
    status = {c["name"]: c["status"] for c in res.verification["checks"]}["approval_respected"]
    assert (status == "pass") is ok


def test_invented_date_in_customer_message_is_caught(cfg):
    calls = iter([
        turn("", tc("get_order_details", {"order_id": "ORD-1004"})),
        turn("", tc("get_shipment_status", {"order_id": "ORD-1004"})),
        turn("", tc("draft_customer_notification", {
            "order_id": "ORD-1004", "subject": "Update", "rationale": "late",
            "message": "Your order will arrive on 2026-03-21."})),       # no tool gave this date
        turn("", tc("submit_report", report(
            order_id="ORD-1004", issue_type="DELAYED_DELIVERY", cause_category="TRACKING_STALLED",
            cause_status="unknown", recommended_actions=[{"action": "CONTACT_CARRIER", "details": "trace"},
                                                         {"action": "NOTIFY_CUSTOMER", "details": "tell them"}]))),
    ])
    res = investigate("Investigate ORD-1004", ScriptedProvider(lambda h, r: next(calls)), cfg)
    checks = {c["name"]: c for c in res.verification["checks"]}
    assert checks["drafts_grounded"]["status"] == "fail" and "2026-03-21" in checks["drafts_grounded"]["detail"]
    assert res.verification["overall"] == "FAIL"


def test_draft_without_recommendation_is_flagged(cfg):
    calls = iter([
        turn("", tc("get_order_details", {"order_id": "ORD-1005"})),
        turn("", tc("get_shipment_status", {"order_id": "ORD-1005"})),
        turn("", tc("draft_customer_notification", {"order_id": "ORD-1005", "subject": "Hi", "message": "On time.",
                                                     "rationale": "r"})),
        turn("", tc("submit_report", report(order_id="ORD-1005"))),   # NO_ACTION_NEEDED only
    ])
    res = investigate("Check ORD-1005", ScriptedProvider(lambda h, r: next(calls)), cfg)
    assert {c["name"]: c["status"] for c in res.verification["checks"]}["drafts_match_recommendations"] == "fail"


def test_drafting_can_be_turned_off(cfg):
    c = replace(cfg, enable_drafting=False)
    res = investigate("Investigate ORD-1012", ScriptedProvider(with_drafting(reactive_policy)), c)
    assert res.trace.meta["drafting_enabled"] is False
    assert not any(e["name"].startswith(("draft", "create_")) and e["result"]["ok"] for e in res.trace.tool_executions())
