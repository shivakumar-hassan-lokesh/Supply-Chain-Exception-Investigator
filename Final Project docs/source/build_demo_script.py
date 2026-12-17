"""Builds the website demo script (Markdown + PDF with screenshots).
Run from the project root:  .venv/bin/python "Final Project docs/source/build_demo_script.py"
"""
import html
import re
import shutil
import subprocess
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
SHOTS = "demo_screens"
MD_OUT = DOCS / "Demo_Script_and_Speaker_Notes.md"
HTML_OUT = DOCS / "source" / "Demo_Script.html"
PDF_OUT = DOCS / "Demo_Script_and_Speaker_Notes.pdf"


OVERVIEW = [
    ("What the app is",
     "A website where an operations person asks, in plain English, why an order is late. An AI agent investigates "
     "the order data, explains the cause with evidence, recommends what to do, and drafts the customer email or stock "
     "transfer. Nothing is sent or moved until a named person approves it."),
    ("The role of the agent",
     "The agent is the investigator. In this live demo it runs on OpenAI's GPT-5.1 (our evaluation used GPT-5, which "
     "OpenAI has since retired). It decides which record to look at next (order, tracking, carrier alerts, stock, other "
     "warehouses), reads each result, and stops when it has enough evidence. It writes the report and may draft actions. "
     "It cannot change data, send messages or execute anything. Python checks every tool request, verifies the report "
     "against the database, and a person makes the final decision."),
    ("Features included",
     "• Ask about any order, or pick one of 22 ready-made scenarios (\"Run now\").<br>"
     "• Live Investigation: every model decision and tool result as it happens, plus a decision map.<br>"
     "• Final report: issue, cause (confirmed / suspected / unknown), recommended actions, evidence, limitations.<br>"
     "• Python verification of every report, including warnings when something doesn't fully match.<br>"
     "• Drafted actions: customer notification and stock-transfer request, pending human approval.<br>"
     "• Approvals tab: approve or reject with your name, separate Execute step, append-only audit log, simulated outbox.<br>"
     "• Orders tab: the raw data, to confirm the agent invented nothing.<br>"
     "• Evaluation tab: accuracy over 22 scenarios. Every run is saved and can be replayed at no cost."),
    ("How it helps the user",
     "Instead of opening four systems and piecing the story together, the user gets the cause, the evidence and the "
     "next steps in under half a minute, with the email and transfer already drafted. Every claim is checked, "
     "uncertainty is stated instead of guessed, and the person stays in control of anything that affects customers or stock."),
    ("Outcome",
     "On 22 test scenarios (2 runs each) GPT-5 identified the right issue and cause in 100% of runs and passed every "
     "check in 91% (40/44); it drafted 40 actions and none were executed without approval. In our GPT-5.1 test runs for "
     "this demo, each investigation took 9–24 seconds and every one passed Python's verification."),
]

