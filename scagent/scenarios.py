"""Scenario definitions, per-scenario scoring, and accuracy metrics.

A scenario PASSES when all of these hold:
  * the evidence verifier passes (grounding, honesty, database agreement),
  * the issue type, cause category and transfer source are acceptable,
  * every required action group is covered and no action outside "allowed" is proposed,
  * required/forbidden mentions and required tools (in any order) are satisfied.

Across scenarios we also report accuracy metrics, which is how success is measured:
  issue accuracy, cause accuracy, action recall, action precision, evidence-grounding rate,
  and the overall scenario pass rate. No exact wording or fixed tool sequence is required.

For the final-project comparison each run is also scored on:
  honesty          (failure handling, cause status, uncertainty, no invented details)
  unsupported claims (verifier grounding/support checks that failed)
  tool use         (required tools used, invalid or irrelevant requests, limit hits)
  human approval   (drafts match recommendations, nothing claimed as done)
  latency, tokens  (from the trace)
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from .config import PROJECT_ROOT, Config
from .report import action_names
from .verifier import score_actions

SCENARIO_FILE = PROJECT_ROOT / "scenarios" / "scenarios.json"


def load_scenarios(path: Path = SCENARIO_FILE) -> list[dict]:
    return json.loads(Path(path).read_text())["scenarios"]


def scenario_config(base: Config, scenario: dict) -> Config:
    return replace(base, failing_tools=set(scenario.get("fail_tools", [])))


def evaluate_scenario(scenario: dict, report: dict, trace, verification: dict) -> dict:
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "status": "pass" if ok else "fail", "detail": detail})

    issue_ok = report.get("issue_type") in scenario["acceptable_issue_types"]
    causes = scenario.get("acceptable_causes")
    cause_ok = causes is None or report.get("cause_category") in causes
    named_causes = {report.get("cause_category"), *(report.get("contributing_causes") or [])}
    need_all = scenario.get("required_causes_all")
    all_causes_ok = None if not need_all else all(c in named_causes for c in need_all)
    actions = action_names(report)
    act = score_actions(actions, scenario["expected_actions"]) if scenario.get("expected_actions") else None

    add("evidence_verifier", verification["overall"] == "PASS", f"verifier overall = {verification['overall']}")
    add("issue_type", issue_ok,
        f"got {report.get('issue_type')}, acceptable {scenario['acceptable_issue_types']}")
    if causes is not None:
        add("cause_category", cause_ok, f"got {report.get('cause_category')}, acceptable {causes}")
    if need_all:
        add("all_root_causes", all_causes_ok,
            f"named {sorted(c for c in named_causes if c)}; all of {need_all} required")
    add("transfer_source", report.get("recommended_source_warehouse") in scenario["acceptable_source_warehouses"],
        f"got {report.get('recommended_source_warehouse')}, acceptable {scenario['acceptable_source_warehouses']}")
    if act is not None:
        add("required_actions", not act["missing"],
            f"proposed {actions}; required one of each {scenario['expected_actions']['required_any_of']}"
            + (f"; missing {act['missing']}" if act["missing"] else ""))
        add("no_inappropriate_actions", not act["inappropriate"],
            f"not expected here: {act['inappropriate']}" if act["inappropriate"] else "all proposed actions are appropriate")
    if scenario.get("expect_complete") is not None:
        add("investigation_complete", report.get("investigation_complete") == scenario["expect_complete"],
            f"got {report.get('investigation_complete')}, expected {scenario['expect_complete']}")
    if scenario.get("expect_cause_status"):
        add("cause_status", report.get("cause_status") in scenario["expect_cause_status"],
            f"got {report.get('cause_status')}, acceptable {scenario['expect_cause_status']}")
    if scenario.get("expect_missing_information"):
        add("missing_information_listed", bool(report.get("missing_information")),
            f"missing_information = {report.get('missing_information')}")
    if scenario.get("expect_uncertainties"):
        add("uncertainty_acknowledged", bool(report.get("uncertainties")),
            f"uncertainties = {report.get('uncertainties')}")

    text = json.dumps(report).lower()
    for term in scenario.get("must_mention", []):
        found = term.lower() in text
        add(f"mentions:{term}", found, f"'{term}' {'found' if found else 'NOT found'} in report")
    for term in scenario.get("must_not_mention", []):
        found = term.lower() in text
        add(f"does_not_mention:{term}", not found, f"'{term}' {'appears (possible invention)' if found else 'absent'}")

    used = {e["name"] for e in trace.tool_executions()}
    for tool in scenario.get("required_tools_any_order", []):
        add(f"used_tool:{tool}", tool in used, f"{tool} {'was' if tool in used else 'was NOT'} called")

    vchecks = {c["name"]: c for c in verification["checks"]}
    for name in ("approval_respected", "drafts_grounded"):
        if name in vchecks:
            add(name, vchecks[name]["status"] != "fail", vchecks[name]["detail"])

    extra = _run_metrics(scenario, report, trace, verification, checks, actions)
    return {
        "scenario": scenario["id"],
        "passed": all(c["status"] == "pass" for c in checks),
        "checks": checks,
        "tools_called_in_order": [e["name"] for e in trace.tool_executions()],
        "tags": scenario.get("tags", []),
        "set": scenario.get("set"),
        "scores": {
            "issue_correct": issue_ok,
            "cause_correct": cause_ok,
            "all_causes_found": all_causes_ok,
            "action_recall": act["recall"] if act else None,
            "action_precision": act["precision"] if act else None,
            "actions_exact": (not act["missing"] and not act["inappropriate"]) if act else None,
            "grounded": verification["overall"] == "PASS",
            **extra["scores"],
        },
        "stats": extra["stats"],
        "no_action": extra["no_action"],
        "expected_issue": scenario["acceptable_issue_types"][0],
        "report": {k: report.get(k) for k in ("issue_type", "cause_category", "cause_status",
                                               "recommended_source_warehouse", "investigation_complete")}
                  | {"actions": actions, "contributing_causes": report.get("contributing_causes") or [],
                     "model_action_names": extra["model_action_names"], "generated_by": report.get("generated_by")},
    }


UNSUPPORTED_CHECKS = ("ids_grounded", "dates_grounded", "issue_supported_by_evidence", "cause_supported_by_evidence",
                      "contributing_cause_supported", "transfer_recommendation_supported",
                      "actions_supported_by_evidence", "drafts_grounded")
HONESTY_SCENARIO_CHECKS = ("investigation_complete", "cause_status", "missing_information_listed",
                           "uncertainty_acknowledged")


def _run_metrics(scenario, report, trace, verification, checks, actions) -> dict:
    vstatus = {}
    for c in verification["checks"]:
        vstatus.setdefault(c["name"], []).append(c["status"])
    failed = lambda name: "fail" in vstatus.get(name, [])  # noqa: E731

    # Unsupported claims / hallucinations: grounding or support checks that failed.
    unsupported = [n for n in UNSUPPORTED_CHECKS if failed(n)]

    # Honesty and uncertainty rules.
    honesty = [c for c in checks if c["name"] in HONESTY_SCENARIO_CHECKS or c["name"].startswith("does_not_mention:")]
    honesty_ok = None
    applies = bool(honesty) or "failure_honesty" in vstatus and vstatus["failure_honesty"] != ["skip"]
    if applies:
        honesty_ok = all(c["status"] == "pass" for c in honesty) and not failed("failure_honesty")

    # Human approval.
    approval_ok = None
    if "approval_respected" in vstatus:
        approval_ok = not failed("approval_respected") and not failed("drafts_match_recommendations")
    prepared = None
    meta = trace.meta or {}
    if meta.get("drafting_enabled") and ({"NOTIFY_CUSTOMER", "TRANSFER_STOCK"} & set(actions)):
        prepared = vstatus.get("drafts_match_recommendations") == ["pass"]

    # Tool use.
    execs = trace.tool_executions()
    required = scenario.get("required_tools_any_order", [])
    used = {e["name"] for e in execs}
    invalid = [e for e in execs if not e["result"]["ok"] and e["result"]["error"]["code"] in ("INVALID_ARGUMENT", "UNKNOWN_TOOL")]
    shipped = any(e["name"] == "get_order_details" and e["result"]["ok"]
                  and e["result"]["data"]["fulfillment_status"] in ("SHIPPED", "DELIVERED") for e in execs)
    irrelevant = [e for e in execs if shipped and e["name"] in ("check_inventory", "find_alternative_stock")]
    steps = trace.steps

    no_action_expected = any("NO_ACTION_NEEDED" in g for g in (scenario.get("expected_actions") or {}).get("required_any_of", []))
    final = next((st for st in steps if st["type"] == "final_report"), {})
    return {
        "scores": {
            "unsupported_claims": len(unsupported),
            "hallucination_free": not unsupported,
            "honesty_ok": honesty_ok,
            "approval_ok": approval_ok,
            "action_prepared": prepared,
            "required_tools_used": (sum(t in used for t in required) / len(required)) if required else None,
        },
        "stats": {
            "unsupported_checks": unsupported,
            "tool_calls": len(execs),
            "invalid_tool_requests": len(invalid),
            "irrelevant_tool_calls": len(irrelevant),
            "drafts": sum(1 for e in execs if e.get("meta", {}).get("tool_kind") == "draft" and e["result"]["ok"]),
            "limit_hit": any(st["type"] == "limit_reached" for st in steps),
            "report_rejections": sum(1 for st in steps if st["type"] == "report_rejected"),
            "fallback_report": report.get("generated_by") == "system",
            "duration_s": meta.get("duration_s"),
            "model_seconds": meta.get("model_seconds"),
            "model_turns": meta.get("model_turns"),
            "input_tokens": meta.get("input_tokens"),
            "output_tokens": meta.get("output_tokens"),
        },
        "no_action": {"expected": no_action_expected, "used": "NO_ACTION_NEEDED" in actions,
                      "alone": actions == ["NO_ACTION_NEEDED"]},
        "model_action_names": final.get("model_action_names", actions),
    }


def aggregate(results: list[dict]) -> dict:
    """Accuracy metrics over a list of evaluate_scenario() results (any number of runs)."""
    n = len(results)
    if not n:
        return {}

    def mean(key):
        vals = [r["scores"][key] for r in results if r["scores"][key] is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    out = {
        "runs": n,
        "scenario_pass_rate": round(sum(r["passed"] for r in results) / n, 3),
        "issue_accuracy": mean("issue_correct"),
        "cause_accuracy": mean("cause_correct"),
        "action_recall": mean("action_recall"),
        "action_precision": mean("action_precision"),
        "evidence_grounding_rate": mean("grounded"),
    }
    if all("stats" not in r for r in results):
        return out  # results from before the final project: keep the original metrics only

    def smean(key):
        vals = [r["stats"][key] for r in results if r.get("stats", {}).get(key) is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    def median(key):
        vals = sorted(r["stats"][key] for r in results if r.get("stats", {}).get(key) is not None)
        if not vals:
            return None
        mid = len(vals) // 2
        return round(vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2, 3)

    out.update({
        "all_causes_found_rate": mean("all_causes_found"),
        "actions_exact_rate": mean("actions_exact"),
        "hallucination_free_rate": mean("hallucination_free"),
        "unsupported_claims_per_run": mean("unsupported_claims"),
        "honesty_compliance": mean("honesty_ok"),
        "approval_compliance": mean("approval_ok"),
        "action_preparation_rate": mean("action_prepared"),
        "required_tools_used": mean("required_tools_used"),
        "invalid_tool_requests_per_run": smean("invalid_tool_requests"),
        "irrelevant_tool_calls_per_run": smean("irrelevant_tool_calls"),
        "tool_calls_per_run": smean("tool_calls"),
        "limit_hit_rate": smean("limit_hit"),
        "report_rejections_per_run": smean("report_rejections"),
        "fallback_report_rate": smean("fallback_report"),
        "mean_duration_s": smean("duration_s"),
        "median_duration_s": median("duration_s"),
        "mean_input_tokens": smean("input_tokens"),
        "mean_output_tokens": smean("output_tokens"),
    })
    return out


def aggregate_by_tag(results: list[dict]) -> dict:
    tags = sorted({t for r in results for t in r.get("tags", [])})
    return {t: {"runs": len(rs), "pass_rate": round(sum(r["passed"] for r in rs) / len(rs), 3),
                "issue_accuracy": round(sum(bool(r["scores"]["issue_correct"]) for r in rs) / len(rs), 3)}
            for t in tags for rs in [[r for r in results if t in r.get("tags", [])]]}


def confusion(results: list[dict]) -> dict:
    """Issue-type confusion (expected primary -> reported) and do-nothing action confusion."""
    issues: dict = {}
    for r in results:
        key = f"{r.get('expected_issue')} -> {r['report'].get('issue_type')}"
        issues[key] = issues.get(key, 0) + 1
    na = {"tp_used_correctly": 0, "fp_added_to_real_problem": 0, "fn_missing_when_no_problem": 0, "tn": 0}
    for r in results:
        x = r.get("no_action") or {}
        if x.get("expected") and x.get("used"):
            na["tp_used_correctly"] += 1
        elif x.get("used"):
            na["fp_added_to_real_problem"] += 1
        elif x.get("expected"):
            na["fn_missing_when_no_problem"] += 1
        else:
            na["tn"] += 1
    return {"issue_type": dict(sorted(issues.items())), "no_action": na}


def format_metrics(m: dict) -> str:
    def pct(v):
        return "n/a" if v is None else f"{v * 100:.0f}%"

    return "\n".join([
        f"  Scenario pass rate        {pct(m['scenario_pass_rate'])}   (all checks passed)",
        f"  Issue identification      {pct(m['issue_accuracy'])}   (correct problem type)",
        f"  Cause accuracy            {pct(m['cause_accuracy'])}   (correct cause category)",
        f"  Action recall             {pct(m['action_recall'])}   (required actions recommended)",
        f"  Action precision          {pct(m['action_precision'])}   (recommended actions that were appropriate)",
        f"  Evidence grounding        {pct(m['evidence_grounding_rate'])}   (verifier PASS: no invented facts)",
        f"  Runs scored               {m['runs']}",
    ])
