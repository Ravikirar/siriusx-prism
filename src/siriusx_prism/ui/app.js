/* SiriusX Prism UI. Talks to Python only through window.pywebview.api. */
"use strict";
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const md = window.PrismMarkdown;
let api = null;
let state = null;            // bootstrap payload
let docs = [];               // attached documents {source, content}
let sending = false;

/* ---------- helpers ---------- */
function money(v, digits) {
  const n = Number(v || 0);
  if (!isFinite(n)) return "$0.00";
  if (digits !== undefined) return "$" + n.toFixed(digits);
  if (n === 0) return "$0.00";
  if (n < 0.01) return "$" + n.toFixed(n < 0.0001 ? 6 : 4);
  return "$" + n.toFixed(2);
}
const num = v => (v === null || v === undefined) ? "—" : Number(v).toLocaleString();
function toast(text) {
  const t = $("#toast"); t.textContent = text; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => { t.hidden = true; }, 3200);
}
async function call(name, ...args) {
  try { return await api[name](...args); }
  catch (e) { return { error: { code: "INTERNAL", message: "Prism couldn't complete that action." } }; }
}
function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") n.className = v; else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else if (v !== false && v !== null) n.setAttribute(k, v === true ? "" : v);
  }
  kids.flat().forEach(k => n.append(k instanceof Node ? k : document.createTextNode(String(k))));
  return n;
}
const profileOf = (p, m) => state.catalog.find(x => x.provider === p && x.model === m);
const approxTokens = s => Math.ceil(new Blob([s]).size / 4);

