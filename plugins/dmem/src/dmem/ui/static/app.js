// The decision browser. It loads one snapshot of the view from /api/view and filters, counts and relates decisions
// here, over that snapshot only. Changes go to the server, which stores them exactly as the dmem commands would.

const CONCERNS = [["scalability", "Scalability"], ["performance", "Performance"], ["spec-changes", "Spec changes"],
  ["operational", "Operational"], ["security", "Security and privacy"], ["cost", "Cost"], ["maintainability", "Maintainability"]];
const KNOWN_CONCERNS = new Set(CONCERNS.map(([c]) => c));
const SCOPE = { tech: ["Generic", "generic", "A technology or practice choice that other projects can learn from"],
                project: ["Project-specific", "specific", "About this project's product or domain; it stays in its project"] };
const BY = { user: "User", approved: "Agent (approved by user)", agent: "Agent (not approved by user)" };
const BY_SHORT = { approved: "Agent (approved)", agent: "Agent (not approved)" };   // shown below 1700 px, see app.css
const BY_TIP = { user: "You decided it", approved: "The agent proposed it and you approved it",
  agent: "The agent decided and recorded it on its own; you have not approved it" };
const STATUSES = [["", "In effect"], ["ended", "No longer in effect"], ["superseded", "Superseded"],
  ["deprecated", "Deprecated"], ["retracted", "Retracted"], ["any", "All"]];
const STATUS_TEST = { "": s => s === "accepted", ended: s => s !== "accepted", any: () => true };
const NEEDS_RETRACTED = new Set(["ended", "retracted", "any"]);   // statuses the default snapshot leaves out
const VIEWS = [["browse", "Decisions", "Every decision, with filters and an overview"],
  ["review", "To review", "Decisions an agent drew from past conversations: confirm, edit or retract each"],
  ["cleanup", "Clean up", "Decisions no longer in effect: delete the ones you do not need permanently"]];
const INTRO = {
  review: "Decisions an agent drew from past conversations. They already count as decisions, so check each one: confirm it if it is right, edit it first if it needs it, or retract it if it is wrong.",
  cleanup: "Decisions that are no longer in effect: replaced, deprecated or retracted. Pick the ones you do not need and delete them permanently. They leave their project and what other projects see; the backup taken first still holds a copy." };
const LINK_KINDS = [["supersedes", "Replaces"], ["depends_on", "Builds on"], ["reaffirms", "Confirms"]];
const LINK_NAMES = { supersedes: "Replaces", superseded_by: "Replaced by", depends_on: "Builds on",
  depended_on_by: "Built on by", reaffirms: "Confirms", reaffirmed_by: "Confirmed by" };
const EDITABLE = { title: "Title", problem: "Problem", context: "Context", decision: "Decision", why: "Why",
  consequences: "Consequences", rejected: "Alternatives considered", topics: "Topics", scope: "Scope" };
const FAMILIES = [["aws", "AWS"], ["storage", "Storage"], ["search", "Storage"], ["ai", "AI and models"], ["python", "Python"],
  ["web", "Web"], ["claude-code", "Agents and plugins"], ["codex", "Agents and plugins"], ["mcp", "Agents and plugins"],
  ["containers", "Containers"], ["git", "Git"], ["observability", "Observability"], ["build", "Build"], ["windows", "Platforms"]];
const FAMILY = Object.fromEntries(FAMILIES);
const NAMES = { sqs: "SQS", sns: "SNS", s3: "S3", iam: "IAM", kms: "KMS", ssm: "SSM", alb: "ALB", vpc: "VPC", ecs: "ECS", waf: "WAF",
  cdk: "CDK", "api-gateway": "API Gateway", dynamodb: "DynamoDB", cloudformation: "CloudFormation", cloudfront: "CloudFront",
  cloudwatch: "CloudWatch", eventbridge: "EventBridge", route53: "Route 53", privatelink: "PrivateLink",
  "identity-center": "Identity Center", sqlite: "SQLite", postgres: "PostgreSQL", fts5: "FTS5", uv: "uv", ner: "NER",
  litellm: "LiteLLM", langgraph: "LangGraph", langfuse: "Langfuse", msw: "MSW", css: "CSS", "claude-code": "Claude Code",
  codex: "Codex", mcp: "MCP", just: "just", "import-linter": "import-linter", llm: "LLM", "llm-calls": "LLM calls",
  "vector-search": "Vector search", aws: "AWS (general)", windows: "Windows", unittest: "unittest", alembic: "Alembic",
  uvicorn: "Uvicorn", openspec: "OpenSpec" };

const nice = s => NAMES[s] || s.split("-").map((w, i) => i ? w : w[0].toUpperCase() + w.slice(1)).join(" ");
const isConcern = t => t.startsWith("concern/");
const isTech = t => !isConcern(t) && FAMILY[t.split("/")[0]] !== undefined;
function topicLabel(t) { const p = t.split("/"), root = p[0];
  if (!isTech(t)) return p.map(nice).join(" › ");
  if (p.length === 1) return nice(root);
  const leaf = nice(p[p.length - 1]);
  return root === "claude-code" || root === "codex" ? `${nice(root)} ${leaf.toLowerCase()}` : leaf; }
const cname = c => (CONCERNS.find(([k]) => k === c) || [c, nice(c)])[1];
const ck = c => KNOWN_CONCERNS.has(c) ? `k-${c}` : "k-other";      // concern colour as a class (no inline styles)
const concernsOf = r => r.draft.topics.filter(isConcern).map(t => t.slice(8));
const techOf = r => r.draft.topics.filter(isTech);
const otherOf = r => r.draft.topics.filter(t => !isConcern(t) && !isTech(t));
const plainTopics = r => r.draft.topics.filter(t => !isConcern(t));
const byKey = r => r.draft.decided_by === "user" ? "user" : r.draft.approved_by ? "approved" : "agent";
const MODEL = m => m.replace(/^claude-/, "Claude ").replace(/^gpt-/, "GPT-").replace(/-(\d+\.\d+)/, " $1")
  .replace(/(Claude )(\w)/, (_, a, b) => a + b.toUpperCase());
const decider = d => d.decided_by === "user" ? "User"
  : d.decided_by.includes("/") ? `Agent (${MODEL(d.decided_by.split("/")[1])})` : "Agent (model not recorded)";
const approval = d => d.decided_by === "user" ? "Not needed" : d.approved_by ? "User"
  : d.review === "unreviewed" ? "Not yet: awaiting review" : "No one";
const $ = id => document.getElementById(id);
const pname = id => PNAME.get(id) || id;
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let ROWS = [], BYKEY = new Map(), PROJECTS = [], PNAME = new Map(), CONCERN_ROWS = CONCERNS, HARVEST = {};
const NOTE_ASK = "Not finding a decision?";
const noteOpen = () => !$("hnote").hidden;
const noteLink = () => `<span class="notelink"><button type="button" class="linkish" data-hnote aria-controls="hnote" aria-expanded="${noteOpen()}">${NOTE_ASK} <span class="caret" aria-hidden="true">▸</span></button></span>`;
let loadedAny = false;
const state = { q: "", scope: "", by: "", concern: "", project: "", term: "", status: "", tab: "tech", tq: "", group: "none",
  sort: "new", sel: null, editing: null, action: null, msg: null, view: "browse", before: "", picked: new Set(),
  notice: null, browseStatus: "" };
