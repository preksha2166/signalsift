// SignalSift front end. All run state lives in this browser tab (and in localStorage, on this device only).
"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const escRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const KEY = "signalsift.session.v1";
const VIEWS = ["setup", "run", "review", "decide", "report"];
const EV_LABEL = { past_behavior: "past behaviour", current_behavior: "current behaviour", opinion: "opinion", hypothetical: "hypothetical" };
const STANCE = { support: "supports your hypothesis", contradict: "contradicts your hypothesis", neutral: "unrelated to hypothesis" };

const blankUsage = () => ({ calls: 0, prompt_tokens: 0, completion_tokens: 0, total_tokens: 0, retries: 0, fallbacks: 0, models: {} });
let state = freshState();
function freshState() {
  return { view: "setup", interviews: [], results: [], insights: [], themes: [], unclustered: [], strongLeftOut: [], issues: [],
    reviews: {}, usage: blankUsage(), agentSeconds: 0, manual: null, report: "", names: {}, reviewMs: 0, reviewStart: 0,
    focus: 0, tab: "themes", confAfterTouched: false };
}
let ivSeq = 0;

// ------------------------------------------------------------ helpers
function toast(msg, err = false) {
  const t = document.createElement("div"); t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), err ? 6000 : 3200);
}
function disp(text) { // pseudonyms -> real names, for the founder's eyes only
  if (!text || !Object.keys(state.names).length) return text ?? "";
  return String(text).replace(/Participant \d+[a-z]?/g, (p) => state.names[p] || p);
}
const byId = () => Object.fromEntries(state.insights.map((i) => [i.id, i]));
const ivNameOf = (interviewId) => disp(state.results.find((r) => r.interview_id === interviewId)?.interview || interviewId);
const evWeight = (i) => (i.verification === "not_found" || i.by_interviewer) ? 0 : ({ past_behavior: 3, current_behavior: 2, opinion: 1, hypothetical: 1 }[i.evidence_type] || 1);
const review = (id) => (state.reviews[id] ||= { verdict: null, note: "", excluded: {}, challenges: [] });
const needsNote = (th) => th.strength.level === "weak" || th.strength.only_soft_evidence;
const hasHyp = () => $("#hypothesis").value.trim().length > 0;

