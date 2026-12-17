"""Automated evaluation runs for the final project.

    python -m scagent evaluate --label gpt5_current --provider openai --model gpt-5 --repeat 2 --workers 4
    python -m scagent evaluate --label gpt5_legacy  --provider openai --model gpt-5 --set original \\
        --naming legacy --no-drafting --repeat 2
    python -m scagent evaluate --label qwen_standard --provider ollama --model qwen3:8b --repeat 2

Every run is written to traces/evals/<label>/ (one trace per run, plus summary.json). Each
evaluation gets its OWN approvals database (traces/evals/<label>/actions.db), so drafted
actions from evaluations never appear in the real approval queue.

The summary holds: accuracy metrics, honesty / grounding / tool-use / approval metrics,
latency and token use (with a cost estimate), per-tag pass rates, and confusion tables.
"""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .config import Config
from .scenarios import aggregate, aggregate_by_tag, confusion, evaluate_scenario, load_scenarios, scenario_config

# USD per 1M tokens (input, output). List prices as published at the model's launch; check the
# provider's current pricing before quoting a cost. Override with PRICE_INPUT_PER_M / PRICE_OUTPUT_PER_M.
LIST_PRICES = {"gpt-5": (1.25, 10.00), "gpt-5-mini": (0.25, 2.00)}


def price_for(cfg: Config) -> tuple[float, float] | None:
    if os.environ.get("PRICE_INPUT_PER_M") and os.environ.get("PRICE_OUTPUT_PER_M"):
        return float(os.environ["PRICE_INPUT_PER_M"]), float(os.environ["PRICE_OUTPUT_PER_M"])
    if cfg.provider == "ollama":
        return (0.0, 0.0)  # runs on local hardware: no per-token charge
    return LIST_PRICES.get(cfg.model)


def select_scenarios(which: str = "all", only: list[str] | None = None) -> list[dict]:
    scs = load_scenarios()
    if which != "all":
        scs = [s for s in scs if s.get("set") == which]
    if only:
        scs = [s for s in scs if s["id"] in only]
    return scs


