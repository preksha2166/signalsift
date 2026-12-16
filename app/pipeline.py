"""The agent's steps. Each function is one visible step in the UI.

  1. extract_interview  - LLM reads one transcript (chunked if long) -> insights
  2. (deterministic)    - every quote verified against the source; interviewer
                          quotes and unverifiable quotes are downgraded
  3. build_themes       - LLM clusters insights across interviews
  4. (deterministic)    - evidence strength per theme is computed in code from
                          the verified evidence, NOT taken from the model
  5. HUMAN CHECKPOINT   - founder accepts / rejects / marks "needs evidence"
  6. build_report       - deterministic report from the founder's decisions only
"""
from __future__ import annotations

import json
import re
import time

from app.llm import LLMClient
from app.prompts import (CHALLENGE_SYSTEM, CHALLENGE_USER, EXTRACT_SYSTEM, EXTRACT_USER, THEMES_SYSTEM,
                         THEMES_USER)
from app.transcript import Transcript, chunk_lines, flag_interviewer_questions, interview_stats, verify_quote

EVIDENCE_WEIGHT = {"past_behavior": 1.0, "current_behavior": 0.8, "opinion": 0.4, "hypothetical": 0.15}
KINDS = {"pain", "workaround", "spend", "goal", "request", "positive", "objection"}


def _clamp_int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


# ------------------------------------------------------------------ step 1 + 2

def extract_interview(llm: LLMClient, t: Transcript, context: str) -> dict:
    started = time.time()
    raw_insights, llm_issues = [], []
    for chunk in chunk_lines(t):
        view = Transcript(t.id, t.name, chunk)
        out = llm.json_call(EXTRACT_SYSTEM, EXTRACT_USER.format(
            context=context or "(not given)", name=t.name, transcript=view.numbered()))
        raw_insights += out.get("insights") or []
        llm_issues += out.get("interviewer_issues") or []

    insights, dropped = [], 0
    for n, ins in enumerate(raw_insights, start=1):
        if not isinstance(ins, dict) or not str(ins.get("quote", "")).strip():
            dropped += 1
            continue
        check = verify_quote(t, str(ins["quote"]), _clamp_int(ins.get("line"), 1, 10**6, None))
        ev = ins.get("evidence_type") if ins.get("evidence_type") in EVIDENCE_WEIGHT else "opinion"
        warnings = []
        if check["status"] == "not_found":
            warnings.append("Quote not found in the transcript: the model may have paraphrased or invented it.")
        elif check["status"] == "close":
            warnings.append(f"Quote is a near match ({int(check['score']*100)}%), not verbatim.")
        if check["by_interviewer"]:
            warnings.append("This was said by the interviewer, not the customer. It is not evidence.")
        insights.append({
            "id": f"{t.id}-{n}",
            "interview_id": t.id,
            "interview": t.name,
            "kind": ins.get("kind") if ins.get("kind") in KINDS else "pain",
            "summary": str(ins.get("summary", ""))[:240],
            "quote": str(ins["quote"])[:600],
            "line": check["line"] or _clamp_int(ins.get("line"), 1, 10**6, None),
            "speaker": check["speaker"],
            "evidence_type": ev,
            "intensity": _clamp_int(ins.get("intensity"), 1, 5, 2),
            "reasoning": str(ins.get("reasoning", ""))[:300],
            "verification": check["status"],
            "by_interviewer": check["by_interviewer"],
            "warnings": warnings,
        })

    # merge rule-based and model-based interviewer flags (rules first, dedupe by line)
    issues = flag_interviewer_questions(t)
    seen = {i["line"] for i in issues}
    for i in llm_issues:
        if not isinstance(i, dict):
            continue
        line = _clamp_int(i.get("line"), 1, 10**6, None)
        if line in seen:
            continue
        src = next((l for l in t.lines if l.no == line), None)
        if src is None or not src.is_interviewer:
            continue  # model pointed at a non-interviewer line: ignore
        seen.add(line)
        issues.append({"line": line, "question": src.text, "issue": str(i.get("issue", "leading")),
                       "advice": str(i.get("advice", ""))[:300], "source": "model"})
    issues.sort(key=lambda x: x["line"])

    return {"interview_id": t.id, "interview": t.name, "words": t.word_count,
            "insights": insights, "interviewer_issues": issues, "dropped": dropped,
            "stats": interview_stats(t, issues),
            "seconds": round(time.time() - started, 1)}