// ------------------------------------------------------------ transcript parsing (client side)
const INT_LABELS = new Set(["interviewer", "q", "me", "founder", "i", "int", "host", "moderator"]);
const SPEAKER = /^(\s*\[?(?:\d{1,2}:\d{2}(?::\d{2})?\]?\s*)?)([A-Za-z][\w .'-]{0,30}?)(\s*:\s*)(.*)$/;
function parseLines(text, label) {
  const labels = new Set(INT_LABELS); if (label) labels.add(label.toLowerCase());
  const lines = text.split(/\r?\n/);
  const parsed = lines.map((l) => { const m = l.match(SPEAKER); return m && m[2].trim().split(/\s+/).length <= 3 ? m : null; });
  const anyInt = parsed.some((m) => m && labels.has(m[2].trim().toLowerCase()));
  const first = parsed.find(Boolean)?.[2].trim();
  const isInt = (n) => anyInt ? labels.has(n.toLowerCase()) : n === first;
  return { lines, parsed, isInt };
}
function transcriptMeta(text, label) {
  const { parsed, isInt } = parseLines(text, label);
  const turns = parsed.filter(Boolean);
  const speakers = [...new Set(turns.map((m) => m[2].trim()))];
  const words = text.split(/\s+/).filter(Boolean).length;
  return { turns: turns.length, words, interviewer: speakers.filter(isInt), others: speakers.filter((s) => !isInt(s)) };
}
function anonymize(text, k, label) {
  const { lines, parsed, isInt } = parseLines(text, label);
  const map = new Map();
  parsed.forEach((m) => { if (!m) return; const n = m[2].trim();
    if (!isInt(n) && !map.has(n)) map.set(n, map.size === 0 ? `Participant ${k}` : `Participant ${k}${String.fromCharCode(97 + map.size)}`); });
  const repl = [];
  for (const [n, p] of map) { repl.push([n, p]); n.split(/\s+/).filter((t) => t.length >= 3).forEach((t) => repl.push([t, p])); }
  repl.sort((a, b) => b[0].length - a[0].length);
  const out = lines.map((l, i) => {
    const m = parsed[i]; let head = "", body = l;
    if (m) { const n = m[2].trim(); head = m[1] + (map.get(n) || m[2]) + m[3]; body = m[4]; }
    for (const [n, p] of repl) body = body.replace(new RegExp(`\\b${escRe(n)}\\b`, "g"), p);
    body = body.replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "[email]").replace(/\+?\d[\d\s().-]{7,}\d/g, "[phone]");
    return head + body;
  });
  return { text: out.join("\n"), map };
}

// ------------------------------------------------------------ setup view
function addInterview(name = "", text = "", collapsed = false) {
  if (!saveEnabled) { saveEnabled = true; $("#resumeBar").classList.add("hidden"); }
  state.interviews.push({ id: `iv${++ivSeq}`, name: name || `Interview ${state.interviews.length + 1}`, text, collapsed });
  renderInterviews(); save();
}
function renderInterviews() {
  const label = $("#interviewerLabel").value.trim();
  $("#ivCount").textContent = state.interviews.length;
  $("#dropHint").classList.toggle("hidden", state.interviews.length > 0);
  $("#ivList").innerHTML = state.interviews.map((iv) => {
    const m = transcriptMeta(iv.text, label);
    const meta = !iv.text.trim() ? `<p class="iv-meta">Paste a transcript: one speaker turn per line.</p>`
      : m.turns < 3 ? `<p class="iv-meta bad">⚠ Only ${m.turns} speaker turns detected. Check the format (Name: text).</p>`
      : `<p class="iv-meta">${m.words.toLocaleString()} words · ${m.turns} turns · interviewer: <b>${esc(m.interviewer.join(", ") || "?")}</b> · interviewee: <b>${esc(m.others.join(", ") || "?")}</b></p>`;
    return `<div class="iv ${iv.collapsed ? "collapsed" : ""}" data-id="${iv.id}">
      <div class="iv-head"><input class="ivName" value="${esc(iv.name)}" aria-label="Interview name">
        <button class="ghost sm ivToggle" title="Show or hide transcript">${iv.collapsed ? "Edit" : "Hide"}</button>
        <button class="ghost sm ivDel" title="Remove" aria-label="Remove interview">✕</button></div>
      ${meta}
      <textarea class="ivText" rows="6" placeholder="Interviewer: …&#10;Customer: …" aria-label="Transcript">${esc(iv.text)}</textarea>
    </div>`;
  }).join("");
  updateRunSummary();
}
function updateRunSummary() {
  const ivs = state.interviews.filter((iv) => iv.text.trim());
  const words = ivs.reduce((a, iv) => a + iv.text.split(/\s+/).filter(Boolean).length, 0);
  const calls = ivs.reduce((a, iv) => a + Math.max(1, Math.ceil(iv.text.length / 9000)), 0) + (ivs.length ? 1 : 0);
  $("#runSummary").innerHTML = ivs.length
    ? `<b>${ivs.length} interview${ivs.length > 1 ? "s" : ""}</b> · ${words.toLocaleString()} words · ${calls} AI calls · about ${Math.max(1, Math.round(calls * 12 / 60))} min · <b>free</b>`
    : "Add interviews to begin.";
  $("#runBtn").disabled = !ivs.length;
}
$("#ivList").addEventListener("input", (e) => {
  const iv = state.interviews.find((x) => x.id === e.target.closest(".iv").dataset.id);
  if (e.target.classList.contains("ivName")) iv.name = e.target.value;
  if (e.target.classList.contains("ivText")) { iv.text = e.target.value; clearTimeout(iv._t); iv._t = setTimeout(renderMetaOnly, 500); }
  updateRunSummary(); save();
});
function renderMetaOnly() {
  const a = document.activeElement, pos = a?.selectionStart, id = a?.closest?.(".iv")?.dataset.id, isText = a?.classList?.contains("ivText");
  renderInterviews();
  if (id && isText) { const t = $(`.iv[data-id="${id}"] .ivText`); t?.focus(); if (pos != null) t.setSelectionRange(pos, pos); }
}
$("#ivList").addEventListener("click", (e) => {
  const box = e.target.closest(".iv"); if (!box) return;
  const iv = state.interviews.find((x) => x.id === box.dataset.id);
  if (e.target.classList.contains("ivDel")) { state.interviews = state.interviews.filter((x) => x !== iv); renderInterviews(); save(); }
  if (e.target.classList.contains("ivToggle")) { iv.collapsed = !iv.collapsed; renderInterviews(); }
});
$("#addIv").onclick = () => addInterview();
async function addFiles(files) {
  let n = 0;
  for (const f of files) { if (!/\.(txt|md)$/i.test(f.name)) { toast(`Skipped ${f.name}: only .txt or .md`, true); continue; }
    addInterview(f.name.replace(/\.(txt|md)$/i, "").replace(/[_-]+/g, " "), await f.text(), true); n++; }
  if (n) toast(`Added ${n} transcript${n > 1 ? "s" : ""}`);
}
$("#fileIn").onchange = async (e) => { await addFiles(e.target.files); e.target.value = ""; };
const dz = $("#dropZone");
["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
dz.addEventListener("drop", (e) => addFiles(e.dataTransfer.files));
$("#demoBtn").onclick = async () => {
  try {
    const r = await fetch("/api/samples").then((r) => r.json());
    $("#context").value = r.context; $("#hypothesis").value = r.hypothesis;
    state.interviews = []; r.interviews.forEach((iv) => addInterview(iv.name, iv.text, true));
    toast("Demo loaded: 4 synthetic interviews for a fictional startup. Press “Run the agent”.");
    $("#own").scrollIntoView({ behavior: "smooth" });
  } catch { toast("Could not load the demo.", true); }
};
$("#ownBtn").onclick = (e) => { e.preventDefault(); if (!state.interviews.length) addInterview(); $("#own").scrollIntoView({ behavior: "smooth" }); };
$("#interviewerLabel").addEventListener("input", () => { renderInterviews(); save(); });
["context", "hypothesis", "prediction", "decision"].forEach((id) => $("#" + id).addEventListener("input", save));
$("#privacy").addEventListener("change", save);
function bindSlider(id, out, after) { $("#" + id).addEventListener("input", () => { $("#" + out).textContent = $("#" + id).value + "%"; after?.(); save(); }); }
bindSlider("confBefore", "confBeforeOut");
bindSlider("confAfter", "confAfterOut", () => { state.confAfterTouched = true; renderConfDelta(); });

// settings / model
$("#settingsBtn").onclick = () => { const p = $("#settings"); p.classList.toggle("hidden"); $("#settingsBtn").setAttribute("aria-expanded", !p.classList.contains("hidden")); };
$("#ownKey").value = sessionStorage.getItem("ownKey") || "";
$("#ownKey").oninput = (e) => sessionStorage.setItem("ownKey", e.target.value.trim());
fetch("/api/health").then((r) => r.json()).then((h) => {
  $("#modelPill").textContent = h.model.split("/").pop() + " · free";
  $("#modelInfo").innerHTML = `Model: <b>${esc(h.model)}</b> (backup: ${esc(h.fallback_model)}) via <code>${esc(h.provider_url)}</code>. ` +
    (h.server_key ? "A shared demo key is configured." : "<b>No server key set: paste your own free key below.</b>");
  if (!h.server_key) $("#settings").classList.remove("hidden");
}).catch(() => { $("#modelPill").textContent = "offline"; $("#modelInfo").textContent = "Server not reachable."; });

// ------------------------------------------------------------ navigation
function show(view, persist = true) {
  state.view = view;
  VIEWS.forEach((v) => $(`#view-${v}`).classList.toggle("hidden", v !== view));
  $$("#stepper li").forEach((li) => { const i = VIEWS.indexOf(li.dataset.step), c = VIEWS.indexOf(view); li.className = i === c ? "on" : i < c ? "done" : ""; });
  if (view === "review" && !state.reviewStart) state.reviewStart = Date.now();
  window.scrollTo(0, 0);
  if (persist) save();
}
$("#homeLink").onclick = (e) => { e.preventDefault(); if (state.view !== "run") show("setup"); };

// ------------------------------------------------------------ API
async function api(path, body) {
  const headers = { "Content-Type": "application/json" };
  const k = sessionStorage.getItem("ownKey"); if (k) headers["X-LLM-Key"] = k;
  const r = await fetch(path, { method: "POST", headers, body: JSON.stringify(body) });
  if (!r.ok) { let msg = `${r.status}`; try { const d = await r.json(); msg = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail); } catch {} throw new Error(msg); }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r.text();
}
function addUsage(u) {
  for (const k of ["calls", "prompt_tokens", "completion_tokens", "total_tokens", "retries", "fallbacks"]) state.usage[k] += u[k] || 0;
  for (const [m, n] of Object.entries(u.models || {})) state.usage.models[m] = (state.usage.models[m] || 0) + n;
}

// ------------------------------------------------------------ run the agent
function logStep(text) {
  const li = document.createElement("li"); li.className = "doing";
  li.innerHTML = `<span class="ic"></span><div><div>${esc(text)}</div><div class="det"></div></div>`;
  $("#log").appendChild(li);
  return { ok: (d) => { li.className = "ok"; li.querySelector(".det").textContent = d || ""; },
           fail: (d) => { li.className = "fail"; li.querySelector(".det").textContent = d || ""; } };
}
$("#runBtn").onclick = async () => {
  const ivs = state.interviews.filter((iv) => iv.text.trim());
  if (!ivs.length) return toast("Add at least one interview, or load the demo.", true);
  const label = $("#interviewerLabel").value.trim(), privacy = $("#privacy").checked;
  Object.assign(state, { results: [], insights: [], themes: [], issues: [], reviews: {}, report: "", names: {}, usage: blankUsage(),
    unclustered: [], strongLeftOut: [], reviewStart: 0, reviewMs: 0, focus: 0, tab: "themes", confAfterTouched: false });
  $("#log").innerHTML = ""; $("#runError").classList.add("hidden"); $("#runProgress").style.width = "3%";
  show("run");
  const t0 = performance.now();
  const tick = setInterval(() => { $("#timer").textContent = ((performance.now() - t0) / 1000).toFixed(1) + "s"; }, 100);
  const context = $("#context").value.trim(), hypothesis = $("#hypothesis").value.trim();
  const total = ivs.length + 1; let done = 0;
  const bump = () => { done++; $("#runProgress").style.width = Math.round(100 * done / total) + "%"; };
  try {
    if (privacy) logStep("Privacy mode: replacing names, emails and phone numbers in your browser").ok("Nothing identifying is sent to the AI");
    for (const [k, iv] of ivs.entries()) {
      let sendName = iv.name, sendText = iv.text;
      if (privacy) { const a = anonymize(iv.text, k + 1, label); sendText = a.text; sendName = `Participant ${k + 1}`;
        state.names[sendName] = iv.name; for (const [real, p] of a.map) if (p !== sendName) state.names[p] = `${iv.name} (${real})`; }
      const s = logStep(`Reading “${iv.name}”: pains, workarounds and spending, each with a quote`);
      try {
        const r = await api("/api/extract", { interview: { id: iv.id, name: sendName, text: sendText }, context, interviewer_label: label });
        addUsage(r.usage); r.raw_id = iv.id; state.results.push(r); state.insights.push(...r.insights);
        state.issues.push(...r.interviewer_issues.map((x) => ({ ...x, interview: sendName, raw_id: iv.id })));
        const v = r.insights.filter((i) => i.verification === "verified").length;
        const bad = r.insights.filter((i) => i.verification === "not_found" || i.by_interviewer).length;
        s.ok(`${r.insights.length} insights · ${v} quotes verified word-for-word · ${bad} unsupported · ${r.interviewer_issues.length} leading questions`);
      } catch (e) { s.fail(e.message); }
      bump();
    }
    if (!state.insights.length) throw new Error("No insights were extracted. Check the transcript format, or the API key in Settings.");
    const words = state.results.reduce((a, r) => a + r.words, 0);
    const s2 = logStep("Comparing interviews: themes, supporting and contradicting evidence, devil's advocate");
    const th = await api("/api/themes", { insights: state.insights, context, hypothesis, total_interviews: state.results.length, words });
    addUsage(th.usage); bump();
    Object.assign(state, { themes: th.themes, unclustered: th.unclustered, strongLeftOut: th.strong_left_out || [], manual: th.manual_estimate });
    s2.ok(`${th.themes.length} themes · ${th.themes.reduce((a, t) => a + t.contradicting_ids.length, 0)} contradicting quotes found · ${th.unclustered.length} insights left over (shown to you)`);
    logStep("Scoring evidence in code: people × evidence type, contradictions subtract").ok("No AI involved in scoring");
    state.agentSeconds = Math.round((performance.now() - t0) / 1000);
    clearInterval(tick);
    setTimeout(() => { renderReview(); show("review"); }, 600);
  } catch (e) {
    clearInterval(tick);
    const box = $("#runError"); box.classList.remove("hidden");
    box.innerHTML = `${esc(e.message)}<div style="margin-top:.5rem"><button class="ghost sm" id="errBack">← Back to interviews</button></div>`;
    $("#errBack").onclick = () => show("setup");
  }
};

// ------------------------------------------------------------ REVIEW (human checkpoint)
function renderReview() {
  const m = state.manual?.total || 0;
  $("#stats").innerHTML = `
    <div class="stat"><b>${state.themes.length}</b><span>themes to judge</span></div>
    <div class="stat"><b>${state.agentSeconds}s</b><span>agent time</span></div>
    <div class="stat" title="Estimate: ${esc(JSON.stringify(state.manual))}"><b>~${m} min</b><span>by hand (est.)</span></div>
    <div class="stat"><b>${state.usage.total_tokens.toLocaleString()}</b><span>tokens · ${state.usage.calls} calls · free</span></div>`;
  const h = $("#hypothesis").value.trim();
  $("#hypReminder").innerHTML = (h ? `<b>Your hypothesis:</b> ${esc(h)} <em>Does the evidence below actually support it?</em>` : "") +
    (state.strongLeftOut.length ? `<div class="leftout">⚠ ${state.strongLeftOut.length} piece(s) of behaviour-based evidence (the strongest kind) fit none of the themes. See <a href="#" id="toLeftOut">Interviews &amp; technique</a> before you decide.</div>` : "");
  $("#toLeftOut")?.addEventListener("click", (e) => { e.preventDefault(); setTab("interviews"); });
  $("#tabThemesCount").textContent = state.themes.length;
  $("#tabIssuesCount").textContent = state.issues.length || "";
  renderThemes(); renderMatrix(); renderInterviewCards(); updateProgress(); setTab(state.tab, false);
}
function setTab(tab, scroll = true) {
  state.tab = tab;
  $$(".tab").forEach((b) => { b.classList.toggle("on", b.dataset.tab === tab); b.setAttribute("aria-selected", b.dataset.tab === tab); });
  $$(".tabpanel").forEach((p) => p.classList.toggle("hidden", p.id !== `tab-${tab}`));
  if (scroll) $(".tabs").scrollIntoView({ behavior: "smooth", block: "start" });
}
$$(".tab").forEach((b) => b.onclick = () => setTab(b.dataset.tab, false));

function quoteLi(i, th, excluded) {
  return `<li class="${excluded ? "excluded" : ""}">
    <input type="checkbox" ${excluded ? "" : "checked"} data-theme="${th.id}" data-ins="${i.id}" class="exToggle" title="Use this quote as evidence" aria-label="Use this quote">
    <div><div class="q">“${esc(disp(i.quote))}”</div>
      <div class="meta"><span class="chip ${i.verification}">${{ verified: "✓ verified", close: "≈ near match", not_found: "✕ not in transcript" }[i.verification]}</span>
        <span class="chip ${i.evidence_type}">${EV_LABEL[i.evidence_type]}</span>
        ${esc(ivNameOf(i.interview_id))}${i.line ? `, line ${i.line}` : ""} · ${esc(i.kind)} · intensity ${i.intensity}/5
        ${i.line ? `· <button class="linkbtn ctxBtn" data-ins="${i.id}">see in context</button>` : ""}</div>
      ${i.reasoning ? `<div class="meta">Why it matters: ${esc(disp(i.reasoning))}</div>` : ""}
      ${i.warnings.map((w) => `<div class="warn">⚠ ${esc(w)}</div>`).join("")}</div></li>`;
}
function sideQuotes(ids, ins) {
  return ids.map((x) => ins[x] ? `“${esc(disp(ins[x].quote).slice(0, 110))}” <span class="muted">${esc(ivNameOf(ins[x].interview_id))}</span>` : "").filter(Boolean).join("<br>")
    || "<span class='muted'>nothing in the interviews</span>";
}
function renderThemes() {
  const ins = byId();
  $("#themeNav").innerHTML = `<div class="muted small" style="padding:.2rem .5rem .4rem">Themes · press <kbd>J</kbd>/<kbd>K</kbd></div>` +
    state.themes.map((th, n) => `<a href="#${th.id}" data-idx="${n}" class="${n === state.focus ? "focus" : ""}">
      <span class="st ${state.reviews[th.id]?.verdict || ""}"></span><span>${esc(disp(th.title))}</span><span class="sc">${th.strength.score}</span></a>`).join("");
  $("#themes").innerHTML = state.themes.map((th, n) => {
    const r = state.reviews[th.id] || {}, s = th.strength;
    const sup = th.insight_ids.map((iid) => ins[iid] && quoteLi(ins[iid], th, r.excluded?.[iid])).join("");
    const contra = (th.contradicting_ids || []).map((iid) => ins[iid]).filter(Boolean).map((i) =>
      `<div class="contra">“${esc(disp(i.quote))}” <span class="muted">(${esc(ivNameOf(i.interview_id))}, line ${i.line ?? "?"})</span>
       ${i.line ? `<button class="linkbtn ctxBtn" data-ins="${i.id}">see in context</button>` : ""}</div>`).join("");
    const chals = (r.challenges || []).map((c) => `<div class="chal-item">
        <div class="you">${esc(c.challenge)}</div><div class="bot">${esc(disp(c.response))}</div>
        <div class="sides"><div><b>Backs your challenge</b>${sideQuotes(c.agrees_ids, ins)}</div><div><b>Goes against it</b>${sideQuotes(c.disagrees_ids, ins)}</div></div>
        ${c.missing ? `<div class="missing">Missing: ${esc(disp(c.missing))}</div>` : ""}</div>`).join("");
    const noteMissing = r.verdict === "accept" && needsNote(th) && !(r.note || "").trim();
    return `<article class="theme ${r.verdict || ""} ${n === state.focus ? "focus" : ""}" id="${th.id}" data-idx="${n}">
      <div class="theme-head">
        <span class="badge b-${s.level}">${s.level} evidence · ${s.score}/100</span>
        ${hasHyp() ? `<span class="badge b-${th.stance}">${STANCE[th.stance] || th.stance}</span>` : ""}
        ${s.only_soft_evidence ? `<span class="badge b-soft">opinions / hypotheticals only</span>` : ""}
        <h3>${esc(disp(th.title))}</h3>
        <p class="claim">${esc(disp(th.claim))}</p>
        <div class="meter ${s.level}"><i style="width:${s.score}%"></i></div>
        <div class="breakdown">Scored by code: ${esc(s.breakdown)}</div>
      </div>
      <div class="theme-body">
        <div class="why"><b>Why the agent grouped these</b>${esc(disp(th.reasoning))}</div>
        <div class="counter"><b>Devil's advocate: what weakens this</b>${esc(disp(th.counter_evidence))}${contra}</div>
        ${th.next_question ? `<div class="next">🔎 Question to test it next time: <em>${esc(disp(th.next_question))}</em></div>` : ""}
        <div class="ev-title">Supporting evidence (${th.insight_ids.length}): untick anything you don't trust</div>
        <ul class="ev">${sup}</ul>
        <div class="chal"><b>Disagree? Challenge the agent</b>
          <form class="chal-form" data-theme="${th.id}"><input class="chal-in" maxlength="600" placeholder="e.g. Tom is an outlier: he works with publishers, not small clients." aria-label="Your challenge">
          <button class="ghost sm" type="submit">Challenge</button></form>${chals}</div>
      </div>
      <div class="verdict">
        <span class="muted small">Your call:</span>
        ${[["accept", "Accept", "A"], ["needs_evidence", "Needs more evidence", "N"], ["reject", "Reject", "R"]].map(([v, l, k]) =>
          `<button class="vbtn ${r.verdict === v ? "sel-" + v : ""}" data-theme="${th.id}" data-v="${v}">${l}<kbd>${k}</kbd></button>`).join("")}
        <div class="note-wrap">
          ${noteMissing ? `<div class="note-req">This theme rests on weak or soft evidence. Write why you accept it anyway.</div>` : ""}
          <textarea class="note" data-theme="${th.id}" rows="2" placeholder="Your note: what do you believe, and why? (required to accept weak evidence)">${esc(r.note || "")}</textarea>
        </div>
      </div></article>`;
  }).join("") || `<div class="card">No themes were proposed. Go back and add more interviews.</div>`;
}
function focusTheme(n, scroll = true) {
  if (!state.themes.length) return;
  state.focus = Math.max(0, Math.min(state.themes.length - 1, n));
  $$(".theme").forEach((el) => el.classList.toggle("focus", +el.dataset.idx === state.focus));
  $$("#themeNav a").forEach((el) => el.classList.toggle("focus", +el.dataset.idx === state.focus));
  if (scroll) $(`#${state.themes[state.focus].id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
}
function setVerdict(tid, v) {
  const r = review(tid); r.verdict = r.verdict === v ? null : v;
  renderThemes(); renderMatrix(); updateProgress(); save();
  const th = state.themes.find((t) => t.id === tid);
  if (r.verdict === "accept" && needsNote(th) && !(r.note || "").trim()) $(`.note[data-theme="${tid}"]`)?.focus();
}
$("#themes").addEventListener("click", (e) => {
  const b = e.target.closest(".vbtn"); if (b) return setVerdict(b.dataset.theme, b.dataset.v);
  const c = e.target.closest(".ctxBtn"); if (c) return openContext(byId()[c.dataset.ins]);
  const card = e.target.closest(".theme"); if (card) focusTheme(+card.dataset.idx, false);
});
$("#themeNav").addEventListener("click", (e) => { const a = e.target.closest("a"); if (!a) return; e.preventDefault(); focusTheme(+a.dataset.idx); });
$("#themes").addEventListener("change", (e) => {
  if (!e.target.classList.contains("exToggle")) return;
  review(e.target.dataset.theme).excluded[e.target.dataset.ins] = !e.target.checked;
  e.target.closest("li").classList.toggle("excluded", !e.target.checked); renderMatrix(); save();
});
$("#themes").addEventListener("input", (e) => {
  if (!e.target.classList.contains("note")) return;
  review(e.target.dataset.theme).note = e.target.value; updateProgress(); save();
  if (e.target.value.trim()) e.target.closest(".theme").querySelector(".note-req")?.remove();
});
$("#themes").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target, input = form.querySelector(".chal-in"), text = input.value.trim(), btn = form.querySelector("button");
  if (text.length < 3) return toast("Write your challenge first.", true);
  const th = state.themes.find((t) => t.id === form.dataset.theme);
  btn.disabled = true; btn.textContent = "Checking the evidence…";
  try {
    const r = await api("/api/challenge", { theme: { title: th.title, claim: th.claim, insight_ids: th.insight_ids, contradicting_ids: th.contradicting_ids },
      challenge: text, insights: state.insights, context: $("#context").value.trim() });
    addUsage(r.usage); review(th.id).challenges.push(r); renderThemes(); save();
  } catch (err) { toast(err.message, true); btn.disabled = false; btn.textContent = "Challenge"; }
});

function renderMatrix() {
  const ins = byId(), cols = state.results;
  if (!state.themes.length) { $("#matrix").innerHTML = ""; return; }
  const head = `<tr><th></th>${cols.map((c) => `<th title="${esc(disp(c.interview))}">${esc(disp(c.interview).replace(/^\d+\s*/, ""))}</th>`).join("")}</tr>`;
  const rows = state.themes.map((th, n) => {
    const r = state.reviews[th.id] || {};
    const cells = cols.map((c) => {
      const sup = th.insight_ids.map((x) => ins[x]).filter((i) => i && i.interview_id === c.interview_id && !r.excluded?.[i.id] && evWeight(i) > 0);
      const con = (th.contradicting_ids || []).map((x) => ins[x]).filter((i) => i && i.interview_id === c.interview_id);
      const best = Math.max(0, ...sup.map(evWeight));
      const tip = [...sup.map((i) => `+ “${disp(i.quote)}”`), ...con.map((i) => `− “${disp(i.quote)}”`)].join("\n") || "Nothing on this theme";
      return `<td><i class="cell ${best ? "s" + best : ""} ${con.length ? "x" : ""}" title="${esc(tip)}">${con.length ? "✕" : ""}</i></td>`;
    }).join("");
    return `<tr><td class="tname" data-idx="${n}"><span class="badge b-${th.strength.level}">${th.strength.score}</span> ${esc(disp(th.title))}</td>${cells}</tr>`;
  }).join("");
  $("#matrix").innerHTML = `<table class="matrix"><thead>${head}</thead><tbody>${rows}</tbody></table>`;
}
$("#matrix").addEventListener("click", (e) => { const t = e.target.closest(".tname"); if (!t) return; setTab("themes", false); focusTheme(+t.dataset.idx); });

function renderInterviewCards() {
  const ins = byId();
  $("#ivCards").innerHTML = state.results.map((r) => {
    const st = r.stats || {}, share = Math.round((st.interviewer_talk_share || 0) * 100);
    const issues = state.issues.filter((i) => i.raw_id === r.raw_id);
    const v = r.insights.filter((i) => i.verification === "verified").length;
    const talkNote = share > 33 ? `<span class="muted small">You talked ${share}% of the time. Aim for under a third.</span>` : `<span class="muted small">Good: the customer did most of the talking.</span>`;
    return `<section class="card"><h3>${esc(disp(r.interview))}</h3>
      <div class="muted small">Talk time: you ${share}% · customer ${100 - share}%</div>
      <div class="talk"><span class="i" style="width:${share}%"></span><span class="c" style="width:${100 - share}%"></span></div>${talkNote}
      <div class="kv"><span>Insights found / quotes verified</span><b>${r.insights.length} / ${v}</b>
        <span>Questions about the past</span><b>${st.past_questions ?? "?"}</b>
        <span>Future / hypothetical questions</span><b>${st.future_questions ?? "?"}</b>
        <span>Leading questions flagged</span><b>${issues.length}</b></div>
      <ul class="plain">${issues.map((i) => `<li><div class="qq">“${esc(disp(i.question))}”</div><div class="adv">line ${i.line} · <b>${esc(i.issue)}</b> · ${esc(i.advice)}</div></li>`).join("") || `<li class="muted">No leading questions detected.</li>`}</ul>
    </section>`;
  }).join("");
  $("#unclustered").innerHTML = state.unclustered.map((id) => { const i = ins[id]; if (!i) return "";
    return `<li><span class="chip ${i.evidence_type}">${EV_LABEL[i.evidence_type]}</span> “${esc(disp(i.quote))}” <span class="muted">(${esc(ivNameOf(i.interview_id))}, line ${i.line ?? "?"})</span>
      ${i.line ? `<button class="linkbtn ctxBtn2" data-ins="${i.id}">see in context</button>` : ""}</li>`; }).join("")
    || `<li class="muted">Every insight was placed in a theme.</li>`;
}
$("#unclustered").addEventListener("click", (e) => { const c = e.target.closest(".ctxBtn2"); if (c) openContext(byId()[c.dataset.ins]); });

function updateProgress() {
  const n = state.themes.length, done = state.themes.filter((t) => state.reviews[t.id]?.verdict).length;
  const blocked = state.themes.filter((t) => state.reviews[t.id]?.verdict === "accept" && needsNote(t) && !(state.reviews[t.id].note || "").trim());
  $("#reviewBar").style.width = n ? Math.round(100 * done / n) + "%" : "0";
  $("#reviewProgress").textContent = done < n ? `${done} of ${n} themes decided` : blocked.length ? "Add a note to the weak theme(s) you accepted" : "All themes decided";
  $("#toDecide").disabled = done < n || blocked.length > 0;
}
$("#toDecide").onclick = () => { renderDecide(); show("decide"); };

function openContext(i) {
  if (!i) return;
  const res = state.results.find((r) => r.interview_id === i.interview_id);
  const iv = state.interviews.find((x) => x.id === res?.raw_id);
  if (!iv) return toast("The original transcript is no longer loaded.", true);
  $("#ctxTitle").textContent = `${iv.name}, line ${i.line}`;
  $("#ctxBody").innerHTML = iv.text.split(/\r?\n/).map((l, n) => {
    const t = `${String(n + 1).padStart(3)}  ${esc(l)}`; return n + 1 === i.line ? `<mark id="hl">${t}</mark>` : t; }).join("\n");
  $("#ctxDialog").showModal(); document.getElementById("hl")?.scrollIntoView({ block: "center" });
}
$("#ctxClose").onclick = () => $("#ctxDialog").close();

// ------------------------------------------------------------ DECIDE: bias check (deterministic)
function biasMirror() {
  const out = [], T = state.themes, R = (t) => state.reviews[t.id] || {};
  const names = (arr) => arr.map((t) => `“${disp(t.title)}”`).join(", ");
  const b = +$("#confBefore").value, a = +$("#confAfter").value;
  if (hasHyp()) {
    const weakSup = T.filter((t) => R(t).verdict === "accept" && t.stance === "support" && t.strength.level === "weak");
    if (weakSup.length) out.push(["warn", `You accepted ${weakSup.length} weak theme(s) that agree with your hypothesis: ${names(weakSup)}. Would you have accepted them if they disagreed?`, weakSup[0]]);
    const rejCon = T.filter((t) => R(t).verdict === "reject" && t.stance === "contradict" && t.strength.level !== "weak");
    if (rejCon.length) out.push(["warn", `You rejected ${rejCon.length} theme(s) that contradict your hypothesis although their evidence is ${rejCon.map((t) => t.strength.level).join("/")}: ${names(rejCon)}.`, rejCon[0]]);
    const exCount = (stance) => T.filter((t) => t.stance === stance).reduce((n, t) => n + Object.values(R(t).excluded || {}).filter(Boolean).length, 0);
    const exC = exCount("contradict"), exS = exCount("support");
    if (exC > exS) out.push(["warn", `You unticked ${exC} quote(s) from themes that challenge your hypothesis, and ${exS} from themes that support it.`]);
    const accCon = T.filter((t) => R(t).verdict === "accept" && t.stance === "contradict");
    if (state.confAfterTouched && accCon.length && a > b) out.push(["warn", `Your confidence went up (${b}% → ${a}%) even though you accepted ${accCon.length} theme(s) that contradict your hypothesis.`]);
    const strongCon = T.filter((t) => t.stance === "contradict" && t.strength.level === "strong");
    if (strongCon.length && a >= b) out.push(["info", `There is strong evidence against your hypothesis (${names(strongCon)}), and your confidence has not gone down.`, strongCon[0]]);
  } else out.push(["info", "You didn't state a hypothesis, so the agent couldn't check whether you favour evidence that agrees with you. Add one next round."]);
  const ignored = T.filter((t) => R(t).verdict === "accept" && (R(t).challenges || []).some((c) => c.disagrees_ids.length && !c.agrees_ids.length));
  if (ignored.length) out.push(["info", `For ${names(ignored)} you challenged the agent, the interviews didn't back your challenge, and you accepted the theme anyway. Fine, if your note explains why.`, ignored[0]]);
  if (state.strongLeftOut.length) out.push(["info", `${state.strongLeftOut.length} behaviour-based quote(s) fit no theme. Did you read them in “Interviews & technique”?`]);
  const single = T.filter((t) => R(t).verdict === "accept" && t.strength.interviewees <= 1);
  if (single.length) out.push(["warn", `${names(single)} rests on a single interviewee.`, single[0]]);
  if (!out.some((o) => o[0] === "warn")) out.unshift(["ok", "No obvious signs of confirmation bias in your choices."]);
  return out;
}
function renderDecide() {
  if (!state.confAfterTouched) { $("#confAfter").value = $("#confBefore").value; $("#confAfterOut").textContent = $("#confAfter").value + "%"; }
  renderMirror(); renderConfDelta();
  const pred = $("#prediction").value.trim();
  const top = [...state.themes].sort((a, b) => b.strength.score - a.strength.score);
  const verdictLabel = { accept: "accepted", reject: "rejected", needs_evidence: "need more evidence" };
  const sup = state.themes.filter((t) => t.stance === "support"), con = state.themes.filter((t) => t.stance === "contradict");
  $("#predCompare").innerHTML = `
    <div class="muted small">You predicted, before seeing anything:</div>
    ${pred ? `<div class="pred">${esc(pred)}</div>` : `<div class="pred muted">You skipped the prediction. Try it next round: it is the easiest way to spot hindsight bias.</div>`}
    <div class="muted small">What the evidence shows (strongest first):</div>
    <ul class="found">${top.map((t) => `<li><span class="badge b-${t.strength.level}">${t.strength.score}</span> ${esc(disp(t.title))} <span class="muted">· you said: ${verdictLabel[state.reviews[t.id]?.verdict] || "?"}</span></li>`).join("")}</ul>
    ${hasHyp() ? `<p class="muted small">${sup.length} theme(s) support your hypothesis, ${con.length} contradict it.</p>` : ""}`;
  updateReportBtn();
}
function renderMirror() {
  $("#mirror").innerHTML = biasMirror().map(([kind, text, th]) => `<li class="${kind}"><span class="ico">${{ warn: "!", ok: "✓", info: "i" }[kind]}</span>
    <div>${esc(text)} ${th ? `<button class="linkbtn revisit" data-id="${th.id}">Revisit</button>` : ""}</div></li>`).join("");
}
$("#mirror").addEventListener("click", (e) => { const b = e.target.closest(".revisit"); if (!b) return;
  show("review"); setTab("themes", false); focusTheme(state.themes.findIndex((t) => t.id === b.dataset.id)); });
function renderConfDelta() {
  const b = +$("#confBefore").value, a = +$("#confAfter").value, d = a - b;
  $("#confDelta").textContent = `Before: ${b}%. ${d === 0 ? "Unchanged." : d > 0 ? `Up ${d} points.` : `Down ${-d} points.`}`;
  if (state.view === "decide") renderMirror();
}
function updateReportBtn() { $("#reportBtn").disabled = $("#decision").value.trim().length < 10; }
$("#decision").addEventListener("input", updateReportBtn);
$("#backToReview").onclick = () => show("review");

// ------------------------------------------------------------ REPORT
function renderSavings() {
  const manual = state.manual?.total || 0, reviewMin = Math.max(1, Math.round(state.reviewMs / 60000)), used = state.agentSeconds / 60 + reviewMin;
  $("#savings").innerHTML = `
    <div><b>~${manual} min</b><span>estimated by hand</span></div>
    <div><b>${Math.max(1, Math.round(used))} min</b><span>with SignalSift: agent ${state.agentSeconds}s + your review ${reviewMin} min (measured)</span></div>
    <div><b>${used ? Math.max(1, Math.round(manual / used)) : "?"}× faster</b><span>and every claim is traceable to a quote</span></div>
    <div><b>${state.usage.total_tokens.toLocaleString()}</b><span>tokens on a free tier · ${state.usage.calls} calls</span></div>`;
}
$("#reportBtn").onclick = async () => {
  if (state.reviewStart) state.reviewMs = Date.now() - state.reviewStart;
  const notes = biasMirror().filter((x) => x[0] !== "ok").map((x) => x[1]);
  const reviewMin = Math.max(1, Math.round(state.reviewMs / 60000));
  try {
    state.report = await api("/api/report", {
      context: $("#context").value.trim(), hypothesis: $("#hypothesis").value.trim(), decision: $("#decision").value.trim(),
      themes: state.themes, insights: state.insights, reviews: state.reviews, usage: state.usage, names: state.names,
      interviewer_issues: state.issues, interviews: state.results.map((r) => r.interview),
      stats: state.results.map((r) => ({ ...(r.stats || {}), interview: r.interview })),
      reflection: { confidence_before: +$("#confBefore").value, confidence_after: +$("#confAfter").value, notes, prediction: $("#prediction").value.trim() },
      timing: { agent_seconds: state.agentSeconds, review_minutes: reviewMin, manual_minutes: state.manual?.total || 0 },
    });
    renderSavings();
    $("#reportOut").innerHTML = mdToHtml(state.report);
    show("report");
  } catch (e) { toast(e.message, true); }
};
$("#backDecide").onclick = () => show("decide");
$("#copyMd").onclick = async () => { try { await navigator.clipboard.writeText(state.report); toast("Markdown copied"); } catch { toast("Copy failed: use Download instead.", true); } };
$("#printBtn").onclick = () => window.print();
$("#dlMd").onclick = () => download("customer-discovery-synthesis.md", state.report, "text/markdown");
$("#newRound").onclick = () => {
  if (!confirm("Start a new round? This clears the current session (download the report first).")) return;
  const keep = { context: $("#context").value, hypothesis: $("#hypothesis").value };
  state = freshState(); localStorage.removeItem(KEY);
  ["prediction", "decision"].forEach((id) => $("#" + id).value = "");
  $("#context").value = keep.context; $("#hypothesis").value = keep.hypothesis;
  renderInterviews(); show("setup");
};
function download(name, text, type) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function mdToHtml(md) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|[\s(])_(.+?)_(?=[\s.,)]|$)/g, "$1<em>$2</em>");
  let html = "", list = [], table = null;
  const closeLists = (to = 0) => { while (list.length > to) html += `</${list.pop()}>`; };
  const flushTable = () => { if (!table) return; html += `<table><thead><tr>${table[0].map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>` +
    table.slice(1).map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("") + "</tbody></table>"; table = null; };
  for (const raw of md.split("\n")) {
    if (/^\|.*\|$/.test(raw.trim())) { closeLists(); if (/^\|[\s|:-]+\|$/.test(raw.trim())) continue;
      (table ||= []).push(raw.trim().slice(1, -1).split("|").map((c) => c.trim())); continue; }
    flushTable();
    const ul = raw.match(/^(\s*)- (.*)$/), ol = raw.match(/^(\d+)\. (.*)$/);
    if (ul) { const depth = ul[1].length >= 2 ? 2 : 1; if (list[0] === "ol") closeLists();
      while (list.length < depth) { html += "<ul>"; list.push("ul"); } closeLists(depth); html += `<li>${inline(ul[2])}</li>`; continue; }
    if (ol) { if (list[0] !== "ol") { closeLists(); html += "<ol>"; list.push("ol"); } html += `<li>${inline(ol[2])}</li>`; continue; }
    closeLists();
    const h = raw.match(/^(#{1,3}) (.*)$/);
    if (h) html += `<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`; else if (raw.trim()) html += `<p>${inline(raw)}</p>`;
  }
  flushTable(); closeLists(); return html;
}

// ------------------------------------------------------------ keyboard shortcuts
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName) || $("dialog[open]")) return;
  if (e.key === "?") { e.preventDefault(); $("#helpDialog").showModal(); return; }
  if (state.view !== "review") return;
  const th = state.themes[state.focus], k = e.key.toLowerCase();
  if (k === "1" || k === "2" || k === "3") return setTab(["themes", "matrix", "interviews"][+k - 1], false);
  if (state.tab !== "themes") return;
  if (k === "j") focusTheme(state.focus + 1);
  else if (k === "k") focusTheme(state.focus - 1);
  else if (th && k === "a") setVerdict(th.id, "accept");
  else if (th && k === "n") setVerdict(th.id, "needs_evidence");
  else if (th && k === "r") setVerdict(th.id, "reject");
  else if (th && k === "c") { e.preventDefault(); $(`#${th.id} .chal-in`)?.focus(); }
});
$("#helpBtn").onclick = () => $("#helpDialog").showModal();
$("#helpClose").onclick = () => $("#helpDialog").close();

