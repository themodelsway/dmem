// The decision browser. It loads one snapshot of the view from /api/view and filters, counts and relates decisions
// here, over that snapshot only. Changes go to the server, which stores them exactly as the dmem commands would.

const CONCERNS = [["scalability", "Scalability"], ["performance", "Performance"], ["spec-changes", "Spec changes"],
  ["operational", "Operational"], ["security", "Security and privacy"], ["cost", "Cost"], ["maintainability", "Maintainability"]];
const KNOWN_CONCERNS = new Set(CONCERNS.map(([c]) => c));
const SCOPE = { tech: ["Generic", "generic", "A technology or practice choice that other projects can learn from"],
                project: ["Project-specific", "specific", "About this project's product or domain; it stays in its project"] };
const BY = { user: "User", approved: "Agent, approved by the user", agent: "Agent alone" };
const STATUSES = [["", "Current"], ["accepted", "Accepted"], ["superseded", "Superseded"], ["deprecated", "Deprecated"],
  ["retracted", "Retracted"], ["any", "Any"]];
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
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let VIEW = { view: "owner", project: null, ensure: null }, ROWS = [], BYKEY = new Map(), PROJECTS = [], CONCERN_ROWS = CONCERNS;
let loadedAny = false;
const state = { q: "", scope: "", by: "", concern: "", project: "", term: "", status: "", tab: "tech", tq: "", group: "none",
  sort: "new", sel: null, editing: null, action: null, msg: null };
const agent = () => VIEW.view === "agent";

// ---------------------------------------------------------------- loading
async function load(keepKey) {
  const any = state.status === "retracted" || state.status === "any";
  const response = await fetch("/api/view" + (any && !agent() ? "?status=any" : ""));
  const data = await response.json();
  if (!response.ok) { $("results").innerHTML = `<p class="empty">${esc(data.error || "The decisions could not be loaded.")}</p>`; return; }
  VIEW = data; loadedAny = any;
  ROWS = data.items.map((item, i) => ({ id: i, key: item.id, project: item.project || (VIEW.project || {}).name || "", draft: item }));
  BYKEY = new Map(ROWS.map(r => [r.key, r]));
  PROJECTS = [...new Set(ROWS.map(r => r.project))].sort((a, b) =>
    ROWS.filter(r => r.project === b).length - ROWS.filter(r => r.project === a).length || a.localeCompare(b));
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
  $("tagline").textContent = agent()
    ? `Agent view${VIEW.project ? " of " + VIEW.project.name : ""}: what its agent can recall (read-only)`
    : `${ROWS.length} decisions from ${PROJECTS.length} project${PROJECTS.length === 1 ? "" : "s"}${span}`;
  $("ensure").hidden = !VIEW.ensure;
  $("ensure").textContent = VIEW.ensure || "";
  $("status").innerHTML = STATUSES.map(([v, l]) => `<option value="${v}"${state.status === v ? " selected" : ""}>${l}</option>`).join(""); }

