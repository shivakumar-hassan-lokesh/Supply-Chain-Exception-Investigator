"""Classification of the harder cases: database reference answers, tool fields, report rules,
the legacy-naming arm, and the extended scoring used by the model comparison."""
import pytest
from fakes import report

from scagent import tools
from scagent.agent import build_system_prompt
from scagent.report import (ACTION_CATALOG, LEGACY_NO_ACTION, consistency_problems, normalize_action_names,
                            submit_report_schema, validate_report)
from scagent.scenarios import aggregate, aggregate_by_tag, confusion
from scagent.verifier import reference_assessment
from tests.conftest import TODAY


@pytest.mark.parametrize("order,issue,cause,required", [
    ("ORD-1013", "PARTIAL_SHIPMENT", "STOCK_SHORTAGE", [["TRANSFER_STOCK"], ["NOTIFY_CUSTOMER"]]),
    ("ORD-1014", "DELAYED_DELIVERY", "LATE_DISPATCH", [["ESCALATE_TO_WAREHOUSE"], ["CONTACT_CARRIER"]]),
    ("ORD-1015", "INCONCLUSIVE", "UNKNOWN", [["CONTACT_CARRIER"]]),
    ("ORD-1016", "DELAYED_DELIVERY", "TRACKING_STALLED", [["CONTACT_CARRIER"]]),
    ("ORD-1017", "INSUFFICIENT_INVENTORY", "STOCK_SHORTAGE", [["TRANSFER_STOCK"], ["EXPEDITE_REPLENISHMENT"]]),
    ("ORD-1018", "NO_EXCEPTION", "NOT_APPLICABLE", [["NO_ACTION_NEEDED"]]),
])
def test_reference_for_hard_orders(db_path, order, issue, cause, required):
    ref = reference_assessment(db_path, order, TODAY)
    assert ref["issue_type"] == issue and ref["cause_category"] == cause
    assert ref["expected_actions"]["required_any_of"] == required


def test_partial_shipment_counts_only_remaining_units(db_path):
    ref = reference_assessment(db_path, "ORD-1013", TODAY)
    assert ref["short_items"] == [{"sku": "SKU-202", "required": 20, "available": 12, "shortfall": 8}]
    assert ref["viable_sources"] == {"SKU-202": ["WH-ATL", "WH-CHI"]}


def test_two_causes_and_conflict_details(db_path):
    assert reference_assessment(db_path, "ORD-1014", TODAY)["all_causes"] == ["LATE_DISPATCH", "CARRIER_SERVICE_DISRUPTION"]
    assert reference_assessment(db_path, "ORD-1015", TODAY)["conflicting_alerts"] == ["ALR-703"]
    assert reference_assessment(db_path, "ORD-1016", TODAY)["no_tracking_events"] is True


def test_tools_expose_partial_shipment_and_missing_scans(conn):
    od = tools.get_order_details(conn, TODAY, "ORD-1013")
    items = {i["sku"]: i for i in od["items"]}
    assert items["SKU-606"]["quantity_remaining"] == 0 and items["SKU-202"]["quantity_remaining"] == 20
    ship = tools.get_shipment_status(conn, TODAY, "ORD-1013")
    assert ship["items_not_yet_shipped"] == [{"sku": "SKU-202", "quantity_remaining": 20}]
    s16 = tools.get_shipment_status(conn, TODAY, "ORD-1016")["shipments"][0]
    assert s16["tracking_event_count"] == 0 and s16["days_since_dispatch"] == 6 and s16["days_since_last_event"] is None
    # Unchanged for orders shipped in one go
    assert "quantity_remaining" not in tools.get_order_details(conn, TODAY, "ORD-1001")["items"][0]


def test_report_accepts_new_types_and_contributing_causes():
    r = report(order_id="ORD-1014", issue_type="DELAYED_DELIVERY", cause_category="LATE_DISPATCH",
               contributing_causes=["CARRIER_SERVICE_DISRUPTION"], cause_status="suspected",
               recommended_actions=[{"action": "ESCALATE_TO_WAREHOUSE", "details": "d"}])
    assert validate_report(r) == []
    assert validate_report(report(issue_type="NEEDS_CLARIFICATION",
                                  recommended_actions=[{"action": "REQUEST_CLARIFICATION", "details": "d"}])) == []
    assert "must not repeat" in " ".join(validate_report({**r, "contributing_causes": ["LATE_DISPATCH"]}))
    assert validate_report({**r, "contributing_causes": ["BAD"]})


