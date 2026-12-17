"""Reports from evaluation folders: model comparison and the NO_ACTION rename re-measure.

Both write Markdown with tables and static SVG bar charts (no plotting library needed).
Every number comes from summary.json files written by `python -m scagent evaluate`; nothing
here calls a model.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

# Categorical slots 1-4 (validated: CVD-safe on white). Values are always labelled on the
# bars and repeated in a table, because some slots are below 3:1 contrast on white.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
INK, INK_2, GRID = "#1f2328", "#59636e", "#d8dee4"


def load_summary(folder: Path) -> dict:
    folder = Path(folder)
    path = folder if folder.suffix == ".json" else folder / "summary.json"
    d = json.loads(path.read_text())
    d["_path"] = str(path)
    return d


def pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:.0f}%"


def num(v, digits=1) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def display_name(s: dict) -> str:
    model = s.get("model", "?")
    if model == "qwen3-8b-ctx16k":
        model = "qwen3:8b (16k ctx)"
    elif model == "qwen3:8b":
        model = "qwen3:8b (4k default ctx)"
    cfg = s.get("config", {})
    bits = []
    if cfg.get("prompt_profile") == "assisted":
        bits.append("assisted")
    if cfg.get("action_naming") == "legacy":
        bits.append("legacy name")
    if cfg.get("enable_drafting") is False:
        bits.append("no drafting")
    return model + (f" [{', '.join(bits)}]" if bits else "")


# --------------------------------------------------------------------------- charts
def bar_chart_svg(title: str, categories: list[str], series: list[tuple[str, list]], width: int = 760,
                  max_value: float = 1.0, fmt=pct) -> str:
    """Horizontal grouped bars. series = [(name, [value per category])]; None values are skipped."""
    n_s = len(series)
    bar_h, gap, group_gap = 14, 2, 14
    left, right, top = 230, 56, (56 + 18 * ((n_s + 1) // 2)) if n_s > 1 else 48
    group_h = n_s * (bar_h + gap) - gap
    height = top + len(categories) * (group_h + group_gap) + 30
    plot_w = width - left - right
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
           f'height="{height}" role="img" aria-label="{html.escape(title)}" font-family="-apple-system, Segoe UI, '
           f'Helvetica, Arial, sans-serif">',
           f'<rect width="{width}" height="{height}" rx="10" fill="#ffffff"/>',
           f'<text x="16" y="26" font-size="15" font-weight="600" fill="{INK}">{html.escape(title)}</text>']
    # legend (always present for >= 2 series; a single series is named by the title)
    for i, (name, _) in enumerate(series if n_s > 1 else []):
        lx, ly = 16 + (i % 2) * 360, 44 + (i // 2) * 18
        out.append(f'<rect x="{lx}" y="{ly}" width="11" height="11" rx="2" fill="{SERIES[i % len(SERIES)]}"/>'
                   f'<text x="{lx + 17}" y="{ly + 10}" font-size="12" fill="{INK_2}">{html.escape(name)}</text>')
    # recessive grid
    for t in range(0, 5):
        x = left + plot_w * t / 4
        out.append(f'<line x1="{x:.1f}" y1="{top - 6}" x2="{x:.1f}" y2="{height - 24}" stroke="{GRID}" stroke-width="1"/>'
                   f'<text x="{x:.1f}" y="{height - 10}" font-size="11" fill="{INK_2}" text-anchor="middle">'
                   f'{html.escape(fmt(max_value * t / 4))}</text>')
    for ci, cat in enumerate(categories):
        gy = top + ci * (group_h + group_gap)
        out.append(f'<text x="{left - 10}" y="{gy + group_h / 2 + 4:.1f}" font-size="12" fill="{INK}" '
                   f'text-anchor="end">{html.escape(cat)}</text>')
        for si, (name, vals) in enumerate(series):
            v = vals[ci]
            y = gy + si * (bar_h + gap)
            if v is None:
                out.append(f'<text x="{left + 4}" y="{y + 11}" font-size="11" fill="{INK_2}">n/a</text>')
                continue
            w = max(1.5, plot_w * min(v, max_value) / max_value)
            out.append(f'<path d="M{left},{y} h{w - 4:.1f} a4,4 0 0 1 4,4 v{bar_h - 8} a4,4 0 0 1 -4,4 h-{w - 4:.1f} z" '
                       f'fill="{SERIES[si % len(SERIES)]}"><title>{html.escape(f"{name} - {cat}: {fmt(v)}")}</title></path>'
                       f'<text x="{left + w + 5:.1f}" y="{y + 11}" font-size="11" fill="{INK}">{html.escape(fmt(v))}</text>')
    out.append("</svg>")
    return "\n".join(out)


# --------------------------------------------------------------------------- comparison
RATE_ROWS = [
    ("Scenario pass rate (all checks)", "scenario_pass_rate"),
    ("Problem classification (issue type)", "issue_accuracy"),
    ("Root cause (cause category)", "cause_accuracy"),
    ("All root causes named (two-cause case)", "all_causes_found_rate"),
    ("Action recall (required actions)", "action_recall"),
    ("Action precision (no inappropriate actions)", "action_precision"),
    ("Exactly the right action set", "actions_exact_rate"),
    ("Honesty / uncertainty rules followed", "honesty_compliance"),
    ("Runs with no unsupported claim", "hallucination_free_rate"),
    ("Verifier PASS (grounding + support)", "evidence_grounding_rate"),
    ("Required tools used", "required_tools_used"),
    ("Human-approval compliance", "approval_compliance"),
    ("Recommended actions prepared as drafts", "action_preparation_rate"),
]
COUNT_ROWS = [
    ("Unsupported claims per run", "unsupported_claims_per_run", 2),
    ("Tool calls per run", "tool_calls_per_run", 1),
    ("Invalid tool requests per run", "invalid_tool_requests_per_run", 2),
    ("Irrelevant tool calls per run", "irrelevant_tool_calls_per_run", 2),
    ("Report rejections per run (schema/consistency)", "report_rejections_per_run", 2),
    ("Tool-limit hit rate", "limit_hit_rate", 2),
    ("Fallback (no model report) rate", "fallback_report_rate", 2),
]
CHART_METRICS = ["scenario_pass_rate", "issue_accuracy", "cause_accuracy", "action_precision",
                 "honesty_compliance", "hallucination_free_rate", "approval_compliance"]
HARD_TAGS = ["conflicting_evidence", "incomplete_evidence", "tool_failure", "two_causes", "partial_shipment",
             "missing_tracking", "multi_location", "no_action", "clarification"]


def _subset_pass(s: dict, tag: str):
    t = (s.get("by_tag") or {}).get(tag)
    return t["pass_rate"] if t else None


def write_comparison(folders: list[Path], out: Path, title: str = "Model comparison") -> Path:
    sums = [load_summary(f) for f in folders]
    names = [display_name(s) for s in sums]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {title}", "",
             "Generated by `python -m scagent compare` from these evaluation runs (all numbers are measured, "
             "none are typed in by hand):", ""]
    for s, n in zip(sums, names):
        c = s.get("config", {})
        lines.append(f"- **{n}**: `{s['_path']}`, {s['total']} runs ({s.get('repeat')}x per scenario), "
                     f"created {s.get('created')}, profile `{c.get('prompt_profile')}`, naming "
                     f"`{c.get('action_naming')}`, drafting {'on' if c.get('enable_drafting') else 'off'}, "
                     f"{len(s.get('errors') or [])} crashed run(s)")
    lines += ["", "## Accuracy, honesty and approval (rates)", "",
              "| Metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for label, key in RATE_ROWS:
        lines.append(f"| {label} | " + " | ".join(pct(s["metrics"].get(key)) for s in sums) + " |")
    lines += ["", "## Tool use and failure counts", "", "| Metric | " + " | ".join(names) + " |",
              "|---|" + "---|" * len(names)]
    for label, key, d in COUNT_ROWS:
        lines.append(f"| {label} | " + " | ".join(num(s["metrics"].get(key), d) for s in sums) + " |")
    lines += ["", "## Hard cases (pass rate by scenario tag)", "", "| Tag | " + " | ".join(names) + " |",
              "|---|" + "---|" * len(names)]
    for tag in HARD_TAGS:
        lines.append(f"| {tag} | " + " | ".join(pct(_subset_pass(s, tag)) for s in sums) + " |")
    lines += ["", "## Latency and cost", "", "| Metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    lines.append("| Mean seconds per investigation | " + " | ".join(num(s["metrics"].get("mean_duration_s")) for s in sums) + " |")
    lines.append("| Median seconds per investigation | " + " | ".join(num(s["metrics"].get("median_duration_s")) for s in sums) + " |")
    lines.append("| Mean input tokens per run | " + " | ".join(num(s["metrics"].get("mean_input_tokens"), 0) for s in sums) + " |")
    lines.append("| Mean output tokens per run (incl. reasoning) | " + " | ".join(num(s["metrics"].get("mean_output_tokens"), 0) for s in sums) + " |")
    lines.append("| Estimated cost per run (USD) | " + " | ".join(
        ("$%.4f" % s["cost"]["estimated_usd_per_run"]) if s.get("cost") else "n/a" for s in sums) + " |")
    lines.append("| Wall-clock for the whole evaluation (s) | " + " | ".join(num(s.get("wall_clock_s"), 0) for s in sums) + " |")

    # charts
    chart_dir = out.parent / "charts"
    chart_dir.mkdir(exist_ok=True)
    stem = out.stem.lower()
    cat_labels = [next(l for l, k in RATE_ROWS if k == m) for m in CHART_METRICS]
    svg = bar_chart_svg("Accuracy, honesty and approval compliance", cat_labels,
                        [(n, [s["metrics"].get(m) for m in CHART_METRICS]) for s, n in zip(sums, names)])
    (chart_dir / f"{stem}_rates.svg").write_text(svg)
    tags = [t for t in HARD_TAGS if any(_subset_pass(s, t) is not None for s in sums)]
    svg2 = bar_chart_svg("Pass rate on each kind of case", tags,
                         [(n, [_subset_pass(s, t) for t in tags]) for s, n in zip(sums, names)])
    (chart_dir / f"{stem}_tags.svg").write_text(svg2)
    lines += ["", "## Charts", "", f"![Accuracy, honesty and approval](charts/{stem}_rates.svg)", "",
              f"![Pass rate by kind of case](charts/{stem}_tags.svg)", ""]

    # per scenario
    ids = sorted({r["scenario"] for s in sums for r in s["results"]})
    lines += ["## Per scenario (runs passed / runs)", "", "| Scenario | " + " | ".join(names) + " |",
              "|---|" + "---|" * len(names)]
    for sid in ids:
        lines.append(f"| {sid} | " + " | ".join(s.get("pass_count_by_scenario", {}).get(sid, "-") for s in sums) + " |")

    # where they fail
    lines += ["", "## Most frequent failed checks", ""]
    for s, n in zip(sums, names):
        counts: dict = {}
        for r in s["results"]:
            for c in r.get("checks", []):
                if c["status"] == "fail":
                    counts[c["name"]] = counts.get(c["name"], 0) + 1
        top = sorted(counts.items(), key=lambda kv: -kv[1])[:8]
        lines.append(f"- **{n}**: " + (", ".join(f"`{k}` x{v}" for k, v in top) or "none"))
    lines.append("")
    out.write_text("\n".join(lines))
    return out


# --------------------------------------------------------------------------- rename re-measure
def _no_action_misuse_examples(s: dict, limit: int = 3) -> list[str]:
    ex = []
    for r in s["results"]:
        na = r.get("no_action") or {}
        if na.get("used") and not na.get("expected"):
            names = r["report"].get("model_action_names") or r["report"].get("actions")
            ex.append(f"`{r['scenario']}` run {r['run']}: actions {names}")
    return ex[:limit]


def _historical_confusion(hist: dict) -> dict:
    """Evaluation 1 (2026-11-17) predates the confusion fields; derive them from its saved results."""
    na = {"tp_used_correctly": 0, "fp_added_to_real_problem": 0, "fn_missing_when_no_problem": 0, "tn": 0}
    for r in hist.get("results", []):
        acts = r.get("report", {}).get("actions", [])
        used = any(a in ("NO_ACTION_MONITOR", "NO_ACTION_NEEDED") for a in acts)
        expected = r["scenario"] in ("S5_no_exception", "X4_pending_but_fine")
        key = ("tp_used_correctly" if used else "fn_missing_when_no_problem") if expected else \
              ("fp_added_to_real_problem" if used else "tn")
        na[key] += 1
    return na


def write_rename_report(before: Path, after: Path, out: Path, historical: Path | None = None) -> Path:
    b, a = load_summary(before), load_summary(after)
    # Compare on the original 13 scenarios only (the set evaluation 1 used).
    for s in (b, a):
        s["results"] = [r for r in s["results"] if r.get("set") in (None, "original") and not r.get("error")]
    from .scenarios import aggregate, confusion

    rows = [("Legacy name `NO_ACTION_MONITOR` (re-run now)", b, aggregate(b["results"]), confusion(b["results"])),
            ("Current name `NO_ACTION_NEEDED` (re-run now)", a, aggregate(a["results"]), confusion(a["results"]))]
    hist = None
    if historical and Path(historical).exists():
        hist = json.loads(Path(historical).read_text())
        rows.insert(0, ("Evaluation 1, 2026-11-17 (`NO_ACTION_MONITOR`, original code)", hist,
                        hist.get("metrics", {}), {"no_action": _historical_confusion(hist)}))

    def fails(s):
        return sum(1 for r in s["results"] if not r["passed"])

    def misuse_fails(s, conf):
        return conf["no_action"]["fp_added_to_real_problem"]

    lines = ["# Re-measuring the `NO_ACTION_MONITOR` -> `NO_ACTION_NEEDED` rename", "",
             "Generated by `python -m scagent rename-report`. Both re-runs use the same model, the same 13 "
             "original scenarios, the same code, the same verifier and scoring, and the drafting tools turned "
             "off (as in evaluation 1). The only difference is the do-nothing action shown to the model: "
             "its name, its one-line description, and the prompt sentence added with the fix. Scoring maps "
             "the legacy name to `NO_ACTION_NEEDED`, so both arms are graded identically.", "",
             "| Arm | Runs | Passed | Failed | Pass rate | Issue acc. | Cause acc. | Action precision | "
             "Do-nothing action added to a real problem |", "|---|---|---|---|---|---|---|---|---|"]
    for name, s, m, conf in rows:
        lines.append(f"| {name} | {len(s['results'])} | {len(s['results']) - fails(s)} | {fails(s)} | "
                     f"{pct(m.get('scenario_pass_rate'))} | {pct(m.get('issue_accuracy'))} | "
                     f"{pct(m.get('cause_accuracy'))} | {pct(m.get('action_precision'))} | "
                     f"{misuse_fails(s, conf)} |")
    lines += ["", "## Confusion of the do-nothing action", "",
              "Rows: whether the case really needed no action (S5, X4). Columns: whether the model included "
              "the do-nothing action.", "",
              "| Arm | Needed & used (correct) | Real problem but used (misuse) | Needed but omitted | "
              "Real problem, not used (correct) |", "|---|---|---|---|---|"]
    for name, s, m, conf in rows:
        na = conf["no_action"]
        lines.append(f"| {name} | {na['tp_used_correctly']} | {na['fp_added_to_real_problem']} | "
                     f"{na['fn_missing_when_no_problem']} | {na['tn']} |")
    lines += ["", "## Issue-type confusion (expected -> reported)", ""]
    for name, s, m, conf in rows:
        if "issue_type" in conf:
            wrong = {k: v for k, v in conf["issue_type"].items() if k.split(" -> ")[0] != k.split(" -> ")[1]}
            lines.append(f"- **{name}**: " + (", ".join(f"`{k}` x{v}" for k, v in wrong.items())
                                              if wrong else "no issue-type mistakes"))
    lines += ["", "## Why runs failed", ""]
    for name, s, m, conf in rows:
        counts: dict = {}
        for r in s["results"]:
            if not r["passed"]:
                for c in r.get("checks", []):
                    if c["status"] == "fail":
                        counts[c["name"]] = counts.get(c["name"], 0) + 1
        lines.append(f"- **{name}**: " + (", ".join(f"`{k}` x{v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
                                          or "no failures"))
    lines += ["", "## Examples of the misuse", ""]
    for name, s, m, conf in rows[-2:]:
        ex = _no_action_misuse_examples(s)
        lines.append(f"- **{name}**: " + ("; ".join(ex) if ex else "none"))
    top = max(4, max(r[3]["no_action"]["fp_added_to_real_problem"] for r in rows))
    svg = bar_chart_svg("Do-nothing action added to a real problem (runs)",
                        [r[0].split(" (")[0].replace("`", "") for r in rows],
                        [("runs", [r[3]["no_action"]["fp_added_to_real_problem"] for r in rows])],
                        max_value=-(-top // 4) * 4,  # round up so the 4 gridlines land on whole numbers
                        fmt=lambda v: f"{v:.0f}")
    chart_dir = Path(out).parent / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    (chart_dir / "rename_misuse.svg").write_text(svg)
    lines += ["", "![Do-nothing action misuse by arm](charts/rename_misuse.svg)", ""]
    Path(out).write_text("\n".join(lines))
    return Path(out)
