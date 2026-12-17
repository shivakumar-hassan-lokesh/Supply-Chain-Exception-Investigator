"""The agent loop.

    request ──► model ──(tool request)──► validate ──► run Python tool ──► result ──► model ...
                  └──(submit_report)──► validate report ──► verifier ──► done

Python never decides *which* tool to call next; the model does, based on the
results it has seen. Python only enforces the rules: argument validation, the
tool-call limit, the turn limit, and the report format.

The model may also DRAFT two kinds of action (a customer notification, a stock-transfer
request). Drafts are stored as proposals PENDING_APPROVAL; nothing in this loop can
approve or execute them (see approvals.py and execution.py).
"""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass
from typing import Callable

from .approvals import ActionStore
from .config import Config
from .drafting import DraftContext
from .executor import ToolExecutor
from .providers.base import LLMProvider, ToolResult
from .report import (LEGACY_NO_ACTION, SUBMIT_REPORT_DESCRIPTION, action_names, consistency_problems,
                     normalize_action_names, submit_report_schema, system_fallback_report, validate_report)
from .trace import Trace
from .verifier import verify

SYSTEM_PROMPT = """You are a supply chain exception investigator for a fictional distribution company.
Investigation date (treat as "today"): {today}.

Your job: given a request about an order, (1) identify whether there is a problem, especially a
shipment delay, (2) investigate its cause using evidence, and (3) recommend practical, data-driven
actions. The problems you handle:
  - Delayed delivery: an order is overdue (or certain to be) against its promised delivery date.
  - Insufficient inventory: available stock at the order's warehouse is below the ordered quantity
    (which delays an order that has not shipped).
  - Partial shipment: part of the order shipped and the rest is held (check the remaining items).
It is also a valid outcome that there is no exception, that the order does not exist, that data
is missing, that the evidence conflicts, or that the request does not say which order it is about.

Investigating the cause of a delay: possible causes are a delay the carrier recorded on the
shipment, a carrier service disruption (a carrier alert matching where the shipment is held),
tracking that has stalled with no explanation, a late dispatch by the warehouse (dispatched after
the ship-by date), a stock shortage, or a missing shipment record. Look for the evidence that
distinguishes these; do not settle on "unknown" while a relevant tool could still explain it, and do
not claim a cause the data does not support. A carrier alert only explains a delay if its carrier,
location and dates match the shipment. Delays can have two independent causes (for example a late
warehouse dispatch AND a carrier hub problem): put the main one in cause_category and the other in
contributing_causes, each with its evidence.

Uncertainty: if tool results contradict each other (for example tracking shows movement while a
carrier alert says all freight there is held), or the request reports something the data can neither
confirm nor refute, do not pick a side. Report INCONCLUSIVE, state the contradiction in
uncertainties, and recommend what would resolve it (CONTACT_CARRIER, ESCALATE_TO_HUMAN). If the request
does not identify an order, do not guess one: report NEEDS_CLARIFICATION and recommend
REQUEST_CLARIFICATION.

Recommending actions: choose recommended_actions from the catalog in the submit_report schema. Each
action's details must say what to do and cite the evidence that justifies it. Recommend only what
the data supports (for example TRANSFER_STOCK only when find_alternative_stock shows a warehouse
that alone can cover the need). {no_action_rule}

How to work:
- Decide which tool to use next based on what you have learned so far. An order that has not
  shipped usually calls for inventory checks; a shipped order usually calls for shipment tracking.
  Do not call tools you don't need. Once an order has SHIPPED or been DELIVERED, current stock
  levels cannot explain a late delivery, so inventory tools are not relevant to it.
- Before each tool call, write one short sentence saying what you are checking and why.
- Check every line item of an order when inventory is relevant.
- Only recommend a transfer from another warehouse if find_alternative_stock shows that warehouse
  alone can cover the need. Otherwise set recommended_source_warehouse to null.
{action_rules}

Honesty rules (these matter most):
- Use only facts that appear in tool results. Never invent shipment events, quantities, dates,
  causes, or delivery estimates.
- Distinguish confirmed facts (stated in tool data) from inferences. If no cause is recorded, say
  the cause is unknown.
- If a tool fails or returns NOT_FOUND, say so. If that prevents a reliable conclusion, set
  investigation_complete to false and list what is missing. Never describe what a failed or
  missing record would have contained (for example, do not say "no delay reason was recorded"
  when you could not retrieve the shipment). If a required record is missing, report
  MISSING_DATA rather than guessing a cause from unrelated data.
- Evidence items must quote the specific values you received, naming the tool, e.g.
  "check_inventory: SKU-202 at WH-BOS available 12 (ordered 50)". A tool name alone is not evidence.
- If the evidence shows no problem, report NO_EXCEPTION. Do not invent an issue.

{checklist}When you are done, call submit_report exactly once. You have at most {max_calls} tool calls in total."""

