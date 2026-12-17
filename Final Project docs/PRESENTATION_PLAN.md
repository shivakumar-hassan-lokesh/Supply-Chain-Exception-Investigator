# Recorded presentation plan (target: about 10 minutes)

The course asks team projects for 8–10 minutes, **with each member presenting their own part**, plus a demonstration. The split below follows who built what. Each slide's speaker notes in `Final_Presentation.pptx` start with the same presenter and timing. Change the split if your division of work differs.

| # | Slide | Presenter | Time |
|---|---|---|---|
| 1 | Title | Nishchay | 0:20 |
| 2 | The problem | ShivaKumar | 0:30 |
| 3 | Four additions since the mini project | Nishchay | 0:35 |
| 4 | What the agent does | ShivaKumar | 0:35 |
| 5 | How it works (loop + approval) | Nishchay | 0:40 |
| 6 | Tools | ShivaKumar | 0:35 |
| 7 | Drafting, approval, execution | Nishchay | 0:45 |
| 8 | Nine harder scenarios | ShivaKumar | 0:40 |
| 9 | **Demo 1**: investigation (live) | ShivaKumar | 0:50 |
| 10 | **Demo 2**: approval flow (live) | Nishchay | 1:05 |
| 11 | Testing and reliability | ShivaKumar | 0:35 |
| 12 | Rename experiment | Nishchay | 0:40 |
| 13 | GPT-5 vs. qwen3:8b | Nishchay | 0:45 |
| 14 | What we learned | ShivaKumar | 0:30 |
| 15 | Limitations and next steps | ShivaKumar | 0:20 |
| 16 | Who did what | Both | 0:20 |
| 17 | Thank you | Nishchay | 0:10 |
| | **Total** | | **about 9:55** |

## Live demo steps

Start the site first (`./start.sh`, or `python -m scagent web`), with `OPENAI_API_KEY` set in `.env` and `LLM_PROVIDER=openai`.

**Demo 1 (ShivaKumar, about 50 s):** Investigate tab → scenario card **D1 Carrier hub disruption** → Run. Switch to **Live Investigation**: point out that the shipment had no delay reason, so the model chose to call `get_carrier_alerts` on its own. Finish on the verifier's PASS.

**Demo 2 (Nishchay, about 65 s):**
1. Investigate `Order ORD-1012 still hasn't shipped.` (or ORD-1013 for the partial shipment). Show the "Drafted actions waiting for a person" card under the results.
2. Open the **Approvals** tab: full payload, rationale, content hash, status *Pending approval*.
3. Point out that a pending proposal has **no Execute button**: it only offers Approve and Reject. Optionally prove the server refuses it too: in a terminal, `python -m scagent actions execute <id> --by "Your Name"` on the pending proposal is refused and logged as `EXECUTION_BLOCKED`.
4. Type your name → **Approve** (confirm). Only now does **Execute (simulated)** appear, as a separate step. Click it, then show the **audit log** (PROPOSED → APPROVED → EXECUTED) and the **simulated outbox**. Reject the second draft to show that it can never run.

Each live run with GPT-5 takes about a minute. If time is tight, run both investigations before recording and use the **Recent runs** list on the Live Investigation tab to replay them.

## Recording checklist
- Open the deck in **PowerPoint**. Keynote does not display the native charts on slides 12 and 13.
- Every number on the slides and in `Final_Report.pdf` comes from the evaluation files. If the remaining qwen runs finish before you record, rebuild both so slide 13 and report section 4.2 include them:
  ```bash
  .venv/bin/python "Final Project docs/source/build_report.py"
  ```
  The deck is rebuilt with `node "Final Project docs/source/deck/make_final_deck.js" <out.pptx> <data.json>`, after running `extract.py` to produce `data.json`. This needs `npm install pptxgenjs`.
- Confirm the contribution lines (slide 16, report section 8) with both members.
