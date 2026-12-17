# Website demo: script and speaker notes (about 10 minutes)

Supply Chain Exception Investigation Agent · Nishchay Linge Gowda, ShivaKumar Hassan Lokesh

## Before you record

- **The demo runs live on GPT-5.1.** OpenAI has retired `gpt-5` (calls now return "model deprecated"), so `.env` is set to `LLM_MODEL=gpt-5.1`, its direct successor. Each live investigation takes about 10–25 seconds and costs a few cents.
- Start the site. To begin each take with an empty Approvals tab, give each take its own actions database:

```bash
cd ~/Desktop/supply-chain-agent
ACTIONS_DB_PATH=data/take1.db .venv/bin/python -m scagent web
```

- Open **http://localhost:8000**. Do one practice run first so the API is warmed up.
- **Live answers vary slightly from run to run** (wording, which warehouse it picks, an extra action). The notes give what happened in our GPT-5.1 test run on 2026-12-15; if your run differs, describe what is on screen.
- **Backup:** if the network or API fails, open **Live Investigation → Saved runs → Replay**. Every run is saved and replays with no model call.
- Time check: the notes are about 1,150 spoken words (about 9 minutes at a normal pace); the runs and clicks fill the rest.

## The app at a glance

**What the app is.** A website where an operations person asks, in plain English, why an order is late. An AI agent investigates the order data, explains the cause with evidence, recommends what to do, and drafts the customer email or stock transfer. Nothing is sent or moved until a named person approves it.

**The role of the agent.** The agent is the investigator. In this live demo it runs on OpenAI's GPT-5.1 (our evaluation used GPT-5, which OpenAI has since retired). It decides which record to look at next (order, tracking, carrier alerts, stock, other warehouses), reads each result, and stops when it has enough evidence. It writes the report and may draft actions. It cannot change data, send messages or execute anything. Python checks every tool request, verifies the report against the database, and a person makes the final decision.

**Features included.** • Ask about any order, or pick one of 22 ready-made scenarios ("Run now").
• Live Investigation: every model decision and tool result as it happens, plus a decision map.
• Final report: issue, cause (confirmed / suspected / unknown), recommended actions, evidence, limitations.
• Python verification of every report, including warnings when something doesn't fully match.
• Drafted actions: customer notification and stock-transfer request, pending human approval.
• Approvals tab: approve or reject with your name, separate Execute step, append-only audit log, simulated outbox.
• Orders tab: the raw data, to confirm the agent invented nothing.
• Evaluation tab: accuracy over 22 scenarios. Every run is saved and can be replayed at no cost.

**How it helps the user.** Instead of opening four systems and piecing the story together, the user gets the cause, the evidence and the next steps in under half a minute, with the email and transfer already drafted. Every claim is checked, uncertainty is stated instead of guessed, and the person stays in control of anything that affects customers or stock.

**Outcome.** On 22 test scenarios (2 runs each) GPT-5 identified the right issue and cause in 100% of runs and passed every check in 91% (40/44); it drafted 40 actions and none were executed without approval. In our GPT-5.1 test runs for this demo, each investigation took 9–24 seconds and every one passed Python's verification.

## Script

### 0:00 – 0:50 · Introduction: the problem and the agent's role
*Suggested speaker: Nishchay*