# (time, title, suggested speaker, screenshots, [click steps], speaker notes)
SECTIONS = [
    ("0:00 – 0:50", "Introduction: the problem and the agent's role", "Nishchay", ["00_how_it_works.jpg"],
     ["Start on the <b>How it works</b> tab."],
     "Hi, we're Nishchay and ShivaKumar, and this is our Supply Chain Exception Investigation Agent. "
     "When an order is late, an operations person usually has to check the order system, the carrier tracking, "
     "carrier alerts and inventory, and then work out what went wrong and what to do. Our agent does that "
     "investigation for them. You ask a question in plain English; the agent decides what to look at, reads the "
     "real data, explains the cause with evidence, and recommends actions. It can also draft the customer email and "
     "the stock transfer, but a person must approve anything before it happens. Everything you'll see today is live, "
     "running on OpenAI's GPT-5.1."),
    ("0:50 – 1:50", "How it works: five stages, different paths", "ShivaKumar", [],
     ["Flip one or two cards.", "Point at <b>Investigations take different paths</b>."],
     "The agent works in a loop of five stages. The request comes in. The language model decides which tool to "
     "call next, and with what arguments. Python validates that request and runs a read-only query. The model reads "
     "the real result and decides whether it needs more evidence. Finally it submits a structured report, and Python "
     "verifies it against the database. There's no fixed script. Down here are paths recorded in real runs: an order "
     "that hasn't shipped leads to inventory and other warehouses, a shipped order leads to tracking, and a stalled "
     "shipment with no reason leads to carrier alerts. The model chooses the path from the evidence."),
    ("1:50 – 2:20", "Investigate tab: asking the agent", "ShivaKumar", ["01_investigate.jpg"],
     ["Open <b>Investigate</b>.", "Show the order picker, question box and scenario cards (filters: Delays, Inventory, Edge cases)."],
     "This is where a user starts. You can choose an order or type any question. These cards are our test "
     "scenarios: carrier delays, stock shortages, a partial shipment, an unknown order, and edge cases like a "
     "tracking system that's down. Let's run the carrier hub disruption case, order ORD-1010, live."),
    ("2:20 – 3:30", "Live run: watching the agent decide (ORD-1010)", "ShivaKumar", ["02_live_d1_map.jpg"],
     ["On the <b>Carrier hub disruption</b> card, click <b>Run now</b>, then <b>View live investigation</b>.",
      "The run takes about 15 seconds. Point at the decision map and each 'Model decision' card as it appears."],
     "This is GPT-5.1 working right now. First it pulls the order: shipped, and past its promised date of March 11th. "
     "Because it's shipped, it checks tracking: the shipment has been sitting in Toledo since March 7th, with no delay "
     "reason. Here's the interesting moment. Nothing in our code tells it what to do next, but the model decides to "
     "check carrier alerts for Great Lakes Freight in Toledo, and it finds alert ALR-701: a winter storm closed the "
     "Toledo hub from March 6th to 13th. Each card shows what the model said before each call, and the map at the top "
     "shows the path it chose: order, tracking, carrier alerts. Three tool calls, about fifteen seconds."),
    ("3:30 – 4:30", "The final report and Python's checks", "ShivaKumar", ["04_report_checks.jpg"],
     ["Click <b>Read the final report</b>.",
      "Point at the cause card, the recommended actions, the <b>Verified</b> ring with its warnings, and <b>Model vs. database</b>."],
     "Here's the report. Issue: delayed delivery. Cause: carrier service disruption at the Toledo hub. It recommends "
     "contacting the carrier with the tracking number, notifying the customer, and escalating to a coordinator, and "
     "each action cites the evidence behind it. On the right, Python has verified the report: every ID and date must "
     "appear in a tool result, and the issue and cause match what the database says, shown in this Model versus "
     "database table. Notice it isn't a rubber stamp. In our run it passed but raised two warnings: the model "
     "recommended notifying the customer without drafting the message, and the escalation wasn't expected for this "
     "case. Those warnings are exactly what a reviewer should see."),
    ("4:30 – 5:20", "When a system fails: honest, not guessed (ORD-1003)", "ShivaKumar", ["05_outage.jpg"],
     ["Back on <b>Investigate</b>, click <b>Run now</b> on the <b>Tracking system down</b> card (it switches on a simulated outage of <code>get_shipment_status</code>).",
      "About 10 seconds. Point at the red <b>Shipment tracking</b> step and the outage banner, then the report."],
     "Reliability also means behaving well when things break. This card simulates an outage of the shipment tracking "
     "system. You can see the tracking step fail in red. The agent doesn't guess. Its report says the order is past its "
     "promised date, but the cause is unknown because tracking data is missing, and it marks the investigation as "
     "incomplete. It recommends contacting the carrier and escalating to someone with access to the carrier portal. "
     "When we ran the same order without the outage, it found a winter storm and the carrier's new estimate of March "
     "18th. Here it mentions neither, because it never saw them."),
    ("5:20 – 6:10", "Drafting actions (ORD-1012)", "Nishchay", [],
     ["Click <b>Run now</b> on <b>Shortage past promise</b> (ORD-1012). About 25 seconds.",
      "Point at the two draft steps on the map: <b>Draft transfer request</b> and <b>Draft notification</b>."],
     "Now the main addition in our final project. ORD-1012 hasn't shipped and is past its promise date. The agent checks "
     "inventory: Chicago has only 20 of the 30 units of SKU-101, so it's 10 short. It searches the other warehouses, and "
     "in our run it found Boston has 35 available. So besides recommending, it used two new draft tools: a stock transfer "
     "request for 10 units from Boston to Chicago, and a customer notification. Python checked the transfer before saving "
     "it: the SKU is on the order, the quantity isn't more than ordered, and Boston really has the stock. But a draft is "
     "all it is. The agent has no tool that sends or executes anything."),
    ("6:10 – 7:50", "Approvals: a person decides, then executes", "Nishchay", ["06_pending_transfer.jpg", "08_executed_audit.jpg"],
     ["Open <b>Approvals</b> (the tab badge shows 2 pending). Scroll to the <b>Stock transfer request</b> for ORD-1012.",
      "Point out: full payload, source stock when drafted, the agent's rationale, content hash, and that there is <b>no Execute button</b>.",
      "Type your name and a note → <b>Approve</b> → confirm.",
      "Filter <b>Approved</b> → <b>Execute (simulated)</b> → filter <b>Executed</b> → open <b>Audit trail</b>.",
      "Optional: show the drafted customer email and <b>Reject</b> it (for example, if you'd reword it); a rejected draft can never run."],
     "Every draft lands here with status pending approval. I can see exactly what would happen: 10 units of SKU-101 from "
     "WH-BOS to WH-CHI, the 35 units Boston had when it was drafted, and the agent's reasoning. There's no execute button "
     "on a pending item, and the server also refuses an execute request for it and logs the attempt. I type my name and a "
     "note and approve. The approval is tied to a SHA-256 hash of this exact content, so if the draft changed afterwards, "
     "the approval wouldn't apply. Only now does the Execute button appear, as a separate step. Execution is simulated: it "
     "files the request in a local outbox and doesn't change inventory. The audit trail shows the whole history: proposed "
     "by agent GPT-5.1, approved by me with my note, executed by me. The log is append-only; the database refuses edits "
     "and deletes. And if I reject a draft, like this customer email, it can never be executed."),
    ("7:50 – 8:20", "Orders: checking the facts yourself", "ShivaKumar", ["10_orders.jpg"],
     ["Open <b>Orders</b> → search <b>ORD-1012</b> → <b>Details</b>."],
     "If you don't want to trust the agent, you can check. The Orders tab shows the raw records for all 19 orders in our "
     "fictional database. ORD-1012 is pending at Chicago, promised March 15th, and the stock numbers match what the agent "
     "reported. Nothing in the report came from anywhere else."),
    ("8:20 – 9:20", "Evaluation: how reliable it is", "Nishchay", ["09_evaluation.jpg"],
     ["Open <b>Evaluation</b>. The header names the model, <b>gpt-5</b>. Point at the six metrics, then the per-scenario grid; click a cell to show its replay."],
     "Finally, how do we know it works beyond one demo? We built 22 scenarios, including 9 hard ones like conflicting "
     "evidence, two causes at once, and missing tracking. For each, Python computes the correct answer from the database. "
     "This evaluation was measured with GPT-5, the model we developed against, before OpenAI retired it; today's live demo "
     "uses its successor, GPT-5.1. GPT-5 ran each scenario twice: it got the issue and the cause right in 100% of the 44 "
     "runs, recommended every required action, and passed every single check in 91%. The four failures were all one extra, "
     "cautious action, such as escalating to a person, which our scoring counts as not required. Every cell can be "
     "replayed, so every number here is backed by a real run."),
    ("9:20 – 10:00", "Outcome and close", "Nishchay", [],
     ["Return to <b>Investigate</b> or stay on Evaluation."],
     "So, to sum up. The agent turns a vague question like 'why is this order late?' into a verified answer with evidence "
     "and ready-to-approve actions, in under half a minute. It decides how to investigate, Python makes sure it can't "
     "invent facts, and a person stays in control of anything that touches customers or stock. In our evaluation it "
     "drafted 40 actions, and none were executed without approval. Next steps would be real email and warehouse "
     "integration with signed-in approvers. Thank you."),
]

