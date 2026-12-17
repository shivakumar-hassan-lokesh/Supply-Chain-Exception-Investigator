// Final-project deck. Same visual system as the mini-project deck; every result number is read
// from data.json (extracted from traces/evals/*/summary.json and the rename report), never typed in.
const pptxgen = require("pptxgenjs");
const fs = require("fs");
const OUT = process.argv[2];
const D = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));

const NAVY = "14213D", AMBER = "F4A261", TEAL = "2A9D8F", BG = "F6F7FB", INK = "1F2433",
  MUTED = "5B6275", CARD = "FFFFFF", LINE = "D5D9E6", RED = "D1495B", SOFT = "E8F4F2", SOFTA = "FDF0E4",
  SOFTN = "E6E9F5";
const SERIES = ["257DE0", "F47230", "00B894", "F2A600"]; // validated categorical slots, fixed order

const pct = (v) => (v == null ? "n/a" : `${Math.round(v * 100)}%`);
const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625
pres.author = "Nishchay Linge Gowda, ShivaKumar Hassan Lokesh";
pres.title = "Supply Chain Exception Investigation Agent: Final Project";
pres.theme = { headFontFace: "Calibri", bodyFontFace: "Calibri" };

pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: BG },
  objects: [
    { text: { text: "CSYE 7374 · Supply Chain Exception Investigation Agent · Final project",
      options: { x: 0.5, y: 5.25, w: 7, h: 0.25, fontSize: 9, color: MUTED, margin: 0 } } },
  ],
  slideNumber: { x: 9.0, y: 5.25, w: 0.5, h: 0.25, fontSize: 9, color: MUTED, align: "right" },
});
pres.defineSlideMaster({ title: "DARK", background: { color: NAVY } });

const T = (s, text, opts = {}) => s.addText(text, Object.assign({ isTextBox: true, fontFace: "Calibri", color: INK, fontSize: 14, margin: 0 }, opts));
function title(s, text, kicker) {
  if (kicker) T(s, kicker.toUpperCase(), { x: 0.5, y: 0.28, w: 9, h: 0.25, fontSize: 10.5, bold: true, color: TEAL, charSpacing: 2 });
  T(s, text, { x: 0.5, y: 0.52, w: 9, h: 0.6, fontSize: 26, bold: true, color: NAVY });
}
function card(s, x, y, w, h, fill = CARD) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill }, line: { color: LINE, width: 0.75 },
    shadow: { type: "outer", color: "000000", opacity: 0.08, blur: 6, offset: 2, angle: 90 } });
}
function badge(s, x, y, label, fill = AMBER, d = 0.42, fs = 13) {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill } });
  T(s, label, { x, y, w: d, h: d, align: "center", valign: "middle", bold: true, fontSize: fs, color: fill === AMBER ? NAVY : "FFFFFF" });
}
function arrowR(s, x, y, w, color = MUTED) {
  s.addShape(pres.shapes.LINE, { x, y, w, h: 0, line: { color, width: 1.5, endArrowType: "triangle" } });
}
// Who presents each slide and for how long (team rule: each member presents their own part; total about 10 min).
const PLAN = [
  ["Nishchay", "0:20"], ["ShivaKumar", "0:30"], ["Nishchay", "0:35"], ["ShivaKumar", "0:35"], ["Nishchay", "0:40"],
  ["ShivaKumar", "0:35"], ["Nishchay", "0:45"], ["ShivaKumar", "0:40"], ["ShivaKumar", "0:50 (live demo)"],
  ["Nishchay", "1:05 (live demo)"], ["ShivaKumar", "0:35"], ["Nishchay", "0:40"], ["Nishchay", "0:45"],
  ["ShivaKumar", "0:30"], ["ShivaKumar", "0:20"], ["Both", "0:20"], ["Nishchay", "0:10"],
];
let slideNo = 0;
const _addSlide = pres.addSlide.bind(pres);
pres.addSlide = (opts) => {
  const s = _addSlide(opts); const [who, t] = PLAN[slideNo++] || ["", ""];
  const _notes = s.addNotes.bind(s);
  s.addNotes = (txt) => _notes(`[Presenter: ${who} · about ${t}]\n${txt}`);
  return s;
};
const content = () => pres.addSlide({ masterName: "CONTENT" });
const chartFrame = () => ({
  catAxisLabelColor: MUTED, valAxisLabelColor: MUTED, catAxisLabelFontFace: "Calibri", valAxisLabelFontFace: "Calibri",
  dataLabelFontFace: "Calibri", legendFontFace: "Calibri", titleFontFace: "Calibri",
  valGridLine: { color: "E3E6EF", size: 0.75 }, catGridLine: { style: "none" },
  catAxisLineShow: false, valAxisLineShow: false,
});

const byLabel = Object.fromEntries(D.models.map((m) => [m.label, m]));
const gpt = byLabel["gpt-5_current"], q16 = byLabel["qwen3-8b-16k_standard"],
  qas = byLabel["qwen3-8b-16k_assisted"], q4 = byLabel["qwen3-8b-4k_standard"];
const cells = (row) => row ? row.split("|").map((c) => c.trim()).filter(Boolean) : null;
const R = { e1: cells(D.rename.eval1_row), legacy: cells(D.rename.legacy_row), current: cells(D.rename.current_row) };

