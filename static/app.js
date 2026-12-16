// SignalSift front end. All run state lives here, in the browser tab.
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const state = {
  interviews: [],      // {id, name, text}
  results: [],         // per-interview extraction results
  insights: [], themes: [], unclustered: [], issues: [],
  reviews: {},         // themeId -> {verdict, note, excluded: {insightId: true}}
  usage: { calls: 0, prompt_tokens: 0, completion_tokens: 0, total_tokens: 0, retries: 0, fallbacks: 0, models: {} },
  agentSeconds: 0, manual: null, report: "",
};
let ivSeq = 0;

// ------------------------------------------------------------ setup view
function addInterview(name = "", text = "") {
  state.interviews.push({ id: `iv${++ivSeq}`, name: name || `Interview ${state.interviews.length + 1}`, text });
  renderInterviews();
}
function renderInterviews() {
  $("#ivCount").textContent = state.interviews.length;
  $("#ivList").innerHTML = state.interviews.map((iv) => `
    <div class="iv" data-id="${iv.id}">
      <div class="row"><input class="ivName" value="${esc(iv.name)}" aria-label="Interview name">
        <button class="ghost ivDel" title="Remove">Remove</button></div>
      <textarea class="ivText" rows="5" placeholder="Interviewer: …&#10;Customer: …" aria-label="Transcript">${esc(iv.text)}</textarea>
    </div>`).join("");
}
$("#ivList").addEventListener("input", (e) => {
  const iv = state.interviews.find((x) => x.id === e.target.closest(".iv").dataset.id);
  if (e.target.classList.contains("ivName")) iv.name = e.target.value;
  if (e.target.classList.contains("ivText")) iv.text = e.target.value;
});
$("#ivList").addEventListener("click", (e) => {
  if (!e.target.classList.contains("ivDel")) return;
  const id = e.target.closest(".iv").dataset.id;
  state.interviews = state.interviews.filter((x) => x.id !== id);
  renderInterviews();
});
$("#addIv").onclick = () => addInterview();
$("#fileIn").onchange = async (e) => {
  for (const f of e.target.files) addInterview(f.name.replace(/\.(txt|md)$/i, ""), await f.text());
  e.target.value = "";
};
$("#demoBtn").onclick = async () => {
  const r = await fetch("/api/samples").then((r) => r.json());
  $("#context").value = r.context; $("#hypothesis").value = r.hypothesis;
  state.interviews = []; r.interviews.forEach((iv) => addInterview(iv.name, iv.text));
};
$("#settingsBtn").onclick = () => {
  const p = $("#settings"); p.classList.toggle("hidden");
  $("#settingsBtn").setAttribute("aria-expanded", !p.classList.contains("hidden"));
};
$("#ownKey").value = sessionStorage.getItem("ownKey") || "";
$("#ownKey").oninput = (e) => sessionStorage.setItem("ownKey", e.target.value.trim());

fetch("/api/health").then((r) => r.json()).then((h) => {
  $("#modelInfo").innerHTML = `Model: <b>${esc(h.model)}</b> (backup: ${esc(h.fallback_model)}) via <code>${esc(h.provider_url)}</code>. ` +
    (h.server_key ? "A shared demo key is configured." : "<b>No server key set: paste your own free key below.</b>");
  if (!h.server_key) $("#settings").classList.remove("hidden");
}).catch(() => { $("#modelInfo").textContent = "Server not reachable."; });

// ------------------------------------------------------------ navigation
function show(step) {
  ["setup", "run", "review", "report"].forEach((s) => $(`#view-${s}`).classList.toggle("hidden", s !== step));
  const order = ["setup", "run", "review", "report"];
  document.querySelectorAll("#stepper li").forEach((li) => {
    const i = order.indexOf(li.dataset.step), cur = order.indexOf(step);
    li.className = i === cur ? "on" : i < cur ? "done" : "";
  });
  window.scrollTo(0, 0);
}