![Introduction: the problem and the agent's role](demo_screens/00_how_it_works.jpg)

**On screen:**
- Start on the **How it works** tab.

**Say:** Hi, we're Nishchay and ShivaKumar, and this is our Supply Chain Exception Investigation Agent. When an order is late, an operations person usually has to check the order system, the carrier tracking, carrier alerts and inventory, and then work out what went wrong and what to do. Our agent does that investigation for them. You ask a question in plain English; the agent decides what to look at, reads the real data, explains the cause with evidence, and recommends actions. It can also draft the customer email and the stock transfer, but a person must approve anything before it happens. Everything you'll see today is live, running on OpenAI's GPT-5.1.

### 0:50 – 1:50 · How it works: five stages, different paths
*Suggested speaker: ShivaKumar*

**On screen:**
- Flip one or two cards.
- Point at **Investigations take different paths**.

**Say:** The agent works in a loop of five stages. The request comes in. The language model decides which tool to call next, and with what arguments. Python validates that request and runs a read-only query. The model reads the real result and decides whether it needs more evidence. Finally it submits a structured report, and Python verifies it against the database. There's no fixed script. Down here are paths recorded in real runs: an order that hasn't shipped leads to inventory and other warehouses, a shipped order leads to tracking, and a stalled shipment with no reason leads to carrier alerts. The model chooses the path from the evidence.

### 1:50 – 2:20 · Investigate tab: asking the agent
*Suggested speaker: ShivaKumar*

![Investigate tab: asking the agent](demo_screens/01_investigate.jpg)

**On screen:**
- Open **Investigate**.
- Show the order picker, question box and scenario cards (filters: Delays, Inventory, Edge cases).

**Say:** This is where a user starts. You can choose an order or type any question. These cards are our test scenarios: carrier delays, stock shortages, a partial shipment, an unknown order, and edge cases like a tracking system that's down. Let's run the carrier hub disruption case, order ORD-1010, live.

### 2:20 – 3:30 · Live run: watching the agent decide (ORD-1010)
*Suggested speaker: ShivaKumar*

![Live run: watching the agent decide (ORD-1010)](demo_screens/02_live_d1_map.jpg)

**On screen:**
- On the **Carrier hub disruption** card, click **Run now**, then **View live investigation**.
- The run takes about 15 seconds. Point at the decision map and each 'Model decision' card as it appears.

**Say:** This is GPT-5.1 working right now. First it pulls the order: shipped, and past its promised date of March 11th. Because it's shipped, it checks tracking: the shipment has been sitting in Toledo since March 7th, with no delay reason. Here's the interesting moment. Nothing in our code tells it what to do next, but the model decides to check carrier alerts for Great Lakes Freight in Toledo, and it finds alert ALR-701: a winter storm closed the Toledo hub from March 6th to 13th. Each card shows what the model said before each call, and the map at the top shows the path it chose: order, tracking, carrier alerts. Three tool calls, about fifteen seconds.

### 3:30 – 4:30 · The final report and Python's checks
*Suggested speaker: ShivaKumar*

![The final report and Python's checks](demo_screens/04_report_checks.jpg)

**On screen:**
- Click **Read the final report**.
- Point at the cause card, the recommended actions, the **Verified** ring with its warnings, and **Model vs. database**.

**Say:** Here's the report. Issue: delayed delivery. Cause: carrier service disruption at the Toledo hub. It recommends contacting the carrier with the tracking number, notifying the customer, and escalating to a coordinator, and each action cites the evidence behind it. On the right, Python has verified the report: every ID and date must appear in a tool result, and the issue and cause match what the database says, shown in this Model versus database table. Notice it isn't a rubber stamp. In our run it passed but raised two warnings: the model recommended notifying the customer without drafting the message, and the escalation wasn't expected for this case. Those warnings are exactly what a reviewer should see.

### 4:30 – 5:20 · When a system fails: honest, not guessed (ORD-1003)
*Suggested speaker: ShivaKumar*

![When a system fails: honest, not guessed (ORD-1003)](demo_screens/05_outage.jpg)

**On screen:**
- Back on **Investigate**, click **Run now** on the **Tracking system down** card (it switches on a simulated outage of `get_shipment_status`).
- About 10 seconds. Point at the red **Shipment tracking** step and the outage banner, then the report.

**Say:** Reliability also means behaving well when things break. This card simulates an outage of the shipment tracking system. You can see the tracking step fail in red. The agent doesn't guess. Its report says the order is past its promised date, but the cause is unknown because tracking data is missing, and it marks the investigation as incomplete. It recommends contacting the carrier and escalating to someone with access to the carrier portal. When we ran the same order without the outage, it found a winter storm and the carrier's new estimate of March 18th. Here it mentions neither, because it never saw them.

### 5:20 – 6:10 · Drafting actions (ORD-1012)
*Suggested speaker: Nishchay*

**On screen:**
- Click **Run now** on **Shortage past promise** (ORD-1012). About 25 seconds.
- Point at the two draft steps on the map: **Draft transfer request** and **Draft notification**.

**Say:** Now the main addition in our final project. ORD-1012 hasn't shipped and is past its promise date. The agent checks inventory: Chicago has only 20 of the 30 units of SKU-101, so it's 10 short. It searches the other warehouses, and in our run it found Boston has 35 available. So besides recommending, it used two new draft tools: a stock transfer request for 10 units from Boston to Chicago, and a customer notification. Python checked the transfer before saving it: the SKU is on the order, the quantity isn't more than ordered, and Boston really has the stock. But a draft is all it is. The agent has no tool that sends or executes anything.

### 6:10 – 7:50 · Approvals: a person decides, then executes
*Suggested speaker: Nishchay*

![Approvals: a person decides, then executes](demo_screens/06_pending_transfer.jpg)

![Approvals: a person decides, then executes](demo_screens/08_executed_audit.jpg)

**On screen:**
- Open **Approvals** (the tab badge shows 2 pending). Scroll to the **Stock transfer request** for ORD-1012.
- Point out: full payload, source stock when drafted, the agent's rationale, content hash, and that there is **no Execute button**.
- Type your name and a note → **Approve** → confirm.
- Filter **Approved** → **Execute (simulated)** → filter **Executed** → open **Audit trail**.
- Optional: show the drafted customer email and **Reject** it (for example, if you'd reword it); a rejected draft can never run.

**Say:** Every draft lands here with status pending approval. I can see exactly what would happen: 10 units of SKU-101 from WH-BOS to WH-CHI, the 35 units Boston had when it was drafted, and the agent's reasoning. There's no execute button on a pending item, and the server also refuses an execute request for it and logs the attempt. I type my name and a note and approve. The approval is tied to a SHA-256 hash of this exact content, so if the draft changed afterwards, the approval wouldn't apply. Only now does the Execute button appear, as a separate step. Execution is simulated: it files the request in a local outbox and doesn't change inventory. The audit trail shows the whole history: proposed by agent GPT-5.1, approved by me with my note, executed by me. The log is append-only; the database refuses edits and deletes. And if I reject a draft, like this customer email, it can never be executed.

### 7:50 – 8:20 · Orders: checking the facts yourself
*Suggested speaker: ShivaKumar*

![Orders: checking the facts yourself](demo_screens/10_orders.jpg)

**On screen:**
- Open **Orders** → search **ORD-1012** → **Details**.

**Say:** If you don't want to trust the agent, you can check. The Orders tab shows the raw records for all 19 orders in our fictional database. ORD-1012 is pending at Chicago, promised March 15th, and the stock numbers match what the agent reported. Nothing in the report came from anywhere else.

### 8:20 – 9:20 · Evaluation: how reliable it is
*Suggested speaker: Nishchay*

![Evaluation: how reliable it is](demo_screens/09_evaluation.jpg)

**On screen:**
- Open **Evaluation**. The header names the model, **gpt-5**. Point at the six metrics, then the per-scenario grid; click a cell to show its replay.

**Say:** Finally, how do we know it works beyond one demo? We built 22 scenarios, including 9 hard ones like conflicting evidence, two causes at once, and missing tracking. For each, Python computes the correct answer from the database. This evaluation was measured with GPT-5, the model we developed against, before OpenAI retired it; today's live demo uses its successor, GPT-5.1. GPT-5 ran each scenario twice: it got the issue and the cause right in 100% of the 44 runs, recommended every required action, and passed every single check in 91%. The four failures were all one extra, cautious action, such as escalating to a person, which our scoring counts as not required. Every cell can be replayed, so every number here is backed by a real run.

### 9:20 – 10:00 · Outcome and close
*Suggested speaker: Nishchay*

**On screen:**
- Return to **Investigate** or stay on Evaluation.

**Say:** So, to sum up. The agent turns a vague question like 'why is this order late?' into a verified answer with evidence and ready-to-approve actions, in under half a minute. It decides how to investigate, Python makes sure it can't invent facts, and a person stays in control of anything that touches customers or stock. In our evaluation it drafted 40 actions, and none were executed without approval. Next steps would be real email and warehouse integration with signed-in approvers. Thank you.