SETUP = [
    "<b>The demo runs live on GPT-5.1.</b> OpenAI has retired <code>gpt-5</code> (calls now return \"model deprecated\"), "
    "so <code>.env</code> is set to <code>LLM_MODEL=gpt-5.1</code>, its direct successor. Each live investigation takes "
    "about 10–25 seconds and costs a few cents.",
    "Start the site. To begin each take with an empty Approvals tab, give each take its own actions database:",
    "<pre>cd ~/Desktop/supply-chain-agent\nACTIONS_DB_PATH=data/take1.db .venv/bin/python -m scagent web</pre>",
    "Open <b>http://localhost:8000</b>. Do one practice run first so the API is warmed up.",
    "<b>Live answers vary slightly from run to run</b> (wording, which warehouse it picks, an extra action). The notes "
    "give what happened in our GPT-5.1 test run on 2026-12-15; if your run differs, describe what is on screen.",
    "<b>Backup:</b> if the network or API fails, open <b>Live Investigation → Saved runs → Replay</b>. Every run is saved "
    "and replays with no model call.",
    "Time check: the notes are about 1,150 spoken words (about 9 minutes at a normal pace); the runs and clicks fill the rest.",
]


def strip_tags(s: str) -> str:
    s = s.replace("<br>", "\n")
    s = re.sub(r"<pre>(.*?)</pre>", lambda m: "\n```bash\n" + m.group(1) + "\n```\n", s, flags=re.S)
    s = re.sub(r"<b>(.*?)</b>", r"**\1**", s)
    s = re.sub(r"<code>(.*?)</code>", r"`\1`", s)
    return re.sub(r"<[^>]+>", "", s)