const pending = r => r.draft.review === "unreviewed" && r.draft.status !== "retracted";

// ---------------------------------------------------------------- loading
async function load(keepKey) {
  const any = NEEDS_RETRACTED.has(state.status);
  const response = await fetch("/api/view" + (any ? "?status=any" : ""));
  const data = await response.json();
  if (!response.ok) { $("results").innerHTML = `<p class="empty">${esc(data.error || "The decisions could not be loaded.")}</p>`; return; }
  loadedAny = any;
  // a project is keyed by its id; two projects with one name are told apart by the end of their ids
  HARVEST = data.harvest || {};
  ROWS = data.items.map((item, i) => ({ id: i, key: item.id, project: item.project_id || "", draft: item }));
  BYKEY = new Map(ROWS.map(r => [r.key, r]));
  const names = new Map(ROWS.map(r => [r.project, r.draft.project || r.project]));
  const twice = new Set([...names.values()].filter((n, i, all) => all.indexOf(n) !== i));
  PNAME = new Map([...names].map(([id, n]) => [id, twice.has(n) ? `${n} (${id.slice(-4)})` : n]));
  PROJECTS = [...names.keys()].sort((a, b) =>
    ROWS.filter(r => r.project === b).length - ROWS.filter(r => r.project === a).length || pname(a).localeCompare(pname(b)));
  const extra = [...new Set(ROWS.flatMap(concernsOf))].filter(c => !KNOWN_CONCERNS.has(c)).sort();
  CONCERN_ROWS = [...CONCERNS, ...extra.map(c => [c, nice(c)])];
  reindex();
  const kept = keepKey && BYKEY.get(keepKey);
  state.sel = kept ? kept.id : null;
  header(); render(); }

function header() {
  const dates = ROWS.map(r => r.draft.decided_at).sort();
  const month = d => new Date(d.slice(0, 7) + "-01T00:00:00").toLocaleString("en", { month: "long", year: "numeric" });
  const span = dates.length ? `, ${month(dates[0])} to ${month(dates[dates.length - 1])}` : "";
  const kept = ROWS.filter(r => r.draft.status !== "retracted").length;
  $("ovtitle").textContent = PROJECTS.length === 1 ? "Project overview" : "Overview by project";
  $("tagline").textContent = `${kept} decisions from ${PROJECTS.length} project${PROJECTS.length === 1 ? "" : "s"}${span}`;
}

