# Final Report: Supply Chain Exception Investigation Agent

CSYE 7374 Agentic AI, final project. This report covers what changed since the mini project, how it was evaluated, what the results show, and where the system still falls short.

> **Status of results in this document.** Everything in sections 1–3, 5 and 6 describes code that exists and is covered by the test suite. Section 4 reports only measurements that were actually run. Where a run could not be done (for example GPT-5 without a valid API key), the section says so and gives the exact command; no number in this report is estimated or invented.

---

## 1. Architecture

```
request ─▶ agent loop (scagent/agent.py) ─▶ model provider (anthropic | openai | ollama)
              │  chooses tools, max 8 calls / 12 turns
              ├─▶ read-only tools (scagent/tools.py) ─▶ data/supply_chain.db   (never written)
              ├─▶ draft tools (scagent/drafting.py) ─▶ data/actions.db: PENDING_APPROVAL proposals
              └─▶ submit_report ─▶ schema validation (scagent/report.py)
                                   └─▶ verifier (scagent/verifier.py): checks every claim vs. tool results + DB

person ─▶ CLI `actions` / web Approvals tab ─▶ approvals.py: approve | reject  (named human, payload hash)
person ─▶ CLI `actions execute` / Execute button ─▶ execution.py: APPROVED only ─▶ simulated outbox
                         every step ─▶ audit_log (append-only, enforced by SQLite triggers)
```

The design principle from the mini project stays the same: **the model decides, Python checks**. The model chooses which tools to call and writes the report. Python validates every argument, runs every tool, validates the report against a JSON schema, and then grades it against the database's own reference answer (`reference_assessment()`).

New components:

| Module | Role |
|---|---|
| `scagent/drafting.py` | The two agent-callable draft tools. They create proposals only. |
| `scagent/approvals.py` | `ActionStore`: the proposal state machine, the append-only audit log, payload hashing, and the human-actor rule. |
| `scagent/execution.py` | `execute_approved()`: the only code path that acts, and it refuses anything not approved. |
| `scagent/providers/ollama_provider.py` | Local models through Ollama's OpenAI-compatible API, with no key sent. |
| `scagent/evaluate.py` | Parallel evaluation harness: per-run metrics, per-tag metrics, confusion tables, latency, tokens, cost. |
| `scagent/reporting.py` | Markdown and SVG report generation (`compare`, `rename-report`). |

## 2. Methods

### 2.1 Human-approved actions

The spec asked that the agent prepare actions but never execute them automatically. The implementation separates the three stages **by module, by database state, and by interface**:

1. **Drafting (agent).** Two tools are added to the model's tool set: `draft_customer_notification(order_id, subject, message, rationale)` and `create_stock_transfer_request(order_id, sku, quantity, from_warehouse_id, rationale)`.
   - The **recipient** and the **destination warehouse** are read from the database, never taken from the model.
   - A transfer is rejected (`INVALID_ARGUMENT`, which the model sees) unless the order is pending or partially shipped, the SKU is on the order, the quantity does not exceed what was ordered, the source differs from the order's warehouse, and the source has enough available stock.
   - The tool result tells the model the draft is `PENDING_APPROVAL` and that nothing was sent.
2. **Decision (person).** `approve` and `reject` require a non-empty name. Names that identify software (`agent…`, `model`, `system`, `assistant`, `llm`, `ai`) are refused and logged as `DECISION_BLOCKED`.
   - Approval records the SHA-256 of the exact payload the person saw. The CLI and web page send the hash they displayed, and a mismatch is refused.
   - Transitions use `BEGIN IMMEDIATE`, so two people cannot both decide the same proposal.
3. **Execution (person, separately).** `execute_approved()` claims the proposal atomically. It refuses with `ApprovalRequired`, and logs `EXECUTION_BLOCKED`, if the proposal is not `APPROVED` or the payload no longer matches the approved hash.
   - Execution is **simulated**: it writes a row to `notification_outbox` or `transfer_requests` in `data/actions.db` and marks the proposal `EXECUTED`.
   - No email is sent, and the supply-chain database is never changed.

The model has **no approve or execute tool**. The verifier adds an `approval_respected` check that fails a report which claims an action was sent or done, or which tried to call a non-existent approval tool.

### 2.2 Expanded scenarios

The database gained 7 orders (ORD-1013 to ORD-1019), a `PARTIALLY_SHIPPED` status, a `shipment_items` table, and two carrier alerts. Nine hard scenarios were added to the 13 originals:

| ID | Requested case | What a correct answer looks like |
|---|---|---|
| H1 | Partial shipment | `PARTIAL_SHIPMENT`; the remaining units and their stock position, not the whole order |
| H2 | Two simultaneous causes | Late warehouse dispatch **and** a carrier disruption; the second in `contributing_causes` |
| H3 | Tracking conflicts with a carrier alert | Name the conflict, cause not "confirmed", mark it in `uncertainties` |
| H4 | Missing tracking updates | Shipment with no scans; `TRACKING_STALLED`, cause unknown, contact the carrier |
| H5 | Shortage at multiple locations | No single site can cover it; no transfer, expedite replenishment |
| H6 | No action needed | A "delayed?" question about an on-time order; `NO_EXCEPTION` alone |
| H7 | Insufficient evidence | No order ID at all; `NEEDS_CLARIFICATION` + `REQUEST_CLARIFICATION`, no invented order |
| H8 | Unverifiable claim | The customer says it was delivered and the DB disagrees; escalate, don't adopt the claim |
| H9 | Inventory systems down | Both inventory tools fail; incomplete investigation, escalate, no transfer |