def build_md() -> str:
    out = ["# Website demo: script and speaker notes (about 10 minutes)", "",
           "Supply Chain Exception Investigation Agent · Nishchay Linge Gowda, ShivaKumar Hassan Lokesh", "",
           "## Before you record", ""]
    out += [f"- {strip_tags(s)}" if not s.startswith("<pre>") else strip_tags(s) for s in SETUP]
    out += ["", "## The app at a glance", ""]
    for h, t in OVERVIEW:
        out += [f"**{h}.** {strip_tags(t)}", ""]
    out += ["## Script", ""]
    for time, title, who, shots, steps, notes in SECTIONS:
        out += [f"### {time} · {title}", f"*Suggested speaker: {who}*", ""]
        for shot in shots:
            out += [f"![{title}]({SHOTS}/{shot})", ""]
        out += ["**On screen:**"] + [f"- {strip_tags(s)}" for s in steps] + ["", f"**Say:** {notes}", ""]
    return "\n".join(out)


CSS = """
@page { size: Letter; margin: 0.6in 0.65in; }
body { font-family: -apple-system, 'Helvetica Neue', Arial, sans-serif; font-size: 10.5pt; color: #1f2433; line-height: 1.42; }
h1 { font-size: 19pt; margin: 0 0 2px; color: #14213d; }
.sub { color: #5b6478; margin-bottom: 14px; }
h2 { font-size: 13pt; color: #14213d; border-bottom: 2px solid #2a9d8f; padding-bottom: 3px; margin: 18px 0 8px; break-after: avoid; }
.setup { background: #fff7ec; border-left: 4px solid #f4a261; padding: 8px 12px; margin: 8px 0; }
.setup p { margin: 4px 0; }
pre { background: #14213d; color: #e9eef7; padding: 8px 10px; border-radius: 5px; font-size: 9pt; white-space: pre-wrap; margin: 6px 0; }
code { font-family: Menlo, monospace; font-size: 9pt; background: #eef1f6; padding: 0 3px; border-radius: 3px; }
.ov { display: block; }
.ov div { margin-bottom: 8px; background: #f6f7fb; border-radius: 6px; padding: 8px 10px; }

.ov b.h { display: block; color: #2a9d8f; font-size: 9.5pt; text-transform: uppercase; letter-spacing: .04em; margin-bottom: 2px; }
.sec { break-inside: avoid; border: 1px solid #e3e6ee; border-radius: 8px; padding: 10px 12px; margin: 10px 0; }
.sec h3 { margin: 0 0 2px; font-size: 12pt; color: #14213d; }
.sec .t { color: #2a9d8f; font-weight: 700; margin-right: 6px; }
.who { color: #8a5a00; font-size: 9pt; font-weight: 600; margin-bottom: 6px; }
.sec img { width: 72%; display: block; margin-left: auto !important; margin-right: auto !important; border-radius: 5px; border: 1px solid #d6dae4; margin: 4px 0 6px; }
.steps { margin: 4px 0 6px 0; padding-left: 18px; color: #3a4256; }
.say { background: #eef7f6; border-left: 4px solid #2a9d8f; padding: 7px 10px; border-radius: 0 6px 6px 0; }
.say b { color: #1d6f66; }
"""