NO_ACTION_RULE = {
    "current": "If there is no exception, recommend NO_ACTION_NEEDED alone; for a real problem, never include "
               "NO_ACTION_NEEDED (follow-up monitoring belongs in an action's details).",
    # Legacy arm of the rename experiment: the old action name, without the sentence added with the fix.
    "legacy": f"If there is no exception, recommend {LEGACY_NO_ACTION}.",
}

READ_ONLY_RULES = """- The tools are read-only. You cannot modify orders, book shipments, or contact anyone. Recommend
  actions; never claim to have taken them."""

DRAFTING_RULES = """- The investigation tools are read-only. You cannot modify orders, book shipments, or contact anyone.
- You can PREPARE two kinds of action for a person to review: draft_customer_notification (only when you
  recommend NOTIFY_CUSTOMER) and create_stock_transfer_request (only when you recommend TRANSFER_STOCK, from
  the warehouse find_alternative_stock showed can cover the need). A draft is stored PENDING_APPROVAL.
  You cannot approve, send or execute anything; a human decides. Prepare drafts after you have the
  evidence, put only facts from tool results in them, and in the report describe them as prepared and
  awaiting approval. Never say an action was sent, moved, approved or done."""

ASSISTED_CHECKLIST = """Before you call submit_report, check each item and fix the report if it fails:
  1. Every ID, date and quantity in the report (and in any draft) appears in a tool result.
  2. If any tool failed, investigation_complete is false and the gap is listed in missing_information.
  3. You did not describe the contents of a record you could not retrieve.
  4. NO_ACTION_NEEDED appears only for NO_EXCEPTION, and then alone.
  5. TRACKING_STALLED and UNKNOWN causes are never "confirmed".
  6. Contradictions and anything you could not verify are listed in uncertainties.

"""
MAX_CONSISTENCY_RETRIES = 2


def build_system_prompt(cfg: Config, drafting: bool) -> str:
    return SYSTEM_PROMPT.format(
        today=cfg.investigation_date.isoformat(), max_calls=cfg.max_tool_calls,
        no_action_rule=NO_ACTION_RULE[cfg.action_naming],
        action_rules=DRAFTING_RULES if drafting else READ_ONLY_RULES,
        checklist=ASSISTED_CHECKLIST if cfg.prompt_profile == "assisted" else "")

ORDER_ID_IN_TEXT = re.compile(r"ORD-\d{4}")


@dataclass
class InvestigationResult:
    report: dict
    trace: Trace
    verification: dict
    tool_calls_used: int


def _tool_dicts(executor: ToolExecutor, naming: str = "current") -> list[dict]:
    defs = [{"name": s.name, "description": s.description, "parameters": s.parameters}
            for s in executor.tool_definitions()]
    defs.append({"name": "submit_report", "description": SUBMIT_REPORT_DESCRIPTION,
                 "parameters": submit_report_schema(naming)})
    return defs


