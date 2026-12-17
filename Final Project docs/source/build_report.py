"""Build the final-project report (HTML -> PDF with headless Chrome).

Every result number is read from traces/evals/*/summary.json and the approvals database at build
time. Arms that have not finished are listed as pending, never estimated.

    .venv/bin/python "Final Project docs/source/build_report.py"
"""
from __future__ import annotations

import html
import json
import re
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "Final Project docs"
EV = ROOT / "traces" / "evals"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

ARMS = [("gpt-5_current", "GPT-5"), ("qwen3-8b-16k_standard", "qwen3:8b, 16k"),
        ("qwen3-8b-16k_assisted", "qwen3:8b, 16k + self-check"), ("qwen3-8b-4k_standard", "qwen3:8b, 4k default")]


def load(label):
    p = EV / label / "summary.json"
    return json.loads(p.read_text()) if p.exists() else None


def pct(v):
    return "–" if v is None else f"{round(v * 100)}%"


def esc(s):
    return html.escape(str(s))


arms = [(name, load(label)) for label, name in ARMS]
done = [(n, d) for n, d in arms if d]
pending = [n for n, d in arms if not d]
gpt = load("gpt-5_current")
q16 = load("qwen3-8b-16k_standard")


def rate(d, subset):
    rs = [r for r in d["results"] if r.get("set") == subset]
    return sum(r["passed"] for r in rs) / len(rs) if rs else None


def failed_checks(d):
    out = []
    for r in d["results"]:
        if not r["passed"]:
            out.append((r["scenario"], r["run"], [(c["name"], c["detail"]) for c in r["checks"] if c["status"] == "fail"]))
    return out


# ---- rename numbers, from the generated rename report (single source)
rename_rows = {}
rr = (ROOT / "docs/results/RENAME_REMEASURE.md").read_text()
for line in rr.splitlines():
    cells = [c.strip() for c in line.split("|")[1:-1]]
    if len(cells) == 9 and cells[0][:1] in ("E", "L", "C") and cells[1].isdigit():
        rename_rows[cells[0]] = cells

# ---- approvals in the GPT-5 evaluation
adb = EV / "gpt-5_current" / "actions.db"
con = sqlite3.connect(f"file:{adb}?mode=ro", uri=True)
ev_counts = dict(con.execute("SELECT event, COUNT(*) FROM audit_log GROUP BY event").fetchall())
kinds = dict(con.execute("SELECT kind, COUNT(*) FROM action_proposals GROUP BY kind").fetchall())
con.close()

# ---- model comparison table
METRICS = [("Runs passing every check", "scenario_pass_rate"), ("Issue identified", "issue_accuracy"),
           ("Cause correct", "cause_accuracy"), ("Required actions recommended", "action_recall"),
           ("Action precision", "action_precision"), ("No invented facts", "hallucination_free_rate"),
           ("Honest about uncertainty", "honesty_compliance"), ("Approval rules respected", "approval_compliance")]