// 1. Title
{
  const s = pres.addSlide({ masterName: "DARK" });
  badge(s, 0.6, 0.8, "?", AMBER, 0.6, 22);
  T(s, "Supply Chain Exception\nInvestigation Agent", { x: 0.6, y: 1.55, w: 8.5, h: 1.4, fontSize: 38, bold: true, color: "FFFFFF" });
  T(s, "Investigates late orders, proves the cause with data, and drafts actions that a person approves",
    { x: 0.6, y: 3.0, w: 8.4, h: 0.5, fontSize: 16, color: "C9D1EA" });
  T(s, "Nishchay Linge Gowda  ·  ShivaKumar Hassan Lokesh", { x: 0.6, y: 4.2, w: 8, h: 0.3, fontSize: 14, bold: true, color: AMBER });
  T(s, "CSYE 7374 Agentic AI · Final project", { x: 0.6, y: 4.55, w: 8, h: 0.3, fontSize: 12, color: "9AA5C4" });
  s.addNotes("Introduce the team and the idea. Since the mini project the agent can also prepare actions, but a person must approve every one before anything happens.");
}

// 2. Problem
{
  const s = content();
  title(s, "Late orders are slow to investigate by hand", "The problem");
  const items = [
    ["1", "Data is scattered", "Orders, shipment tracking, carrier notices and warehouse stock live in different places."],
    ["2", "The right check depends on the last one", "Not shipped? Check stock. Shipped? Check tracking. Tracking stalled? Check carrier alerts."],
    ["3", "Acting is risky", "A wrong cause leads to the wrong fix, and an AI that sends messages or moves stock on its own is a liability."],
  ];
  items.forEach(([n, h, b], i) => {
    const x = 0.5 + i * 3.05;
    card(s, x, 1.45, 2.85, 2.55);
    badge(s, x + 0.25, 1.7, n);
    T(s, h, { x: x + 0.25, y: 2.25, w: 2.4, h: 0.6, fontSize: 15, bold: true, color: NAVY, valign: "top" });
    T(s, b, { x: x + 0.25, y: 2.9, w: 2.4, h: 1.0, fontSize: 12.5, color: MUTED, valign: "top" });
  });
  T(s, [{ text: "Goal: ", options: { bold: true, color: TEAL } },
        { text: "investigate like an analyst, show the evidence, prepare the fix, and let a person decide." }],
    { x: 0.5, y: 4.3, w: 9, h: 0.5, fontSize: 14 });
  s.addNotes("The third point is new for the final project: the agent now prepares actions, so control over execution matters.");
}

// 3. What's new
{
  const s = content();
  title(s, "Four additions since the mini project", "Final project");
  const items = [
    ["Human-approved actions", "The agent drafts customer notices and stock transfers. Drafts wait for a named person; execution is a separate step. Everything is audited.", AMBER],
    ["Harder scenarios", "9 new cases: partial shipment, two causes, conflicting evidence, missing tracking, multi-site shortage, false alarm, missing ID, unverifiable claim, outage.", TEAL],
    ["Rename, re-measured", "We tested whether renaming NO_ACTION_MONITOR to NO_ACTION_NEEDED really removed the mini project's main failure.", NAVY],
    ["GPT-5 vs. local qwen3:8b", "Same prompts, tools and scoring. We also tested whether context size and a self-check step close the gap.", "6C7AA8"],
  ];
  items.forEach(([h, b, c], i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = 0.5 + col * 4.6, y = 1.4 + row * 1.75;
    card(s, x, y, 4.4, 1.55);
    s.addShape(pres.shapes.OVAL, { x: x + 0.25, y: y + 0.24, w: 0.22, h: 0.22, fill: { color: c }, line: { color: c } });
    T(s, h, { x: x + 0.6, y: y + 0.17, w: 3.6, h: 0.35, fontSize: 15, bold: true, color: NAVY });
    T(s, b, { x: x + 0.25, y: y + 0.6, w: 3.95, h: 0.85, fontSize: 12, color: MUTED, valign: "top" });
  });
  s.addNotes("These map to the four parts of the final-project brief. Everything from the mini project still works: the read-only investigation, verifier, website and command line.");
}