// ------------------------------------------------------------ run the agent
async function api(path, body) {
  const headers = { "Content-Type": "application/json" };
  const k = sessionStorage.getItem("ownKey"); if (k) headers["X-LLM-Key"] = k;
  const r = await fetch(path, { method: "POST", headers, body: JSON.stringify(body) });
  if (!r.ok) {
    let msg = `${r.status}`; try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r.text();
}
function addUsage(u) {
  for (const k of ["calls", "prompt_tokens", "completion_tokens", "total_tokens", "retries", "fallbacks"]) state.usage[k] += u[k] || 0;
  for (const [m, n] of Object.entries(u.models || {})) state.usage.models[m] = (state.usage.models[m] || 0) + n;
}
function logStep(text) {
  const li = document.createElement("li"); li.className = "doing";
  li.innerHTML = `<span class="ic"></span><div><div>${esc(text)}</div><div class="det"></div></div>`;
  $("#log").appendChild(li);
  return { ok: (d) => { li.className = "ok"; li.querySelector(".det").textContent = d || ""; },
           fail: (d) => { li.className = "fail"; li.querySelector(".det").textContent = d || ""; } };
}

$("#runBtn").onclick = async () => {
  const ivs = state.interviews.filter((iv) => iv.text.trim());
  if (!ivs.length) return alert("Add at least one interview (or load the demo).");
  Object.assign(state, { results: [], insights: [], themes: [], issues: [], reviews: {}, report: "",
    usage: { calls: 0, prompt_tokens: 0, completion_tokens: 0, total_tokens: 0, retries: 0, fallbacks: 0, models: {} } });
  $("#log").innerHTML = ""; $("#runError").classList.add("hidden");
  show("run");
  const t0 = performance.now();
  const tick = setInterval(() => { $("#timer").textContent = ((performance.now() - t0) / 1000).toFixed(1) + "s"; }, 100);
  const context = $("#context").value.trim(), hypothesis = $("#hypothesis").value.trim();
  try {
    for (const iv of ivs) {
      const s = logStep(`Reading “${iv.name}”: extracting pains, workarounds and spending, with quotes`);
      try {
        const r = await api("/api/extract", { interview: iv, context, interviewer_label: $("#interviewerLabel").value.trim() });
        addUsage(r.usage);
        r.raw_id = iv.id; state.results.push(r);
        state.insights.push(...r.insights);
        state.issues.push(...r.interviewer_issues.map((x) => ({ ...x, interview: iv.name, raw_id: iv.id })));
        const v = r.insights.filter((i) => i.verification === "verified").length;
        const bad = r.insights.filter((i) => i.verification === "not_found" || i.by_interviewer).length;
        s.ok(`${r.insights.length} insights · ${v} quotes verified word-for-word · ${bad} flagged as unsupported · ${r.interviewer_issues.length} interviewer questions flagged`);
      } catch (e) { s.fail(e.message); state.failed = (state.failed || 0) + 1; }
    }
    if (!state.insights.length) throw new Error("No insights were extracted. Check the transcripts' format, or the model key in Settings.");
    const words = state.results.reduce((a, r) => a + r.words, 0);
    const s2 = logStep("Comparing interviews: grouping evidence into themes, with counter-evidence for each");
    const th = await api("/api/themes", { insights: state.insights, context, hypothesis, total_interviews: state.results.length, words });
    addUsage(th.usage);
    state.themes = th.themes; state.unclustered = th.unclustered; state.strongLeftOut = th.strong_left_out || []; state.manual = th.manual_estimate;
    s2.ok(`${th.themes.length} themes proposed · ${th.unclustered.length} insights left unclustered (shown to you)`);
    logStep("Scoring evidence strength in code (people × evidence type, unverified quotes excluded)").ok("Done, no AI involved");
    state.agentSeconds = (performance.now() - t0) / 1000;
    clearInterval(tick);
    setTimeout(() => { renderReview(); show("review"); }, 700);
  } catch (e) {
    clearInterval(tick);
    const box = $("#runError"); box.classList.remove("hidden");
    box.innerHTML = `${esc(e.message)}<br><button class="ghost" onclick="show('setup')">← Back</button>`;
  }
};

// ------------------------------------------------------------ HUMAN CHECKPOINT
const byId = () => Object.fromEntries(state.insights.map((i) => [i.id, i]));
const needsNote = (th) => th.strength.level === "weak" || th.strength.only_soft_evidence;

function renderReview() {
  const m = state.manual?.total || 0, a = state.agentSeconds;
  $("#stats").innerHTML = `
    <div class="stat"><b>${state.themes.length}</b><span>themes to review</span></div>
    <div class="stat"><b>${a.toFixed(0)}s</b><span>agent time</span></div>
    <div class="stat" title="${esc(JSON.stringify(state.manual))}"><b>~${m} min</b><span>by hand (estimate)</span></div>
    <div class="stat"><b>${state.usage.total_tokens.toLocaleString()}</b><span>tokens · ${state.usage.calls} calls · free</span></div>`;
  const h = $("#hypothesis").value.trim();
  $("#hypReminder").innerHTML = (h ? `<b>Your hypothesis:</b> ${esc(h)} <em>Does the evidence below actually support it?</em>` : "") +
    (state.strongLeftOut.length ? `<div class="leftout">⚠ ${state.strongLeftOut.length} piece(s) of behaviour-based evidence (the strongest kind) fit none of the agent's themes. They are listed on the right under “Left out of every theme”: read them before you decide.</div>` : "");
  renderThemes(); renderSide(); updateProgress();
}

function renderThemes() {
  const ins = byId();
  $("#themes").innerHTML = state.themes.map((th) => {
    const r = state.reviews[th.id] || {}, s = th.strength;
    const ev = th.insight_ids.map((iid) => {
      const i = ins[iid]; if (!i) return "";
      const ex = r.excluded?.[iid];
      return `<li class="${ex ? "excluded" : ""}">
        <input type="checkbox" ${ex ? "" : "checked"} data-theme="${th.id}" data-ins="${iid}" class="exToggle" title="Include this quote">
        <div><div class="q">“${esc(i.quote)}”</div>
          <div class="meta"><span class="chip ${i.verification}">${{ verified: "✓ verified", close: "≈ near match", not_found: "✕ not in transcript" }[i.verification]}</span>
            <span class="chip ${i.evidence_type}">${esc(i.evidence_type.replace("_", " "))}</span>
            ${esc(i.interview)}${i.line ? `, line ${i.line}` : ""} · ${esc(i.kind)} · intensity ${i.intensity}/5
            ${i.line ? `· <button class="linkbtn ctxBtn" data-ins="${iid}">see in context</button>` : ""}</div>
          ${i.reasoning ? `<div class="meta">Agent's reasoning: ${esc(i.reasoning)}</div>` : ""}
          ${i.warnings.map((w) => `<div class="warn">⚠ ${esc(w)}</div>`).join("")}</div></li>`;
    }).join("");
    const noteMissing = r.verdict === "accept" && needsNote(th) && !(r.note || "").trim();
    return `<article class="theme ${r.verdict || ""}" id="${th.id}">
      <div class="theme-head">
        <span class="badge b-${s.level}">${s.level} evidence · ${s.score}/100</span>
        ${s.only_soft_evidence ? `<span class="badge b-soft">opinions/hypotheticals only</span>` : ""}
        <h3 style="margin-top:.4rem">${esc(th.title)}</h3>
        <p class="claim">${esc(th.claim)}</p>
        <div class="breakdown">Score from code: ${esc(s.breakdown)}</div>
      </div>
      <div class="theme-body">
        <div class="why"><b>Why the agent grouped these</b>${esc(th.reasoning)}</div>
        <div class="counter"><b>Devil's advocate: what weakens this</b>${esc(th.counter_evidence)}
          ${(th.contradicting_ids || []).map((iid) => ins[iid]).filter(Boolean).map((i) =>
            `<div class="contra">“${esc(i.quote)}” <span class="muted">(${esc(i.interview)}, line ${i.line ?? "?"})</span>
             ${i.line ? `<button class="linkbtn ctxBtn" data-ins="${i.id}">see in context</button>` : ""}</div>`).join("")}</div>
        ${th.next_question ? `<div class="next">Question to test it next time: <em>${esc(th.next_question)}</em></div>` : ""}
        <ul class="ev">${ev}</ul>
      </div>
      <div class="verdict">
        <span class="muted small">Your call:</span>
        ${[["accept", "Accept"], ["needs_evidence", "Needs more evidence"], ["reject", "Reject"]].map(([v, l]) =>
          `<button class="vbtn ${r.verdict === v ? "sel-" + v : ""}" data-theme="${th.id}" data-v="${v}">${l}</button>`).join("")}
        <div class="note-wrap">
          ${noteMissing ? `<div class="note-req">This theme rests on weak or soft evidence. Write why you accept it anyway before you continue.</div>` : ""}
          <textarea class="note" data-theme="${th.id}" rows="2" placeholder="Your note (optional, but required to accept weak evidence): what do you believe, and why?">${esc(r.note || "")}</textarea>
        </div>
      </div></article>`;
  }).join("") || `<div class="panel">No themes were proposed. Go back and add more interviews.</div>`;
}

function renderSide() {
  $("#issues").innerHTML = state.issues.map((i) => `<li><div class="qq">“${esc(i.question)}”</div>
    <div class="adv">${esc(i.interview)}, line ${i.line} · <b>${esc(i.issue)}</b> · ${esc(i.advice)}</div></li>`).join("")
    || `<li class="muted">No leading questions detected.</li>`;
  const ins = byId();
  $("#unclustered").innerHTML = state.unclustered.map((id) => { const i = ins[id];
    return `<li><span class="chip ${i.evidence_type}">${esc(i.evidence_type.replace("_", " "))}</span> “${esc(i.quote)}” <span class="muted">(${esc(i.interview)}, line ${i.line ?? "?"})</span></li>`; }).join("")
    || `<li class="muted">Every insight was placed in a theme.</li>`;
}

function review(id) { return (state.reviews[id] ||= { verdict: null, note: "", excluded: {} }); }
function updateProgress() {
  const done = state.themes.filter((t) => state.reviews[t.id]?.verdict).length;
  const blocked = state.themes.filter((t) => state.reviews[t.id]?.verdict === "accept" && needsNote(t) && !(state.reviews[t.id].note || "").trim());
  const hasDecision = $("#decision").value.trim().length >= 10;
  const left = state.themes.length - done;
  $("#reviewProgress").textContent = left ? `${done} of ${state.themes.length} themes decided`
    : blocked.length ? `Add a note to the weak theme(s) you accepted` : !hasDecision ? `Write your decision to continue` : `Ready`;
  $("#reportBtn").disabled = !!left || !!blocked.length || !hasDecision;
}

$("#themes").addEventListener("click", (e) => {
  const b = e.target.closest(".vbtn");
  if (b) { const r = review(b.dataset.theme); r.verdict = r.verdict === b.dataset.v ? null : b.dataset.v; renderThemes(); updateProgress(); return; }
  const c = e.target.closest(".ctxBtn"); if (c) openContext(byId()[c.dataset.ins]);
});
$("#themes").addEventListener("change", (e) => {
  if (!e.target.classList.contains("exToggle")) return;
  const r = review(e.target.dataset.theme); r.excluded[e.target.dataset.ins] = !e.target.checked;
  renderThemes(); updateProgress();
});
$("#themes").addEventListener("input", (e) => {
  if (!e.target.classList.contains("note")) return;
  review(e.target.dataset.theme).note = e.target.value; updateProgress();
  const card = e.target.closest(".theme"), req = card.querySelector(".note-req");
  if (req && e.target.value.trim()) req.remove();
});
$("#decision").addEventListener("input", updateProgress);

function openContext(i) {
  const res = state.results.find((r) => r.interview_id === i.interview_id);
  const iv = state.interviews.find((x) => x.id === res?.raw_id);
  if (!iv) return;
  $("#ctxTitle").textContent = `${iv.name}, line ${i.line}`;
  $("#ctxBody").innerHTML = iv.text.split(/\r?\n/).map((l, n) => {
    const t = `${String(n + 1).padStart(3)}  ${esc(l)}`;
    return n + 1 === i.line ? `<mark id="hl">${t}</mark>` : t;
  }).join("\n");
  $("#ctxDialog").showModal();
  document.getElementById("hl")?.scrollIntoView({ block: "center" });
}
$("#ctxClose").onclick = () => $("#ctxDialog").close();

// ------------------------------------------------------------ report
$("#reportBtn").onclick = async () => {
  try {
    state.report = await api("/api/report", {
      context: $("#context").value.trim(), hypothesis: $("#hypothesis").value.trim(), decision: $("#decision").value.trim(),
      themes: state.themes, insights: state.insights, reviews: state.reviews, usage: state.usage,
      interviewer_issues: state.issues, interviews: state.results.map((r) => r.interview),
    });
    $("#reportOut").innerHTML = mdToHtml(state.report);
    show("report");
  } catch (e) { alert(e.message); }
};
$("#backReview").onclick = () => show("review");
$("#copyMd").onclick = async () => { await navigator.clipboard.writeText(state.report); $("#copyMd").textContent = "Copied ✓"; };
$("#dlMd").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([state.report], { type: "text/markdown" }));
  a.download = "customer-discovery-synthesis.md"; a.click();
};

function mdToHtml(md) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|[\s(])_(.+?)_(?=[\s.,)]|$)/g, "$1<em>$2</em>");
  let html = "", inList = 0;
  for (const raw of md.split("\n")) {
    const m = raw.match(/^(\s*)- (.*)$/);
    if (m) {
      const depth = m[1].length >= 2 ? 2 : 1;
      while (inList < depth) { html += "<ul>"; inList++; }
      while (inList > depth) { html += "</ul>"; inList--; }
      html += `<li>${inline(m[2])}</li>`; continue;
    }
    while (inList) { html += "</ul>"; inList--; }
    const h = raw.match(/^(#{1,3}) (.*)$/);
    if (h) html += `<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`;
    else if (raw.trim()) html += `<p>${inline(raw)}</p>`;
  }
  while (inList) { html += "</ul>"; inList--; }
  return html;
}

addInterview();