/* ---------- navigation ---------- */
function show(view) {
  $$(".nav-item").forEach(b => { const on = b.dataset.view === view; b.classList.toggle("is-active", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
  $$(".view").forEach(v => { const on = v.id === "view-" + view; v.hidden = !on; v.classList.toggle("is-active", on); });
  if (view === "history") loadHistory();
  if (view === "savings") loadSavings();
  if (view === "settings") fillSettings();
}
$$(".nav-item").forEach(b => b.addEventListener("click", () => show(b.dataset.view)));

/* ---------- budget rail ---------- */
function paintSpend(spend) {
  if (!spend) return;
  spend = Object.assign({}, state.spend || {}, spend);
  state.spend = spend;
  const s = state.settings;
  $("#spend-today").textContent = money(spend.today_usd) + " of " + money(s.daily_usd);
  $("#spend-month").textContent = money(spend.month_usd) + " of " + money(s.monthly_usd);
  const set = (id, used, cap) => { const pct = Math.min(100, 100 * Number(used) / Number(cap || 1)); const i = $(id); i.style.width = pct + "%"; i.classList.toggle("is-high", pct >= 80); };
  set("#meter-today", spend.today_usd, s.daily_usd); set("#meter-month", spend.month_usd, s.monthly_usd);
  const hasTotal = !!s.lifetime_usd; $("#total-row").hidden = !hasTotal; $("#total-meter").hidden = !hasTotal;
  if (hasTotal) { $("#spend-total").textContent = money(spend.total_usd) + " of " + money(s.lifetime_usd); set("#meter-total", spend.total_usd, s.lifetime_usd); }
  $("#per-request-limit").textContent = money(s.per_request_usd);
}

/* ---------- compose ---------- */
function fillRoute() {
  const sel = $("#provider"); sel.replaceChildren();
  for (const [id, name] of Object.entries(state.providers)) sel.append(el("option", { value: id, text: name }));
  sel.value = state.settings.default_provider; fillModels();
}
function fillModels() {
  const provider = $("#provider").value, sel = $("#model"); sel.replaceChildren();
  state.catalog.filter(x => x.provider === provider).forEach(x => sel.append(el("option", { value: x.model, text: x.label + (x.experimental ? " (experimental)" : "") })));
  sel.value = state.settings.models[provider] || sel.options[0].value; noteModel();
}
function noteModel() {
  const p = profileOf($("#provider").value, $("#model").value), note = $("#model-note");
  note.replaceChildren();
  if (!p) return;
  if (p.optimization && !p.paused && state.settings.optimize) note.append(el("span", { class: "tag tag-opt", text: "Duplicate removal on" }));
  if (p.experimental) note.append(el("span", { class: "tag tag-exp", text: "Experimental" }));
  note.append(p.paused ? "Duplicate removal is paused for this model — see Settings." : p.note);
  if (!state.keys[p.provider].saved) note.append(" ", el("a", { href: "#", text: "Add a key", onclick: e => { e.preventDefault(); show("settings"); } }));
  paintPreviewButton();
}
function paintPreviewButton() { const p = profileOf($("#provider").value, $("#model").value); $("#preview").hidden = !(p && p.provider === "GEMINI"); }
$("#provider").addEventListener("change", fillModels);
$("#model").addEventListener("change", noteModel);

function paintDocs() {
  const list = $("#doc-list"); list.replaceChildren();
  const seen = new Map();
  docs.forEach((d, i) => {
    const key = d.source + "\u0000" + d.content;
    const dup = seen.has(key) && !d.protected; seen.set(key, true);
    list.append(el("li", {},
      el("span", { class: "doc-name", title: d.source, text: d.source }),
      el("span", { class: "doc-size" + (dup ? " dup" : ""), text: dup ? "exact copy" : "~" + approxTokens(d.content).toLocaleString() + " tokens" }),
      el("button", { type: "button", class: "doc-remove", "aria-label": "Remove " + d.source, text: "✕", onclick: () => { docs.splice(i, 1); paintDocs(); } })));
  });
  const copies = docs.length - seen.size;
  $("#docs-count").textContent = docs.length ? docs.length + (docs.length === 1 ? " document" : " documents") + (copies ? " · " + copies + " exact " + (copies === 1 ? "copy" : "copies") : "") : "No documents attached";
  $("#drop-hint").hidden = docs.length > 0;
}
function addDocs(found) {
  if (!found) return;
  if (found.error) { toast(found.error.message); return; }
  const room = 64 - docs.length;
  found.documents.slice(0, room).forEach(d => docs.push({ source: d.source, content: d.content }));
  paintDocs();
  const notes = [];
  if (found.skipped && found.skipped.length) notes.push("Couldn't read: " + found.skipped.join(", "));
  if (found.documents.some(d => d.truncated)) notes.push("Long files were cut to 400,000 characters.");
  if (found.documents.length > room) notes.push("Prism attaches up to 64 documents.");
  if (notes.length) toast(notes.join(" "));
}
$("#add-files").addEventListener("click", async () => addDocs(await call("pick_documents")));
$("#add-text").addEventListener("click", () => { $("#paste-text").value = ""; $("#paste-name").value = "Pasted text " + (docs.length + 1); $("#paste-dialog").showModal(); });
$("#paste-dialog").addEventListener("close", () => {
  if ($("#paste-dialog").returnValue !== "add") return;
  const content = $("#paste-text").value.trim(), source = $("#paste-name").value.trim() || "Pasted text";
  if (content) { docs.push({ source: source.slice(0, 200), content }); paintDocs(); }
});
const dropZone = $("#docs");
["dragenter", "dragover"].forEach(t => dropZone.addEventListener(t, e => { e.preventDefault(); dropZone.classList.add("is-drop"); }));
["dragleave", "drop"].forEach(t => dropZone.addEventListener(t, () => dropZone.classList.remove("is-drop")));
dropZone.addEventListener("drop", async e => {
  e.preventDefault();
  const files = Array.from(e.dataTransfer.files || []);
  const paths = files.map(f => f.pywebviewFullPath || f.path).filter(Boolean);
  if (paths.length) { addDocs(await call("read_dropped", paths)); return; }
  for (const f of files.slice(0, 64 - docs.length)) {
    if (f.size > 2e6 || !/\.(txt|md|csv|json|log|html?|xml)$/i.test(f.name)) { toast("Use Attach files for " + f.name); continue; }
    docs.push({ source: f.name, content: await f.text() });
  }
  paintDocs();
});

function setWorking(on, text) {
  sending = on; $("#working").hidden = !on; $("#send").disabled = on; $("#preview").disabled = on; $("#stop").hidden = !on;
  if (text) $("#working-text").textContent = text;
}
$("#stop").addEventListener("click", () => { call("cancel"); $("#working-text").textContent = "Stopping after the current step…"; });

$("#composer").addEventListener("submit", async e => {
  e.preventDefault();
  if (sending) return;
  const prompt = $("#prompt").value;
  if (!prompt.trim()) { $("#prompt").focus(); toast("Write a prompt first."); return; }
  const payload = { provider: $("#provider").value, model: $("#model").value, prompt, documents: docs };
  const p = profileOf(payload.provider, payload.model);
  setWorking(true, p && p.provider === "GEMINI" ? "Counting tokens and checking for duplicates…" : "Waiting for " + (p ? p.label : "the model") + "…");
  $("#answer-error").hidden = true;
  const reply = await call("send", payload);
  setWorking(false);
  if (reply.error) { showError(reply.error); refreshState(); return; }
  showAnswer(reply.result);
  paintSpend(reply.result.spend);
  if (reply.result.warning === "ACCOUNTING") refreshState();
});

$("#preview").addEventListener("click", async () => {
  if (sending) return;
  const prompt = $("#prompt").value;
  if (!prompt.trim()) { $("#prompt").focus(); toast("Write a prompt first."); return; }
  setWorking(true, "Counting tokens (free)…"); $("#answer-error").hidden = true;
  const reply = await call("preview", { provider: $("#provider").value, model: $("#model").value, prompt, documents: docs });
  setWorking(false);
  if (reply.error) { showError(reply.error); return; }
  showPreview(reply.preview);
});
function showPreview(v) {
  $("#answer-empty").hidden = true; $("#answer-body").hidden = false;
  beam(v);
  const facts = $("#facts"); facts.replaceChildren();
  const fact = (label, value, cls) => facts.append(el("div", { class: cls || "" }, el("dt", { text: label }), el("dd", { text: value })));
  fact("Model", v.model_label); fact("Would send", num(v.forwarded_tokens) + " tokens");
  fact("Exact copies", String(v.duplicate_documents)); fact("Most it could cost", money(v.max_cost_usd));
  const body = $("#answer-body"); body.querySelectorAll(".reason, .notice").forEach(n => n.remove());
  const reason = el("p", { class: "reason" + (v.would_optimize ? " is-optimized" : ""), text: v.would_optimize
    ? "Preview: Prism would remove " + v.removed_documents + " exact " + (v.removed_documents === 1 ? "copy" : "copies") + ". Nothing was generated or charged."
    : "Preview: sent as-is. " + v.reason_text });
  facts.after(reason);
  if (!v.would_optimize && v.reason === "CACHE_UNKNOWN") reason.after(el("p", { class: "notice", text: "Duplicate removal applies to requests up to about " + num(v.cohort_max_tokens) + " tokens. Remove some documents and preview again." }));
  if (!v.would_optimize && v.reason === "TOO_SMALL") reason.after(el("p", { class: "notice", text: "The copies must add up to at least " + num(v.minimum_removed_tokens) + " tokens to be worth removing." }));
  $("#answer-text").replaceChildren(el("p", { class: "muted", text: "Press Send to get an answer." }));
  $("#copy-answer").hidden = true;
}
function showError(err) {
  $("#answer-empty").hidden = true;
  const box = $("#answer-error"); box.replaceChildren(el("b", { text: err.code === "CANCELLED" ? "Stopped" : "Not sent" }), err.message);
  if (err.code === "KEY_MISSING" || err.code === "KEY_REJECTED") box.append(" ", el("a", { href: "#", text: "Open Settings", onclick: ev => { ev.preventDefault(); show("settings"); } }));
  if (err.code && err.code.startsWith("BUDGET")) box.append(" ", el("a", { href: "#", text: "Change limits", onclick: ev => { ev.preventDefault(); show("settings"); } }));
  box.hidden = false;
}

// Widths go through the CSSOM: the page's CSP blocks inline style attributes.
function widthSpan(cls, pct) { const n = el("span", { class: cls }); n.style.width = pct + "%"; return n; }
function beam(r) {
  const b = $("#beam"); b.replaceChildren(); b.classList.remove("is-new");
  if (!r.original_tokens) { b.hidden = true; return; }
  b.hidden = false;
  const removed = Math.max(0, r.original_tokens - r.forwarded_tokens);
  const sentPct = 100 * r.forwarded_tokens / r.original_tokens;
  const prism = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  prism.setAttribute("viewBox", "0 0 48 48"); prism.setAttribute("class", "beam-prism"); prism.setAttribute("aria-hidden", "true");
  prism.innerHTML = '<path d="M24 5 43 39H5Z" class="mark-glass"/>';
  b.append(
    el("div", { class: "beam-in" }, el("div", { class: "beam-labels" }, el("span", {}, "Your request ", el("b", { text: num(r.original_tokens) }))), el("div", { class: "beam-bar" })),
    prism,
    el("div", { class: "beam-out" },
      el("div", { class: "beam-labels" }, el("span", {}, "Sent ", el("b", { text: num(r.forwarded_tokens) })), removed ? el("span", { class: "saved" }, "Removed ", el("b", { text: num(removed) })) : el("span", { text: "Nothing removed" })),
      el("div", { class: "beam-split", role: "img", "aria-label": num(r.forwarded_tokens) + " tokens sent, " + num(removed) + " removed" },
        widthSpan("sent", sentPct), widthSpan("removed", 100 - sentPct))));
  void b.offsetWidth; b.classList.add("is-new");
}

function showAnswer(r) {
  $("#answer-empty").hidden = true; $("#answer-body").hidden = false;
  beam(r);
  const facts = $("#facts"); facts.replaceChildren();
  const fact = (label, value, cls) => facts.append(el("div", { class: cls || "" }, el("dt", { text: label }), el("dd", { text: value })));
  fact("Model", r.model_label);
  fact("Estimated cost", money(r.cost_usd));
  fact("Input saved", Number(r.gross_saving_usd) > 0 ? money(r.gross_saving_usd) : "—", Number(r.gross_saving_usd) > 0 ? "is-saving" : "");
  fact("Answer time", (r.provider_ms / 1000).toFixed(1) + " s");
  const body = $("#answer-body");
  body.querySelectorAll(".reason, .notice").forEach(n => n.remove());
  const reason = el("p", { class: "reason" + (r.strategy === "DEDUPLICATE" ? " is-optimized" : ""),
    text: r.strategy === "DEDUPLICATE" ? "Removed " + r.removed_documents + " exact " + (r.removed_documents === 1 ? "copy" : "copies") + " in " + Math.round(r.optimization_ms) + " ms. " + r.reason_text : r.reason_text });
  facts.after(reason);
  const notices = [];
  if (r.truncated) notices.push("The answer reached your length limit and was cut off. Raise “Longest answer” in Settings for longer answers.");
  if (r.warning === "ACCOUNTING") notices.push("The provider counted tokens differently from Prism. Duplicate removal for this model is paused; you can turn it back on in Settings.");
  if (r.warning === "USAGE_MISSING") notices.push("The provider didn't report token usage, so the cost shown is the amount Prism set aside.");
  notices.forEach(t => reason.after(el("p", { class: "notice", text: t })));
  $("#answer-text").innerHTML = md.render(r.text || "");
  $("#copy-answer").hidden = false;
  $("#copy-answer").onclick = () => { navigator.clipboard.writeText(r.text || "").then(() => toast("Answer copied.")); };
}

/* ---------- history ---------- */
function resultPill(row) {
  if (row.status === "OK") return row.strategy === "DEDUPLICATE" ? el("span", { class: "pill pill-opt", text: "Optimized" }) : el("span", { class: "pill pill-sent", text: row.reason === "KEY_CHECK" ? "Key check" : "Sent as-is" });
  if (row.status === "INTERRUPTED") return el("span", { class: "pill pill-held", text: "Interrupted" });
  return el("span", { class: "pill pill-fail", text: row.status === "CANCELLED" ? "Stopped" : "Failed" });
}
async function loadHistory() {
  const reply = await call("history", 300, 0);
  const rows = $("#history-rows"); rows.replaceChildren();
  const items = reply.items || [];
  $("#history-empty").hidden = items.length > 0;
  $("#history-note").textContent = state.settings.save_transcripts ? "Requests with saved text can be reopened." : "Only counts and costs are kept. Turn on saving prompts and answers in Settings to reread them.";
  for (const r of items) {
    const when = new Date(r.created_utc);
    const label = r.title || (r.status === "OK" ? "Request" : (r.error_code || "Request").replace(/_/g, " ").toLowerCase());
    const reqCell = el("td", { class: "req" }, r.has_transcript ? el("button", { type: "button", text: label, onclick: () => openTranscript(r.id) }) : el("span", { class: r.title ? "" : "muted", text: label }));
    const p = profileOf(r.provider, r.model);
    const saved = Number(r.gross_saving_usd);
    rows.append(el("tr", {},
      el("td", { text: when.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " " + when.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) }),
      reqCell, el("td", { text: p ? p.label : r.model }), el("td", {}, resultPill(r)),
      el("td", { class: "num", text: r.forwarded_tokens != null && r.original_tokens !== r.forwarded_tokens ? num(r.original_tokens) + " → " + num(r.forwarded_tokens) : num(r.original_tokens) }),
      el("td", { class: "num", text: money(r.charged_usd) + (r.status !== "OK" && Number(r.charged_usd) > 0 ? " held" : "") }),
      el("td", { class: "num", text: saved > 0 ? money(r.gross_saving_usd) : "—" })));
  }
}
async function openTranscript(id) {
  const reply = await call("transcript", id);
  const t = reply.transcript, body = $("#transcript-body"); body.replaceChildren();
  if (!t) { body.append(el("p", { text: "No saved text for this request." })); }
  else {
    if (t.system) body.append(el("h3", { text: "Instructions" }), el("pre", { text: t.system }));
    body.append(el("h3", { text: "Prompt" }), el("pre", { text: t.prompt }));
    if (t.documents.length) body.append(el("p", { class: "hint", text: "Documents: " + t.documents.map(d => d.source).join(", ") }));
    body.append(el("h3", { text: "Answer" }), el("pre", { text: t.response }));
  }
  $("#transcript-dialog").showModal();
}
$("#export-csv").addEventListener("click", async () => { const r = await call("export_csv"); if (r.error) toast(r.error.message); else if (r.saved) toast("History exported."); });

/* ---------- savings ---------- */
async function loadSavings() {
  const v = await call("summary", 30);
  if (v.error) { toast(v.error.message); return; }
  const t = v.totals, tally = $("#tally"); tally.replaceChildren();
  const add = (label, value, cls) => tally.append(el("div", { class: cls || "" }, el("dt", { text: label }), el("dd", { text: value })));
  add("Spent (estimated)", money(t.spend));
  add("Input cost saved", money(t.gross_saved), "is-saving");
  add("Tokens removed", num(t.tokens_removed));
  add("Optimized requests", t.optimized + " of " + t.requests);
  drawChart(v.series);
}
function drawChart(series) {
  const svg = $("#chart"), W = 720, H = 220, L = 64, B = 24, T = 10;
  const max = Math.max(0.0001, ...series.map(d => Math.max(Number(d.spend), Number(d.saved))));
  const step = (W - L - 6) / series.length, bw = Math.max(3, step / 2 - 2);
  const y = v => H - B - (H - B - T) * (v / max);
  let out = "";
  for (let g = 0; g <= 2; g++) { const v = max * g / 2, yy = y(v); out += `<line class="axis" x1="${L}" x2="${W}" y1="${yy}" y2="${yy}"/><text x="${L - 6}" y="${yy + 4}" text-anchor="end">${money(v, v === 0 ? 2 : v < 0.01 ? 4 : 2)}</text>`; }
  series.forEach((d, i) => {
    const x = L + i * step + 2, s = Number(d.spend), sv = Number(d.saved);
    out += `<rect class="bar-spend" x="${x}" y="${y(s)}" width="${bw}" height="${H - B - y(s)}" rx="2"><title>${d.day}: spent ${money(s)}</title></rect>`;
    out += `<rect class="bar-saved" x="${x + bw + 1}" y="${y(sv)}" width="${bw}" height="${H - B - y(sv)}" rx="2"><title>${d.day}: saved ${money(sv)}</title></rect>`;
    if (i % 5 === 0) out += `<text x="${x + bw}" y="${H - 6}" text-anchor="middle">${d.day.slice(5)}</text>`;
  });
  svg.innerHTML = out;
}

/* ---------- settings ---------- */
let draft = {};
function markDirty(changes) { Object.assign(draft, changes); $("#save-bar").hidden = Object.keys(draft).length === 0; }
function fillSettings() {
  const s = state.settings; draft = {}; $("#save-bar").hidden = true;
  // keys
  const rows = $("#key-rows"); rows.replaceChildren();
  for (const [id, name] of Object.entries(state.providers)) {
    const k = state.keys[id];
    const input = el("input", { type: "password", placeholder: k.saved ? "Replace key (" + k.masked + ")" : "Paste your " + name + " key", autocomplete: "off", spellcheck: "false", "aria-label": name + " API key" });
    const remember = el("input", { type: "checkbox" }); remember.checked = state.can_remember_keys && s.remember_keys; remember.disabled = !state.can_remember_keys;
    const status = el("span", { class: "status" + (k.saved ? " is-set" : ""), text: k.saved ? "Key added " + k.masked : "No key" });
    const label = id === "GEMINI" ? "Check and save" : "Save key";
    const save = el("button", { type: "button", class: "primary", text: label });
    save.addEventListener("click", async () => {
      if (!input.value.trim()) { input.focus(); return; }
      save.disabled = true; save.textContent = "Checking…";
      const r = await call("set_key", id, input.value, remember.checked, true);
      save.disabled = false; save.textContent = label;
      if (r.error) { status.textContent = r.error.message; status.className = "status"; return; }
      state.keys = r.keys; input.value = "";
      const checked = r.tested && r.tested.checked;
      toast(name + " key " + (checked ? "checked and saved" : "saved") + (r.remembered ? " to Windows Credential Manager." : " for this session.") + (checked ? "" : " It's verified on your first request."));
      fillSettings(); noteModel(); refreshState();
    });
    const actions = el("div", { class: "row-actions" },
      el("label", { class: "toggle" }, remember, el("span", { text: "Remember on this PC" })),
      el("a", { href: "#", text: "Get a key", onclick: e => { e.preventDefault(); call("open_link", id === "GEMINI" ? "gemini_keys" : "inception_keys"); } }));
    if (k.saved) actions.append(el("button", { type: "button", class: "danger", text: "Remove key", onclick: async () => { const r = await call("delete_key", id); state.keys = r.keys; fillSettings(); noteModel(); } }));
    if (state.breakers[id] > 0) actions.append(el("button", { type: "button", class: "ghost", text: "Resume " + name + " now", onclick: async () => { await call("reset_breaker", id); refreshState(); } }));
    rows.append(el("div", { class: "key-row" }, el("div", { class: "key-title" }, el("b", { text: name }), status), el("div", { class: "key-entry" }, input, save), actions));
  }
  // limits & options
  const bind = (sel, key, val, parse) => { const n = $(sel); n.value = val; n.oninput = () => markDirty({ [key]: parse ? parse(n.value) : n.value }); };
  bind("#lim-request", "per_request_usd", s.per_request_usd); bind("#lim-day", "daily_usd", s.daily_usd); bind("#lim-month", "monthly_usd", s.monthly_usd);
  bind("#lim-total", "lifetime_usd", s.lifetime_usd, v => v.trim());
  paintLegacy();
  bind("#opt-max-output", "max_output_tokens", s.max_output_tokens, v => parseInt(v, 10));
  bind("#opt-temperature", "temperature", s.temperature, v => Number(v));
  bind("#opt-system", "system_prompt", s.system_prompt);
  const check = (sel, key) => { const n = $(sel); n.checked = s[key]; n.onchange = () => markDirty({ [key]: n.checked }); };
  check("#opt-optimize", "optimize"); check("#opt-transcripts", "save_transcripts"); check("#opt-updates", "check_updates");
  // paused models
  const paused = $("#paused-models"); paused.replaceChildren();
  state.catalog.filter(x => x.paused).forEach(x => paused.append(el("div", { class: "paused" },
    el("span", { text: "Duplicate removal is paused for " + x.label + " after a token-count mismatch." }),
    el("button", { type: "button", class: "ghost", text: "Turn back on", onclick: async () => { await call("resume_optimization", x.provider, x.model); await refreshState(); fillSettings(); } }))));
  // prices
  $("#price-hint").textContent = "Used for spending limits and estimates. Prism's built-in prices were checked on " + state.prices_checked + ". If your provider charges differently, enter your own.";
  const pr = $("#price-rows"); pr.replaceChildren(el("div", { class: "price-row price-head" }, el("span", { text: "Model" }), el("span", { text: "Input / 1M" }), el("span", { text: "Cached / 1M" }), el("span", { text: "Output / 1M" }), el("span")));
  for (const x of state.catalog) {
    const ins = ["input", "cached_input", "output"].map(f => { const n = el("input", { inputmode: "decimal", "aria-label": x.label + " " + f.replace("_", " ") + " price" }); n.value = x.price[f]; return n; });
    const keyName = x.provider + "/" + x.model;
    const apply = () => { const o = Object.assign({}, state.settings.price_overrides, draft.price_overrides || {}); o[keyName] = { input: ins[0].value, cached_input: ins[1].value, output: ins[2].value }; markDirty({ price_overrides: o }); };
    ins.forEach(n => n.addEventListener("input", apply));
    const reset = x.custom_price ? el("button", { type: "button", class: "ghost", text: "Reset", onclick: () => { const o = Object.assign({}, state.settings.price_overrides, draft.price_overrides || {}); delete o[keyName]; markDirty({ price_overrides: o }); ins.forEach(n => n.disabled = true); } }) : el("span");
    const sub = x.custom_price ? "Your custom price" : x.price.source + (x.upcoming.length ? ". From " + x.upcoming[0].from + ": $" + x.upcoming[0].input + " in / $" + x.upcoming[0].output + " out" : "");
    pr.append(el("div", { class: "price-row" }, el("span", {}, el("b", { text: x.label }), el("br"), el("span", { class: "muted", text: sub })), ...ins, reset));
  }
  $("#about-version").textContent = "SiriusX Prism " + state.display_version + ". Your data stays in " + state.data_folder + ".";
  $("#updates-toggle").hidden = !state.updates_configured; $("#check-updates").hidden = !state.updates_configured;
  if (!state.updates_configured) $("#update-status").textContent = "Update checks aren't set up in this build.";
}
async function paintLegacy() {
  const r = await call("legacy_status"), box = $("#legacy");
  if (r.error) return;
  const carried = Number(r.carried_usd), f = r.found;
  box.hidden = !(carried > 0 || f);
  const parts = [];
  if (carried > 0) parts.push(money(r.carried_usd) + " of earlier SiriusX Prism beta spending is counted in your total.");
  if (f && !f.imported) parts.push("Prism found a beta spending record on this PC with " + money(f.total_usd) + " reserved. Include it so your total limit covers it. The file is only read, never changed.");
  if (!parts.length) parts.push("Spending from the SiriusX Prism betas can count toward your total limit.");
  $("#legacy-text").textContent = parts.join(" ");
  $("#legacy-import").hidden = !(f && !f.imported);
}
async function importLegacy(useFound) {
  const r = await call("import_legacy", useFound);
  if (r.error) { toast(r.error.message); return; }
  if (!r.imported) return;
  toast(Number(r.added_usd) > 0 ? "Added " + money(r.added_usd) + " of earlier spending to your total." : "That spending was already included.");
  paintSpend(r.spend); paintLegacy();
}
$("#legacy-import").addEventListener("click", () => importLegacy(true));
$("#legacy-pick").addEventListener("click", () => importLegacy(false));
$("#discard").addEventListener("click", fillSettings);
$("#save-settings").addEventListener("click", async () => {
  const r = await call("save_settings", draft);
  if (r.error) { toast(r.error.message); return; }
  await refreshState(); fillSettings(); fillModels(); toast("Settings saved.");
});
$("#open-folder").addEventListener("click", () => call("open_data_folder"));
$("#delete-text").addEventListener("click", async () => { if (!confirm("Delete every saved prompt and answer? Costs and counts stay.")) return; await call("delete_transcripts"); toast("Saved prompts and answers deleted."); });
$("#delete-all").addEventListener("click", async () => { if (!confirm("Delete all history, including today's and this month's spending totals? Daily and monthly limits will count from zero. Imported beta spending stays in your total.")) return; await call("delete_everything"); await refreshState(); toast("All history deleted."); });
$("#check-updates").addEventListener("click", checkUpdates);
async function checkUpdates(quiet) {
  const r = await call("check_updates"), out = $("#update-status"); out.replaceChildren();
  if (!r.configured) return;
  if (r.error) { if (quiet !== true) out.textContent = "Couldn't check right now."; return; }
  if (r.update) {
    out.append("Version " + r.latest + " is available. ", el("a", { href: "#", text: "Download", onclick: e => { e.preventDefault(); call("open_link", r.url); } }));
    if (quiet === true) toast("A new version of SiriusX Prism is available — see Settings.");
  } else if (quiet !== true) out.textContent = "You have the latest version.";
}

/* ---------- onboarding ---------- */
let step = 0;
function paintSteps() {
  $$("#welcome-steps > li").forEach((li, i) => { li.classList.toggle("is-current", i === step); li.classList.toggle("is-done", i < step); });
  $("#w-back").hidden = step === 0; $("#w-next").textContent = step === 2 ? "Start using Prism" : "Continue";
}
const wProvider = () => document.querySelector("input[name=w-provider]:checked").value;
$("#w-key-link").addEventListener("click", e => { e.preventDefault(); call("open_link", wProvider() === "GEMINI" ? "gemini_keys" : "inception_keys"); });
$("#w-back").addEventListener("click", () => { step = Math.max(0, step - 1); paintSteps(); });
$("#w-next").addEventListener("click", async () => {
  $("#w-error").textContent = "";
  if (step === 1) {
    const key = $("#w-key").value.trim();
    if (!key) { $("#w-error").textContent = "Paste your API key, or close this window to add it later in Settings."; return; }
    $("#w-next").disabled = true; $("#w-next").textContent = "Checking key…";
    const r = await call("set_key", wProvider(), key, $("#w-remember").checked, true);
    $("#w-next").disabled = false;
    if (r.error) { $("#w-error").textContent = r.error.message; paintSteps(); return; }
    $("#w-key").value = "";
  }
  if (step === 2) {
    const r = await call("save_settings", { onboarded: true, default_provider: wProvider(), daily_usd: $("#w-daily").value, remember_keys: $("#w-remember").checked });
    if (r.error) { $("#w-error").textContent = r.error.message; return; }
    $("#welcome").close(); await refreshState(); fillRoute(); toast("You're set. Write a prompt to begin."); return;
  }
  step += 1; paintSteps();
});
$("#welcome").addEventListener("cancel", async () => { await call("save_settings", { onboarded: true }); });

/* ---------- startup ---------- */
async function refreshState() {
  const s = await call("bootstrap");
  if (s.error) { toast(s.error.message); return; }
  state = s; paintSpend(s.spend); $("#version").textContent = "Version " + s.display_version; noteModel();
}
async function start() {
  api = window.pywebview.api;
  await refreshState();
  if (!state) return;
  fillRoute(); paintDocs();
  if (!state.settings.onboarded) { paintSteps(); $("#welcome").showModal(); }
  if (state.settings.check_updates && state.updates_configured) checkUpdates(true);
  document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !$("#view-compose").hidden) $("#composer").requestSubmit(); });
}
if (window.pywebview && window.pywebview.api && window.pywebview.api.bootstrap) start();
else window.addEventListener("pywebviewready", start, { once: true });