// ------------------------------------------------------------ autosave / resume / export
const FORM = ["context", "hypothesis", "interviewerLabel", "prediction", "decision", "confBefore", "confAfter"];
function snapshot() {
  const form = Object.fromEntries(FORM.map((id) => [id, $("#" + id).value])); form.privacy = $("#privacy").checked;
  return { v: 1, savedAt: new Date().toISOString(), form, state: { ...state, interviews: state.interviews.map(({ _t, ...iv }) => iv) } };
}
let saveTimer, saveEnabled = false;
function save() { if (!saveEnabled) return; clearTimeout(saveTimer); saveTimer = setTimeout(() => { try { localStorage.setItem(KEY, JSON.stringify(snapshot())); } catch {} }, 400); }
function restore(snap) {
  if (!snap || snap.v !== 1 || !snap.state) throw new Error("Not a SignalSift session file.");
  state = { ...freshState(), ...snap.state };
  ivSeq = Math.max(0, ...state.interviews.map((iv) => +String(iv.id).replace(/\D/g, "") || 0));
  for (const id of FORM) if (snap.form?.[id] != null) $("#" + id).value = snap.form[id];
  $("#privacy").checked = snap.form?.privacy !== false;
  $("#confBeforeOut").textContent = $("#confBefore").value + "%"; $("#confAfterOut").textContent = $("#confAfter").value + "%";
  renderInterviews();
  let view = state.view === "run" ? "setup" : state.view;
  if (state.themes.length) renderReview(); else if (view !== "setup") view = "setup";
  if (view === "decide") renderDecide();
  if (view === "report") { if (state.report) { $("#reportOut").innerHTML = mdToHtml(state.report); renderSavings(); } else { renderDecide(); view = "decide"; } }
  saveEnabled = true; show(view);
}
$("#exportSession").onclick = () => download(`signalsift-session-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(snapshot(), null, 1), "application/json");
$("#importSession").onchange = async (e) => {
  try { restore(JSON.parse(await e.target.files[0].text())); $("#resumeBar").classList.add("hidden"); toast("Session imported"); } catch (err) { toast(err.message, true); }
  e.target.value = "";
};
$("#clearSession").onclick = () => { localStorage.removeItem(KEY); toast("Saved session cleared from this browser"); };

(function init() {
  let snap = null; try { snap = JSON.parse(localStorage.getItem(KEY) || "null"); } catch {}
  renderInterviews(); show("setup", false);
  if (snap?.state?.interviews?.some((iv) => iv.text?.trim())) {
    const s = snap.state, when = new Date(snap.savedAt).toLocaleString();
    $("#resumeText").textContent = `Saved session from ${when}: ${s.interviews.length} interview(s)${s.themes?.length ? `, ${s.themes.length} themes` : ""}, at step “${s.view}”. Stored only in this browser.`;
    $("#resumeBar").classList.remove("hidden");
    $("#resumeBtn").onclick = () => { $("#resumeBar").classList.add("hidden"); try { restore(snap); } catch (e) { toast(e.message, true); saveEnabled = true; } };
    $("#discardBtn").onclick = () => { $("#resumeBar").classList.add("hidden"); localStorage.removeItem(KEY); saveEnabled = true; };
    // the saved session is only overwritten once the user resumes, discards, or starts typing
    document.addEventListener("input", () => { saveEnabled = true; }, { once: true });
  } else saveEnabled = true;
})();