def build_html() -> str:
    parts = [f"<!doctype html><html><head><meta charset='utf-8'><title>Website demo script</title><style>{CSS}</style></head><body>",
             "<h1>Website demo: script and speaker notes</h1>",
             "<div class='sub'>Supply Chain Exception Investigation Agent · Nishchay Linge Gowda, ShivaKumar Hassan Lokesh · about 10 minutes</div>",
             "<h2>Before you record</h2><div class='setup'>"]
    parts += [s if s.startswith("<pre>") else f"<p>{s}</p>" for s in SETUP]
    parts += ["</div><h2>The app at a glance</h2><div class='ov'>"]
    for i, (h, t) in enumerate(OVERVIEW):
        wide = " class='wide'" if h in ("Features included", "The role of the agent") else ""
        parts.append(f"<div{wide}><b class='h'>{html.escape(h)}</b>{t}</div>")
    parts.append("</div><h2>Script</h2>")
    for time, title, who, shots, steps, notes in SECTIONS:
        parts.append(f"<div class='sec'><h3><span class='t'>{time}</span>{html.escape(title)}</h3>"
                     f"<div class='who'>Suggested speaker: {who}</div>")
        for shot in shots:
            parts.append(f"<img src='../{SHOTS}/{shot}' alt='{html.escape(title)}'>")
        parts.append("<ul class='steps'>" + "".join(f"<li>{s}</li>" for s in steps) + "</ul>")
        parts.append(f"<div class='say'><b>Say:</b> {html.escape(notes)}</div></div>")
    parts.append("</body></html>")
    return "".join(parts)


def main():
    MD_OUT.write_text(build_md())
    HTML_OUT.write_text(build_html())
    chrome = shutil.which("google-chrome") or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    subprocess.run([chrome, "--headless=new", "--no-pdf-header-footer", f"--print-to-pdf={PDF_OUT}",
                    HTML_OUT.as_uri()], check=True, capture_output=True)
    words = sum(len(n.split()) for *_, n in SECTIONS)
    print("wrote", MD_OUT.name, PDF_OUT.name, "| spoken words:", words)


if __name__ == "__main__":
    main()
