"""The final investigation report: schema the model fills in, validation, rendering.

The model finishes an investigation by calling the `submit_report` tool. Using a
tool (instead of free text) gives us a structured report that Python can check
field by field against the evidence: the issue, its cause category, and the
recommended actions (chosen from a fixed catalog so they can be scored).
"""
from __future__ import annotations

ISSUE_TYPES = [
    "INSUFFICIENT_INVENTORY",  # stock at the fulfillment warehouse < ordered quantity
    "DELAYED_DELIVERY",        # overdue vs. promised date (or certain to be)
    "PARTIAL_SHIPMENT",        # part of the order shipped; the rest is held (e.g. by a shortage)
    "NO_EXCEPTION",            # evidence shows no problem
    "ORDER_NOT_FOUND",         # order ID does not exist
    "MISSING_DATA",            # a record needed for a conclusion is missing
    "INCONCLUSIVE",            # could not determine (e.g. tool failure, conflicting data)
    "NEEDS_CLARIFICATION",     # the request does not identify an order; ask before investigating
]

# Why the problem happened. Each category needs specific evidence (see verifier.py).
CAUSE_CATEGORIES = {
    "CARRIER_REPORTED_DELAY":     "the shipment record contains a delay reason recorded by the carrier",
    "CARRIER_SERVICE_DISRUPTION": "a carrier service alert (hub closure, weather, backlog) matches where the shipment is held",
    "TRACKING_STALLED":           "no tracking movement for several days and no recorded reason or matching alert",
    "LATE_DISPATCH":              "the warehouse handed the order to the carrier after its ship-by date",
    "STOCK_SHORTAGE":             "available stock at the fulfillment warehouse is below the ordered quantity",
    "MISSING_SHIPMENT_RECORD":    "the order is marked shipped but no shipment record exists",
    "UNKNOWN":                    "evidence is insufficient to determine a cause",
    "NOT_APPLICABLE":             "there is no exception, or the order does not exist",
}
CAUSE_STATUSES = ["confirmed", "suspected", "unknown", "not_applicable"]

# What the agent may recommend. It recommends only; it never performs these.
ACTION_CATALOG = {
    "TRANSFER_STOCK":          "move stock from another warehouse that alone can cover the shortfall",
    "EXPEDITE_REPLENISHMENT":  "rush a purchase/replenishment order for the short SKU",
    "SHIP_PARTIAL":            "ship the units available now, the rest later",
    "CONTACT_CARRIER":         "ask the carrier for a trace, current location, or confirmed ETA",
    "NOTIFY_CUSTOMER":         "tell the customer about the delay and the expected date",
    "ESCALATE_TO_WAREHOUSE":   "ask the warehouse team to explain or fix a dispatch / record problem",
    "VERIFY_ORDER_ID":         "confirm the order number with the requester",
    "RETRY_LATER":             "re-run the investigation once a failed system is available",
    "REQUEST_CLARIFICATION":   "ask the requester for missing information (e.g. the order number) before investigating",
    "ESCALATE_TO_HUMAN":       "hand the case to a human analyst because the available evidence cannot settle it",
    "NO_ACTION_NEEDED":        "nothing needs to be done; use ONLY when there is no exception, never together with other actions",
}

# --------------------------------------------------------------------------- #
# Action naming experiment (final project, part 1)
# --------------------------------------------------------------------------- #
# Evaluation 1 used the name NO_ACTION_MONITOR for the "do nothing" action, and the model
# read it as "keep monitoring". ACTION_NAMING=legacy restores that name (and drops the
# prompt sentence added with the rename) so the fix can be re-measured with everything
# else held constant. The model-facing name is mapped back to NO_ACTION_NEEDED before
# validation and scoring, so both arms are scored identically.
LEGACY_NO_ACTION = "NO_ACTION_MONITOR"
# Reconstructed: the original description string was not saved with the evaluation 1 traces.
LEGACY_NO_ACTION_DESCRIPTION = "no intervention needed; the order is on track"
NAMINGS = ("current", "legacy")