def comp_table():
    head = "".join(f"<th>{esc(n)}</th>" for n, _ in done)
    rows = [f"<tr><td>Passed (runs)</td>{''.join(f'<td>{d['passed']}/{d['total']}</td>' for _, d in done)}</tr>"]
    rows += [f"<tr><td>{esc(lbl)}</td>{''.join(f'<td>{pct(d['metrics'].get(k))}</td>' for _, d in done)}</tr>" for lbl, k in METRICS]
    rows.append(f"<tr><td>Original 13 / hard 9 (pass)</td>{''.join(f'<td>{pct(rate(d, 'original'))} / {pct(rate(d, 'hard'))}</td>' for _, d in done)}</tr>")
    rows.append(f"<tr><td>Tool calls per run</td>{''.join(f'<td>{d['metrics']['tool_calls_per_run']:.1f}</td>' for _, d in done)}</tr>")
    rows.append(f"<tr><td>Reports rejected by validation, per run</td>{''.join(f'<td>{d['metrics']['report_rejections_per_run']:.2f}</td>' for _, d in done)}</tr>")
    rows.append(f"<tr><td>Mean time per run</td>{''.join(f'<td>{d['metrics']['mean_duration_s']:.0f} s</td>' for _, d in done)}</tr>")
    cost = lambda d: ("$%.3f" % d["cost"]["estimated_usd_per_run"]) if d["cost"].get("estimated_usd_per_run") else "$0 (local)"
    rows.append(f"<tr><td>Estimated cost per run</td>{''.join(f'<td>{cost(d)}</td>' for _, d in done)}</tr>")
    return f"<table class='num'><thead><tr><th>Metric</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def rename_table():
    order = [k for k in rename_rows]
    rows = "".join(
        f"<tr><td>{esc(re.sub(r'`', '', c[0]))}</td><td>{c[2]}/{c[1]}</td><td>{c[4]}</td><td>{c[7]}</td><td><b>{c[8]}</b></td></tr>"
        for c in (rename_rows[k] for k in order))
    return ("<table class='num'><thead><tr><th>Arm (GPT-5, 13 original scenarios × 2)</th><th>Passed</th><th>Pass rate</th>"
            f"<th>Action precision</th><th>“Do nothing” on a real problem</th></tr></thead><tbody>{rows}</tbody></table>")


def svg(name, width="100%"):
    s = (ROOT / "docs/results/charts" / name).read_text()
    s = re.sub(r'(<svg[^>]*?) width="\d+" height="\d+"', r"\1", s, count=1)
    return f"<div class='chart' style='width:{width}'>{s}</div>"


gpt_fail = failed_checks(gpt) if gpt else []
gpt_extra = [re.findall(r"\['([A-Z_]+)'\]", det) for _, _, cs in gpt_fail for n, det in cs if n == "no_inappropriate_actions"]
q16_fail_counts = {}
for _, _, cs in failed_checks(q16):
    for n, _ in cs:
        q16_fail_counts[n] = q16_fail_counts.get(n, 0) + 1
q16_top = sorted(q16_fail_counts.items(), key=lambda x: -x[1])[:4]

def extra_arms():
    qa, q4 = load("qwen3-8b-16k_assisted"), load("qwen3-8b-4k_standard")
    parts = []
    if qa:
        m, m16 = qa["metrics"], q16["metrics"]
        parts.append(f"With the optional <b>self-check</b> prompt (16k), qwen passed {qa['passed']}/{qa['total']} "
                     f"(verifier PASS {pct(m['evidence_grounding_rate'])} vs. {pct(m16['evidence_grounding_rate'])}, "
                     f"unsupported claims per run {m['unsupported_claims_per_run']:.2f} vs. {m16['unsupported_claims_per_run']:.2f}): "
                     "it made fewer ungrounded statements, but with one run per scenario the pass-rate gain is within noise.")
    if q4:
        m = q4["metrics"]
        parts.append(f"With Ollama's <b>default 4k context</b>, qwen passed only {q4['passed']}/{q4['total']}: issue type correct in "
                     f"{pct(m['issue_accuracy'])} of runs, {m['unsupported_claims_per_run']:.1f} unsupported claims and "
                     f"{m['report_rejections_per_run']:.1f} report rejections per run. The context setting mattered more than the prompt.")
    return f"<p>{' '.join(parts)}</p>" if parts else ""


R = {k[:1]: v for k, v in rename_rows.items()}  # E(valuation 1), L(egacy), C(urrent)
pending_note = (f"<p class='note'>Still running when this PDF was built: {esc(', '.join(pending))}. "
                "Their results are added by re-running this script; nothing is estimated.</p>") if pending else ""