# ------------------------------------------------------------------ step 3 + 4

def _insight_weight(i: dict) -> float:
    if i["verification"] == "not_found" or i["by_interviewer"]:
        return 0.0
    w = EVIDENCE_WEIGHT[i["evidence_type"]]
    return w * (0.9 if i["verification"] == "close" else 1.0)


def score_theme(insights: list[dict], total_interviews: int, contradicting: list[dict] | None = None) -> dict:
    """Transparent, rule-based evidence strength. Shown with its breakdown.

    breadth = interviewees with support, each weighted by their strongest evidence, / all interviewees
    depth   = average evidence weight of that support (past behaviour 1.0 ... hypothetical 0.15)
    score   = 100 * (0.5 * breadth + 0.5 * depth) - 12 per interviewee who contradicts it
              (with an opinion or stronger evidence; hypotheticals do not count against)
    """
    contradicting = contradicting or []
    usable = [i for i in insights if _insight_weight(i) > 0]
    people = sorted({i["interview_id"] for i in usable})
    # a hypothetical ("I'd totally use it") cannot outweigh what people actually did: only opinion or stronger counts against
    against = sorted({i["interview_id"] for i in contradicting if _insight_weight(i) >= 0.35} - set(people))
    # each person counts as much as their strongest evidence: 3 people saying "I'd pay" < 1 person who paid
    best = {}
    for i in usable:
        best[i["interview_id"]] = max(best.get(i["interview_id"], 0), _insight_weight(i))
    breadth = sum(best.values()) / max(total_interviews, 1)
    depth = (sum(_insight_weight(i) for i in usable) / len(usable)) if usable else 0.0
    score = max(0, round(100 * (0.5 * breadth + 0.5 * depth)) - 12 * len(against))
    level = "strong" if score >= 65 else "moderate" if score >= 40 else "weak"
    counts = {k: sum(1 for i in usable if i["evidence_type"] == k) for k in EVIDENCE_WEIGHT}
    excluded = len(insights) - len(usable)
    why = (f"supported by {len(people)} of {total_interviews} interviewees "
           f"({counts['past_behavior']} past-behaviour, {counts['current_behavior']} current-behaviour, "
           f"{counts['opinion']} opinion, {counts['hypothetical']} hypothetical)")
    if against:
        why += f"; contradicted by {len(against)} interviewee(s), -{12 * len(against)}"
    if excluded:
        why += f"; {excluded} quote(s) excluded (unverified or said by interviewer)"
    return {"score": score, "level": level, "interviewees": len(people), "against": len(against),
            "breakdown": why,
            "only_soft_evidence": bool(usable) and not any(
                i["evidence_type"] in ("past_behavior", "current_behavior") for i in usable)}


def make_humaniser(by_id: dict):
    """Replace insight ids in model text ("(iv2-4)") with the interview name, which means something to a founder."""
    if not by_id:
        return lambda text: text
    id_re = re.compile(r"\b(" + "|".join(re.escape(x) for x in sorted(by_id, key=len, reverse=True)) + r")\b")
    return lambda text: id_re.sub(lambda m: by_id[m.group(1)]["interview"], text)


def _listing(insights: list[dict]) -> str:
    return "\n".join(
        f'{i["id"]} | interview={i["interview_id"]} | {i["kind"]} | {i["evidence_type"]} | intensity={i["intensity"]} | '
        f'verified={i["verification"]} | {i["summary"]} | "{i["quote"]}"'
        for i in insights)