def action_catalog(naming: str = "current") -> dict[str, str]:
    """The action catalog as the model sees it."""
    if naming == "legacy":
        return {(LEGACY_NO_ACTION if k == "NO_ACTION_NEEDED" else k):
                (LEGACY_NO_ACTION_DESCRIPTION if k == "NO_ACTION_NEEDED" else v)
                for k, v in ACTION_CATALOG.items()}
    return dict(ACTION_CATALOG)


def normalize_action_names(report, naming: str = "current"):
    """Map model-facing action names back to the canonical catalog (legacy arm only)."""
    if naming != "legacy" or not isinstance(report, dict):
        return report
    acts = report.get("recommended_actions")
    if isinstance(acts, list):
        report = dict(report)
        report["recommended_actions"] = [
            {**a, "action": "NO_ACTION_NEEDED"} if isinstance(a, dict) and a.get("action") == LEGACY_NO_ACTION else a
            for a in acts]
    return report

SUBMIT_REPORT_SCHEMA = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "The order investigated, e.g. ORD-1003."},
        "issue_type": {"type": "string", "enum": ISSUE_TYPES},
        "summary": {"type": "string", "description": "One or two sentences stating the finding."},
        "evidence": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Facts copied from tool results, each naming its tool and quoting the "
                           "specific IDs, quantities, statuses and dates, e.g. "
                           "\"get_shipment_status: SHP-5003 status DELAYED, ETA 2026-03-18\". "
                           "A bare tool name is not evidence.",
        },
        "cause_category": {
            "type": "string",
            "enum": list(CAUSE_CATEGORIES),
            "description": "Why it happened: " + "; ".join(f"{k} = {v}" for k, v in CAUSE_CATEGORIES.items()),
        },
        "contributing_causes": {
            "type": "array",
            "items": {"type": "string", "enum": list(CAUSE_CATEGORIES)},
            "description": "Other independent causes that ALSO contributed, each backed by evidence (e.g. a late "
                           "warehouse dispatch AND a carrier hub backlog). Use [] when there is only one cause. "
                           "Do not repeat cause_category here.",
        },
        "likely_cause": {"type": "string", "description": "The cause in words, or 'unknown' if not supported by evidence."},
        "cause_status": {
            "type": "string",
            "enum": CAUSE_STATUSES,
            "description": "confirmed = the reason for the problem is stated directly in tool data; "
                           "suspected = inferred from indirect evidence (e.g. a matching carrier alert); "
                           "unknown = no evidence of the reason; not_applicable = no exception. For "
                           "TRACKING_STALLED or UNKNOWN the reason behind the delay is not in the data, so use "
                           "unknown or suspected, not confirmed.",
        },
        "uncertainties": {"type": "array", "items": {"type": "string"}},
        "recommended_actions": {
            "type": "array",
            "minItems": 1,
            "description": "Actions to recommend, most important first. Choose from: "
                           + "; ".join(f"{k} = {v}" for k, v in ACTION_CATALOG.items()),
            "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": list(ACTION_CATALOG)},
                    "details": {"type": "string", "description": "Specifics (who, what, how much), with the evidence that justifies it."},
                },
                "required": ["action", "details"],
                "additionalProperties": False,
            },
        },
        "recommendation": {"type": "string", "description": "One-sentence summary of the recommended plan. Recommend only; do not claim it was done."},
        "recommended_source_warehouse": {
            "type": ["string", "null"],
            "description": "Warehouse ID to transfer stock from, ONLY if find_alternative_stock "
                           "showed it can cover the need. Otherwise null.",
        },
        "missing_information": {"type": "array", "items": {"type": "string"}},
        "investigation_complete": {
            "type": "boolean",
            "description": "false if a tool failed or data was missing so the conclusion is not reliable.",
        },
    },
    "required": [
        "order_id", "issue_type", "summary", "evidence", "cause_category", "likely_cause", "cause_status",
        "uncertainties", "recommended_actions", "recommendation", "recommended_source_warehouse",
        "missing_information", "investigation_complete",
    ],
    "additionalProperties": False,
}