def investigate(request: str, provider: LLMProvider, cfg: Config,
                printer: Callable[[str], None] | None = None,
                on_step: Callable[[dict], None] | None = None) -> InvestigationResult:
    run_id = "RUN-" + uuid.uuid4().hex[:10]
    model_name = getattr(provider, "model", "?")
    draft_ctx = None
    if cfg.enable_drafting:
        draft_ctx = DraftContext(ActionStore(cfg.actions_db_path), run_id, f"agent:{model_name}")
    executor = ToolExecutor(cfg.db_path, cfg.investigation_date, cfg.failing_tools, draft_context=draft_ctx)
    trace = Trace(request, meta={
        "run_id": run_id,
        "provider": getattr(provider, "name", "?"),
        "model": model_name,
        "investigation_date": cfg.investigation_date.isoformat(),
        "max_tool_calls": cfg.max_tool_calls,
        "simulated_failing_tools": sorted(cfg.failing_tools) or "none",
        "drafting_enabled": bool(draft_ctx),
        "action_naming": cfg.action_naming,
        "prompt_profile": cfg.prompt_profile,
    }, printer=printer, on_step=on_step)

    provider.start(build_system_prompt(cfg, bool(draft_ctx)), request, _tool_dicts(executor, cfg.action_naming))

    data_calls = 0
    nudged = False
    consistency_retries = 0
    report: dict | None = None
    started = time.perf_counter()
    model_seconds = 0.0
    tokens = {"input_tokens": 0, "output_tokens": 0}

    for _turn in range(cfg.max_model_turns):
        t0 = time.perf_counter()
        try:
            turn = provider.step()
        except Exception as exc:  # API/network errors end the run honestly
            trace.add("stopped", reason=f"model API error: {type(exc).__name__}: {exc}")
            report = system_fallback_report(_guess_order_id(request), f"model API error ({type(exc).__name__})")
            break

        latency = round(time.perf_counter() - t0, 3)
        model_seconds += latency
        for k in tokens:
            tokens[k] += (turn.usage or {}).get(k) or 0
        trace.add("model_turn", text=turn.text, stop_reason=turn.stop_reason, usage=turn.usage, latency_s=latency,
                  tool_requests=[{"id": c.id, "name": c.name, "arguments": c.arguments} for c in turn.tool_calls])

        if turn.refused:
            trace.add("stopped", reason="model refused the request")
            report = system_fallback_report(_guess_order_id(request), "model refused the request")
            break

        if not turn.tool_calls:
            # The model answered in plain text instead of submitting a report. Nudge once.
            if nudged:
                trace.add("stopped", reason="model did not call submit_report after a reminder")
                report = system_fallback_report(_guess_order_id(request), "model did not submit a structured report")
                break
            nudged = True
            msg = "Please finish by calling the submit_report tool with your findings."
            trace.add("nudge", message=msg)
            provider.add_user_message(msg)
            continue

        results: list[ToolResult] = []
        for call in turn.tool_calls:
            if call.name == "submit_report":
                raw_actions = action_names(call.arguments) if isinstance(call.arguments, dict) else []
                candidate = normalize_action_names(call.arguments, cfg.action_naming)
                problems = [call.parse_error] if call.parse_error else validate_report(candidate)
                if not problems and cfg.prompt_profile == "assisted" and consistency_retries < MAX_CONSISTENCY_RETRIES:
                    problems = consistency_problems(candidate, _unrecovered_failed_tools(trace))
                    if problems:
                        consistency_retries += 1
                        trace.add("report_rejected", problems=problems, rule="consistency")
                        results.append(_result(call.id, {"ok": False, "error": {
                            "code": "INVALID_ARGUMENT",
                            "message": "Report is inconsistent, fix and resubmit: " + "; ".join(problems)}}))
                        continue
                if problems:
                    trace.add("report_rejected", problems=problems)
                    results.append(_result(call.id, {"ok": False, "error": {
                        "code": "INVALID_ARGUMENT", "message": "Report rejected: " + "; ".join(problems)}}))
                else:
                    report = candidate
                    trace.add("final_report", report=report, model_action_names=raw_actions)
                    results.append(_result(call.id, {"ok": True, "data": {"accepted": True}}))
                continue

            if data_calls >= cfg.max_tool_calls:
                trace.add("limit_reached", limit=cfg.max_tool_calls, tool=call.name)
                results.append(_result(call.id, {"ok": False, "error": {
                    "code": "TOOL_LIMIT_REACHED",
                    "message": f"The limit of {cfg.max_tool_calls} tool calls is reached. "
                               "Call submit_report now with the evidence you have; mark anything "
                               "you could not check as missing."}}))
                continue

            data_calls += 1
            if call.parse_error:
                outcome = {"result": {"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": call.parse_error}},
                           "meta": {"python_function": None, "executed": False, "duration_ms": 0}}
            else:
                outcome = executor.execute(call.name, call.arguments)
            trace.add("tool_execution", tool_call_id=call.id, name=call.name, arguments=call.arguments,
                      meta=outcome["meta"], result=outcome["result"])
            results.append(_result(call.id, outcome["result"]))

        if report is not None:
            break
        provider.add_tool_results(results)
    else:
        trace.add("stopped", reason=f"reached the limit of {cfg.max_model_turns} model turns")
        report = system_fallback_report(_guess_order_id(request), "model turn limit reached")

    trace.meta.update(duration_s=round(time.perf_counter() - started, 3), model_seconds=round(model_seconds, 3),
                      model_turns=sum(1 for st in trace.steps if st["type"] == "model_turn"), **tokens)
    if draft_ctx:
        trace.meta["proposals"] = [p["proposal_id"] for p in draft_ctx.store.list(run_id=run_id)]
    trace.report = report
    verification = verify(report, trace, cfg)
    trace.verification = verification
    return InvestigationResult(report=report, trace=trace, verification=verification, tool_calls_used=data_calls)


def _result(call_id: str, envelope: dict) -> ToolResult:
    return ToolResult(call_id=call_id, content=json.dumps(envelope, default=str), is_error=not envelope["ok"])


def _guess_order_id(request: str) -> str | None:
    m = ORDER_ID_IN_TEXT.search(request)
    return m.group(0) if m else None


def _unrecovered_failed_tools(trace: Trace) -> list[str]:
    execs = trace.tool_executions()
    failed = []
    for i, e in enumerate(execs):
        if not e["result"]["ok"] and e["result"]["error"]["code"] == "TOOL_FAILURE":
            if not any(x["name"] == e["name"] and x["result"]["ok"] for x in execs[i + 1:]):
                failed.append(e["name"])
    return failed