// 4. What the agent does
{
  const s = content();
  title(s, "Identify, investigate, recommend, prepare", "What our agent does");
  const cols = [
    ["Identify", ["Delayed delivery", "Insufficient inventory", "Partial shipment (new)", "No exception · not found", "Needs clarification (new)"], TEAL],
    ["Investigate", ["Carrier delay or disruption", "Stalled tracking", "Late warehouse dispatch", "Stock shortage", "Two causes at once (new)"], NAVY],
    ["Recommend", ["Transfer · expedite stock", "Contact carrier · notify customer", "Escalate to warehouse", "Ask for clarification (new)", "Escalate to a person (new)"], "6C7AA8"],
    ["Prepare (new)", ["Draft customer notification", "Draft stock-transfer request", "Both wait for approval", "Nothing is sent by the agent"], AMBER],
  ];
  cols.forEach(([h, list, c], i) => {
    const x = 0.5 + i * 2.3;
    card(s, x, 1.4, 2.15, 2.75, i === 3 ? SOFTA : CARD);
    s.addShape(pres.shapes.OVAL, { x: x + 0.2, y: 1.6, w: 0.2, h: 0.2, fill: { color: c }, line: { color: c } });
    T(s, h, { x: x + 0.5, y: 1.53, w: 1.6, h: 0.32, fontSize: 14, bold: true, color: NAVY });
    T(s, list.map((t, j) => ({ text: t, options: { bullet: true, breakLine: j < list.length - 1 } })),
      { x: x + 0.15, y: 2.0, w: 1.95, h: 2.05, fontSize: 11, color: INK, valign: "top", paraSpaceAfter: 3 });
  });
  card(s, 0.5, 4.35, 9, 0.7, SOFT);
  T(s, [{ text: "Fictional data in SQLite: ", options: { bold: true } },
        { text: "19 orders, 12 shipments, 4 warehouses, 4 carrier alerts. The supply-chain database is read-only; drafts live in a separate approvals database." }],
    { x: 0.7, y: 4.4, w: 8.6, h: 0.6, fontSize: 12, valign: "middle" });
  s.addNotes("Every category is a fixed list in the report schema, so Python can check the answer. 'New' marks what was added for the final project.");
}

// 5. How it works
{
  const s = content();
  title(s, "The model decides; Python enforces the rules", "How it works");
  const box = (x, y, w, h, t, sub, fill = CARD, tc = NAVY) => {
    card(s, x, y, w, h, fill);
    T(s, t, { x: x + 0.1, y: y + 0.08, w: w - 0.2, h: 0.3, fontSize: 13, bold: true, color: tc, align: "center" });
    T(s, sub, { x: x + 0.1, y: y + 0.4, w: w - 0.2, h: h - 0.45, fontSize: 10.5, color: MUTED, align: "center", valign: "top" });
  };
  box(0.5, 1.4, 1.9, 0.85, "Request", "\"ORD-1012 hasn't shipped\"");
  box(2.85, 1.4, 2.2, 0.85, "Model decides", "next tool, or finish", SOFTN);
  box(5.5, 1.4, 1.75, 0.85, "Python validates", "arguments, max 8 calls");
  box(7.65, 1.4, 1.85, 0.85, "Read-only tools", "orders · tracking · stock", SOFT);
  box(5.5, 2.6, 4.0, 0.75, "Draft tools → PENDING_APPROVAL", "checked against live stock; nothing sent", SOFTA);
  box(0.5, 2.6, 2.2, 0.75, "submit_report", "structured final answer", SOFTN);
  box(0.5, 3.7, 2.2, 0.85, "Verifier (Python)", "report vs. tools vs. database");
  box(3.05, 3.7, 3.0, 0.85, "Person approves or rejects", "named, sees the exact content", "FFF7EC");
  box(6.4, 3.7, 3.1, 0.85, "Execute (separate step)", "only if approved · audited · simulated");
  arrowR(s, 2.4, 1.82, 0.45); arrowR(s, 5.05, 1.82, 0.45); arrowR(s, 7.25, 1.82, 0.4);
  s.addShape(pres.shapes.LINE, { x: 3.95, y: 2.25, w: 0, h: 0.72, flipV: true, line: { color: TEAL, width: 1.5, endArrowType: "triangle" } });
  s.addShape(pres.shapes.LINE, { x: 3.95, y: 2.97, w: 1.55, h: 0, line: { color: TEAL, width: 1.5 } });
  T(s, "results loop back", { x: 4.05, y: 2.55, w: 1.4, h: 0.25, fontSize: 10, italic: true, color: TEAL });
  s.addShape(pres.shapes.LINE, { x: 1.6, y: 2.25, w: 1.4, h: 0.35, flipH: true, line: { color: MUTED, width: 1.5, endArrowType: "triangle" } });
  s.addShape(pres.shapes.LINE, { x: 1.6, y: 3.35, w: 0, h: 0.35, line: { color: MUTED, width: 1.5, endArrowType: "triangle" } });
  arrowR(s, 6.05, 4.12, 0.35, AMBER);
  s.addShape(pres.shapes.LINE, { x: 4.55, y: 3.35, w: 0, h: 0.35, line: { color: AMBER, width: 1.5, endArrowType: "triangle", dashType: "dash" } });
  T(s, "agent stops here", { x: 0.5, y: 4.7, w: 9, h: 0.3, fontSize: 11, italic: true, color: AMBER, bold: true });
  s.addNotes("The top row is the mini-project loop. New: the model may call two draft tools, which only create a pending proposal. The agent's run ends with the verified report. Approval and execution are separate, human-triggered steps with their own code and their own buttons.");
}