def challenge_theme(llm: LLMClient, theme: dict, challenge: str, insights: list[dict], context: str) -> dict:
    """Founder pushes back on a theme; the agent answers from the evidence only (it never decides)."""
    by_id = {i["id"]: i for i in insights}
    out = llm.json_call(CHALLENGE_SYSTEM, CHALLENGE_USER.format(
        context=context or "(not given)", title=theme.get("title", ""), claim=theme.get("claim", ""),
        sup=", ".join(theme.get("insight_ids", [])), contra=", ".join(theme.get("contradicting_ids", [])),
        challenge=challenge, insights=_listing(insights)), temperature=0.2)
    humanise = make_humaniser(by_id)
    clean = lambda ids: list(dict.fromkeys(x for x in (ids or []) if isinstance(x, str) and x in by_id))
    agrees = clean(out.get("agrees_ids"))
    disagrees = [x for x in clean(out.get("disagrees_ids")) if x not in agrees]
    return {"challenge": challenge, "response": humanise(str(out.get("response", "")))[:900],
            "agrees_ids": agrees, "disagrees_ids": disagrees,
            "missing": humanise(str(out.get("missing", "")))[:400]}


def build_themes(llm: LLMClient, insights: list[dict], context: str, hypothesis: str,
                 total_interviews: int) -> dict:
    started = time.time()
    by_id = {i["id"]: i for i in insights}
    listing = _listing(insights)
    out = llm.json_call(THEMES_SYSTEM, THEMES_USER.format(
        context=context or "(not given)", hypothesis=hypothesis or "(none stated)", insights=listing),
        temperature=0.2, effort="medium")  # the one call that needs to weigh everything

    humanise = make_humaniser(by_id)

    themes, used = [], set()
    for n, th in enumerate(out.get("themes") or [], start=1):
        if not isinstance(th, dict):
            continue
        sup = th.get("supporting_ids") or th.get("insight_ids") or []
        ids = [x for x in sup if isinstance(x, str) and x in by_id and x not in used]
        ids = list(dict.fromkeys(ids))
        if not ids:
            continue  # theme cited nothing real: drop it rather than show an unsupported claim
        contra = [x for x in (th.get("contradicting_ids") or [])
                  if isinstance(x, str) and x in by_id and x not in ids]
        contra = list(dict.fromkeys(contra))
        used.update(ids)
        members = [by_id[x] for x in ids]
        stance = th.get("stance") if th.get("stance") in ("support", "contradict", "neutral") else "neutral"
        if not hypothesis:
            stance = "neutral"
        themes.append({
            "id": f"t{n}",
            "stance": stance,
            "title": str(th.get("title", f"Theme {n}"))[:120],
            "claim": humanise(str(th.get("claim", ""))[:400]),
            "reasoning": humanise(str(th.get("reasoning", ""))[:500]),
            "counter_evidence": humanise(str(th.get("counter_evidence") or "The model gave no counter-evidence: look for it yourself.")[:500]),
            "next_question": str(th.get("next_question", ""))[:300],
            "insight_ids": ids,
            "contradicting_ids": contra,
            "strength": score_theme(members, total_interviews, [by_id[x] for x in contra]),
        })
    themes.sort(key=lambda t: -t["strength"]["score"])
    contra_all = {x for t in themes for x in t["contradicting_ids"]}
    unclustered = sorted((i for i in insights if i["id"] not in used and i["id"] not in contra_all),
                         key=lambda i: (-_insight_weight(i), -i["intensity"]))
    unclustered = [i["id"] for i in unclustered]
    strong_left_out = [x for x in unclustered
                       if by_id[x]["evidence_type"] in ("past_behavior", "current_behavior") and _insight_weight(by_id[x]) > 0]
    return {"themes": themes, "unclustered": unclustered, "strong_left_out": strong_left_out,
            "seconds": round(time.time() - started, 1)}


