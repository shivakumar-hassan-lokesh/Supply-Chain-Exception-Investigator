"""Command-line interface.

    python -m scagent init-db
    python -m scagent investigate "Investigate why order ORD-1003 is delayed"
    python -m scagent investigate "..." --fail-tool get_shipment_status
    python -m scagent tool get_order_details '{"order_id": "ORD-1003"}'
    python -m scagent scenarios [--only S1_shortage_with_alternative]
    python -m scagent truth ORD-1003

Final project:
    python -m scagent evaluate --label gpt5 --provider openai --model gpt-5 --repeat 2 --workers 4
    python -m scagent compare traces/evals/gpt5 traces/evals/qwen --out docs/results/MODEL_COMPARISON.md
    python -m scagent actions list [--status PENDING_APPROVAL]
    python -m scagent actions show ACT-1A2B3C4D
    python -m scagent actions approve ACT-1A2B3C4D --by "Jane Doe" [--note "..."]
    python -m scagent actions reject  ACT-1A2B3C4D --by "Jane Doe" --note "wrong ETA"
    python -m scagent actions execute ACT-1A2B3C4D --by "Jane Doe"
    python -m scagent actions audit [--proposal ACT-1A2B3C4D]
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from .config import load_config
from .db import init_db


def _cfg(args):
    overrides = {}
    if getattr(args, "max_tool_calls", None):
        overrides["max_tool_calls"] = args.max_tool_calls
    cfg = load_config(**overrides)
    if getattr(args, "fail_tool", None):
        cfg = replace(cfg, failing_tools=cfg.failing_tools | set(args.fail_tool))
    return cfg


def cmd_init_db(args) -> int:
    cfg = load_config()
    path = init_db(cfg.db_path)
    print(f"Database created at {path}")
    return 0


def cmd_tool(args) -> int:
    """Run a single tool directly, without the model (useful for checking facts)."""
    from .executor import ToolExecutor

    cfg = _cfg(args)
    ex = ToolExecutor(cfg.db_path, cfg.investigation_date, cfg.failing_tools)
    try:
        tool_args = json.loads(args.arguments)
    except json.JSONDecodeError as exc:
        print(f"arguments must be JSON: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(ex.execute(args.name, tool_args), indent=2, default=str))
    return 0


def cmd_truth(args) -> int:
    """Show what the database says is true for an order (the verifier's reference)."""
    from .verifier import reference_assessment

    cfg = load_config()
    print(json.dumps(reference_assessment(cfg.db_path, args.order_id, cfg.investigation_date), indent=2))
    return 0


def _print_verification(v: dict) -> None:
    print("\nEVIDENCE VERIFICATION (computed by Python from tool results + database)")
    for c in v["checks"]:
        print(f"  [{c['status'].upper():4}] {c['name']}: {c['detail']}")
    print(f"  Overall: {v['overall']}")


def cmd_investigate(args) -> int:
    from .agent import investigate
    from .providers import make_provider
    from .report import render_report

    cfg = _cfg(args)
    provider = make_provider(cfg)
    printer = None if args.quiet else print
    print(f"Provider={cfg.provider} model={cfg.model} date={cfg.investigation_date} "
          f"max_tool_calls={cfg.max_tool_calls} failing_tools={sorted(cfg.failing_tools) or 'none'}\n")
    result = investigate(args.request, provider, cfg, printer=printer)
    print("\n" + render_report(result.report))
    _print_verification(result.verification)
    summary = result.report.get("summary", "")
    if "AuthenticationError" in summary or "authentication method" in summary or "TypeError" in summary:
        print("\nHint: the API key was missing or rejected. Check .env (see .env.example) and LLM_PROVIDER.")
    elif "RateLimitError" in summary:
        print("\nHint: the provider refused for quota/rate reasons (e.g. no credits). Check billing, or wait and retry.")
    elif "API error" in summary:
        print("\nHint: the model API call failed. Check LLM_PROVIDER, LLM_MODEL and network access.")
    if not args.no_save:
        label = (result.report.get("order_id") or "run").replace("/", "_")
        json_path, md_path = result.trace.save(cfg.trace_dir, label)
        print(f"\nTrace saved: {json_path}\n             {md_path}")
    return 0 if result.verification["overall"] == "PASS" else 1


def cmd_scenarios(args) -> int:
    from .agent import investigate
    from .providers import make_provider
    from datetime import datetime

    from .scenarios import aggregate, evaluate_scenario, format_metrics, load_scenarios, scenario_config

    base = _cfg(args)
    scenarios = [s for s in load_scenarios() if not args.only or s["id"] in args.only]
    outcomes = []
    for run in range(1, args.repeat + 1):
        for sc in scenarios:
            cfg = scenario_config(base, sc)
            print(f"\n=== {sc['id']}  (run {run}/{args.repeat}) ===\n"
                  f"Request: {sc['request']}  (failing tools: {sorted(cfg.failing_tools) or 'none'})")
            result = investigate(sc["request"], make_provider(cfg), cfg, printer=None if args.quiet else print)
            ev = evaluate_scenario(sc, result.report, result.trace, result.verification)
            ev["run"] = run
            for c in ev["checks"]:
                print(f"  [{c['status'].upper():4}] {c['name']}: {c['detail']}")
            print(f"  -> {'PASSED' if ev['passed'] else 'FAILED'}  tools: {ev['tools_called_in_order']}")
            result.trace.meta.update(scenario=sc["id"], scenario_passed=ev["passed"], run=run)
            result.trace.save(cfg.trace_dir / "scenarios", f"{sc['id']}_run{run}")
            outcomes.append(ev)

    metrics = aggregate(outcomes)
    passed = sum(o["passed"] for o in outcomes)
    print(f"\nSCENARIO SUMMARY: {passed}/{len(outcomes)} passed  ({base.provider} / {base.model})")
    print(format_metrics(metrics))
    per_scenario = {}
    for o in outcomes:
        per_scenario.setdefault(o["scenario"], []).append(o["passed"])
    summary_path = base.trace_dir / "scenarios" / "summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps({
        "provider": base.provider, "model": base.model, "created": datetime.now().isoformat(timespec="seconds"),
        "repeat": args.repeat, "passed": passed, "total": len(outcomes), "metrics": metrics,
        "pass_count_by_scenario": {k: f"{sum(v)}/{len(v)}" for k, v in per_scenario.items()},
        "results": outcomes,
    }, indent=2))
    print(f"Summary saved: {summary_path}")
    return 0 if passed == len(outcomes) else 1