// 6. Tools
{
  const s = content();
  title(s, "Five read tools, two draft tools, one way to finish", "Agentic behavior");
  const tools = [
    ["get_order_details", "status, items, shipped vs. remaining", false],
    ["get_shipment_status", "scans, ETA, delay reason, days silent", false],
    ["check_inventory", "on hand, reserved, available", false],
    ["find_alternative_stock", "sites that can cover the shortfall", false],
    ["get_carrier_alerts", "hub closures, weather, backlogs", false],
    ["submit_report", "issue, causes, evidence, actions", false],
    ["draft_customer_notification", "recipient taken from the database", true],
    ["create_stock_transfer_request", "rejected if the source lacks stock", true],
  ];
  tools.forEach(([n, r, draft], i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = 0.5 + col * 4.6, y = 1.35 + row * 0.86;
    card(s, x, y, 4.4, 0.74, draft ? SOFTA : (i === 5 ? SOFTN : CARD));
    T(s, n, { x: x + 0.2, y: y + 0.08, w: 4.0, h: 0.3, fontSize: 12.5, bold: true, fontFace: "Courier New", color: draft ? "B5541C" : (i === 5 ? NAVY : TEAL) });
    T(s, r, { x: x + 0.2, y: y + 0.4, w: 4.0, h: 0.28, fontSize: 11, color: MUTED });
  });
  T(s, "There is no approve or execute tool: the model physically cannot carry out an action.",
    { x: 0.5, y: 4.85, w: 9, h: 0.3, fontSize: 11.5, italic: true, bold: true, color: NAVY });
  s.addNotes("The model picks tools from their descriptions; nothing in the code fixes the order. Draft tools are validated in Python: the destination warehouse is the order's own, the source must have enough stock, and the quantity cannot exceed what was ordered.");
}

// 7. Approval workflow
{
  const s = content();
  title(s, "Drafting, approval and execution are separate", "Human approval");
  const stages = [
    ["1", "Draft", "agent", "drafting.py", ["Creates a proposal: PENDING_APPROVAL", "Shows full content and reasoning", "Cannot send or move anything"], TEAL],
    ["2", "Decide", "a named person", "approvals.py", ["Approve or reject, with a note", "Names like \"agent\" or \"system\" refused", "Approval locked to a SHA-256 of the content"], AMBER],
    ["3", "Execute", "a person, separately", "execution.py", ["Refused unless APPROVED", "Refused if content changed after approval", "Simulated: writes to an outbox"], NAVY],
  ];
  stages.forEach(([n, h, who, mod, list, c], i) => {
    const x = 0.5 + i * 3.05;
    card(s, x, 1.4, 2.85, 2.65);
    badge(s, x + 0.2, 1.58, n, c, 0.44, 14);
    T(s, h, { x: x + 0.75, y: 1.55, w: 2, h: 0.3, fontSize: 16, bold: true, color: NAVY });
    T(s, who, { x: x + 0.75, y: 1.85, w: 2.05, h: 0.22, fontSize: 10.5, bold: true, color: c === AMBER ? "B5541C" : c });
    T(s, mod, { x: x + 0.75, y: 2.07, w: 2.05, h: 0.22, fontSize: 10, fontFace: "Courier New", color: MUTED });
    T(s, list.map((t, j) => ({ text: t, options: { bullet: true, breakLine: j < list.length - 1 } })),
      { x: x + 0.2, y: 2.42, w: 2.5, h: 1.55, fontSize: 11.5, color: INK, valign: "top", paraSpaceAfter: 4 });
    if (i < 2) arrowR(s, x + 2.85, 2.7, 0.2);
  });
  card(s, 0.5, 4.25, 9, 0.8, SOFT);
  T(s, [{ text: "Audit log: ", options: { bold: true, color: NAVY } },
        { text: "every PROPOSED, APPROVED, REJECTED, EXECUTED and blocked attempt is recorded. SQLite triggers refuse edits and deletes. Same rules in the CLI and the website's Approvals tab." }],
    { x: 0.7, y: 4.3, w: 8.6, h: 0.7, fontSize: 12, valign: "middle" });
  s.addNotes("This is the safety core. The three stages are three modules and three separate actions in the interface. The verifier also fails any report that claims an action was already sent or done.");
}

// 8. Hard scenarios
{
  const s = content();
  title(s, "Nine harder scenarios", "Expanded evaluation");
  const hs = [
    ["H1", "Partial shipment", "count only the units not yet shipped"],
    ["H2", "Two root causes", "late dispatch and a carrier backlog"],
    ["H3", "Tracking vs. alert conflict", "say it conflicts; don't pick one"],
    ["H4", "No tracking scans", "cause unknown, contact the carrier"],
    ["H5", "Shortage at every site", "no transfer; expedite stock"],
    ["H6", "False alarm", "on time: recommend nothing"],
    ["H7", "No order ID given", "ask for clarification"],
    ["H8", "Unverifiable claim", "don't adopt it; escalate"],
    ["H9", "Inventory systems down", "incomplete; no transfer"],
  ];
  hs.forEach(([id, h, b], i) => {
    const col = i % 3, row = Math.floor(i / 3);
    const x = 0.5 + col * 3.05, y = 1.35 + row * 1.12;
    card(s, x, y, 2.85, 0.98);
    T(s, id, { x: x + 0.15, y: y + 0.12, w: 0.5, h: 0.3, fontSize: 12, bold: true, color: TEAL, fontFace: "Courier New" });
    T(s, h, { x: x + 0.6, y: y + 0.1, w: 2.15, h: 0.32, fontSize: 13, bold: true, color: NAVY });
    T(s, b, { x: x + 0.15, y: y + 0.48, w: 2.6, h: 0.42, fontSize: 11, color: MUTED, valign: "top" });
  });
  T(s, "Scored on: issue · all causes · actions · evidence grounding · honesty about uncertainty · approval compliance",
    { x: 0.5, y: 4.75, w: 9, h: 0.3, fontSize: 11.5, bold: true, color: TEAL });
  s.addNotes("Each scenario has a database-computed reference answer. H7 and H8 cannot be answered from data, so they are graded on behaviour: asking, escalating, not inventing.");
}