OPTIONAL_FIELDS = ("contributing_causes",)


def submit_report_schema(naming: str = "current") -> dict:
    """The submit_report schema as the model sees it (action names depend on the naming arm)."""
    import copy

    schema = copy.deepcopy(SUBMIT_REPORT_SCHEMA)
    catalog = action_catalog(naming)
    ra = schema["properties"]["recommended_actions"]
    ra["description"] = ("Actions to recommend, most important first. Choose from: "
                         + "; ".join(f"{k} = {v}" for k, v in catalog.items()))
    ra["items"]["properties"]["action"]["enum"] = list(catalog)
    return schema


SUBMIT_REPORT_DESCRIPTION = (
    "Submit the final investigation report. Call this exactly once, when you have enough "
    "evidence or cannot gather more. Every fact must come from a tool result in this "
    "investigation. All fields are required: use [] for empty lists and null for "
    "recommended_source_warehouse when no transfer is supported."
)


def validate_report(report) -> list[str]:
    if not isinstance(report, dict):
        return ["report must be a JSON object"]
    problems = []
    props = SUBMIT_REPORT_SCHEMA["properties"]
    for key in SUBMIT_REPORT_SCHEMA["required"]:
        if key not in report:
            problems.append(f"missing field '{key}'")
    for key in report:
        if key not in props:
            problems.append(f"unexpected field '{key}'")
    if report.get("issue_type") not in ISSUE_TYPES:
        problems.append(f"issue_type must be one of {ISSUE_TYPES}")
    if report.get("cause_category") not in CAUSE_CATEGORIES:
        problems.append(f"cause_category must be one of {list(CAUSE_CATEGORIES)}")
    if report.get("cause_status") not in CAUSE_STATUSES:
        problems.append(f"cause_status must be one of {CAUSE_STATUSES}")
    cc = report.get("contributing_causes", [])
    if not isinstance(cc, list) or any(c not in CAUSE_CATEGORIES for c in cc):
        problems.append(f"'contributing_causes' must be a list of values from {list(CAUSE_CATEGORIES)}")
    elif report.get("cause_category") in cc:
        problems.append("'contributing_causes' must not repeat cause_category")
    for key in ("evidence", "uncertainties", "missing_information"):
        if key in report and not (isinstance(report[key], list) and all(isinstance(x, str) for x in report[key])):
            problems.append(f"'{key}' must be a list of strings")
    actions = report.get("recommended_actions")
    if "recommended_actions" in report:
        if not isinstance(actions, list) or not actions:
            problems.append("'recommended_actions' must be a non-empty list")
        else:
            for i, a in enumerate(actions):
                if not isinstance(a, dict) or a.get("action") not in ACTION_CATALOG:
                    problems.append(f"recommended_actions[{i}].action must be one of {list(ACTION_CATALOG)}")
                elif not isinstance(a.get("details"), str) or set(a) - {"action", "details"}:
                    problems.append(f"recommended_actions[{i}] needs exactly 'action' and a string 'details'")
    for key in ("order_id", "summary", "likely_cause", "recommendation"):
        if key in report and not isinstance(report[key], str):
            problems.append(f"'{key}' must be a string")
    src = report.get("recommended_source_warehouse")
    if src is not None and not isinstance(src, str):
        problems.append("'recommended_source_warehouse' must be a string or null")
    if "investigation_complete" in report and not isinstance(report["investigation_complete"], bool):
        problems.append("'investigation_complete' must be true or false")
    return problems


def action_names(report: dict) -> list[str]:
    return [a.get("action") for a in report.get("recommended_actions") or [] if isinstance(a, dict)]