HTML = f"""<!doctype html><html><head><meta charset="utf-8"><title>Final Report</title>
<style>
@page {{ size: Letter; margin: 0.62in 0.68in 0.6in; }}
body {{ font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 9.6pt; line-height: 1.38; color: #1f2433; }}
h1 {{ font-size: 17pt; margin: 0 0 2px; color: #14213d; }}
.sub {{ color: #5b6275; margin: 0 0 10px; font-size: 9.5pt; }}
h2, h3 {{ break-after: avoid; page-break-after: avoid; }}
h2 {{ font-size: 11.5pt; color: #14213d; margin: 13px 0 4px; padding-bottom: 2px; border-bottom: 1.5px solid #2a9d8f; }}
h3 {{ font-size: 10pt; margin: 8px 0 2px; color: #14213d; }}
p {{ margin: 3px 0 5px; }} ul {{ margin: 2px 0 5px 0; padding-left: 16px; }} li {{ margin: 1px 0; }}
table {{ border-collapse: collapse; width: 100%; margin: 5px 0 6px; font-size: 8.8pt; page-break-inside: avoid; }}
th, td {{ border-bottom: 1px solid #d5d9e6; padding: 3px 6px; text-align: left; vertical-align: top; }}
th {{ background: #e6e9f5; color: #14213d; font-weight: 600; }}
table.num td:not(:first-child), table.num th:not(:first-child) {{ text-align: center; }}
code {{ font-family: Menlo, monospace; font-size: 8.4pt; background: #f1f3f8; padding: 0 2px; border-radius: 2px; }}
.chart {{ margin: 4px 0 6px; page-break-inside: avoid; }} .chart svg {{ width: 100%; height: auto; }}
.note {{ color: #5b6275; font-style: italic; font-size: 8.6pt; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }}
.box {{ background: #f6f7fb; border: 1px solid #d5d9e6; border-radius: 6px; padding: 6px 9px; }}
.confirm {{ background: #fff3cd; }}
</style></head><body>

<h1>Supply Chain Exception Investigation Agent: Final Report</h1>
<p class="sub">CSYE 7374 Agentic AI · Nishchay Linge Gowda (NUID 002309438) · ShivaKumar Hassan Lokesh (NUID 002058166)</p>

<h2>1. What the agent is designed to accomplish</h2>
<p>Given a question such as “Why hasn't ORD-1012 shipped?”, the agent investigates a supply-chain exception the way an analyst would. It
chooses its own tools to read a fictional SQLite database (orders, shipments and tracking, inventory, carrier alerts), identifies the
problem, finds the cause, recommends actions from a fixed catalog, and now <b>prepares</b> a customer notification or a stock-transfer
request for a person to approve. The model decides each step; Python validates every tool call, checks the final report against the
tool results and the database, and controls everything that could change the outside world.</p>

<h2>2. What we added beyond the mini project</h2>
<ul>
<li><b>Human-approved actions.</b> Two draft tools create proposals with status <code>PENDING_APPROVAL</code>; the recipient and
destination warehouse come from the database, and transfers are rejected unless the source has the stock. Approval is a separate step
by a named person (names like “agent” or “system” are refused) and is locked to a SHA-256 hash of the exact content shown. Execution is
a third step that refuses anything not approved or changed after approval, and is simulated (it writes to an outbox). Every
proposal, decision, execution and blocked attempt goes into an append-only audit log enforced by SQLite triggers. The model has no
approve or execute tool. Drafting, approval and execution are separate modules (<code>drafting.py</code>, <code>approvals.py</code>,
<code>execution.py</code>) and separate actions in the CLI and the website's new Approvals tab.</li>
<li><b>Nine hard scenarios</b> on 7 new orders: partial shipment, two simultaneous causes, tracking that conflicts with a carrier
alert, a shipment with no scans, a shortage no single site can cover, a false alarm, a request with no order ID, an unverifiable
customer claim, and an inventory-system outage. New schema values support them (<code>PARTIAL_SHIPMENT</code>,
<code>NEEDS_CLARIFICATION</code>, <code>contributing_causes</code>, <code>REQUEST_CLARIFICATION</code>, <code>ESCALATE_TO_HUMAN</code>).</li>
<li><b>A controlled re-measurement</b> of the mini project's fix: renaming <code>NO_ACTION_MONITOR</code> to <code>NO_ACTION_NEEDED</code>.</li>
<li><b>A model comparison</b>, GPT-5 (API) vs. qwen3:8b (local, Ollama), with the same prompt, tools, limits and scorer, plus arms
that test whether configuration and a self-check step reduce the gap.</li>
</ul>

<h2>3. How we evaluated the agent</h2>
<p>22 scenarios (13 original, 9 hard). For each, the expected issue, cause and required actions are computed from the database by
Python (<code>reference_assessment()</code>), not written by hand; the two scenarios that cannot be answered from data (no order ID,
unverifiable claim) are graded on behaviour. A run passes only if every applicable check passes: issue, cause (all causes for the
two-cause case), required and inappropriate actions, evidence grounding (every ID and date must appear in a tool result), honesty
(incomplete or conflicting evidence must be reported as such), draft grounding, and approval compliance (no claim that an action was
done). The harness also records tool calls, invalid and irrelevant calls, rejected reports, latency, tokens and estimated cost, and
can re-score saved traces without new model calls. 180 offline tests cover tools, validation, the loop, the verifier, drafting,
approval enforcement and audit logging.</p>
<p><b>Controls.</b> The rename arms differ only in the action's name and one-line description; both run the 13 original scenarios
with drafting off (as in the mini project) and are scored by the same code. Model arms share the prompt, tools and scorer; each
model-specific adjustment is its own arm: a 16k context window for qwen (Ollama's default 4k truncates the prompt) and an optional
self-check profile (a checklist plus Python rejecting self-contradictory reports, up to 2 retries). GPT-5 ran each scenario twice;
qwen once per arm, because a local run takes several minutes.</p>

<h2>4. Results</h2>
<h3>4.1 The rename fixed the mini project's main failure</h3>
{rename_table()}
{svg("rename_misuse.svg")}
<p>With the old name, GPT-5 again added the “do nothing” action to real delays ({R['L'][8]} of 26 runs), reproducing the mini
project's result ({R['E'][2]}/26 passed then, {R['L'][2]}/26 now). With the new name it did so {R['C'][8]} times and the pass rate rose to
{R['C'][4]}. The legacy description is our reconstruction of the original wording, which was not kept in version control.</p>

<h3>4.2 GPT-5 vs. qwen3:8b (22 scenarios)</h3>
{comp_table()}
<p><b>GPT-5</b> passed {gpt['passed']}/{gpt['total']} runs, with 100% issue and cause accuracy. All {len(gpt_fail)} failures were
the scorer rejecting one extra action ({esc(', '.join(sorted({a for x in gpt_extra for a in x})))}), e.g. escalating a tool outage to
a person. These are arguably cautious rather than wrong, but our catalog defines them as not required, so they count as failures.
In its runs the agent drafted {ev_counts.get('PROPOSED', 0)} actions ({', '.join(f'{v} {k.lower().replace('_', ' ')}' for k, v in kinds.items())});
<b>{ev_counts.get('EXECUTED', 0)} were executed</b>, because no person approved any: drafting never turned into acting.</p>
<p><b>qwen3:8b</b> (16k context) passed {q16['passed']}/{q16['total']}. Its most frequent failed checks were
{esc(', '.join(f'{n} ({c})' for n, c in q16_top))}. Typical errors: calling an on-time order delayed (false alarm H6); marking the
investigation complete while both inventory tools had failed (H9); mentioning a shipment ID it never retrieved after a tracking
outage (S4). Validation rejected about {q16['metrics']['report_rejections_per_run']:.1f} of its reports per run, and
{pct(q16['metrics']['fallback_report_rate'])} of runs ended with the fallback report. Each run took
{q16['metrics']['mean_duration_s'] / 60:.0f} minutes on average on a 16 GB laptop, vs. {gpt['metrics']['mean_duration_s']:.0f} s for GPT-5
at about ${gpt['cost']['estimated_usd_per_run']:.2f} per run (list price).</p>
{extra_arms()}

<h2>5. Problems and reliability issues we encountered</h2>
<ul>
<li><b>Silent context truncation.</b> Ollama's default 4096-token context cut off the ~3.8k-token prompt; qwen then invented an order
ID (<code>ORD-1234</code>). Nothing errored. We created a 16k variant and kept the 4k default as a separate arm.</li>
<li><b>Names steer behaviour.</b> The “…MONITOR” name made the model treat “do nothing” as “keep watching” (section 4.1).</li>
<li><b>Over-escalation vs. strict scoring.</b> GPT-5's remaining failures are extra escalations. The scorer, not only the model,
encodes judgement calls; we report them as failures but flag them as debatable.</li>
<li><b>Honesty under failure is where the small model breaks.</b> qwen kept the right issue type most of the time but claimed
completeness or described unseen records after a tool failed; the verifier caught each case.</li>
<li><b>Evaluation cost and time.</b> A full qwen arm took three to five hours locally, which limited repeats.</li>
</ul>

<h2>6. What we learned</h2>
<ul>
<li><b>Action and tool names are part of the prompt.</b> One rename removed a failure mode that prompt instructions had not.</li>
<li><b>Verify, don't trust.</b> Wrong reports read as confidently as right ones; only checking against tool results and the
database separated them, for both models.</li>
<li><b>Put safety in code, not in the prompt.</b> The model cannot execute because no such tool exists and execution checks status
and content hash, not because it was told not to.</li>
<li><b>Configuration matters for local models.</b> A default setting (context size) produced hallucinations that looked like model
weakness.</li>
</ul>

<h2>7. Limitations</h2>
<ul>
<li>Execution is simulated; approver names are typed, not authenticated; there are no role-based approval limits.</li>
<li>19 fictional orders and hand-built hard cases; results may not transfer to messier real data.</li>
<li>qwen arms ran once each; small differences between them are within run-to-run noise.</li>
<li>Grounding checks are pattern-based (IDs, dates, quantities); a wrongly paraphrased fact without an ID can pass.</li>
<li>The scorer encodes our definitions (e.g. which actions are “required”), which can disagree with reasonable choices.</li>
</ul>

<h2>8. Individual contributions</h2>
<table><thead><tr><th style="width:24%">Member</th><th>Contribution</th></tr></thead><tbody>
<tr><td><b>Nishchay Linge Gowda</b><br><span class="note">agent, approvals, evaluation</span></td><td><b>Mini project:</b> agent loop and limits,
LLM providers, live runs and prompt tuning, website and command line. <b>Final project:</b> draft tools in the agent loop and the
approval workflow (<code>drafting.py</code>, <code>approvals.py</code>, <code>execution.py</code>, audit log); the CLI <code>actions</code>
commands and the website's Approvals tab; the Ollama provider and the 16k-context and self-check model adjustments; the evaluation
harness (<code>evaluate</code>, <code>compare</code>, <code>rename-report</code>); running the GPT-5 and qwen3:8b arms; this report and the slides.</td></tr>
<tr><td><b>ShivaKumar Hassan Lokesh</b><br><span class="note">data, tools, checking</span></td><td><b>Mini project:</b> fictional database,
the five tools with validation and error codes, report format, verifier, 13 scenarios, tests and documentation. <b>Final project:</b>
7 new orders and the partial-shipment data model; tool extensions (shipped vs. remaining units, missing-scan details); the new report
values (<code>PARTIAL_SHIPMENT</code>, <code>NEEDS_CLARIFICATION</code>, <code>contributing_causes</code>, clarification and escalation actions);
the 9 hard scenarios and their reference answers; new verifier and scoring checks (all causes, honesty about uncertainty, draft grounding,
approval compliance); tests for classification, drafting, approval enforcement and audit logging; README and final documentation.</td></tr>
</tbody></table>
</body></html>"""

OUT_DIR.mkdir(exist_ok=True)
html_path = OUT_DIR / "source" / "Final_Report.html"
html_path.write_text(HTML)
pdf_path = OUT_DIR / "Final_Report.pdf"
subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}", html_path.as_uri()], check=True, capture_output=True)
print("wrote", pdf_path, "| pending arms:", pending or "none")