// ---------------------------------------------------------------- filtering
const words = () => state.q.toLowerCase().split(/\s+/).filter(w => w.length > 1);
function hl(text) { let s = esc(text).replace(/`([^`]+)`/g, "<code>$1</code>");
  for (const w of words()) s = s.replace(new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")(?![^<]*>)", "gi"), "<mark>$1</mark>");
  return s; }
const haystack = r => [pname(r.project), r.draft.title, r.draft.problem, r.draft.decision, r.draft.why, r.draft.context,
  r.draft.consequences, ...(r.draft.rejected || []), ...r.draft.topics.map(t => topicLabel(t) + " " + t)].join(" ").toLowerCase();
const termMatch = (r, term) => !term || r.draft.topics.some(t => t === term || t.startsWith(term + "/"));
const statusMatch = r => (STATUS_TEST[state.status] || (s => s === state.status))(r.draft.status);
const viewMatch = r => state.view !== "review" ? statusMatch(r) : pending(r);
const beforeMatch = r => state.view !== "cleanup" || !state.before || r.draft.decided_at < state.before;

// rows passing everything except the facet named in `skip` (so each facet shows counts for the others)
function filtered(skip) { const ws = words();
  return ROWS.filter(r => viewMatch(r) && beforeMatch(r)
    && (skip === "scope" || !state.scope || r.draft.scope === state.scope)
    && (skip === "by" || !state.by || byKey(r) === state.by)
    && (skip === "concern" || skip === "matrix" || !state.concern || concernsOf(r).includes(state.concern))
    && (skip === "project" || skip === "matrix" || !state.project || r.project === state.project)
    && (skip === "term" || termMatch(r, state.term))
    && ws.every(w => haystack(r).includes(w))); }

function toggle(facet, value) { state[facet] = state[facet] === value ? "" : value; render(); }

function segs(id, key, options) {
  const base = filtered(key);
  $(id).innerHTML = options.map(([v, label, tip]) => {
    const n = v ? base.filter(r => (key === "scope" ? r.draft.scope : byKey(r)) === v).length : base.length;
    return `<button aria-pressed="${state[key] === v}" data-v="${v}" title="${esc(tip || "")} (${n})">${label}</button>`; }).join("");
  $(id).onclick = e => { const b = e.target.closest("button"); if (b) { state[key] = b.dataset.v; render(); } }; }

// ---------------------------------------------------------------- overview: concerns by project, topic index
// a project whose harvest offer is off, or whose last harvest is older than twice its period, is marked
function harvestMark(p) {
  const h = HARVEST[p]; if (!h) return "";
  const last = h.last ? new Date(h.last) : null;
  const late = last && (Date.now() - last.getTime()) > 2 * h.days * 864e5;
  if (h.background && !late) return "";
  const said = h.background ? `Background harvest every ${h.days === 1 ? "day" : h.days + " days"}` : "Background harvest off";
  const tip = `${said} · last harvest ${last ? last.toISOString().slice(0, 10) : "never"}`;
  return ` <span class="hmark" title="${esc(tip)}" aria-label="${esc(tip)}">◷</span>`; }

let noteOpener = null;
function toggleNote(opener) {
  const note = $("hnote"), open = note.hidden;
  if (open && opener) (opener.closest("#results") ? $("results") : $("intro")).after(note);
  note.hidden = !open;
  document.querySelectorAll("[data-hnote]").forEach(b => b.setAttribute("aria-expanded", String(open)));
  if (open) { noteOpener = opener; note.focus(); } else if (noteOpener) { noteOpener.focus(); noteOpener = null; } }

function matrix() {
  const pool = filtered("matrix");
  const count = (c, p) => pool.filter(r => (!c || concernsOf(r).includes(c)) && (!p || r.project === p)).length;
  const shownRows = pool.length ? CONCERN_ROWS.filter(([c]) => count(c, "") || state.concern === c) : CONCERN_ROWS;
  const max = Math.max(1, ...shownRows.flatMap(([c]) => PROJECTS.map(p => count(c, p))));
  let h = `<colgroup><col class="label">${PROJECTS.map(() => "<col>").join("")}<col class="sum"></colgroup><thead><tr><th></th>${PROJECTS.map(p => `<th class="${state.project === p ? "on" : ""}"><button data-p="${esc(p)}">${esc(pname(p)).replace(/-/g, "-<wbr>")}</button>${harvestMark(p)}</th>`).join("")}<th>All</th></tr></thead><tbody>`;
  for (const [c, label] of shownRows) {
    h += `<tr class="${ck(c)}"><th class="${state.concern === c ? "on" : ""}"><button data-c="${esc(c)}"><i class="swatch"></i>${esc(label)}</button></th>`;
    for (const p of PROJECTS) { const n = count(c, p), v = n / max;
      h += `<td><button class="cell${n ? "" : " zero"}${v > .62 ? " dark" : ""}" data-cv="${v.toFixed(3)}" data-c="${esc(c)}" data-p="${esc(p)}"
        aria-pressed="${state.concern === c && state.project === p}" ${n ? "" : "disabled"} aria-label="${esc(label)} in ${esc(pname(p))}: ${n}">${n || "·"}</button></td>`; }
    h += `<td class="total">${count(c, "")}</td></tr>`; }
  h += `<tr><th>All decisions</th>${PROJECTS.map(p => `<td class="total">${count("", p)}</td>`).join("")}<td class="total">${pool.length}</td></tr></tbody>`;
  $("matrix").innerHTML = h;
  $("matrix").querySelectorAll(".cell[data-cv]").forEach(b => b.style.setProperty("--v", b.dataset.cv));
  $("ovempty").hidden = pool.length > 0;
  $("ovempty").textContent = "No decisions match the scope, decider, topic, status or search filters, so every count is zero. Clear one of them to fill the table.";
  $("matrix").onclick = e => { const b = e.target.closest("button"); if (!b || b.disabled) return;
    const c = b.dataset.c ?? null, p = b.dataset.p ?? null;
    if (c !== null && p !== null) { const same = state.concern === c && state.project === p; state.concern = same ? "" : c; state.project = same ? "" : p; render(); }
    else if (c !== null) toggle("concern", c);
    else if (p !== null) toggle("project", p); }; }

function index() {
  $("tabs").innerHTML = [["tech", "Technology"], ["other", "Other topics"]].map(([k, l]) =>
    `<button role="tab" aria-selected="${state.tab === k}" data-k="${k}">${l}</button>`).join("");
  $("tabs").onclick = e => { const b = e.target.closest("button"); if (b) { state.tab = b.dataset.k; index(); } };
  const pool = filtered("term"), counts = new Map();
  for (const r of pool) for (const t of (state.tab === "tech" ? techOf(r) : otherOf(r))) counts.set(t, (counts.get(t) || 0) + 1);
  const tq = state.tq.toLowerCase();
  const entries = [...counts].filter(([t]) => !tq || t.includes(tq) || topicLabel(t).toLowerCase().includes(tq));
  if (state.term && isTech(state.term) === (state.tab === "tech") && !entries.some(([t]) => t === state.term)) entries.push([state.term, 0]);
  const groups = new Map();
  for (const [t, n] of entries) { const fam = state.tab === "tech" ? FAMILY[t.split("/")[0]] : nice(t.split("/")[0]);
    if (!groups.has(fam)) groups.set(fam, []); groups.get(fam).push([t, n]); }
  const size = f => groups.get(f).reduce((n, [, c]) => n + c, 0);
  const order = [...groups.keys()].sort((a, b) => size(b) - size(a) || a.localeCompare(b));
  const rootCount = root => pool.filter(r => otherOf(r).some(t => t.split("/")[0] === root)).length;
  const head = fam => { if (state.tab === "tech") return `<div class="family">${esc(fam)}</div>`;
    const root = groups.get(fam)[0][0].split("/")[0];
    return `<button class="family root" aria-pressed="${state.term === root}" data-t="${esc(root)}" title="Everything about ${esc(fam.toLowerCase())}">${esc(fam)}<span>${rootCount(root)}</span></button>`; };
  const name = t => state.tab === "tech" ? topicLabel(t) : t.includes("/") ? nice(t.split("/").pop()) : "General";
  $("terms").innerHTML = order.map(fam => head(fam) + groups.get(fam)
    .sort((a, b) => b[1] - a[1] || name(a[0]).localeCompare(name(b[0])))
    .map(([t, n]) => `<button class="${state.tab === "tech" ? "" : "sub"}" aria-pressed="${state.term === t}" data-t="${esc(t)}" title="${esc(topicLabel(t))}">${esc(name(t))}<span>${n}</span></button>`).join("")).join("")
    || `<p class="empty compact">${state.tq ? `Nothing matches “${esc(state.tq)}”.` : "No topics here yet."}</p>`;
  $("terms").onclick = e => { const b = e.target.closest("button"); if (b) toggle("term", b.dataset.t); }; }

// ---------------------------------------------------------------- the list
function topicTag(x) { const p = x.split("/"), on = v => state.term === v;
  if (isTech(x) || p.length === 1)
    return `<button class="tag" data-f="term" data-v="${esc(x)}" title="${esc(x)}" aria-pressed="${on(x)}">${esc(topicLabel(x))}</button>`;
  const root = p[0], sub = nice(p[p.length - 1]);
  return `<span class="tag split"><button data-f="term" data-v="${esc(root)}" aria-pressed="${on(root)}" title="Everything about ${esc(nice(root).toLowerCase())}">${esc(nice(root))}</button><button data-f="term" data-v="${esc(x)}" aria-pressed="${on(x)}" title="Only ${esc(topicLabel(x))}">${esc(sub)}</button></span>`; }

function tags(r) { const d = r.draft;
  const c = concernsOf(r).map(x => `<button class="tag concern ${ck(x)}" data-f="concern" data-v="${esc(x)}" aria-pressed="${state.concern === x}">${esc(cname(x))}</button>`);
  const t = plainTopics(r).filter(x => !concernsOf(r).includes(x)).map(topicTag);   // a plain "cost" topic repeats the Cost concern
  const [label, cls, tip] = SCOPE[d.scope] || SCOPE.project;
  const s = `<button class="tag ${cls}" data-f="scope" data-v="${esc(d.scope)}" title="${tip}" aria-pressed="${state.scope === d.scope}">${label}</button>`;
  const p = r.project ? `<button class="tag proj" data-f="project" data-v="${esc(r.project)}" aria-pressed="${state.project === r.project}">${esc(pname(r.project))}</button>` : "";
  const st = d.status !== "accepted" ? `<span class="tag state">${esc(d.status)}</span>` : "";
  const rv = pending(r) ? `<span class="tag state pending" title="Drawn from a past conversation and not yet checked">Unreviewed</span>` : "";
  return p + st + rv + c.join("") + t.join("") + s; }

function row(r) { const d = r.draft;
  const rail = concernsOf(r).map(c => `<i class="${ck(c)}" title="${esc(cname(c))}"></i>`).join("");
  const box = state.view === "browse" ? "" : `<label class="pickbox"><input type="checkbox" data-pick="${esc(r.key)}"
    ${state.picked.has(r.key) ? "checked" : ""} aria-label="Select ${esc(d.title)}"></label>`;
  return `<li class="item${state.sel === r.id ? " sel" : ""}${box ? " pickable" : ""}" data-id="${r.id}"><div class="rail">${rail}</div>${box}<div>
    <button class="head" data-id="${r.id}" aria-current="${state.sel === r.id}">
      <div class="line1"><span class="date">${esc(d.decided_at)}</span><span class="title">${hl(d.title)}</span></div>
      <div class="decision">${hl(d.decision)}</div></button>
    <div class="tags">${tags(r)}</div></div></li>`; }

function chipsHtml() {
  const chips = [];
  if (state.concern) chips.push(["concern", cname(state.concern)]);
  if (state.project) chips.push(["project", pname(state.project)]);
  if (state.term) chips.push(["term", topicLabel(state.term)]);
  if (state.scope) chips.push(["scope", SCOPE[state.scope][0]]);
  if (state.by) chips.push(["by", "Decided by: " + BY[state.by].toLowerCase()]);
  if (state.status && state.view === "browse") chips.push(["status", "Status: " + STATUSES.find(([v]) => v === state.status)[1].toLowerCase()]);
  if (state.before && state.view === "cleanup") chips.push(["before", `Decided before ${state.before}`]);
  if (state.q) chips.push(["q", `“${state.q}”`]);
  return chips.length ? `<span class="chips">${chips.map(([k, l]) => `<button class="chip" data-k="${k}" aria-label="Remove filter ${esc(l)}">${esc(l)}</button>`).join("")}</span>
      <button class="clear" id="clear">Clear all</button>` : ""; }

function grouped(rows) {
  if (state.group === "project") return PROJECTS.map(p => [pname(p), "", rows.filter(r => r.project === p)]);
  if (state.group === "concern") return CONCERN_ROWS.map(([c, l]) => [l, c, rows.filter(r => concernsOf(r).includes(c))]);
  if (state.group !== "tech") return [["", "", rows]];
  const m = new Map();
  for (const r of rows) for (const t of (techOf(r).length ? techOf(r) : ["~none"])) { if (!m.has(t)) m.set(t, []); m.get(t).push(r); }
  return [...m].map(([t, rs]) => [t === "~none" ? "No technology named" : topicLabel(t), "", rs, t === "~none" ? "" : FAMILY[t.split("/")[0]]])
    .sort((a, b) => (a[0] === "No technology named") - (b[0] === "No technology named") || b[2].length - a[2].length || a[0].localeCompare(b[0])); }

function results() {
  const rows = filtered("");
  const s = state.sort;
  rows.sort((a, b) => s === "title" ? a.draft.title.localeCompare(b.draft.title)
    : (s === "old" ? 1 : -1) * (a.draft.decided_at.localeCompare(b.draft.decided_at) || a.draft.title.localeCompare(b.draft.title)));
  const noun = { browse: "decisions", review: "to review", cleanup: "no longer in effect" }[state.view];
  $("summary").innerHTML = `<b>${rows.length}</b> ${noun}` + chipsHtml();
  bulk(rows);
  if (!ROWS.length) { $("results").innerHTML = `<p class="empty">No decisions yet. They appear here once an agent or you record them with <code>dmem record</code>.${noteLink()}</p>`; return rows; }
  if (!rows.length) { $("results").innerHTML = emptyText(); return rows; }
  $("results").innerHTML = grouped(rows).filter(g => g[2].length).map(([label, c, rs, fam]) => `<section class="group">${label ? `<h3>${c ? `<i class="swatch ${ck(c)}"></i>` : ""}${esc(label)} <small>${fam ? esc(fam) + ", " : ""}${rs.length}</small></h3>` : ""}
    <ul class="list">${rs.map(row).join("")}</ul></section>`).join("");
  return rows; }

function emptyText() {
  const filters = [state.q, state.scope, state.by, state.concern, state.project, state.term].some(Boolean)
    || (state.view === "cleanup" && state.before);
  const clear = filters ? ` <button id="reset">Clear the filters</button> to see more.` : "";
  const n = ROWS.length, all = `${n} decision${n === 1 ? "" : "s"}`;
  if (state.view === "review" && !ROWS.some(pending)) return `<p class="empty">Nothing to review: ${n === 1 ? "the one decision is" : `all ${all} are`} confirmed. When an agent draws decisions from past conversations (a harvest), they wait here until you confirm or retract them.${noteLink()}</p>`;
  if (state.view === "cleanup" && ROWS.every(r => r.draft.status === "accepted")) return `<p class="empty">Nothing to clean up: ${n === 1 ? "the one decision is" : `all ${all} are`} still in effect. Decisions show up here once they are replaced, deprecated or retracted.</p>`;
  if (state.view === "review") return `<p class="empty">Nothing to review${filters ? " under these filters" : ""}. Decisions drawn from past conversations wait here until you confirm or retract them.${clear}</p>`;
  if (state.view === "cleanup") return `<p class="empty">Nothing to clean up${filters ? " under these filters" : ": every decision is in effect"}.${clear}</p>`;
  return `<p class="empty">No decisions match these filters.${filters ? clear : ""}${noteLink()}</p>`; }

// the bar above the list in Review and Clean up: select what is shown, then act on it
const chosen = rows => rows.filter(r => state.picked.has(r.key));
function bulk(rows) {
  const bar = $("bulk");
  bar.hidden = state.view === "browse" || !rows.length;
  if (bar.hidden) return;
  const picked = chosen(rows), all = picked.length === rows.length;
  const act = state.view === "review"
    ? `<button class="primary" data-bulk="confirm"${picked.length ? "" : " disabled"}>Confirm ${picked.length || ""}</button>
       <button class="danger" data-bulk="retract"${picked.length ? "" : " disabled"}>Retract ${picked.length || ""}…</button>`
    : `<button class="danger solid" data-bulk="delete"${picked.length ? "" : " disabled"}>Delete ${picked.length || ""} permanently…</button>`;
  bar.innerHTML = `<label class="all"><input type="checkbox" data-bulk="all"${all ? " checked" : ""}> Select all ${rows.length} shown</label>
    <span class="count">${picked.length} selected</span><span class="acts">${act}</span>`; }

// ---------------------------------------------------------------- relatedness (over this view's snapshot only)
const STOP = new Set("the and for with that this from into when what which while where are was were has have had not but its their them they then than also only each every more most less very can could should would will must may one two use used uses using any all per via about after before over under same other own new old get got make makes made way just like such does done how why who".split(" "));
const tokens = r => ((r.draft.title + " " + r.draft.problem + " " + (r.draft.context || "") + " " + r.draft.decision).toLowerCase()
  .match(/[a-z][a-z0-9-]{2,}/g) || []).filter(w => !STOP.has(w));
let DF = new Map(), TDF = new Map();
const idf = (m, k) => Math.log(ROWS.length / (m.get(k) || 1));
function reindex() {
  DF = new Map(); TDF = new Map();
  ROWS.forEach(r => { new Set(tokens(r)).forEach(w => DF.set(w, (DF.get(w) || 0) + 1));
    new Set(plainTopics(r).flatMap(t => [t, t.split("/")[0]])).forEach(t => TDF.set(t, (TDF.get(t) || 0) + 1)); });
  ROWS.forEach(r => { const v = new Map(); for (const w of tokens(r)) v.set(w, (v.get(w) || 0) + idf(DF, w));
    const n = Math.hypot(...v.values()) || 1; for (const [w, x] of v) v.set(w, x / n); r.vec = v; }); }
const cosine = (a, b) => { let s = 0; for (const [w, x] of a.vec) { const y = b.vec.get(w); if (y) s += x * y; } return s; };

function related(r, limit = 9) {
  const mine = plainTopics(r), roots = new Set(mine.map(t => t.split("/")[0]));
  return ROWS.filter(o => o !== r && o.draft.status !== "retracted").map(o => {
    const theirs = plainTopics(o);
    const shared = mine.filter(t => theirs.includes(t));
    const parents = [...roots].filter(p => idf(TDF, p) > 1.2 && !shared.some(t => t.startsWith(p)) && theirs.some(t => t.split("/")[0] === p));
    const text = cosine(r, o);
    const score = shared.reduce((s, t) => s + idf(TDF, t), 0) + 0.35 * parents.reduce((s, p) => s + idf(TDF, p), 0)
      + 4 * text + (o.project === r.project ? 0.2 : 0);
    const via = shared.length ? shared : parents.length ? parents : text > 0.12 ? ["~text"] : [];
    return { o, score, via };
  }).filter(x => x.via.length && x.score > 1.1).sort((a, b) => b.score - a.score).slice(0, limit); }

function graph(r) {
  const rel = related(r);
  if (!rel.length) return `<p class="hint">No other decision shares a topic or close wording with this one.</p>`;
  const tw = new Map(); rel.forEach(x => x.via.forEach(t => tw.set(t, (tw.get(t) || 0) + x.score)));
  const topicsOrder = [...tw.keys()].sort((a, b) => (a === "~text") - (b === "~text") || tw.get(b) - tw.get(a)).slice(0, 6);
  rel.forEach(x => { x.via = x.via.filter(t => topicsOrder.includes(t)); x.first = Math.min(...x.via.map(t => topicsOrder.indexOf(t))); });
  const shown = rel.filter(x => x.via.length).sort((a, b) => a.first - b.first || b.score - a.score);
  const label = t => t === "~text" ? "Similar wording" : topicLabel(t);
  const pillW = Math.min(170, Math.max(...topicsOrder.map(t => label(t).length)) * 7.2 + 28);
  const xs = 14, xt = 176, xd = xt + pillW + 44, W = xd + 300, rowH = 42;
  const H = Math.max(shown.length * rowH, topicsOrder.length * 46) + 16;
  const yD = i => 22 + i * rowH, yT = i => H / 2 - (topicsOrder.length - 1) * 23 + i * 46, ySelf = H / 2;
  const cut = (s, n) => s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s;
  let e = "", n = "";
  topicsOrder.forEach((t, i) => { e += `<path class="g-edge${t === "~text" ? " text" : ""}" d="M${xs + 150},${ySelf} C${xt - 40},${ySelf} ${xt - 60},${yT(i)} ${xt - 6},${yT(i)}"/>`; });
  shown.forEach((x, j) => x.via.forEach(t => { const i = topicsOrder.indexOf(t);
    e += `<path class="g-edge${t === "~text" ? " text" : ""}" d="M${xt - 6 + pillW},${yT(i)} C${xd - 30},${yT(i)} ${xd - 40},${yD(j)} ${xd - 8},${yD(j)}"/>`; }));
  topicsOrder.forEach((t, i) => { const l = cut(label(t), 22);
    n += `<g class="g-node g-topic${state.term === t ? " on" : ""}" data-t="${t === "~text" ? "" : esc(t)}" transform="translate(${xt - 6},${yT(i) - 13})">
      <title>${t === "~text" ? "Related by wording in the title, context or decision" : "Filter the list by " + esc(label(t))}</title>
      <rect width="${pillW}" height="26" rx="13"/><text x="${pillW / 2}" y="17.5" text-anchor="middle">${esc(l)}</text></g>`; });
  shown.forEach((x, j) => { const same = x.o.project === r.project;
    n += `<g class="g-node g-dec ${same ? "same" : "other"}" data-id="${x.o.id}" transform="translate(${xd},${yD(j)})">
      <title>${esc(x.o.draft.title)} (${esc(pname(x.o.project))})</title><circle r="5.5"/>
      <text x="13" y="-2">${esc(cut(x.o.draft.title, 42))}</text>
      <text class="sub" x="13" y="13">${esc(pname(x.o.project))}${same ? "" : ", other project"}</text></g>`; });
  n += `<g class="g-node g-self" transform="translate(${xs},${ySelf})"><circle cx="6" r="7"/>
      <text x="20" y="-3">This decision</text><text class="sub" x="20" y="13">${esc(cut(r.draft.title, 22))}</text></g>`;
  return `<p class="hint">Linked through the topics it shares. Pick a topic to filter the list, or a decision to open it.</p>
    <svg viewBox="0 -6 ${W} ${H}" role="img" aria-label="Decisions related to ${esc(r.draft.title)}">${e}${n}</svg>
    <div class="legend"><span><i class="same"></i>Same project</span><span><i></i>Other project</span><span><i class="text"></i>Similar wording</span></div>
    <ul class="rel-list">${shown.map(x => `<li><button class="g-dec" data-id="${x.o.id}">${esc(x.o.draft.title)}</button>
      <span>${esc(pname(x.o.project))}, shares ${x.via.map(label).map(esc).join(" and ")}</span></li>`).join("")}</ul>`; }

// ---------------------------------------------------------------- the open record
const editBtn = field => state.editing ? ""
  : `<button class="edit" data-edit="${field}">Edit ${EDITABLE[field].toLowerCase()}</button>`;

function editValue(d, field) {
  if (field === "topics") return d.topics.join(", ");
  if (field === "rejected") return (d.rejected || []).join("\n");
  return d[field] || ""; }

function editor(d, field) {
  const hint = { topics: "Comma-separated topic keys, such as area-a/item-a, concern/cost.",
    rejected: "One alternative per line, at most three." }[field] || "";
  const input = field === "scope"
    ? `<select name="value">${Object.entries(SCOPE).map(([k, [l]]) => `<option value="${k}"${d.scope === k ? " selected" : ""}>${l}</option>`).join("")}</select>`
    : field === "title" || field === "topics" ? `<input name="value" value="${esc(editValue(d, field))}">`
    : `<textarea name="value" rows="${field === "context" ? 6 : 4}">${esc(editValue(d, field))}</textarea>`;
  return `<form class="editor" data-field="${field}"><label>${EDITABLE[field]}${input}</label>${hint ? `<small>${hint}</small>` : ""}
    <div class="buttons"><button type="submit" class="primary">Save ${EDITABLE[field].toLowerCase()}</button><button type="button" data-cancel>Cancel</button></div></form>`; }

function field(d, name, body) { return state.editing === name ? editor(d, name) : body; }

function linkName(key) { const o = BYKEY.get(key);
  return o ? `<button class="g-dec linkto" data-id="${o.id}">${esc(o.draft.title)}</button>` : `<span class="muted">${esc(key)}</span>`; }

function linksSection(d) {
  const entries = Object.entries(d.links || {}).filter(([, ids]) => ids.length);
  if (!entries.length) return "";
  return `<section class="sect"><h4>Links</h4><dl class="links">${entries.map(([kind, ids]) =>
    `<dt>${esc(LINK_NAMES[kind] || kind)}</dt><dd>${ids.map(linkName).join("")}</dd>`).join("")}</dl></section>`; }

function historySection(d) {
  if (!d.history || !d.history.length) return "";
  const what = h => h.kind === "edited" ? esc(`Edited ${EDITABLE[h.field] ? EDITABLE[h.field].toLowerCase() : h.field}`)
    : h.kind === "closed" ? `Replaced when ${linkName(h.by)} was confirmed`
    : h.kind === "linked" ? `${esc(LINK_NAMES[h.link] || h.link)} ${linkName(h.to)}`
    : LINK_NAMES[h.kind] ? `${esc(LINK_NAMES[h.kind])} ${linkName(h.from)}`
    : esc(h.kind[0].toUpperCase() + h.kind.slice(1) + (h.note ? `: ${h.note}` : ""));
  return `<section class="sect"><h4>History <small>(UTC)</small></h4><ol class="history">${d.history.map(h =>
    `<li><span class="date">${esc(h.at.slice(0, 16).replace("T", " "))}</span> ${what(h)}</li>`).join("")}</ol></section>`; }

function actions(r) {
  const d = r.draft;
  const forget = `<button data-act="delete" class="danger" title="Remove it from its project permanently; a backup is taken first">Delete permanently…</button>`;
  if (d.status === "retracted") return `<div class="actions">${forget}</div>`;
  if (state.action === "deprecate") return `<form class="editor" data-action="deprecate"><label>Why it no longer applies (optional)
      <input name="note" maxlength="120"></label><div class="buttons"><button type="submit" class="primary">Deprecate</button><button type="button" data-cancel>Cancel</button></div></form>`;
  if (state.action === "link") {
    const others = ROWS.filter(o => o.project === r.project && o !== r && o.draft.status !== "retracted")
      .sort((a, b) => a.draft.title.localeCompare(b.draft.title));
    return `<form class="editor" data-action="link"><label>This decision
      <select name="kind">${LINK_KINDS.map(([k, l]) => `<option value="${k}">${l.toLowerCase()}</option>`).join("")}</select></label>
      <label>Decision of ${esc(pname(r.project))} <select name="other">${others.map(o => `<option value="${esc(o.key)}">${esc(o.draft.title)}</option>`).join("")}</select></label>
      <div class="buttons"><button type="submit" class="primary"${others.length ? "" : " disabled"}>Link</button><button type="button" data-cancel>Cancel</button></div></form>`; }
  const review = pending(r) ? `<button data-act="confirm" class="primary" title="Mark it as checked and right">Confirm</button>` : "";
  return `<div class="actions">${review}${d.status === "accepted" ? `<button data-act="deprecate">Deprecate…</button>` : ""}
    <button data-act="link">Link to another…</button><button data-act="retract" class="danger">Retract…</button>${forget}</div>`; }

function record() { const box = $("record");
  const r = state.sel === null ? null : ROWS[state.sel];
  if (!r) { box.innerHTML = `<p class="empty">Pick a decision to read it here.</p>`; return; }
  const d = r.draft, para = (t, cls = "") => t ? `<p class="${cls}">${hl(t)}</p>` : "";
  const msg = state.msg ? `<p class="msg ${state.msg.kind}" role="status">${esc(state.msg.text)}</p>` : "";
  box.innerHTML = `<button class="close" id="close">Close</button>${msg}
    <div class="where tags">${tags(r)}${editBtn("topics")}${editBtn("scope")}</div>
    ${state.editing === "topics" || state.editing === "scope" ? editor(d, state.editing) : ""}
    ${field(d, "title", `<h1>${hl(d.title)} ${editBtn("title")}</h1>`)}
    <dl class="meta"><dt>Status</dt><dd>${esc(d.status[0].toUpperCase() + d.status.slice(1))}${pending(r) ? ", unreviewed" : ""}</dd><dt>Date</dt><dd>${esc(d.decided_at)}</dd>
      <dt>Decided by</dt><dd>${esc(decider(d))}</dd><dt>Approved by</dt><dd>${esc(approval(d))}</dd>
      <dt>Project</dt><dd>${esc(pname(r.project))}</dd><dt>ID</dt><dd><code title="Use it with dmem commands in this project">${esc(d.short || d.id)}</code></dd></dl>
    ${d.note ? `<p class="note">${esc(d.note)}</p>` : ""}
    <section class="sect"><h4>Context ${editBtn("problem")}${editBtn("context")}</h4>${field(d, "problem", para(d.problem, "q"))}${field(d, "context", para(d.context))}</section>
    <section class="sect"><h4>Decision ${editBtn("decision")}${editBtn("why")}</h4>${field(d, "decision", para(d.decision))}${field(d, "why", para(d.why, "why"))}</section>
    <section class="sect"><h4>Consequences ${editBtn("consequences")}</h4>${field(d, "consequences", para(d.consequences) || `<p class="muted">None recorded.</p>`)}</section>
    <section class="sect"><h4>Alternatives considered ${editBtn("rejected")}</h4>${field(d, "rejected", d.rejected && d.rejected.length
      ? `<ul class="alt">${d.rejected.map(x => `<li>${hl(x)}</li>`).join("")}</ul>` : `<p class="muted">None recorded.</p>`)}</section>
    ${actions(r)}${linksSection(d)}
    <section class="sect graph"><h4>Related decisions</h4>${graph(r)}</section>${historySection(d)}`;
  const first = box.querySelector(".editor input, .editor textarea, .editor select");
  if (first) first.focus(); }

function select(id, focusList) {
  if (state.sel !== id) Object.assign(state, { editing: null, action: null, msg: null });
  state.sel = id;
  document.querySelectorAll(".item").forEach(li => { const on = +li.dataset.id === id; li.classList.toggle("sel", on);
    li.querySelector(".head").setAttribute("aria-current", on); });
  record(); $("record").classList.add("shown"); $("record").scrollTop = 0;
  if (focusList) { const li = document.querySelector(`.item[data-id="${id}"]`); if (li) li.scrollIntoView({ block: "nearest" }); } }

// ---------------------------------------------------------------- changes
async function post(path, body) {
  const response = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  let data = {};
  try { data = await response.json(); } catch (_) { /* a refusal without a body */ }
  return [response, data]; }

const changePath = (d, action) => `/api/decisions/${encodeURIComponent(d.project_id)}/${encodeURIComponent(d.id)}/${action}`;

async function change(r, action, body) {
  const d = r.draft;
  const [response, data] = await post(changePath(d, action), { version: d.version, ...body });
  if (response.ok || response.status === 409) {
    Object.assign(state, { editing: null, action: null });
    const message = response.ok ? { kind: "info", text: done(action) }
      : { kind: "error", text: "This decision was changed elsewhere after you opened it, so your change was not saved. This is the current version." };
    state.msg = message;
    await load(d.id);
    const open = ROWS[state.sel];
    if (!open || open.key !== d.id) {        // it left this view (confirmed, retracted): say so above the list
      state.msg = null; notice(message.kind, `${d.title}: ${message.text}`); record(); }
  } else {
    state.msg = { kind: "error", text: data.error || `The change was refused (status ${response.status}).` };
    record(); } }

const done = action => ({ edit: "Saved. The earlier value is kept in the history.",
  deprecate: "Deprecated.", link: "Linked.", confirm: "Confirmed. It now counts as checked.",
  retract: "Retracted. It is hidden from listings and recall; Clean up lists it." })[action] || "Saved.";

function notice(kind, text) { state.notice = text ? { kind, text } : null;
  const box = $("notice"); box.hidden = !text;
  box.className = `notice ${kind}`;
  box.innerHTML = text ? `<span>${esc(text)}</span><button class="dismiss" data-dismiss aria-label="Dismiss">✕</button>` : ""; }

// several decisions confirmed or retracted, one by one, each on the version shown
async function each(rows, action) {
  let ok = 0; const failed = [];
  for (const r of rows) { const [response, data] = await post(changePath(r.draft, action), { version: r.draft.version });
    if (response.ok) ok++; else failed.push(`${r.draft.title}: ${response.status === 409 ? "changed elsewhere meanwhile" : data.error || response.status}`); }
  state.picked.clear();
  await load(ROWS[state.sel] && ROWS[state.sel].key);
  const verb = action === "confirm" ? "Confirmed" : "Retracted";
  notice(failed.length ? "error" : "info", `${verb} ${ok} of ${rows.length}.${failed.length ? " Not changed: " + failed.join("; ") + "." : ""}`); }

// a change that cannot be taken back is asked first, in the page's own dialog, naming each decision it touches;
// keeping them is the default (Return or Esc keeps them)
let asked = null;
function ask(rows, title, paragraphs, go, run) {
  asked = { rows, run };
  const n = rows.length;
  $("del").innerHTML = `<h2 id="del-title">${esc(title)}</h2>
    <ul class="del-list">${rows.map(r => `<li><b>${esc(r.draft.title)}</b> <span>${esc(pname(r.project))}, ${esc(r.draft.status)}</span></li>`).join("")}</ul>${paragraphs}
    <div class="buttons"><button type="button" data-dlg="keep" autofocus>Keep ${n === 1 ? "it" : "them"}</button>
      <button type="button" class="danger solid" data-dlg="go">${esc(go)}</button></div>`;
  $("del").showModal(); }

$("del").addEventListener("cancel", () => { asked = null; });   // Esc keeps them

function answer(go) {
  const was = asked; asked = null; $("del").close();
  if (go && was) was.run(was.rows); }

function askRetract(rows) {
  const n = rows.length, one = n === 1;
  ask(rows, one ? "Retract this decision?" : `Retract ${n} decisions?`,
    `<p>Retract is for a decision recorded in error. ${one ? "It is" : "They are"} then hidden from listings and from what agents recall, and kept with ${one ? "its" : "their"} history; a retracted decision cannot be put back into effect. To mark one that applied but no longer does, deprecate it instead.</p>`,
    "Retract", picked => one ? change(picked[0], "retract", {}) : each(picked, "retract")); }

// delete permanently: ask first, in a dialog that names what goes and what stays
function askDelete(rows) {
  const n = rows.length, live = rows.filter(r => r.draft.status === "accepted").length;
  ask(rows, `Delete ${n === 1 ? "this decision" : `${n} decisions`} permanently?`,
    `${live ? `<p class="warn">${live === n ? (n === 1 ? "It is" : "They are") : `${live} of them are`} still in effect. To stop using a decision without losing it, deprecate or retract it instead.</p>` : ""}
    <p>${n === 1 ? "It leaves" : "They leave"} the project's memory, its history and what other projects see, and cannot be brought back from this page. A backup is taken first and holds ${n === 1 ? "a copy" : "copies"}; older backups and files you exported may hold ${n === 1 ? "it" : "them"} too.</p>`,
    "Delete permanently", deletePermanently); }