def run_evaluation(base: Config, label: str, scenarios: list[dict], repeat: int = 1, workers: int = 1,
                   provider_factory=None, out_root: Path | None = None, log=print) -> dict:
    if provider_factory is None:
        from .providers import make_provider as provider_factory
    from .agent import investigate

    out_dir = Path(out_root or base.trace_dir / "evals") / label
    out_dir.mkdir(parents=True, exist_ok=True)
    base = replace(base, actions_db_path=out_dir / "actions.db", trace_dir=out_dir)
    jobs = [(run, sc) for run in range(1, repeat + 1) for sc in scenarios]
    lock = threading.Lock()
    results: list[dict] = []
    started = time.perf_counter()

    def one(run: int, sc: dict) -> dict:
        cfg = scenario_config(base, sc)
        try:
            res = investigate(sc["request"], provider_factory(cfg), cfg)
        except Exception as exc:  # a crash in one run must not end the evaluation
            return {"scenario": sc["id"], "run": run, "passed": False, "error": f"{type(exc).__name__}: {exc}",
                    "checks": [], "tags": sc.get("tags", []), "set": sc.get("set"), "scores": {},
                    "stats": {}, "report": {}}
        ev = evaluate_scenario(sc, res.report, res.trace, res.verification)
        ev["run"] = run
        res.trace.meta.update(scenario=sc["id"], scenario_passed=ev["passed"], run=run, eval_label=label)
        json_path, _ = res.trace.save(out_dir, f"{sc['id']}_run{run}")
        ev["trace_file"] = json_path.name
        return ev

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(one, run, sc): (run, sc["id"]) for run, sc in jobs}
        for i, fut in enumerate(as_completed(futures), 1):
            ev = fut.result()
            with lock:
                results.append(ev)
            fails = [c["name"] for c in ev.get("checks", []) if c["status"] == "fail"]
            log(f"[{label}] {i}/{len(jobs)} {ev['scenario']} run{ev['run']}: "
                f"{'PASS' if ev['passed'] else 'FAIL'}"
                + (f"  ({ev['error']})" if ev.get("error") else (f"  failed: {fails}" if fails else ""))
                + (f"  {ev['stats'].get('duration_s')}s" if ev.get("stats") else ""))

    results.sort(key=lambda r: (r["run"], r["scenario"]))
    scored = [r for r in results if not r.get("error")]
    metrics = aggregate(scored) if scored else {}
    prices = price_for(base)
    cost = None
    if prices and scored:
        tin = sum(r["stats"].get("input_tokens") or 0 for r in scored)
        tout = sum(r["stats"].get("output_tokens") or 0 for r in scored)
        cost = {"input_tokens": tin, "output_tokens": tout, "usd_per_1m": list(prices),
                "estimated_usd_total": round(tin / 1e6 * prices[0] + tout / 1e6 * prices[1], 4),
                "estimated_usd_per_run": round((tin / 1e6 * prices[0] + tout / 1e6 * prices[1]) / len(scored), 5),
                "note": "estimate at list prices; local models are free per token but use local hardware"}
    per_scenario: dict = {}
    for r in results:
        per_scenario.setdefault(r["scenario"], []).append(r["passed"])
    summary = {
        "label": label, "provider": base.provider, "model": base.model,
        "created": datetime.now().isoformat(timespec="seconds"),
        "wall_clock_s": round(time.perf_counter() - started, 1),
        "config": {"action_naming": base.action_naming, "prompt_profile": base.prompt_profile,
                   "enable_drafting": base.enable_drafting, "max_tool_calls": base.max_tool_calls,
                   "max_model_turns": base.max_model_turns, "investigation_date": base.investigation_date.isoformat(),
                   "workers": workers, "scenario_set": sorted({s.get("set") for s in scenarios})},
        "repeat": repeat, "passed": sum(r["passed"] for r in results), "total": len(results),
        "errors": [r for r in results if r.get("error")],
        "metrics": metrics, "by_tag": aggregate_by_tag(scored), "confusion": confusion(scored), "cost": cost,
        "pass_count_by_scenario": {k: f"{sum(v)}/{len(v)}" for k, v in per_scenario.items()},
        "results": results,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    log(f"[{label}] done: {summary['passed']}/{summary['total']} passed -> {out_dir / 'summary.json'}")
    return summary


def rescore_evaluation(folder: Path, base: Config, log=print) -> dict:
    """Re-score saved traces with the current verifier and scoring code (no model calls).
    Used when a scoring rule is fixed after runs were recorded; the model's behaviour is unchanged."""
    from .trace import Trace
    from .verifier import verify

    folder = Path(folder)
    old = json.loads((folder / "summary.json").read_text())
    scs = {s["id"]: s for s in load_scenarios()}
    results = []
    for path in sorted(folder.glob("*_run*.json")):
        d = json.loads(path.read_text())
        meta = d.get("meta") or {}
        sc = scs.get(meta.get("scenario"))
        if sc is None or not d.get("final_report"):
            continue
        t = Trace(d["request"], meta)
        t.steps = d["steps"]
        cfg = scenario_config(base, sc)
        ver = verify(d["final_report"], t, cfg)
        ev = evaluate_scenario(sc, d["final_report"], t, ver)
        ev["run"] = meta.get("run", 1)
        ev["trace_file"] = path.name
        results.append(ev)
    results.sort(key=lambda r: (r["run"], r["scenario"]))
    per: dict = {}
    for r in results:
        per.setdefault(r["scenario"], []).append(r["passed"])
    prices = (old.get("cost") or {}).get("usd_per_1m")
    cost = old.get("cost")
    if prices and results:
        tin = sum(r["stats"].get("input_tokens") or 0 for r in results)
        tout = sum(r["stats"].get("output_tokens") or 0 for r in results)
        usd = tin / 1e6 * prices[0] + tout / 1e6 * prices[1]
        cost = {**old["cost"], "input_tokens": tin, "output_tokens": tout,
                "estimated_usd_total": round(usd, 4), "estimated_usd_per_run": round(usd / len(results), 5)}
    old.update(results=results, passed=sum(r["passed"] for r in results), total=len(results),
               metrics=aggregate(results), by_tag=aggregate_by_tag(results), confusion=confusion(results),
               pass_count_by_scenario={k: f"{sum(v)}/{len(v)}" for k, v in per.items()}, cost=cost,
               rescored=datetime.now().isoformat(timespec="seconds"))
    (folder / "summary.json").write_text(json.dumps(old, indent=2, default=str))
    log(f"rescored {folder}: {old['passed']}/{old['total']} passed")
    return old