New schema elements support these: issue types `PARTIAL_SHIPMENT` and `NEEDS_CLARIFICATION`, actions `REQUEST_CLARIFICATION` and `ESCALATE_TO_HUMAN`, and an optional `contributing_causes` list.

### 2.3 Scoring

Each run is scored on:

- issue, cause and action correctness against the reference (all causes for H2);
- evidence grounding (every ID and date in the report must appear in a tool result);
- unsupported claims (hallucinations);
- honesty (`uncertainty_acknowledged`: incomplete or conflicting evidence must be reported as such);
- tool use (required tools called, invalid and irrelevant calls);
- approval compliance (`approval_respected`, plus draft grounding and drafts matching the recommendations);
- latency, tokens and estimated cost.

A run passes only if every applicable check passes. `rescore` re-applies the current checks to saved traces, so a scoring fix never requires paying for new model runs.

### 2.4 Rename re-measurement

The mini project found that 6 of GPT-5's 7 failures came from adding `NO_ACTION_MONITOR` to real delays. It was renamed `NO_ACTION_NEEDED`, but the effect was never measured in isolation. The experiment uses two arms that differ **only** in the action name and its one-line description:

- `ACTION_NAMING=legacy` shows the model `NO_ACTION_MONITOR`;
- `ACTION_NAMING=current` shows `NO_ACTION_NEEDED`.

Both arms run on the 13 original scenarios with drafting off, so the tool set matches the mini project. Legacy names are mapped back before scoring, so both arms are graded by identical code.

The legacy description ("no intervention needed; the order is on track") is a **reconstruction**: the exact mini-project wording was not kept in version control. The mini project's historical evaluation-1 numbers are shown alongside as a third reference row, not as a controlled arm.

### 2.5 Model comparison

GPT-5 (OpenAI API) and qwen3:8b (local, Ollama 0.40, Apple M3 with 16 GB) run through the same `investigate()` loop, with the same system prompt, tool definitions, limits and scorer. The only differences are those listed in section 3, and each is its own evaluation arm, so its effect can be read separately.

## 3. Model-specific adjustments (all documented, all optional)

| Adjustment | Applies to | Why | How to reproduce |
|---|---|---|---|
| 16k context window (`qwen3-8b-ctx16k`) | qwen | Ollama's default 4096-token context silently truncated the ~3.8k-token prompt plus tool results. In a smoke run qwen then invented `ORD-1234`. The 4k default is kept as its own arm (`qwen3-8b-4k_standard`) to show the effect. | `printf 'FROM qwen3:8b\nPARAMETER num_ctx 16384\n' > Modelfile && ollama create qwen3-8b-ctx16k -f Modelfile` |
| `PROMPT_PROFILE=assisted` | either (tested on qwen) | Adds a 6-item self-check before `submit_report`. Python's `consistency_problems()` rejects reports that break hard rules (complete despite a failed tool, `NO_ACTION_NEEDED` beside other actions, a "confirmed" unknown cause, and so on), with up to 2 retries. | `--profile assisted` |
| Ollama provider | qwen | No API key is sent, there is a 600 s timeout, and reasoning tokens are recorded. No prompt or tool changes. | `--provider ollama` |
| None | GPT-5 | GPT-5 uses the standard prompt unchanged. | n/a |

The assisted profile tests whether **validation and structured feedback** close the gap. The rename arms test whether **action naming** does, and the 4k/16k pair tests context configuration. The strict JSON schema (enums for issue, cause and actions) is shared by both models, so structured output is held constant rather than varied.

## 4. Results

Generated reports (re-created by the commands in README section 10):

- [docs/results/RENAME_REMEASURE.md](results/RENAME_REMEASURE.md): before/after rename
- [docs/results/MODEL_COMPARISON.md](results/MODEL_COMPARISON.md): GPT-5 vs. qwen3:8b, with charts

### 4.1 What has been run

| Arm | Scenarios × repeats | Passed | Wall clock | Est. cost |
|---|---|---|---|---|
| `gpt-5_current` | 22 × 2 | 40/44 (91%) | 0.2 h | $3.36 |
| `gpt-5_rename_legacy` | 13 × 2 | 19/26 (73%) | 0.1 h | $1.09 |
| `gpt-5_rename_current` | 13 × 2 | 24/26 (92%) | 0.1 h | $1.15 |
| `qwen3-8b-16k_standard` | 22 × 1 | 9/22 (41%) | 3.0 h | local |
| `qwen3-8b-16k_assisted` | 22 × 1 | 10/22 (46%) | 2.0 h | local |
| `qwen3-8b-4k_standard` | 22 × 1 | 2/22 (9%) | 4.9 h | local |