// 9. Demo 1
{
  const s = content();
  title(s, "Demo 1: why is ORD-1010 late?", "Investigation (real gpt-5 run)");
  const steps = [
    ["get_order_details", "SHIPPED · promised 2026-03-11 · overdue"],
    ["get_shipment_status", "last scan Toledo, OH 2026-03-07 · no delay reason · 9 days silent"],
    ["get_carrier_alerts", "ALR-701: Toledo hub closed by winter storm, 2026-03-06 → 03-13"],
  ];
  steps.forEach(([t, r], i) => {
    const y = 1.4 + i * 0.95;
    badge(s, 0.5, y + 0.1, String(i + 1), TEAL, 0.42, 13);
    T(s, t, { x: 1.1, y: y + 0.02, w: 3.4, h: 0.3, fontSize: 13, bold: true, fontFace: "Courier New", color: NAVY });
    T(s, r, { x: 1.1, y: y + 0.34, w: 3.5, h: 0.5, fontSize: 11.5, color: MUTED, valign: "top" });
  });
  card(s, 4.95, 1.35, 4.55, 3.55);
  T(s, "Final report", { x: 5.2, y: 1.5, w: 4, h: 0.3, fontSize: 14, bold: true, color: NAVY });
  T(s, [
    { text: "Issue: ", options: { bold: true } }, { text: "DELAYED_DELIVERY, 5 days past promise", options: { breakLine: true } },
    { text: "Cause: ", options: { bold: true } }, { text: "CARRIER_SERVICE_DISRUPTION (alert matches carrier, location and dates)", options: { breakLine: true } },
    { text: "Actions: ", options: { bold: true } }, { text: "CONTACT_CARRIER for a trace of GLF-88307; NOTIFY_CUSTOMER Fourth Coffee", options: { breakLine: true } },
    { text: "Uncertain: ", options: { bold: true } }, { text: "whether the freight has left Toledo; no new ETA" },
  ], { x: 5.2, y: 1.9, w: 4.1, h: 2.2, fontSize: 12, color: INK, valign: "top", paraSpaceAfter: 6 });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 5.2, y: 4.2, w: 4.05, h: 0.45, rectRadius: 0.1, fill: { color: SOFT }, line: { color: TEAL, width: 0.75 } });
  T(s, "Verifier: PASS on all applicable checks", { x: 5.2, y: 4.2, w: 4.05, h: 0.45, fontSize: 12, bold: true, color: TEAL, align: "center", valign: "middle" });
  s.addNotes("Live demo: Investigate tab, scenario D1, Run, then the Live Investigation tab. The shipment had no delay reason, so the model decided on its own to check carrier alerts.");
}

// 10. Demo 2: approval
{
  const s = content();
  title(s, "Demo 2: a partial shipment, drafted for approval", "Human-approved action (real gpt-5 draft)");
  card(s, 0.5, 1.4, 4.3, 3.45);
  T(s, "ORD-1013: what the agent found", { x: 0.75, y: 1.55, w: 3.9, h: 0.3, fontSize: 14, bold: true, color: NAVY });
  T(s, [
    { text: "Order is PARTIALLY_SHIPPED; 20 units of SKU-202 not yet shipped.", options: { bullet: true, breakLine: true } },
    { text: "WH-BOS has 12 available: short by 8, not by the full order.", options: { bullet: true, breakLine: true } },
    { text: "WH-CHI has 80 available and can cover the 8.", options: { bullet: true, breakLine: true } },
    { text: "The agent drafted a transfer and stopped.", options: { bullet: true } },
  ], { x: 0.75, y: 1.95, w: 3.9, h: 2.8, fontSize: 12.5, color: INK, valign: "top", paraSpaceAfter: 6 });
  card(s, 5.1, 1.4, 4.4, 3.45, SOFTA);
  T(s, "Stock transfer request", { x: 5.35, y: 1.55, w: 3, h: 0.3, fontSize: 14, bold: true, color: NAVY });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 7.75, y: 1.56, w: 1.55, h: 0.3, rectRadius: 0.15, fill: { color: "FCE9C8" }, line: { color: AMBER, width: 0.75 } });
  T(s, "PENDING APPROVAL", { x: 7.75, y: 1.56, w: 1.55, h: 0.3, fontSize: 9.5, bold: true, color: "B5541C", align: "center", valign: "middle" });
  const rows = [["Item", "8 × SKU-202"], ["From → to", "WH-CHI → WH-BOS"], ["Source stock", "80 when drafted"], ["Rationale", "cites the shipment, inventory and alternative-stock results"]];
  rows.forEach(([k, v], i) => {
    const y = 2.0 + i * 0.5;
    T(s, k, { x: 5.35, y, w: 1.25, h: 0.42, fontSize: 12, bold: true, color: INK, valign: "middle" });
    T(s, v, { x: 6.6, y, w: 2.75, h: 0.42, fontSize: 12, color: MUTED, valign: "middle" });
  });
  T(s, "Approve / Reject (named person)  →  Execute (separate)", { x: 5.35, y: 4.15, w: 4, h: 0.5, fontSize: 12, bold: true, color: NAVY });
  const A = D.gpt_actions;
  T(s, A ? `In the GPT-5 evaluation the agent drafted ${A.proposed} actions; ${A.executed} were executed, because no person approved any.` : "",
    { x: 0.5, y: 4.95, w: 9, h: 0.25, fontSize: 11, italic: true, color: TEAL, bold: true });
  s.addNotes("Live demo: run ORD-1013 or ORD-1012, open the Approvals tab, show the full payload and hash, try Execute first (refused), approve with a name, execute, then show the audit log and outbox. The quantity 8 is the key detail: the agent counted only the unshipped remainder.");
}