// ---------------------------------------------------------------- filtering
const words = () => state.q.toLowerCase().split(/\s+/).filter(w => w.length > 1);
function hl(text) { let s = esc(text).replace(/`([^`]+)`/g, "<code>$1</code>");
  for (const w of words()) s = s.replace(new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")(?![^<]*>)", "gi"), "<mark>$1</mark>");
  return s; }
const haystack = r => [r.project, r.draft.title, r.draft.problem, r.draft.decision, r.draft.why, r.draft.context,
  r.draft.consequences, ...(r.draft.rejected || []), ...r.draft.topics.map(t => topicLabel(t) + " " + t)].join(" ").toLowerCase();
const termMatch = (r, term) => !term || r.draft.topics.some(t => t === term || t.startsWith(term + "/"));
const statusMatch = r => state.status === "any" || (state.status ? r.draft.status === state.status : r.draft.status !== "retracted");

// rows passing everything except the facet named in `skip` (so each facet shows counts for the others)
function filtered(skip) { const ws = words();
  return ROWS.filter(r => statusMatch(r)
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
function matrix() {
  const pool = filtered("matrix");
  const count = (c, p) => pool.filter(r => (!c || concernsOf(r).includes(c)) && (!p || r.project === p)).length;
  const max = Math.max(1, ...CONCERN_ROWS.flatMap(([c]) => PROJECTS.map(p => count(c, p))));
  let h = `<colgroup><col class="label">${PROJECTS.map(() => "<col>").join("")}<col class="sum"></colgroup><thead><tr><th></th>${PROJECTS.map(p => `<th class="${state.project === p ? "on" : ""}"><button data-p="${esc(p)}">${esc(p).replace(/-/g, "-<wbr>")}</button></th>`).join("")}<th>All</th></tr></thead><tbody>`;
  for (const [c, label] of CONCERN_ROWS) {
    h += `<tr class="${ck(c)}"><th class="${state.concern === c ? "on" : ""}"><button data-c="${esc(c)}"><i class="swatch"></i>${esc(label)}</button></th>`;
    for (const p of PROJECTS) { const n = count(c, p), v = n / max;
      h += `<td><button class="cell${n ? "" : " zero"}${v > .62 ? " dark" : ""}" data-cv="${v.toFixed(3)}" data-c="${esc(c)}" data-p="${esc(p)}"
        aria-pressed="${state.concern === c && state.project === p}" ${n ? "" : "disabled"} aria-label="${esc(label)} in ${esc(p)}: ${n}">${n || "·"}</button></td>`; }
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
  const p = r.project ? `<button class="tag proj" data-f="project" data-v="${esc(r.project)}" aria-pressed="${state.project === r.project}">${esc(r.project)}</button>` : "";
  const ref = d.origin === "other-project" ? `<span class="tag ref" title="${esc(d.direction_of_use)}">Reference only</span>` : "";
  const st = d.status !== "accepted" ? `<span class="tag state">${esc(d.status)}</span>` : "";
  return p + ref + st + c.join("") + t.join("") + s; }

function row(r) { const d = r.draft;
  const rail = concernsOf(r).map(c => `<i class="${ck(c)}" title="${esc(cname(c))}"></i>`).join("");
  return `<li class="item${state.sel === r.id ? " sel" : ""}" data-id="${r.id}"><div class="rail">${rail}</div><div>
    <button class="head" data-id="${r.id}" aria-current="${state.sel === r.id}">
      <div class="line1"><span class="date">${esc(d.decided_at)}</span><span class="title">${hl(d.title)}</span></div>
      <div class="decision">${hl(d.decision)}</div></button>
    <div class="tags">${tags(r)}</div></div></li>`; }

function chipsHtml() {
  const chips = [];
  if (state.concern) chips.push(["concern", cname(state.concern)]);
  if (state.project) chips.push(["project", state.project]);
  if (state.term) chips.push(["term", topicLabel(state.term)]);
  if (state.scope) chips.push(["scope", SCOPE[state.scope][0]]);
  if (state.by) chips.push(["by", "Decided by: " + BY[state.by].toLowerCase()]);
  if (state.status) chips.push(["status", "Status: " + STATUSES.find(([v]) => v === state.status)[1].toLowerCase()]);
  if (state.q) chips.push(["q", `“${state.q}”`]);
  return chips.length ? `<span class="chips">${chips.map(([k, l]) => `<button class="chip" data-k="${k}" aria-label="Remove filter ${esc(l)}">${esc(l)}</button>`).join("")}</span>
      <button class="clear" id="clear">Clear all</button>` : ""; }

function grouped(rows) {
  if (state.group === "project") return PROJECTS.map(p => [p, "", rows.filter(r => r.project === p)]);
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
  $("summary").innerHTML = `<b>${rows.length}</b> of ${ROWS.length} decisions` + chipsHtml();
  if (!ROWS.length) { $("results").innerHTML = `<p class="empty">No decisions yet. They appear here once an agent or you record them with <code>dmem record</code>.</p>`; return rows; }
  if (!rows.length) { $("results").innerHTML = `<p class="empty">No decisions match these filters. <button id="reset">Clear the filters</button> to see all ${ROWS.length}.</p>`; return rows; }
  $("results").innerHTML = grouped(rows).filter(g => g[2].length).map(([label, c, rs, fam]) => `<section class="group">${label ? `<h3>${c ? `<i class="swatch ${ck(c)}"></i>` : ""}${esc(label)} <small>${fam ? esc(fam) + ", " : ""}${rs.length}</small></h3>` : ""}
    <ul class="list">${rs.map(row).join("")}</ul></section>`).join("");
  return rows; }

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
      <title>${esc(x.o.draft.title)} (${esc(x.o.project)})</title><circle r="5.5"/>
      <text x="13" y="-2">${esc(cut(x.o.draft.title, 42))}</text>
      <text class="sub" x="13" y="13">${esc(x.o.project)}${same ? "" : ", other project"}</text></g>`; });
  n += `<g class="g-node g-self" transform="translate(${xs},${ySelf})"><circle cx="6" r="7"/>
      <text x="20" y="-3">This decision</text><text class="sub" x="20" y="13">${esc(cut(r.draft.title, 22))}</text></g>`;
  return `<p class="hint">Linked through the topics it shares. Pick a topic to filter the list, or a decision to open it.</p>
    <svg viewBox="0 -6 ${W} ${H}" role="img" aria-label="Decisions related to ${esc(r.draft.title)}">${e}${n}</svg>
    <div class="legend"><span><i class="same"></i>Same project</span><span><i></i>Other project</span><span><i class="text"></i>Similar wording</span></div>
    <ul class="rel-list">${shown.map(x => `<li><button class="g-dec" data-id="${x.o.id}">${esc(x.o.draft.title)}</button>
      <span>${esc(x.o.project)}, shares ${x.via.map(label).map(esc).join(" and ")}</span></li>`).join("")}</ul>`; }