async function deletePermanently(rows) {
  const [response, data] = await post("/api/prune", { items: rows.map(r => ({ project_id: r.draft.project_id, id: r.key, version: r.draft.version })) });
  state.picked.clear(); Object.assign(state, { editing: null, action: null, msg: null });
  await load(rows.some(r => r.id === state.sel) ? null : ROWS[state.sel] && ROWS[state.sel].key);
  if (response.ok) notice("info", `Deleted ${data.pruned.length} decision${data.pruned.length === 1 ? "" : "s"} permanently. ${data.pruned.length === 1 ? "It is" : "They are"} gone from the live memory. The backup ${data.backup} holds a copy, and older backups or exports may too.`);
  else if (response.status === 409) notice("error", "One of them changed after the page showed it, so nothing was deleted. The list shows the current state; check it and try again.");
  else notice("error", data.error || `Nothing was deleted (status ${response.status}).`); }

function submit(form) {
  const r = ROWS[state.sel], data = new FormData(form);
  if (form.dataset.field) {
    const name = form.dataset.field;
    let value = String(data.get("value") ?? "");
    if (name === "rejected") value = JSON.stringify(value.split("\n").map(s => s.trim()).filter(Boolean));
    return change(r, "edit", { field: name, value }); }
  if (form.dataset.action === "deprecate") return change(r, "deprecate", { note: String(data.get("note") || "") });
  return change(r, "link", { kind: String(data.get("kind")), other: String(data.get("other")) }); }