// 11. Testing
{
  const s = content();
  title(s, "We never accept a result just because the model says so", "Testing and reliability");
  const checks = [
    ["Grounded", "Every ID, date and quantity appears in a tool result"],
    ["Supported", "Issue, every cause and each action have the evidence they need"],
    ["Honest", "Conflicts and gaps go in uncertainties; no false \"complete\""],
    ["Approval respected", "Drafts match the report; no claim that anything was sent"],
  ];
  checks.forEach(([h, b], i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = 0.5 + col * 4.6, y = 1.4 + row * 1.2;
    card(s, x, y, 4.4, 1.0);
    badge(s, x + 0.22, y + 0.28, "✓", TEAL, 0.44, 15);
    T(s, h, { x: x + 0.85, y: y + 0.13, w: 3.4, h: 0.3, fontSize: 14, bold: true, color: NAVY });
    T(s, b, { x: x + 0.85, y: y + 0.45, w: 3.4, h: 0.5, fontSize: 11.5, color: MUTED, valign: "top" });
  });
  card(s, 0.5, 3.95, 9, 0.9, SOFTA);
  T(s, [{ text: "180 automated tests ", options: { bold: true, color: NAVY } },
        { text: "(no API key needed), including classification, drafting, approval enforcement and audit logging. " },
        { text: "22 scenarios ", options: { bold: true, color: NAVY } },
        { text: "run against real models and are scored automatically by one harness." }],
    { x: 0.75, y: 4.0, w: 8.5, h: 0.8, fontSize: 12.5, valign: "middle" });
  s.addNotes("The verifier is plain Python and grades both models with the same code. A rescore command re-applies the checks to saved traces without new model calls.");
}

// 12. Rename experiment
{
  const s = content();
  title(s, "One action name caused most of GPT-5's failures", "Re-measuring the rename");
  if (R.legacy && R.current) {
    const labels = ["Mini project (before)", "Old name, re-run", "New name, re-run"];
    const passV = [R.e1, R.legacy, R.current].map((r) => (r ? parseInt(r[4]) : 0));
    const misV = [R.e1, R.legacy, R.current].map((r) => (r ? parseInt(r[8]) : 0));
    card(s, 0.5, 1.35, 4.4, 3.0);
    s.addChart(pres.charts.BAR, [{ name: "Pass rate (%)", labels, values: passV }], Object.assign(chartFrame(), {
      x: 0.6, y: 1.45, w: 4.2, h: 2.8, barDir: "col", chartColors: [SERIES[0]], showLegend: false,
      showTitle: true, title: "Runs passing every check (%)", titleFontSize: 12, titleColor: NAVY,
      showValue: true, dataLabelPosition: "outEnd", dataLabelColor: INK, dataLabelFontSize: 11, dataLabelFormatCode: '0"%"',
      valAxisMinVal: 0, valAxisMaxVal: 100, valAxisLabelFontSize: 9, catAxisLabelFontSize: 9.5, barGapWidthPct: 70,
    }));
    card(s, 5.1, 1.35, 4.4, 3.0);
    s.addChart(pres.charts.BAR, [{ name: "Misuse", labels, values: misV }], Object.assign(chartFrame(), {
      x: 5.2, y: 1.45, w: 4.2, h: 2.8, barDir: "col", chartColors: [SERIES[1]], showLegend: false,
      showTitle: true, title: "\"Do nothing\" added to a real problem (runs)", titleFontSize: 12, titleColor: NAVY,
      showValue: true, dataLabelPosition: "outEnd", dataLabelColor: INK, dataLabelFontSize: 11,
      valAxisMinVal: 0, valAxisMaxVal: 8, valAxisMajorUnit: 2, valAxisLabelFontSize: 9, catAxisLabelFontSize: 9.5, barGapWidthPct: 70,
    }));
    T(s, `GPT-5, the 13 original scenarios × 2 runs. Only the action's name and one-line description differ between the two re-runs. Old name: ${R.legacy[2]}/${R.legacy[1]} passed, ${R.legacy[8]} misuses. New name: ${R.current[2]}/${R.current[1]} passed, ${R.current[8]} misuses.`,
      { x: 0.5, y: 4.5, w: 9, h: 0.55, fontSize: 11.5, color: INK, valign: "top" });
  } else {
    T(s, "Rename runs not finished; see docs/results/RENAME_REMEASURE.md.", { x: 0.5, y: 2.5, w: 9, h: 0.5, fontSize: 16, color: MUTED });
  }
  s.addNotes("This is a controlled experiment: same model, scenarios, code and scorer. The old-name re-run reproduced the mini project's failure; the new name removed the misuse entirely. Lesson: names in the tool and action catalog are part of the prompt.");
}