// ---------------------------------------------------------------- the open record
const editBtn = field => agent() || state.editing ? ""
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
  const what = h => h.kind === "edited" ? `Edited ${EDITABLE[h.field] ? EDITABLE[h.field].toLowerCase() : h.field}`
    : h.kind === "linked" ? `${LINK_NAMES[h.link] || h.link} ${h.to}` : LINK_NAMES[h.kind] ? `${LINK_NAMES[h.kind]} ${h.from}`
    : h.kind[0].toUpperCase() + h.kind.slice(1) + (h.note ? `: ${h.note}` : "");
  return `<section class="sect"><h4>History</h4><ol class="history">${d.history.map(h =>
    `<li><span class="date">${esc(h.at.slice(0, 16).replace("T", " "))}</span> ${esc(what(h))}</li>`).join("")}</ol></section>`; }

function actions(r) {
  const d = r.draft;
  if (agent() || d.status === "retracted") return "";
  if (state.action === "deprecate") return `<form class="editor" data-action="deprecate"><label>Why it no longer applies (optional)
      <input name="note" maxlength="120"></label><div class="buttons"><button type="submit" class="primary">Deprecate</button><button type="button" data-cancel>Cancel</button></div></form>`;
  if (state.action === "link") {
    const others = ROWS.filter(o => o.project === r.project && o !== r && o.draft.status !== "retracted")
      .sort((a, b) => a.draft.title.localeCompare(b.draft.title));
    return `<form class="editor" data-action="link"><label>This decision
      <select name="kind">${LINK_KINDS.map(([k, l]) => `<option value="${k}">${l.toLowerCase()}</option>`).join("")}</select></label>
      <label>Decision of ${esc(r.project)} <select name="other">${others.map(o => `<option value="${esc(o.key)}">${esc(o.draft.title)}</option>`).join("")}</select></label>
      <div class="buttons"><button type="submit" class="primary"${others.length ? "" : " disabled"}>Link</button><button type="button" data-cancel>Cancel</button></div></form>`; }
  return `<div class="actions">${d.status === "accepted" ? `<button data-act="deprecate">Deprecate…</button>` : ""}
    <button data-act="link">Link to another…</button><button data-act="retract" class="danger">Retract…</button></div>`; }