// ---------------------------------------------------------------- render and events
function nav() {
  const n = ROWS.filter(pending).length;
  $("nav").innerHTML = VIEWS.map(([k, label, tip]) => `<button role="tab" aria-selected="${state.view === k}" data-view="${k}"
    title="${esc(tip)}">${label}${k === "review" && n ? ` <span class="badge" aria-label="${n} waiting">${n}</span>` : ""}</button>`).join("");
  $("ov").hidden = state.view !== "browse";
  $("intro").hidden = !INTRO[state.view];
  $("intro").innerHTML = esc(INTRO[state.view] || "") + (state.view === "review"
    ? ` <button type="button" class="info" data-hnote aria-controls="hnote" aria-expanded="${noteOpen()}" aria-label="${NOTE_ASK}" title="${NOTE_ASK}">?</button>` : "");
  $("status-box").hidden = state.view === "review";
  $("before-box").hidden = state.view !== "cleanup";
  $("status").innerHTML = STATUSES.filter(([v]) => state.view !== "cleanup" || v !== "")
    .map(([v, l]) => `<option value="${v}"${state.status === v ? " selected" : ""}>${l}</option>`).join(""); }

async function go(view) {
  if (view === state.view) return;
  if (state.view === "browse") state.browseStatus = state.status;
  Object.assign(state, { view, editing: null, action: null, msg: null, sel: null });
  state.picked.clear(); notice();
  state.status = view === "cleanup" ? "ended" : view === "browse" ? state.browseStatus : "";
  if (NEEDS_RETRACTED.has(state.status) && !loadedAny) await load(); else render(); }