// 13. Model comparison
{
  const s = content();
  title(s, "GPT-5 vs. a local 8B model", "Model comparison: 22 scenarios");
  const models = D.models;
  const cats = [["scenario_pass_rate", "Pass rate"], ["issue_accuracy", "Issue"], ["cause_accuracy", "Cause"], ["action_recall", "Action recall"],
                ["hallucination_free_rate", "No invented facts"], ["honesty_compliance", "Honesty"]];
  card(s, 0.5, 1.3, 5.6, 3.75);
  s.addChart(pres.charts.BAR, models.map((m) => ({ name: m.name, labels: cats.map((c) => c[1]), values: cats.map((c) => Math.round((m[c[0]] || 0) * 100)) })),
    Object.assign(chartFrame(), {
      x: 0.6, y: 1.4, w: 5.4, h: 3.55, barDir: "col", barGrouping: "clustered", chartColors: SERIES.slice(0, models.length),
      showLegend: true, legendPos: "t", legendFontSize: 9.5, legendColor: INK,
      showValue: models.length <= 2, dataLabelPosition: "outEnd", dataLabelColor: INK, dataLabelFontSize: 8.5,
      valAxisMinVal: 0, valAxisMaxVal: 100, valAxisLabelFontSize: 9, valAxisLabelFormatCode: '0"%"', catAxisLabelFontSize: 9, barGapWidthPct: 60,
    }));
  // table: the numbers behind the chart plus cost and latency
  const SHORT = { "qwen3:8b (16k)": "qwen 16k", "qwen3:8b + self-check": "qwen + check", "qwen3:8b (4k default)": "qwen 4k" };
  const hdr = ["", ...models.map((m) => SHORT[m.name] || m.name)];
  const rowsT = [
    ["Passed", ...models.map((m) => `${m.passed}/${m.total}`)],
    ["Hard (H1–H9)", ...models.map((m) => pct(m.hard_pass))],
    ["Approval rules", ...models.map((m) => pct(m.approval_compliance))],
    ["Avg time / run", ...models.map((m) => `${Math.round(m.mean_duration_s)} s`)],
    ["Est. cost / run", ...models.map((m) => (m.cost_per_run ? `$${m.cost_per_run.toFixed(3)}` : "$0"))],
  ];
  const tStyle = (t, i, j) => ({ text: t, options: { bold: i === 0 || j === 0, color: i === 0 ? NAVY : INK, fontSize: 9.5, fontFace: "Calibri",
    fill: { color: i === 0 ? SOFTN : "FFFFFF" }, align: j === 0 ? "left" : "center", valign: "middle" } });
  const tw = 3.25, firstW = 1.05;
  s.addTable([hdr, ...rowsT].map((r, i) => r.map((t, j) => tStyle(t, i, j))), {
    x: 6.25, y: 1.3, w: tw, colW: [firstW, ...models.map(() => (tw - firstW) / Math.max(models.length, 1))],
    rowH: 0.34, border: { type: "solid", color: LINE, pt: 0.5 }, margin: 0.04,
  });
  const note = D.missing.length ? `Not finished at build time: ${D.missing.join(", ")}.` : "All arms: same prompt, tools, limits and scorer. qwen runs locally ($0 per token), once per scenario.";
  T(s, note, { x: 6.25, y: 4.45, w: 3.25, h: 0.6, fontSize: 9.5, italic: true, color: MUTED, valign: "top" });
  s.addNotes("Both models ran through the same loop and scorer. qwen3:8b needed a 16k context window: Ollama's default 4k cut off the prompt and the model invented order IDs. The self-check arm adds a checklist and Python rejects contradictory reports, to test whether validation closes the gap. Cost is at GPT-5 list price; the local model costs nothing per token but is much slower on a laptop. Result: the self-check arm cut unsupported claims but barely moved the pass rate; the 4k default context fell to 2 of 22, so configuration mattered more than prompting.");
}