def cmd_evaluate(args) -> int:
    from .evaluate import run_evaluation, select_scenarios

    overrides = {k: v for k, v in {"provider": args.provider, "model": args.model,
                                   "action_naming": args.naming, "prompt_profile": args.profile,
                                   "max_tool_calls": args.max_tool_calls}.items() if v}
    if args.provider and not args.model:
        from .config import DEFAULT_MODELS
        overrides["model"] = DEFAULT_MODELS.get(args.provider, "")
    cfg = load_config(**overrides)
    if args.no_drafting:
        cfg = replace(cfg, enable_drafting=False)
    scenarios = select_scenarios(args.set, args.only)
    if not scenarios:
        print("No scenarios selected.", file=sys.stderr)
        return 2
    label = args.label or f"{cfg.model.replace(':', '-')}_{cfg.action_naming}_{cfg.prompt_profile}"
    print(f"Evaluating {len(scenarios)} scenario(s) x {args.repeat} with {cfg.provider}/{cfg.model} "
          f"(naming={cfg.action_naming}, profile={cfg.prompt_profile}, drafting={cfg.enable_drafting}, "
          f"workers={args.workers}) -> traces/evals/{label}/")
    summary = run_evaluation(cfg, label, scenarios, repeat=args.repeat, workers=args.workers)
    from .scenarios import format_metrics
    print(format_metrics(summary["metrics"]) if summary["metrics"] else "no scored runs")
    return 0