function render() {
  nav();
  segs("scope", "scope", [["", "All"], ["tech", "Generic", SCOPE.tech[2]], ["project", "Project-specific", SCOPE.project[2]]]);
  segs("by", "by", [["", "All", "Every decision, whoever decided it"], ...Object.keys(BY).map(v => [v, BY_SHORT[v] ? `<span class="long">${BY[v]}</span><span class="short">${BY_SHORT[v]}</span>` : BY[v], BY_TIP[v]])]);
  matrix(); index(); const rows = results();
  if (state.sel !== null && !rows.some(r => r.id === state.sel))   // a decision the filters hide is not shown
    Object.assign(state, { sel: null, editing: null, action: null, msg: null });
  if (state.sel === null && rows.length && !matchMedia("(max-width:1180px)").matches) state.sel = rows[0].id;
  record(); }

document.addEventListener("click", e => {
  if (e.target.closest("[data-hnote]")) { toggleNote(e.target.closest("[data-hnote]")); return; }
  if (e.target.closest("[data-hnote-close]")) { toggleNote(null); return; }
  const ed = e.target.closest("[data-edit]"); if (ed) { Object.assign(state, { editing: ed.dataset.edit, action: null, msg: null }); record(); return; }
  if (e.target.closest("[data-cancel]")) { Object.assign(state, { editing: null, action: null }); record(); return; }
  const act = e.target.closest("[data-act]");
  if (act) { const r = ROWS[state.sel];
    if (act.dataset.act === "retract") {
      askRetract([r]);
    } else if (act.dataset.act === "confirm") change(r, "confirm", {});
    else if (act.dataset.act === "delete") askDelete([r]);
    else { Object.assign(state, { action: act.dataset.act, editing: null, msg: null }); record(); }
    return; }
  const view = e.target.closest("[data-view]"); if (view) { go(view.dataset.view); return; }
  const dlg = e.target.closest("[data-dlg]");
  if (dlg) { answer(dlg.dataset.dlg === "go"); return; }
  if (e.target.closest("[data-dismiss]")) { notice(); return; }
  const pick = e.target.closest("[data-pick]");
  if (pick) { if (pick.checked) state.picked.add(pick.dataset.pick); else state.picked.delete(pick.dataset.pick); bulk(filtered("")); return; }
  if (e.target.closest(".pickbox")) return;
  const many = e.target.closest("[data-bulk]");
  if (many) { const rows = filtered("");
    if (many.dataset.bulk === "all") { if (many.checked) rows.forEach(r => state.picked.add(r.key)); else state.picked.clear(); results(); return; }
    const picked = chosen(rows);
    if (many.dataset.bulk === "delete") askDelete(picked);
    else if (many.dataset.bulk === "confirm") each(picked, "confirm");
    else if (many.dataset.bulk === "retract") askRetract(picked);
    return; }
  const tag = e.target.closest("[data-f]"); if (tag) { toggle(tag.dataset.f, tag.dataset.v); return; }
  const head = e.target.closest(".head"); if (head) { select(+head.dataset.id); return; }
  const dec = e.target.closest(".g-dec"); if (dec) { select(+dec.dataset.id, true); return; }
  const top = e.target.closest(".g-topic"); if (top && top.dataset.t) { toggle("term", top.dataset.t); return; }
  const chip = e.target.closest(".chip"); if (chip) { state[chip.dataset.k] = "";
    if (chip.dataset.k === "q") $("q").value = ""; if (chip.dataset.k === "before") $("before").value = "";
    render(); return; }
  if (e.target.id === "clear" || e.target.id === "reset") {
    Object.assign(state, { q: "", scope: "", by: "", concern: "", project: "", term: "", before: "" });
    if (state.view === "browse") state.status = "";
    $("q").value = ""; $("before").value = ""; render(); return; }
  if (e.target.id === "close") $("record").classList.remove("shown"); });