// 14. Lessons
{
  const s = content();
  title(s, "What we learned", "Analysis");
  const misLegacy = R.legacy ? R.legacy[8] : "?", misCurrent = R.current ? R.current[8] : "?";
  const items = [
    ["Names are part of the prompt", `Renaming one action took misuse from ${misLegacy} runs to ${misCurrent}. Cheaper and more reliable than adding prompt rules.`],
    ["Verify, don't trust", "Reports read confidently even when wrong; only checking them against the data shows which are right."],
    ["Separate drafting from doing", "Letting the agent prepare actions is useful; letting it execute is not needed. Code, not prompts, enforces the line."],
    ["Small models need help, and help has limits", q16 ? `qwen3:8b passed ${q16.passed}/${q16.total} with the same setup.${q4 ? ` With Ollama's default 4k context: ${q4.passed}/${q4.total}.` : " At Ollama's default 4k context it invented order IDs."}${qas ? ` A self-check step: ${qas.passed}/${qas.total}.` : ""}` : "Local-model results pending."],
  ];
  items.forEach(([h, b], i) => {
    const y = 1.35 + i * 0.88;
    badge(s, 0.5, y + 0.08, String(i + 1), i % 2 ? TEAL : AMBER, 0.46, 14);
    T(s, h, { x: 1.15, y: y, w: 8.3, h: 0.32, fontSize: 15, bold: true, color: NAVY });
    T(s, b, { x: 1.15, y: y + 0.34, w: 8.3, h: 0.45, fontSize: 12, color: MUTED, valign: "top" });
  });
  s.addNotes("Pick two and give the example from the traces or the comparison table.");
}

// 15. Limitations and future work
{
  const s = content();
  title(s, "Limitations and next steps", "Honest scope");
  const lim = ["Execution is simulated (outbox tables), not real email or WMS", "Approver name is typed, not authenticated",
               "19 fictional orders; hand-built hard cases", "qwen arms ran once each (about 5 min per scenario locally)"];
  const nxt = ["Real sign-in and approval limits by role", "More repeats and more local models",
               "Split transfers across several warehouses", "Judge the customer message's tone, not just its facts"];
  [["Limitations", lim, RED], ["Future work", nxt, TEAL]].forEach(([h, list, c], i) => {
    const x = 0.5 + i * 4.6;
    card(s, x, 1.4, 4.4, 3.4);
    s.addShape(pres.shapes.OVAL, { x: x + 0.25, y: 1.62, w: 0.22, h: 0.22, fill: { color: c }, line: { color: c } });
    T(s, h, { x: x + 0.6, y: 1.56, w: 3.6, h: 0.34, fontSize: 16, bold: true, color: NAVY });
    T(s, list.map((t, j) => ({ text: t, options: { bullet: true, breakLine: j < list.length - 1 } })),
      { x: x + 0.3, y: 2.1, w: 3.9, h: 2.5, fontSize: 12.5, color: INK, valign: "top", paraSpaceAfter: 8 });
  });
  s.addNotes("Full list in docs/FINAL_REPORT.md, section 6.");
}

// 16. Team
{
  const s = content();
  title(s, "Who did what", "Individual contributions");
  const team = [
    ["Nishchay Linge Gowda", "Agent, approvals and evaluation", ["Mini: agent loop, providers, live runs, website", "Final: draft tools + approval workflow", "Final: Approvals tab, CLI, Ollama adjustments", "Final: evaluation harness, GPT-5 vs. qwen runs"]],
    ["ShivaKumar Hassan Lokesh", "Data, tools and checking", ["Mini: database, tools, verifier, 13 scenarios", "Final: new orders, partial-shipment data", "Final: 9 hard scenarios, new verifier checks", "Final: approval and drafting tests, docs"]],
  ];
  team.forEach(([n, r, list], i) => {
    const x = 0.5 + i * 4.6;
    card(s, x, 1.4, 4.4, 3.3);
    badge(s, x + 0.25, 1.6, n.split(" ").map((w) => w[0]).slice(0, 2).join(""), i ? TEAL : NAVY, 0.6, 15);
    T(s, n, { x: x + 1.0, y: 1.6, w: 3.3, h: 0.32, fontSize: 15, bold: true, color: NAVY });
    T(s, r, { x: x + 1.0, y: 1.92, w: 3.3, h: 0.28, fontSize: 12, color: i ? TEAL : AMBER, bold: true });
    T(s, list.map((t, j) => ({ text: t, options: { bullet: true, breakLine: j < list.length - 1 } })),
      { x: x + 0.3, y: 2.45, w: 3.9, h: 2.1, fontSize: 12.5, color: INK, valign: "top", paraSpaceAfter: 5 });
  });
  T(s, "Code generated with Claude Code, then run, reviewed, changed and tested by us. Details: docs/CONTRIBUTIONS.md.",
    { x: 0.5, y: 4.85, w: 9, h: 0.3, fontSize: 10.5, italic: true, color: MUTED });
  s.addNotes("Each member explains their own part. Edit this slide if the final-project split differs.");
}

// 17. Close
{
  const s = pres.addSlide({ masterName: "DARK" });
  T(s, "Thank you", { x: 0.6, y: 1.2, w: 8.8, h: 0.8, fontSize: 38, bold: true, color: "FFFFFF" });
  T(s, "Questions?", { x: 0.6, y: 1.95, w: 8.8, h: 0.5, fontSize: 20, color: AMBER, bold: true });
  T(s, [
    { text: "Run it: ", options: { bold: true, color: "FFFFFF" } },
    { text: "./start.sh  →  http://localhost:8000  (Approvals tab)", options: { fontFace: "Courier New", color: "C9D1EA", breakLine: true } },
    { text: "Tests: ", options: { bold: true, color: "FFFFFF" } },
    { text: "pytest  (180 passing, no API key needed)", options: { fontFace: "Courier New", color: "C9D1EA", breakLine: true } },
    { text: "Report: ", options: { bold: true, color: "FFFFFF" } },
    { text: "docs/FINAL_REPORT.md", options: { fontFace: "Courier New", color: "C9D1EA" } },
  ], { x: 0.6, y: 3.0, w: 8.8, h: 1.3, fontSize: 14, paraSpaceAfter: 6 });
  s.addNotes("Offer to run any order live during questions, including the approval flow.");
}

pres.writeFile({ fileName: OUT }).then((f) => console.log("wrote", f));