# ------------------------------------------------------------------ time model

def manual_minutes_estimate(words: int, interviews: int) -> dict:
    """Conservative estimate of doing this by hand (documented in TIME_SAVED.md).

    read + highlight at ~150 wpm, twice (read, then tag quotes)
    + 10 min per interview to write up notes
    + 20 min base + 5 min per interview for cross-interview affinity mapping
    + 15 min to write the summary for co-founders / advisors
    """
    read = 2 * words / 150
    notes = 10 * interviews
    synth = 20 + 5 * interviews
    report = 15
    total = read + notes + synth + report
    return {"read_and_tag": round(read), "notes": notes, "synthesis": synth, "report": report,
            "total": round(total)}


# ------------------------------------------------------------------ step 6

STANCE_LABEL = {"support": "supports your hypothesis", "contradict": "contradicts your hypothesis",
                "neutral": "unrelated to your hypothesis"}


def build_report(payload: dict) -> str:
    """Deterministic: the report contains ONLY what the founder decided, in their words. No AI is used here."""
    ctx = payload.get("context", "")
    hyp = payload.get("hypothesis", "")
    decision = payload.get("decision", "").strip()
    themes = payload.get("themes", [])
    insights = {i["id"]: i for i in payload.get("insights", [])}
    reviews = payload.get("reviews", {})
    issues = payload.get("interviewer_issues", [])
    interviews = payload.get("interviews", [])
    stats = payload.get("stats", [])
    reflection = payload.get("reflection", {}) or {}
    timing = payload.get("timing", {}) or {}
    names = payload.get("names", {}) or {}  # pseudonym -> real name, restored locally for the founder's report

    def real(text: str) -> str:
        for k in sorted(names, key=len, reverse=True):
            text = text.replace(k, names[k])
        return text

    def cite(i):
        return f'{real(i["interview"])}, line {i["line"]}'

    def quotes(th):
        rows = []
        for iid in th["insight_ids"]:
            i = insights.get(iid)
            if not i or reviews.get(th["id"], {}).get("excluded", {}).get(iid):
                continue
            tag = "" if i["verification"] == "verified" else f" _(quote {i['verification'].replace('_', ' ')})_"
            rows.append(f'  - "{real(i["quote"])}" - {cite(i)} ({i["evidence_type"].replace("_", " ")}){tag}')
        return rows or ["  - (all evidence excluded by founder)"]

    groups = {"accept": [], "needs_evidence": [], "reject": []}
    for th in themes:
        r = reviews.get(th["id"], {})
        if r.get("verdict") in groups:
            groups[r["verdict"]].append((th, r))

    out = ["# Customer discovery synthesis",
           f"_Generated {time.strftime('%Y-%m-%d')} with SignalSift. Every conclusion below was reviewed and "
           f"decided by the founder; the AI only proposed themes, found quotes and answered challenges._", ""]
    if ctx:
        out += [f"**Startup:** {ctx}", ""]
    if hyp:
        out += [f"**Hypothesis going in:** {hyp}", ""]
    out += [f"**Interviews analysed:** {len(interviews)} ({', '.join(real(x) for x in interviews)})", ""]

    if decision:
        out += ["## Founder's decision", decision, ""]

    b, a = reflection.get("confidence_before"), reflection.get("confidence_after")
    notes = reflection.get("notes") or []
    if b is not None or notes or reflection.get("prediction"):
        out.append("## Reflection")
        if b is not None and a is not None:
            shift = int(a) - int(b)
            out.append(f"- Confidence in the hypothesis: **{b}% before → {a}% after** "
                       f"({'+' if shift >= 0 else ''}{shift} points)")
        if reflection.get("prediction"):
            out.append(f"- Prediction written before seeing any results: _{reflection['prediction']}_")
        for n in notes[:8]:
            out.append(f"- Bias check: {n}")
        out.append("")

    def section(title, items, empty):
        out.append(f"## {title}")
        if not items:
            out.extend([empty, ""])
            return
        for th, r in items:
            s = th["strength"]
            out.append(f"### {real(th['title'])}")
            out.append(real(th["claim"]))
            out.append(f"- Evidence strength: **{s['level']}** ({s['score']}/100: {s['breakdown']})")
            if hyp and th.get("stance"):
                out.append(f"- Relation to hypothesis: {STANCE_LABEL.get(th['stance'], th['stance'])}")
            if r.get("note"):
                out.append(f"- Founder's note: {r['note']}")
            out.append(f"- Counter-evidence: {real(th['counter_evidence'])}")
            out.append("- Supporting quotes:")
            out.extend(quotes(th))
            contra = [insights[x] for x in th.get("contradicting_ids", []) if x in insights]
            if contra:
                out.append("- Contradicting quotes:")
                out.extend(f'  - "{real(i["quote"])}" - {cite(i)}' for i in contra)
            for c in (r.get("challenges") or [])[:5]:
                out.append(f'- Founder challenged: "{c.get("challenge", "")}"')
                out.append(f'  - Agent (evidence only): {real(c.get("response", ""))}')
                if c.get("missing"):
                    out.append(f'  - Missing evidence: {real(c["missing"])}')
            if th.get("next_question"):
                out.append(f"- Next question to ask: _{real(th['next_question'])}_")
            out.append("")

    section("Validated (accepted by founder)", groups["accept"], "_No theme accepted._")
    section("Needs more evidence", groups["needs_evidence"], "_None._")
    section("Rejected by founder", groups["reject"], "_None._")

    # next interview guide: questions for everything still open, plus technique reminders
    open_q = [real(th["next_question"]) for th, r in groups["needs_evidence"] if th.get("next_question")]
    open_q += [real(th["next_question"]) for th, r in groups["accept"]
               if th.get("next_question") and th["strength"]["level"] == "weak"]
    out += ["## Next interview guide",
            "_Questions about what people did, not what they would do. Built from the themes you marked "
            "\"needs more evidence\" or accepted on weak evidence._", ""]
    if open_q:
        out += [f"{n}. {q}" for n, q in enumerate(dict.fromkeys(open_q), start=1)]
    else:
        out.append("_No open themes: nothing left to test from this round._")
    out += ["", "Reminders: let them talk (aim to speak less than a third of the time) · ask about the last time it "
            "happened · ask what they already pay or use · never pitch before the end · dig into strong emotions.", ""]

    if stats:
        out += ["## Interview technique", "| Interview | You talked | Past-focused Qs | Future/hypothetical Qs | Leading Qs |",
                "|---|---|---|---|---|"]
        for st in stats:
            out.append(f'| {real(st["interview"])} | {int(st["interviewer_talk_share"] * 100)}% | {st["past_questions"]} | '
                       f'{st["future_questions"]} | {st["leading_questions"]} |')
        out.append("")
    if issues:
        out.append("**Questions to rephrase next time:**")
        for i in issues[:12]:
            out.append(f'- {real(i.get("interview", ""))} line {i["line"]}: "{real(i["question"])}" - {i["advice"]}')
        out.append("")

    usage = payload.get("usage") or {}
    if usage:
        out += ["## How this was produced",
                f"- Model calls: {usage.get('calls', 0)}, tokens: {usage.get('total_tokens', 0)} "
                f"(free tier, models: {', '.join(usage.get('models', {}).keys()) or 'n/a'})",
                "- Quote verification, evidence scores, the bias check and this report are computed by code, not by the model.",
                *([f"- Time: agent {timing.get('agent_seconds', 0)} s + founder review {timing.get('review_minutes', 0)} min, "
                   f"versus ~{timing.get('manual_minutes', 0)} min estimated by hand"] if timing else []),
                f"- Names {'were replaced with pseudonyms before anything was sent to the model' if names else 'were sent to the model as written'}.",
                ""]
    return "\n".join(out)


def safe_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "interview"