document.addEventListener("submit", e => { e.preventDefault(); submit(e.target); });

let typingTimer;
$("q").addEventListener("input", e => { clearTimeout(typingTimer); typingTimer = setTimeout(() => { state.q = e.target.value.trim(); render(); }, 120); });
$("tq").addEventListener("input", e => { state.tq = e.target.value.trim(); index(); });
$("group").addEventListener("change", e => { state.group = e.target.value; results(); });
$("sort").addEventListener("change", e => { state.sort = e.target.value; results(); });
$("status").addEventListener("change", e => { state.status = e.target.value;
  if (NEEDS_RETRACTED.has(state.status) && !loadedAny) load(ROWS[state.sel] && ROWS[state.sel].key); else render(); });
$("before").addEventListener("change", e => { state.before = e.target.value; render(); });
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !$("hnote").hidden) { toggleNote(null); e.stopPropagation(); return; }
  const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName);
  if (e.key === "/" && !typing) { e.preventDefault(); $("q").focus(); }
  if (e.key === "o" && !typing && state.view === "browse") ov.open = !ov.open;
  if (e.key === "Escape") {
    if (state.editing || state.action) { Object.assign(state, { editing: null, action: null }); record(); }
    else if (document.activeElement === $("q")) { $("q").value = ""; state.q = ""; render(); }
    else $("record").classList.remove("shown"); }
  if ((e.key === "j" || e.key === "k") && !typing) { const ids = [...document.querySelectorAll(".item")].map(li => +li.dataset.id);
    const i = ids.indexOf(state.sel), next = ids[Math.max(0, Math.min(ids.length - 1, i + (e.key === "j" ? 1 : -1)))];
    if (next !== undefined) select(next, true); } });

const ov = $("ov");
const remembered = localStorage.getItem("dmem.overview");
let narrowStart = !remembered && matchMedia("(max-width:980px)").matches;   // closed for room, not as a choice to keep
if (remembered === "closed" || narrowStart) ov.open = false;
const ovLabel = () => { $("ovbtn").textContent = ov.open ? "Hide" : "Show"; };
ov.addEventListener("toggle", () => {
  if (narrowStart) narrowStart = false; else localStorage.setItem("dmem.overview", ov.open ? "open" : "closed");
  ovLabel(); });
ovLabel();
load();
