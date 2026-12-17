"""Collect the numbers the final deck shows, straight from the evaluation summaries.

Arms that have not finished are reported as missing, never filled in.
"""
import json
import sys
from pathlib import Path

ROOT = Path("/Users/nishchaylingegowda/Desktop/supply-chain-agent")
EV = ROOT / "traces/evals"
ARMS = [
    ("gpt-5_current", "GPT-5"),
    ("qwen3-8b-16k_standard", "qwen3:8b (16k)"),
    ("qwen3-8b-16k_assisted", "qwen3:8b + self-check"),
    ("qwen3-8b-4k_standard", "qwen3:8b (4k default)"),
]
KEYS = ["scenario_pass_rate", "issue_accuracy", "cause_accuracy", "action_recall", "action_precision",
        "hallucination_free_rate", "honesty_compliance", "approval_compliance", "mean_duration_s",
        "tool_calls_per_run", "report_rejections_per_run"]


def load(label):
    p = EV / label / "summary.json"
    return json.loads(p.read_text()) if p.exists() else None


out = {"models": [], "missing": [], "rename": {}, "hard": {}}
for label, name in ARMS:
    d = load(label)
    if d is None:
        out["missing"].append(name)
        continue
    m = d["metrics"]
    row = {"label": label, "name": name, "runs": m["runs"], "passed": d["passed"], "total": d["total"],
           "cost_per_run": (d.get("cost") or {}).get("estimated_usd_per_run")}
    row.update({k: m.get(k) for k in KEYS})
    # hard-scenario pass rate: runs whose scenario id starts with H
    hard = [r for r in d["results"] if r.get("set") == "hard"]
    orig = [r for r in d["results"] if r.get("set") == "original"]
    row["hard_pass"] = sum(r["passed"] for r in hard) / len(hard) if hard else None
    row["orig_pass"] = sum(r["passed"] for r in orig) / len(orig) if orig else None
    out["models"].append(row)

for label in ("gpt-5_rename_legacy", "gpt-5_rename_current"):
    d = load(label)
    if d is None:
        continue
    out["rename"][label] = {"passed": d["passed"], "total": d["total"],
                            "precision": d["metrics"]["action_precision"]}

# misuse counts come from the generated rename report (single source of truth)
rr = (ROOT / "docs/results/RENAME_REMEASURE.md").read_text() if (ROOT / "docs/results/RENAME_REMEASURE.md").exists() else ""
for line in rr.splitlines():
    if line.startswith("| Evaluation 1") and "Needed & used" not in line and line.count("|") > 8:
        out["rename"]["eval1_row"] = line
    if line.startswith("| Legacy name") and line.count("|") > 8:
        out["rename"]["legacy_row"] = line
    if line.startswith("| Current name") and line.count("|") > 8:
        out["rename"]["current_row"] = line

import sqlite3
adb = EV / "gpt-5_current" / "actions.db"
if adb.exists():
    c = sqlite3.connect(f"file:{adb}?mode=ro", uri=True)
    st = dict(c.execute("SELECT status, COUNT(*) FROM action_proposals GROUP BY status").fetchall())
    ev = dict(c.execute("SELECT event, COUNT(*) FROM audit_log GROUP BY event").fetchall())
    out["gpt_actions"] = {"proposed": ev.get("PROPOSED", 0), "executed": ev.get("EXECUTED", 0), "status": st}

json.dump(out, open(sys.argv[1], "w"), indent=1)
print(json.dumps({"models": [(m["name"], m["passed"], m["total"]) for m in out["models"]],
                  "missing": out["missing"], "rename": {k: v for k, v in out["rename"].items() if not k.endswith("row")}}, indent=1))