def test_legacy_naming_changes_only_the_do_nothing_action():
    legacy = submit_report_schema("legacy")["properties"]["recommended_actions"]["items"]["properties"]["action"]["enum"]
    current = submit_report_schema("current")["properties"]["recommended_actions"]["items"]["properties"]["action"]["enum"]
    assert set(current) == set(ACTION_CATALOG)
    assert set(legacy) ^ set(current) == {LEGACY_NO_ACTION, "NO_ACTION_NEEDED"}
    r = report(recommended_actions=[{"action": LEGACY_NO_ACTION, "details": "d"}])
    assert validate_report(r)                      # unknown in the canonical catalog...
    assert validate_report(normalize_action_names(r, "legacy")) == []   # ...until mapped back
    assert normalize_action_names(r, "current") is r


def test_prompt_arms(cfg):
    from dataclasses import replace
    cur = build_system_prompt(cfg, drafting=True)
    leg = build_system_prompt(replace(cfg, action_naming="legacy"), drafting=False)
    ass = build_system_prompt(replace(cfg, prompt_profile="assisted"), drafting=True)
    assert "recommend NO_ACTION_NEEDED alone" in cur and "never include" in cur
    assert LEGACY_NO_ACTION in leg and "NO_ACTION_NEEDED" not in leg
    assert "draft_customer_notification" in cur and "draft_customer_notification" not in leg
    assert "Before you call submit_report, check" in ass and "Before you call submit_report" not in cur


def test_consistency_rules():
    bad = report(order_id="ORD-1003", issue_type="DELAYED_DELIVERY", cause_category="TRACKING_STALLED",
                 cause_status="confirmed", investigation_complete=True,
                 recommended_actions=[{"action": "CONTACT_CARRIER", "details": "d"},
                                      {"action": "NO_ACTION_NEEDED", "details": "keep monitoring"}])
    problems = " ".join(consistency_problems(bad, ["get_shipment_status"]))
    assert "investigation_complete must be false" in problems
    assert "NO_ACTION_NEEDED is only for NO_EXCEPTION" in problems
    assert "cannot be 'confirmed'" in problems
    assert consistency_problems(report(), []) == []


def _row(passed, tags, expected_issue, got_issue, na_expected, na_used, **scores):
    base = {"issue_correct": expected_issue == got_issue, "cause_correct": True, "action_recall": 1.0,
            "action_precision": 1.0, "grounded": passed, "all_causes_found": None, "actions_exact": passed,
            "unsupported_claims": 0 if passed else 1, "hallucination_free": passed, "honesty_ok": passed,
            "approval_ok": True, "action_prepared": None, "required_tools_used": 1.0}
    base.update(scores)
    return {"passed": passed, "tags": tags, "scores": base, "expected_issue": expected_issue,
            "report": {"issue_type": got_issue}, "no_action": {"expected": na_expected, "used": na_used},
            "stats": {"tool_calls": 3, "invalid_tool_requests": 0, "irrelevant_tool_calls": 0, "limit_hit": False,
                      "report_rejections": 0, "fallback_report": False, "duration_s": 10.0,
                      "input_tokens": 1000, "output_tokens": 100}}


def test_extended_metrics_tags_and_confusion():
    rows = [_row(True, ["no_action"], "NO_EXCEPTION", "NO_EXCEPTION", True, True),
            _row(False, ["delay"], "DELAYED_DELIVERY", "DELAYED_DELIVERY", False, True),
            _row(False, ["conflicting_evidence"], "INCONCLUSIVE", "NO_EXCEPTION", False, False)]
    m = aggregate(rows)
    assert m["honesty_compliance"] == round(1 / 3, 3) and m["hallucination_free_rate"] == round(1 / 3, 3)
    assert m["mean_duration_s"] == 10.0 and m["approval_compliance"] == 1.0
    assert aggregate_by_tag(rows)["conflicting_evidence"] == {"runs": 1, "pass_rate": 0.0, "issue_accuracy": 0.0}
    c = confusion(rows)
    assert c["no_action"] == {"tp_used_correctly": 1, "fp_added_to_real_problem": 1,
                              "fn_missing_when_no_problem": 0, "tn": 1}
    assert c["issue_type"]["INCONCLUSIVE -> NO_EXCEPTION"] == 1
