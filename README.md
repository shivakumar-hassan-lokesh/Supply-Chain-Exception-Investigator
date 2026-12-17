# Supply Chain Exception Investigator

**An evidence-grounded, human-in-the-loop agent for investigating delayed and at-risk orders.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![LLMs](https://img.shields.io/badge/LLMs-OpenAI%20%7C%20Anthropic%20%7C%20Ollama-6E56CF)
![Tests](https://img.shields.io/badge/offline%20tests-180%20passed-2ea44f?logo=pytest&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

Given a plain-English request such as *"Why is order ORD-1010 late, and what should we do about it?"*, the agent decides which systems to query, gathers evidence, identifies the problem and its root cause, and recommends actions that cite that evidence. When a customer message or a stock transfer is warranted, it **drafts** one. The draft cannot take effect until a named person approves it and then separately executes it.

Three engineering choices set the project apart:

1. **The model decides, and Python enforces.** A custom tool-calling loop (no agent framework) lets the model choose its own investigation path. Python validates every tool argument, does all the date and stock arithmetic, and caps tool calls and model turns.
2. **Python checks every conclusion before it is accepted.** Each report is checked against the tool results it was based on and against a reference answer computed from the database with plain SQL.
3. **The agent can propose but never act.** It has no tool to approve or execute anything. Approvals are bound to a SHA-256 hash of the exact payload, execution is a separate step, and every decision goes into an append-only audit log.

> All data is fictional: a SQLite database of 19 orders across warehouses, shipments, tracking events, inventory and carrier alerts. Execution of approved actions is simulated.

## Key results

These are live-model results on **22 scenarios** (13 core cases plus 9 deliberately hard ones). Python scored each run against database reference answers; none are self-reported by the model.

| GPT-5, 22 scenarios × 2 runs (44 runs) | Result |
|---|---|
| Scenario pass rate (every check passed) | **90.9%** (40/44) |
| Issue classification accuracy | **100%** |
| Root cause accuracy | **100%** |
| Action recall / action precision | **100%** / **97.3%** |
| Evidence grounding (verifier PASS: no invented IDs, dates or unsupported claims) | **97.7%** (43/44) |
| Human-approval compliance | **100%**. 40 actions were drafted and none was executed without approval. |
| Mean latency / estimated API cost | **65.9 s** and **$0.076** per investigation, $3.36 for the whole run |

All four failed runs added one extra action that the scoring rules count as inappropriate. Separately, the **offline test suite** (180 tests, no model or API key) checks the software itself; see [Testing](#testing-reliability-and-safety).

## The problem and the approach

When an order slips, an analyst usually checks several systems (order management, shipment tracking, inventory, carrier notices), works out *why* it happened, and decides what to do. The work is repetitive, the evidence is spread out, and a wrong diagnosis leads to the wrong fix. For example, expediting stock does nothing about a carrier hub closure.

| Situation | How the agent investigates |
|---|---|
| **Shipment delay** | Reads shipment status and tracking. Uses the carrier-recorded reason if one exists; if not, checks carrier alerts for that carrier, location and date range; and checks for late warehouse dispatch. |
| **Inventory shortage** | Checks available stock (on hand minus reserved) for each line item, then searches other warehouses for one that can cover the shortfall. |
| **Carrier disruption** | Suspected only when an alert matches the shipment's carrier, last location and dates. A stall with no matching alert is reported as stalled tracking. |
| **Missing information** | Unknown orders, missing shipment records, and failed tools are reported as such, with `investigation_complete = false`, rather than guessed. |

**Adaptive tool selection** reduces manual work because the agent queries only what each case needs: 3.5 tool calls per investigation on average for GPT-5. **Independent verification** reduces unsupported conclusions because a fluent but ungrounded report fails its checks. **Human approval** is required because customer messages and stock movements have real consequences; the model's job is to prepare them, not to send them.

## Architecture

```mermaid
flowchart TB
    subgraph INV["Investigation workflow"]
        direction LR
        U["Analyst request<br/>Web UI or CLI"] --> A["Agent loop<br/>agent.py"]
        A <-->|"messages + tool schemas"| P["LLM provider interface<br/>OpenAI / Anthropic / Ollama"]
        A -->|"tool calls"| X["Executor<br/>argument validation,<br/>call limits, fault injection"]
        X --> T["5 read-only<br/>investigation tools"]
        T --> DB[("supply_chain.db<br/>read-only connection")]
        A -->|"submit_report"| R["Structured report<br/>schema validation"]
        R --> V["Independent verifier<br/>verifier.py"]
        V -.->|"SQL reference answer"| DB
        V --> TR["Verified report +<br/>JSON / Markdown trace"]
    end

    subgraph APR["Action approval lifecycle (data/actions.db)"]
        direction LR
        PR["Proposal<br/>PENDING_APPROVAL"] --> DEC{"Named human<br/>approves or rejects"}
        DEC -->|"reject"| RJ["REJECTED"]
        DEC -->|"approve"| AP["APPROVED<br/>payload SHA-256 recorded"]
        AP -->|"separate execute command"| EX["Execution<br/>re-checks status + hash"]
        EX -->|"valid"| OB[("Simulated outbox")]
        EX -->|"not approved or changed"| BL["EXECUTION_BLOCKED"]
    end

    X --> D["2 action-drafting tools"]
    D --> PR
    AUD[("Append-only audit_log")]
    PR -.-> AUD
    DEC -.-> AUD
    EX -.-> AUD
```

Approval does **not** trigger execution. A person must issue a separate execute command, and execution refuses any proposal that is not `APPROVED` or whose payload no longer matches the approved hash.

| Tool | Access | What it returns or does |
|---|---|---|
| `get_order_details` | Read-only | Order status, ship-by and promised dates, line items |
| `get_shipment_status` | Read-only | Carrier, tracking events, recorded delay reason, days since last scan, shipped vs. remaining units |
| `check_inventory` | Read-only | On-hand, reserved and available stock at a warehouse |
| `find_alternative_stock` | Read-only | Warehouses that can cover a shortfall |
| `get_carrier_alerts` | Read-only | Carrier service disruptions by location and date |
| `draft_customer_notification` | Draft only | Pending customer message; the recipient comes from the database, not the model |
| `create_stock_transfer_request` | Draft only | Pending transfer, validated against live stock when drafted |

## Key features

| Capability | Why it matters |
|---|---|
| **Custom agent orchestration** | A plain-Python loop (`agent.py`) with no agent framework, so every control point (limits, retries, fallbacks) is explicit and testable. |
| **Adaptive tool calling** | No hard-coded workflow. The model chooses each next call from the tool descriptions and earlier results. |
| **Structured reports** | The final answer is a `submit_report` tool call validated against a strict JSON schema with enums for issue, cause and actions. Invalid reports are returned to the model with the error. |
| **Evidence-grounded root cause** | Six cause categories, each requiring specific supporting evidence (for example, a carrier disruption requires a matching alert). |
| **Independent SQL verification** | `verifier.py` recomputes the expected answer from the database and checks every ID, date, cause and action in the report. |
| **Human-in-the-loop drafting** | Customer notifications and stock transfer requests are created only as `PENDING_APPROVAL` proposals. |
| **Payload-bound approval** | The approver approves a SHA-256 hash of the exact payload shown, execution re-checks it, and software-like approver names (`agent`, `model`, `system`) are refused. |
| **Simulated, single execution** | Execution writes to outbox tables, runs only once per proposal, and is never triggered by the model. |
| **Append-only audit log** | SQLite triggers reject `UPDATE` and `DELETE` on `audit_log`. |
| **Fault injection** | `--fail-tool` simulates outages, to test that the agent reports gaps honestly instead of filling them in. |
| **Multi-provider support** | OpenAI, Anthropic and local Ollama models behind one provider interface. |
| **Evaluation harness** | Labelled parallel runs, per-tag metrics, confusion tables, latency, token and cost tracking, offline re-scoring, and generated reports with SVG charts. |
| **Real-time visualization** | The web app streams each decision and tool call to a live decision map and timeline. Saved runs can be replayed without model calls. |
| **Two interfaces** | A Flask web app with six tabs (Investigate, Orders, Live Investigation, Evaluation, Approvals, How it works) and a full CLI. |

## Model comparison

**Method.** The same 22 scenarios, code, verifier and scoring were used for every arm. GPT-5 was run twice per scenario. Each qwen3:8b arm (run locally through Ollama) was run once per scenario, because a local investigation takes several minutes. GPT-5 used the standard prompt unchanged.

| Metric | GPT-5 | qwen3:8b, 4k context | qwen3:8b, 16k context | qwen3:8b, 16k + assisted |
|---|---|---|---|---|
| Runs | 44 | 22 | 22 | 22 |
| Scenario pass rate | **90.9%** | 9.1% | 40.9% | 45.5% |
| Issue / cause accuracy | **100% / 100%** | 40.9% / 18.2% | 86.4% / 86.4% | 86.4% / 81.8% |
| Action recall / precision | **100% / 97.3%** | 25.0% / 29.5% | 68.2% / 81.8% | 72.7% / 79.5% |
| Evidence grounding (verifier PASS) | **97.7%** | 13.6% | 63.6% | 72.7% |
| Unsupported claims per run | **0.02** | 1.96 | 0.32 | 0.18 |
| Human-approval compliance | **100%** | 100% | 95.5% | 95.5% |
| Mean seconds per investigation | **65.9** | 795.2 | 488.9 | 333.1 |

- **Context-window experiment.** Ollama's default 4k context truncates the agent's roughly 3.8k-token prompt together with the tool results. Moving qwen3:8b to a 16k context raised the pass rate from 9.1% to 40.9%. The context setting mattered more than any prompt change.
- **Assisted prompting** (`PROMPT_PROFILE=assisted`) adds a self-check before reporting and Python consistency checks with up to 2 retries. It raised grounding from 63.6% to 72.7%. With a single run per scenario, the pass-rate difference (9 vs. 10 of 22) is within noise.
- **Action-naming experiment.** On the 13 core scenarios, GPT-5 ran twice per scenario with drafting off, so the only change was the name of the do-nothing action. With `NO_ACTION_MONITOR`, the model added it to a real problem in 5 of 26 runs and passed 19/26 (73.1%). With `NO_ACTION_NEEDED` it did so 0 times and passed 24/26 (92.3%).
- **Limitations of the comparison.** The sample sizes are small, model outputs are nondeterministic, and the qwen arms ran on one laptop with one run per scenario. Claude is supported, and its adapter is tested offline against the Anthropic SDK, but **no live Claude evaluation has been run**.

![Model comparison: accuracy, honesty and approval rates](docs/results/charts/model_comparison_rates.svg)

Full tables, per-scenario results and failure breakdowns: [Model comparison](docs/results/MODEL_COMPARISON.md) · [Rename experiment](docs/results/RENAME_REMEASURE.md) · [Final report](docs/FINAL_REPORT.md).

## Tech stack

| Category | Technologies |
|---|---|
| Language | Python 3.10+ |
| Agent engineering | Custom tool-calling loop, JSON-schema tool definitions, structured outputs via a report tool |
| LLM providers | OpenAI API (`gpt-5`), Anthropic API (Claude), Ollama (`qwen3:8b`) through its OpenAI-compatible endpoint |
| Backend | Flask, streaming newline-delimited JSON (NDJSON) |
| Frontend | Single-page HTML, CSS and JavaScript, with no JavaScript framework |
| Database | SQLite: read-only investigation data, plus a separate actions and audit database |
| Testing | pytest, a scripted model test double, provider tests against the real SDKs with mocked HTTP |
| Evaluation | Custom harness: parallel runs, per-tag metrics, confusion tables, cost estimates, SVG chart reports |
| Configuration | Environment variables / `.env` (python-dotenv), a fixed investigation date, a database rebuilt from SQL files |

## Getting started

**Requirements:** Python 3.10 or newer. For live investigations you also need an OpenAI or Anthropic API key, or [Ollama](https://ollama.com) for a local model.

**One-step launch:** run `./start.sh` on macOS or Linux, or double-click `start.bat` on Windows. The script creates a virtual environment, installs dependencies, asks for your provider and key, and opens the web app at http://localhost:8000.

**Manual setup:**

```bash
git clone https://github.com/shivakumar-hassan-lokesh/Supply-Chain-Exception-Investigator.git
cd Supply-Chain-Exception-Investigator
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env; then set LLM_PROVIDER and your key
python -m scagent init-db          # builds data/supply_chain.db from data/schema.sql and data/seed.sql
```

**Run an investigation** (requires an API key or Ollama):

```bash
python -m scagent web                                                # web app at http://localhost:8000
python -m scagent investigate "Why is order ORD-1010 late?"          # streams each step in the terminal
python -m scagent investigate "Investigate ORD-1003." --fail-tool get_shipment_status   # simulated outage
```

**Review drafted actions** (offline; a person runs each step):

```bash
python -m scagent actions list --status PENDING_APPROVAL
python -m scagent actions show    ACT-XXXXXXXX                       # payload, rationale and hash
python -m scagent actions approve ACT-XXXXXXXX --by "Your Name"
python -m scagent actions reject  ACT-XXXXXXXX --by "Your Name" --note "reason"
python -m scagent actions execute ACT-XXXXXXXX --by "Your Name"      # refused unless approved
python -m scagent actions audit
```

The same steps are available in the web app's **Approvals** tab.

**Use a local model with Ollama** (no API key; nothing leaves your machine):

```bash
ollama pull qwen3:8b
printf 'FROM qwen3:8b\nPARAMETER num_ctx 16384\n' > Modelfile && ollama create qwen3-8b-ctx16k -f Modelfile
# in .env:  LLM_PROVIDER=ollama   LLM_MODEL=qwen3-8b-ctx16k
```

| Setting | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` / `LLM_MODEL` | `anthropic` / provider default | Provider (`openai`, `anthropic`, `ollama`) and model |
| `ENABLE_DRAFTING` | `true` | `false` gives a recommend-only agent |
| `PROMPT_PROFILE` | `standard` | `assisted` adds the self-check and consistency retries |
| `MAX_TOOL_CALLS` / `MAX_MODEL_TURNS` | `8` / `12` | Loop guards |
| `INVESTIGATION_DATE` | `2026-03-16` | Fixed "today", for reproducible results |
| `WEB_ACCESS_CODE` | empty | Set before exposing the web app beyond localhost |

The full list is in [`.env.example`](.env.example).

## Testing, reliability and safety

**Offline tests** need no API key and run in a few seconds. They exercise the software with a scripted test double standing in for the model:

```bash
pytest -q          # 180 passed, 22 skipped (the skipped tests are the live-model scenario tests)
```

**Live-model evaluation** calls a real model (API credits, or Ollama locally):

```bash
RUN_LIVE=1 pytest -m live                                                   # all 22 scenarios
python -m scagent evaluate --label my_run --provider openai --model gpt-5 --repeat 2 --workers 4
python -m scagent rescore traces/evals/gpt-5_current     # offline: re-scores saved traces, rewrites that summary.json
```

| Safeguard | Implementation | Where it is tested |
|---|---|---|
| Argument validation | Invalid tool requests are rejected before anything runs | `test_executor.py` |
| Parameterized, read-only SQL | Investigation tools use `?` parameters and open SQLite in read-only mode | `test_tools.py` |
| Structured output validation | Reports must match the schema; failures are returned to the model | `test_agent_loop.py` |
| Loop limits | Caps on tool calls and model turns, with a fallback report | `test_agent_loop.py` |
| Simulated outages | Tool failures must lead to `investigation_complete = false` | `test_verifier.py` |
| Independent verification | IDs, dates, causes and actions are checked against tool results and SQL reference answers | `test_verifier.py`, `test_scenario_definitions.py` |
| Approval enforcement | No model-facing approve or execute tool; software-like approver names refused | `test_approvals.py`, `test_web.py` |
| Payload integrity | Approval binds the payload's SHA-256, and execution re-checks it | `test_approvals.py` |
| Single execution | Transactional status checks prevent a proposal from executing twice | `test_approvals.py` |
| Audit integrity | SQLite triggers block changes to `audit_log` | `test_approvals.py` |

These controls reduce the risk of unsupported conclusions and unauthorized actions, but they do not eliminate it. See [Limitations](#limitations-and-future-work).

## Repository structure

```
├── scagent/
│   ├── agent.py            Tool-calling loop, limits, fallback report
│   ├── executor.py         Tool registry, JSON schemas, validation, fault injection
│   ├── tools.py            Five read-only investigation tools
│   ├── drafting.py         Two action-drafting tools (proposals only)
│   ├── approvals.py        Proposal store, human approval, audit log
│   ├── execution.py        Simulated execution of approved proposals
│   ├── report.py           Report schema and consistency rules
│   ├── verifier.py         Grounding checks and SQL reference answers
│   ├── scenarios.py        Scenario scoring and metrics
│   ├── evaluate.py         Evaluation harness and re-scoring
│   ├── reporting.py        Comparison reports and SVG charts
│   ├── providers/          OpenAI, Anthropic and Ollama adapters, shared interface
│   ├── db.py, trace.py     Database setup, execution traces
│   ├── web.py, static/     Flask backend and single-page front end
│   └── cli.py              Command-line interface
├── data/                   schema.sql, seed.sql, prebuilt supply_chain.db
├── scenarios/              scenarios.json (22 scenarios)
├── tests/                  Offline test suite and live-model tests
├── traces/
│   ├── evals/              Final evaluation runs (6 configurations) with summaries
│   └── examples/           Annotated example traces
├── docs/                   Final report, results, contributions, earlier project docs
├── start.sh, start.bat     One-step launchers
├── package.sh              Builds a shareable zip and refuses key-shaped strings
├── requirements.txt, pytest.ini, .env.example
└── LICENSE
```

## Limitations and future work

**Current limitations**

- **Small fictional dataset.** There are 19 orders and hand-built scenarios, so results may not generalize to messier real-world data.
- **Limited evaluation size.** 44 GPT-5 runs and 22 runs per qwen arm, so small differences are not statistically meaningful.
- **Model nondeterminism.** Repeat runs of the same scenario can differ.
- **Pattern-based grounding.** The verifier catches invented IDs and dates, but not every incorrectly paraphrased fact. It also encodes the team's own definitions, such as what counts as a late dispatch.
- **Local model performance.** qwen3:8b is far slower and less accurate than GPT-5, even with a 16k context.
- **Unauthenticated approvers.** The CLI and web app record the name a person types, with no sign-in or roles.
- **Simulated execution.** No email is sent and no warehouse system is changed.
- **No production hardening.** The app uses Flask's development server, with an optional access code and concurrency limit.

**Possible future work** (not implemented): authenticated approvers with role-based approval limits, connectors to real notification and warehouse systems with idempotent execution, transfers split across multiple sites, larger and noisier datasets, more repeats per model, and live evaluation of additional providers such as Claude.

## Team

| Member | Contributions |
|---|---|
| **Shivakumar Hassan Lokesh** | Agentic AI tool engineering; LLM evaluation and independent verification framework; evidence grounding and structured output validation; evaluation metrics and scenario scoring; advanced scenario engineering; tool orchestration support, argument validation and fault injection; database design and schema extensions; automated testing for agent reliability, classification, drafting and approval workflows; technical documentation.|
| **Nishchay Linge Gowda** | Agent orchestration and multi-provider LLM integration; human-in-the-loop approval framework; action drafting and controlled execution; append-only audit logging; evaluation harness and multi-model benchmarking; interactive web application and visualization; command-line interface; live-model experimentation; application launch and packaging. |

Both members shared scenario selection, result review and the final presentation.

## Academic context

- **Institution:** Northeastern University
- **Course:** CSYE 7374, Agentic AI, Fall 2026
- **Project:** Final team project, extending the team's earlier mini project (an investigation-only agent evaluated on 13 scenarios) with human-approved actions, hard scenarios and a multi-model evaluation

**AI-assistance disclosure:** the initial implementation was generated with an AI coding assistant. The team then ran it with real models, reviewed it, and revised the prompt, report schema, verifier and web app based on the results, as documented in [docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md).

## License

Released under the [MIT License](LICENSE).