function record() { const box = $("record");
  const r = state.sel === null ? null : ROWS[state.sel];
  if (!r) { box.innerHTML = `<p class="empty">Pick a decision to read it here.</p>`; return; }
  const d = r.draft, para = (t, cls = "") => t ? `<p class="${cls}">${hl(t)}</p>` : "";
  const msg = state.msg ? `<p class="msg ${state.msg.kind}" role="status">${esc(state.msg.text)}</p>` : "";
  box.innerHTML = `<button class="close" id="close">Close</button>${msg}
    <div class="where tags">${tags(r)}${editBtn("topics")}${editBtn("scope")}</div>
    ${state.editing === "topics" || state.editing === "scope" ? editor(d, state.editing) : ""}
    ${field(d, "title", `<h1>${hl(d.title)} ${editBtn("title")}</h1>`)}
    <dl class="meta"><dt>Status</dt><dd>${esc(d.status[0].toUpperCase() + d.status.slice(1))}</dd><dt>Date</dt><dd>${esc(d.decided_at)}</dd>
      <dt>Decided by</dt><dd>${esc(decider(d))}</dd><dt>Approved by</dt><dd>${d.approved_by ? "User" : "Not needed"}</dd></dl>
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
async function change(r, action, body) {
  const d = r.draft;
  const response = await fetch(`/api/decisions/${encodeURIComponent(d.project_id)}/${encodeURIComponent(d.id)}/${action}`,
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ version: d.version, ...body }) });
  let data = {};
  try { data = await response.json(); } catch (_) { /* a refusal without a body */ }
  if (response.ok || response.status === 409) {
    Object.assign(state, { editing: null, action: null });
    state.msg = response.ok ? { kind: "info", text: done(action) }
      : { kind: "error", text: "This decision was changed elsewhere after you opened it, so your change was not saved. This is the current version." };
    await load(d.id);
    if (state.sel === null) state.msg = null;
  } else {
    state.msg = { kind: "error", text: data.error || `The change was refused (status ${response.status}).` };
    record(); } }

const done = action => ({ edit: "Saved. The earlier value is kept in the history.",
  deprecate: "Deprecated.", link: "Linked.",
  retract: "Retracted. It is hidden now; pick the status Retracted or Any to see it." })[action] || "Saved.";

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
function render() {
  segs("scope", "scope", [["", "All"], ["tech", "Generic", SCOPE.tech[2]], ["project", "Project-specific", SCOPE.project[2]]]);
  segs("by", "by", [["", "Anyone"], ["user", "User"], ["approved", "Agent + user"], ["agent", "Agent"]].map(([v, l]) => [v, l, BY[v]]));
  matrix(); index(); const rows = results();
  if ((state.sel === null || !rows.some(r => r.id === state.sel)) && rows.length && !matchMedia("(max-width:1180px)").matches) {
    if (state.sel !== null) Object.assign(state, { editing: null, action: null });
    state.sel = rows[0].id; }
  record(); }

document.addEventListener("click", e => {
  const ed = e.target.closest("[data-edit]"); if (ed) { Object.assign(state, { editing: ed.dataset.edit, action: null, msg: null }); record(); return; }
  if (e.target.closest("[data-cancel]")) { Object.assign(state, { editing: null, action: null }); record(); return; }
  const act = e.target.closest("[data-act]");
  if (act) { const r = ROWS[state.sel];
    if (act.dataset.act === "retract") {
      if (confirm(`Retract “${r.draft.title}”? It is hidden from listings and recall, and kept in the history.`)) change(r, "retract", {});
    } else { Object.assign(state, { action: act.dataset.act, editing: null, msg: null }); record(); }
    return; }
  const tag = e.target.closest("[data-f]"); if (tag) { toggle(tag.dataset.f, tag.dataset.v); return; }
  const head = e.target.closest(".head"); if (head) { select(+head.dataset.id); return; }
  const dec = e.target.closest(".g-dec"); if (dec) { select(+dec.dataset.id, true); return; }
  const top = e.target.closest(".g-topic"); if (top && top.dataset.t) { toggle("term", top.dataset.t); return; }
  const chip = e.target.closest(".chip"); if (chip) { state[chip.dataset.k] = ""; if (chip.dataset.k === "q") $("q").value = ""; render(); return; }
  if (e.target.id === "clear" || e.target.id === "reset") {
    Object.assign(state, { q: "", scope: "", by: "", concern: "", project: "", term: "", status: "" }); $("q").value = ""; header(); render(); return; }
  if (e.target.id === "close") $("record").classList.remove("shown"); });

document.addEventListener("submit", e => { e.preventDefault(); submit(e.target); });

let typingTimer;
$("q").addEventListener("input", e => { clearTimeout(typingTimer); typingTimer = setTimeout(() => { state.q = e.target.value.trim(); render(); }, 120); });
$("tq").addEventListener("input", e => { state.tq = e.target.value.trim(); index(); });
$("group").addEventListener("change", e => { state.group = e.target.value; results(); });
$("sort").addEventListener("change", e => { state.sort = e.target.value; results(); });
$("status").addEventListener("change", e => { state.status = e.target.value;
  const needAny = state.status === "retracted" || state.status === "any";
  if (needAny && !loadedAny && !agent()) load(ROWS[state.sel] && ROWS[state.sel].key); else render(); });
document.addEventListener("keydown", e => {
  const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName);
  if (e.key === "/" && !typing) { e.preventDefault(); $("q").focus(); }
  if (e.key === "o" && !typing) ov.open = !ov.open;
  if (e.key === "Escape") {
    if (state.editing || state.action) { Object.assign(state, { editing: null, action: null }); record(); }
    else if (document.activeElement === $("q")) { $("q").value = ""; state.q = ""; render(); }
    else $("record").classList.remove("shown"); }
  if ((e.key === "j" || e.key === "k") && !typing) { const ids = [...document.querySelectorAll(".item")].map(li => +li.dataset.id);
    const i = ids.indexOf(state.sel), next = ids[Math.max(0, Math.min(ids.length - 1, i + (e.key === "j" ? 1 : -1)))];
    if (next !== undefined) select(next, true); } });

const ov = $("ov");
if (localStorage.getItem("dmem.overview") === "closed") ov.open = false;
const ovLabel = () => { $("ovbtn").textContent = ov.open ? "Hide" : "Show"; };
ov.addEventListener("toggle", () => { localStorage.setItem("dmem.overview", ov.open ? "open" : "closed"); ovLabel(); });
ovLabel();
load();