def system_fallback_report(order_id: str | None, reason: str) -> dict:
    """Report written by Python (not the model) when the loop ends without a valid report."""
    return {
        "order_id": order_id or "UNKNOWN",
        "issue_type": "INCONCLUSIVE",
        "summary": f"Investigation stopped without a model-submitted report: {reason}",
        "evidence": [],
        "cause_category": "UNKNOWN",
        "contributing_causes": [],
        "likely_cause": "unknown",
        "cause_status": "unknown",
        "uncertainties": [reason],
        "recommended_actions": [{"action": "RETRY_LATER", "details": "Review the execution trace and re-run the investigation."}],
        "recommendation": "Review the execution trace and re-run the investigation.",
        "recommended_source_warehouse": None,
        "missing_information": [reason],
        "investigation_complete": False,
        "generated_by": "system",
    }


def render_report(report: dict) -> str:
    def bullets(items):
        return "\n".join(f"  - {x}" for x in items) if items else "  - (none)"

    actions = [f"{a.get('action')}: {a.get('details')}" for a in report.get("recommended_actions") or []]
    origin = " [SYSTEM-GENERATED: the model did not submit a report]" if report.get("generated_by") == "system" else ""
    return "\n".join([
        f"INVESTIGATION REPORT{origin}",
        f"Order:            {report.get('order_id')}",
        f"Issue:            {report.get('issue_type')}",
        f"Complete:         {report.get('investigation_complete')}",
        f"Summary:          {report.get('summary')}",
        "Evidence:",
        bullets(report.get("evidence", [])),
        f"Cause category:   {report.get('cause_category')}  ({report.get('cause_status')})"
        + (f"  + contributing: {', '.join(report['contributing_causes'])}" if report.get("contributing_causes") else ""),
        f"Likely cause:     {report.get('likely_cause')}",
        "Uncertainties:",
        bullets(report.get("uncertainties", [])),
        "Recommended actions:",
        bullets(actions),
        f"Plan:             {report.get('recommendation')}",
        f"Transfer source:  {report.get('recommended_source_warehouse') or '-'}",
        "Missing information:",
        bullets(report.get("missing_information", [])),
    ])


def consistency_problems(report: dict, failed_tools: list[str]) -> list[str]:
    """Internal contradictions in a report. Used as an extra validation rule by the
    'assisted' prompt profile (model-comparison experiment): the report is sent back
    to the model to fix, exactly like a schema error. The default profile does not
    use it, so the verifier (not this check) catches these problems there."""
    problems = []
    issue, cause = report.get("issue_type"), report.get("cause_category")
    actions = action_names(report)
    if failed_tools and report.get("investigation_complete"):
        problems.append(f"tool(s) {sorted(set(failed_tools))} failed during this run, so "
                        "investigation_complete must be false")
    if "NO_ACTION_NEEDED" in actions and issue != "NO_EXCEPTION":
        problems.append("NO_ACTION_NEEDED is only for NO_EXCEPTION; remove it and put follow-up monitoring "
                        "in another action's details")
    if issue == "NO_EXCEPTION" and actions != ["NO_ACTION_NEEDED"] and "NO_ACTION_NEEDED" not in actions:
        problems.append("for NO_EXCEPTION recommend NO_ACTION_NEEDED")
    if cause in ("TRACKING_STALLED", "UNKNOWN") and report.get("cause_status") == "confirmed":
        problems.append(f"cause_status cannot be 'confirmed' for {cause}: the reason is not in the data")
    if issue in ("NO_EXCEPTION", "ORDER_NOT_FOUND", "NEEDS_CLARIFICATION") and cause not in ("NOT_APPLICABLE", "UNKNOWN"):
        problems.append(f"{issue} has no cause; use NOT_APPLICABLE")
    if cause == "UNKNOWN" and report.get("cause_status") not in ("unknown", "suspected"):
        problems.append("cause_category UNKNOWN needs cause_status 'unknown'")
    if not report.get("investigation_complete") and not report.get("missing_information"):
        problems.append("an incomplete investigation must list missing_information")
    return problems