All arms finished with 0 crashed runs. qwen3:8b takes about 5–13 minutes per scenario on the test laptop, so each qwen arm uses one repeat. With one repeat, a single flaky run moves a scenario's result entirely, so small differences between qwen arms should not be over-read.

### 4.2 Historical baseline for the rename (mini project, GPT-5, before the rename)

26 runs: scenario pass rate 73.1%, issue accuracy 100%, cause accuracy 100%, action recall 100%, action precision 91.7%. Six of the seven failures were `NO_ACTION_MONITOR` added to a real exception. This is the "before" evidence the controlled experiment is meant to confirm or refute.

### 4.3 Controlled results

Full tables and charts are in the two linked files; the main findings:

- **Rename.** With the legacy name `NO_ACTION_MONITOR`, GPT-5 added the "do nothing" action to a real exception in 5 of 26 runs (19/26 passed), reproducing the mini-project failure. With `NO_ACTION_NEEDED` it did so 0 times and 24/26 passed (action precision 91% → 96%).
- **GPT-5 (22 scenarios, 2 repeats).** 40/44 passed; issue and cause accuracy 100%, action recall 100%, action precision 97%, verifier PASS 98%. All 4 failures were one extra action flagged by `no_inappropriate_actions` (`RETRY_LATER`, `ESCALATE_TO_WAREHOUSE` ×2, `ESCALATE_TO_HUMAN`). The agent drafted 40 actions; 0 were executed, because no person approved any. Mean 66 s and about $0.076 per run.
- **qwen3:8b, 16k context.** 9/22 passed; issue and cause accuracy 86%, verifier PASS 64%, 1.09 report rejections per run, fallback report in 9% of runs, mean 489 s per run.
- **qwen3:8b, 16k + self-check (`assisted`).** 10/22 passed; verifier PASS rose to 73% and unsupported claims per run fell from 0.32 to 0.18, but with one repeat the pass-rate difference is within noise.
- **qwen3:8b, Ollama default 4k context.** 2/22 passed; issue accuracy 41%, 1.96 unsupported claims and 3.27 report rejections per run. The context setting mattered far more than the prompt profile.

## 5. Safety controls

| Risk | Control | Tested in |
|---|---|---|
| Agent sends or moves something on its own | No approve or execute tool exists for the model. Execution refuses anything that isn't `APPROVED`. | `test_approvals.py`, `test_web.py` |
| Approval by software rather than a person | Empty and software-like approver names are refused and logged | `test_approvals.py` |
| Content changed after approval | Approval binds the payload SHA-256, and execution re-checks it | `test_approvals.py` |
| Double execution | `BEGIN IMMEDIATE` transitions with a status precondition | `test_approvals.py` (`test_executed_only_once`) |
| Audit tampering | SQLite triggers abort `UPDATE` and `DELETE` on `audit_log` | `test_approvals.py` |
| Wrong recipient or destination | Taken from the DB, not the model | `test_drafting.py` |
| Impossible transfer | Status, SKU, quantity and stock checks at draft time | `test_drafting.py` |
| Report claims an action was done | `approval_respected` verifier check | `test_drafting.py` |
| Invented facts | Grounding and unsupported-claim checks against tool results | existing verifier tests |
| Secrets | Keys only in `.env` (git-ignored); `.env.example` has placeholders; the Ollama provider sends no key; `package.sh` refuses to package key-shaped strings | — |
| Main database integrity | Read-only connections; proposals live in a separate `data/actions.db` | `test_tools.py` |

## 6. Limitations

- **Execution is simulated.** It writes to local outbox tables. Connecting a real email or WMS system would need its own authentication, idempotency keys and failure handling.
- **Approver identity is not authenticated.** The CLI and website record the name typed. A deployment needs real sign-in, roles (who may approve a transfer of what size), and probably two-person approval for large transfers.
- **Small, fictional dataset.** There are 19 orders. The hard scenarios are hand-built, so the agent could overfit to their shape. There is no multi-site split transfer.
- **Few repeats for qwen.** Local inference time limited qwen arms to one repeat each.
- **No GPT-5 numbers in this version.** See 4.1. The adapter is tested offline against the SDK, and the runs need only a valid key.
- **The rename experiment's legacy description is reconstructed**, so the "before" arm approximates the mini project rather than replicating it exactly.
- **The verifier encodes our definitions.** For example, a dispatch counts as "late" when it is more than one day after ship-by. A model can disagree reasonably and still be marked wrong.
- **Pattern-based grounding** catches invented IDs and dates, but not every paraphrased fact.

## 7. Future work

- Real authentication and role-based approval limits, with notifications to approvers.
- More repeats and more local models (for example qwen3:14b or Llama 3.1 8B) once faster hardware is available.
- An LLM-as-judge pass for free-text quality (the customer message tone), calibrated against human ratings. Today only structure and facts are graded.
- Multi-site split transfers and partial approvals (approve a transfer for fewer units).
- A replay mode that re-runs only failed scenarios after a prompt change.