def cmd_rescore(args) -> int:
    from .evaluate import rescore_evaluation

    cfg = load_config()
    for folder in args.evals:
        rescore_evaluation(Path(folder), cfg)
    return 0


def cmd_compare(args) -> int:
    from .reporting import write_comparison

    path = write_comparison([Path(d) for d in args.evals], Path(args.out), title=args.title)
    print(f"Comparison written to {path}")
    return 0


def cmd_rename_report(args) -> int:
    from .reporting import write_rename_report

    path = write_rename_report(Path(args.before), Path(args.after), Path(args.out),
                               historical=Path(args.historical) if args.historical else None)
    print(f"Rename report written to {path}")
    return 0


def cmd_actions(args) -> int:
    """Human side of the approval workflow. The agent has no access to any of this."""
    from .approvals import ActionStore, ApprovalError
    from .execution import execute_approved

    cfg = load_config()
    store = ActionStore(cfg.actions_db_path)
    try:
        if args.action_cmd == "list":
            rows = store.list(status=args.status)
            if not rows:
                print("No proposals.")
            for r in rows:
                print(f"{r['proposal_id']}  {r['status']:<16} {r['kind']:<22} {r['order_id']}  "
                      f"{r['created_at']}  by {r['proposed_by']}")
        elif args.action_cmd == "show":
            r = store.get(args.proposal_id)
            if not r:
                print(f"No proposal {args.proposal_id}", file=sys.stderr)
                return 1
            print(json.dumps(r, indent=2))
        elif args.action_cmd == "approve":
            r = store.get(args.proposal_id)
            if r and not args.yes:
                print(json.dumps(r["payload"], indent=2))
                if input(f"Approve {args.proposal_id} exactly as shown above? [y/N] ").strip().lower() != "y":
                    print("Not approved.")
                    return 1
            r = store.approve(args.proposal_id, args.by, args.note or "",
                              seen_sha256=r["payload_sha256"] if r else None)
            print(f"{r['proposal_id']} is now {r['status']} (by {r['decided_by']}). It has NOT been executed yet.")
        elif args.action_cmd == "reject":
            r = store.reject(args.proposal_id, args.by, args.note or "")
            print(f"{r['proposal_id']} is now {r['status']} (by {r['decided_by']}).")
        elif args.action_cmd == "execute":
            r = execute_approved(store, args.proposal_id, args.by)
            print(f"{r['proposal_id']} is now {r['status']}: {r['execution_result']['effect']}")
        elif args.action_cmd == "audit":
            for e in reversed(store.audit_log(args.proposal)):
                print(f"#{e['entry_id']:<4} {e['at']}  {e['event']:<18} {e['proposal_id'] or '-':<13} "
                      f"by {e['actor']}  {json.dumps(e['details'])[:160]}")
    except ApprovalError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_web(args) -> int:
    from .web import run_server

    run_server(args.host, args.port, open_browser=args.open)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="scagent", description="Supply Chain Exception Investigation Agent")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="create/reset the SQLite database with fictional data").set_defaults(func=cmd_init_db)

    inv = sub.add_parser("investigate", help="run the agent on one request")
    inv.add_argument("request")
    inv.add_argument("--fail-tool", action="append", help="simulate an outage of this tool (repeatable)")
    inv.add_argument("--max-tool-calls", type=int)
    inv.add_argument("--quiet", action="store_true", help="hide step-by-step output")
    inv.add_argument("--no-save", action="store_true", help="do not save a trace file")
    inv.set_defaults(func=cmd_investigate)

    sc = sub.add_parser("scenarios", help="run all evaluation scenarios with the real model")
    sc.add_argument("--only", nargs="*", help="scenario IDs to run")
    sc.add_argument("--max-tool-calls", type=int)
    sc.add_argument("--repeat", type=int, default=1, help="run every scenario N times (reports pass rates)")
    sc.add_argument("--quiet", action="store_true")
    sc.set_defaults(func=cmd_scenarios, fail_tool=None)

    tl = sub.add_parser("tool", help="call one tool directly (no model)")
    tl.add_argument("name")
    tl.add_argument("arguments", help='JSON, e.g. \'{"order_id": "ORD-1003"}\'')
    tl.add_argument("--fail-tool", action="append")
    tl.set_defaults(func=cmd_tool)

    web = sub.add_parser("web", help="start the web interface")
    web.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to allow other machines on your network")
    web.add_argument("--port", type=int, default=8000)
    web.add_argument("--open", action="store_true", help="open the page in your browser")
    web.set_defaults(func=cmd_web)

    ev = sub.add_parser("evaluate", help="run a labelled evaluation (final project: all metrics, parallel)")
    ev.add_argument("--label", help="folder name under traces/evals/")
    ev.add_argument("--provider", choices=["openai", "anthropic", "ollama"])
    ev.add_argument("--model")
    ev.add_argument("--set", default="all", choices=["all", "original", "hard"])
    ev.add_argument("--only", nargs="*")
    ev.add_argument("--repeat", type=int, default=1)
    ev.add_argument("--workers", type=int, default=1, help="parallel runs (keep 1 for a local model)")
    ev.add_argument("--naming", choices=["current", "legacy"], help="name of the do-nothing action shown to the model")
    ev.add_argument("--profile", choices=["standard", "assisted"], help="prompt profile")
    ev.add_argument("--no-drafting", action="store_true", help="do not offer the drafting tools")
    ev.add_argument("--max-tool-calls", type=int)
    ev.set_defaults(func=cmd_evaluate)

    rs = sub.add_parser("rescore", help="re-score saved evaluation traces with the current scoring code (no model calls)")
    rs.add_argument("evals", nargs="+")
    rs.set_defaults(func=cmd_rescore)

    cp = sub.add_parser("compare", help="write a comparison report (tables + SVG charts) from evaluation folders")
    cp.add_argument("evals", nargs="+")
    cp.add_argument("--out", default="docs/results/MODEL_COMPARISON.md")
    cp.add_argument("--title", default="Model comparison")
    cp.set_defaults(func=cmd_compare)

    rr = sub.add_parser("rename-report", help="before/after report for the NO_ACTION_MONITOR rename")
    rr.add_argument("--before", required=True, help="evaluation folder run with --naming legacy")
    rr.add_argument("--after", required=True, help="evaluation folder run with --naming current")
    rr.add_argument("--historical", help="optional: the original evaluation 1 summary.json")
    rr.add_argument("--out", default="docs/results/RENAME_REMEASURE.md")
    rr.set_defaults(func=cmd_rename_report)

    ac = sub.add_parser("actions", help="review, approve, reject and execute drafted actions (human only)")
    asub = ac.add_subparsers(dest="action_cmd", required=True)
    al = asub.add_parser("list"); al.add_argument("--status")  # noqa: E702
    ash = asub.add_parser("show"); ash.add_argument("proposal_id")  # noqa: E702
    for name in ("approve", "reject", "execute"):
        x = asub.add_parser(name)
        x.add_argument("proposal_id")
        x.add_argument("--by", required=True, help="your name (the agent can never approve)")
        if name != "execute":
            x.add_argument("--note")
        if name == "approve":
            x.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    aa = asub.add_parser("audit"); aa.add_argument("--proposal")  # noqa: E702
    ac.set_defaults(func=cmd_actions)

    tr = sub.add_parser("truth", help="show the database reference assessment for an order")
    tr.add_argument("order_id")
    tr.set_defaults(func=cmd_truth)

    args = p.parse_args(argv)
    return args.func(args)
