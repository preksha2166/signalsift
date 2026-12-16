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
from app.prompts import EXTRACT_SYSTEM, EXTRACT_USER, THEMES_SYSTEM, THEMES_USER
from app.transcript import Transcript, chunk_lines, flag_interviewer_questions, verify_quote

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


def build_themes(llm: LLMClient, insights: list[dict], context: str, hypothesis: str,
                 total_interviews: int) -> dict:
    started = time.time()
    by_id = {i["id"]: i for i in insights}
    listing = "\n".join(
        f'{i["id"]} | interview={i["interview_id"]} | {i["kind"]} | {i["evidence_type"]} | intensity={i["intensity"]} | '
        f'verified={i["verification"]} | {i["summary"]} | "{i["quote"]}"'
        for i in insights)
    out = llm.json_call(THEMES_SYSTEM, THEMES_USER.format(
        context=context or "(not given)", hypothesis=hypothesis or "(none stated)", insights=listing),
        temperature=0.2, effort="medium")  # the one call that needs to weigh everything

    id_re = re.compile(r"\b(" + "|".join(re.escape(x) for x in sorted(by_id, key=len, reverse=True)) + r")\b") if by_id else None

    def humanise(text: str) -> str:  # "(iv2-4)" means nothing to a founder: show the interviewee instead
        return id_re.sub(lambda m: by_id[m.group(1)]["interview"], text) if id_re else text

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
        themes.append({
            "id": f"t{n}",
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

def build_report(payload: dict) -> str:
    """Deterministic: the report contains ONLY what the founder accepted, in their words."""
    ctx = payload.get("context", "")
    hyp = payload.get("hypothesis", "")
    decision = payload.get("decision", "").strip()
    themes = payload.get("themes", [])
    insights = {i["id"]: i for i in payload.get("insights", [])}
    reviews = payload.get("reviews", {})
    issues = payload.get("interviewer_issues", [])
    interviews = payload.get("interviews", [])

    def quotes(th):
        rows = []
        for iid in th["insight_ids"]:
            i = insights.get(iid)
            if not i or reviews.get(th["id"], {}).get("excluded", {}).get(iid):
                continue
            tag = "" if i["verification"] == "verified" else f" _(quote {i['verification'].replace('_', ' ')})_"
            rows.append(f'  - "{i["quote"]}" - {i["interview"]}, line {i["line"]} '
                        f'({i["evidence_type"].replace("_", " ")}){tag}')
        return "\n".join(rows) or "  - (all evidence excluded by founder)"

    groups = {"accept": [], "needs_evidence": [], "reject": []}
    for th in themes:
        r = reviews.get(th["id"], {})
        if r.get("verdict") in groups:
            groups[r["verdict"]].append((th, r))

    out = [f"# Customer discovery synthesis",
           f"_Generated {time.strftime('%Y-%m-%d')} with SignalSift. Every conclusion below was reviewed and "
           f"decided by the founder; the AI only proposed themes and found quotes._", ""]
    if ctx:
        out += [f"**Startup:** {ctx}", ""]
    if hyp:
        out += [f"**Hypothesis going in:** {hyp}", ""]
    out += [f"**Interviews analysed:** {len(interviews)} ({', '.join(interviews)})", ""]

    if decision:
        out += ["## Founder's decision", decision, ""]

    def section(title, items, empty):
        out.append(f"## {title}")
        if not items:
            out.extend([empty, ""])
            return
        for th, r in items:
            s = th["strength"]
            out.append(f"### {th['title']}")
            out.append(f"{th['claim']}")
            out.append(f"- Evidence strength: **{s['level']}** ({s['score']}/100: {s['breakdown']})")
            if r.get("note"):
                out.append(f"- Founder's note: {r['note']}")
            out.append(f"- Counter-evidence: {th['counter_evidence']}")
            out.append("- Supporting quotes:")
            out.append(quotes(th))
            contra = [insights[x] for x in th.get("contradicting_ids", []) if x in insights]
            if contra:
                out.append("- Contradicting quotes:")
                out.extend(f'  - "{i["quote"]}" - {i["interview"]}, line {i["line"]}' for i in contra)
            if th.get("next_question"):
                out.append(f"- Next question to ask: _{th['next_question']}_")
            out.append("")

    section("Validated (accepted by founder)", groups["accept"], "_No theme accepted yet._")
    section("Needs more evidence", groups["needs_evidence"], "_None._")
    section("Rejected by founder", groups["reject"], "_None._")

    if issues:
        out.append("## Interview technique: questions to rephrase next time")
        for i in issues[:12]:
            out.append(f'- {i.get("interview", "")} line {i["line"]}: "{i["question"]}" - {i["advice"]}')
        out.append("")

    usage = payload.get("usage") or {}
    if usage:
        out += ["## How this was produced",
                f"- Model calls: {usage.get('calls', 0)}, tokens: {usage.get('total_tokens', 0)} "
                f"(free tier, models: {', '.join(usage.get('models', {}).keys()) or 'n/a'})",
                "- Quote verification and evidence scores are computed by code, not by the model.", ""]
    return "\n".join(out)


def safe_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "interview"
