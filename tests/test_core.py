import os
os.environ["LLM_PROVIDER"] = "mock"

from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.pipeline import build_report, score_theme
from app.transcript import flag_interviewer_questions, parse_transcript, verify_quote

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
client = TestClient(app)


def maya():
    return parse_transcript("maya", "Maya", (SAMPLES / "01_maya_brand_designer.txt").read_text(encoding="utf-8"))


def test_parse_roles():
    t = maya()
    assert t.lines[0].is_interviewer and not t.lines[1].is_interviewer
    assert t.lines[1].speaker == "Maya"


def test_verify_exact_close_missing_and_interviewer():
    t = maya()
    assert verify_quote(t, "I have a column for the due date")["status"] == "verified"
    assert verify_quote(t, "i have a column for the due-date!")["status"] == "verified"
    assert verify_quote(t, "I paid for an invoicing tool for around a year, 12 euros a month")["status"] == "close"
    assert verify_quote(t, "I would happily pay 50 euros a month for this")["status"] == "not_found"
    r = verify_quote(t, "Wouldn't it be great if the reminders were written in your own voice")
    assert r["status"] == "verified" and r["by_interviewer"]


def test_leading_question_rules():
    t = parse_transcript("lena", "Lena", (SAMPLES / "03_lena_ux_freelancer.txt").read_text(encoding="utf-8"))
    issues = {i["issue"] for i in flag_interviewer_questions(t)}
    assert "hypothetical" in issues
    assert len(flag_interviewer_questions(t)) >= 3


def test_score_excludes_unverified():
    base = dict(by_interviewer=False, verification="verified")
    good = [dict(base, interview_id="a", evidence_type="past_behavior"), dict(base, interview_id="b", evidence_type="past_behavior")]
    soft = [dict(base, interview_id="a", evidence_type="hypothetical"), dict(base, interview_id="a", evidence_type="past_behavior", verification="not_found")]
    assert score_theme(good, 2)["level"] == "strong"
    s = score_theme(soft, 4)
    assert s["level"] == "weak" and s["only_soft_evidence"] and "excluded" in s["breakdown"]


def test_full_api_flow_with_checkpoint():
    s = client.get("/api/samples").json()
    assert len(s["interviews"]) == 4 and s["hypothesis"]
    insights, words = [], 0
    for n, iv in enumerate(s["interviews"]):
        r = client.post("/api/extract", json={"interview": {"id": f"iv{n}", "name": iv["name"], "text": iv["text"]}, "context": s["context"]})
        assert r.status_code == 200, r.text
        body = r.json()
        # the mock invents one quote per interview: it must be caught
        assert any(i["verification"] == "not_found" and i["warnings"] for i in body["insights"])
        insights += body["insights"]; words += body["words"]
    th = client.post("/api/themes", json={"insights": insights, "total_interviews": 4, "words": words}).json()
    assert th["themes"] and th["manual_estimate"]["total"] > 30
    all_ids = {i["id"] for i in insights}
    assert all(x in all_ids for t in th["themes"] for x in t["insight_ids"])  # bogus id dropped
    payload = {"themes": th["themes"], "insights": insights, "reviews": {}, "decision": "Interview more agencies."}
    # checkpoint enforced server-side
    assert client.post("/api/report", json=payload).status_code == 409
    payload["reviews"] = {t["id"]: {"verdict": "accept" if k == 0 else "needs_evidence", "note": "ok"} for k, t in enumerate(th["themes"])}
    assert th["themes"][0]["stance"] == "neutral"  # no hypothesis given -> always neutral
    ch = client.post("/api/challenge", json={"theme": th["themes"][0], "challenge": "Tom is an outlier", "insights": insights}).json()
    assert ch["agrees_ids"] and "bogus" not in ch["disagrees_ids"] and "Mom" not in ch["response"]
    payload["reviews"][th["themes"][0]["id"]]["challenges"] = [ch]
    payload["reflection"] = {"confidence_before": 70, "confidence_after": 40, "notes": ["You accepted a weak theme."]}
    payload["names"] = {"Participant 1": "Maya"}
    payload["stats"] = [body["stats"] | {"interview": "Participant 1"}]
    rep = client.post("/api/report", json=payload)
    assert rep.status_code == 200 and "Founder's decision" in rep.text and "Needs more evidence" in rep.text
    assert "70% before" in rep.text and "Founder challenged" in rep.text and "Next interview guide" in rep.text
    assert "| Maya |" in rep.text


def test_rejects_tiny_transcript():
    r = client.post("/api/extract", json={"interview": {"id": "x", "name": "x", "text": "hello"}})
    assert r.status_code == 422


def test_contradiction_lowers_score_and_is_not_support():
    base = dict(by_interviewer=False, verification="verified", evidence_type="current_behavior")
    sup = [dict(base, interview_id="a"), dict(base, interview_id="b")]
    alone = score_theme(sup, 4)
    contested = score_theme(sup, 4, [dict(base, interview_id="c")])
    assert contested["score"] == alone["score"] - 12 and contested["against"] == 1
    assert contested["interviewees"] == 2 and "contradicted by 1" in contested["breakdown"]


def test_hypothetical_does_not_contradict_behaviour():
    base = dict(by_interviewer=False, verification="verified", evidence_type="current_behavior")
    sup = [dict(base, interview_id="a")]
    s = score_theme(sup, 4, [dict(base, interview_id="c", evidence_type="hypothetical")])
    assert s["against"] == 0


def test_many_hypotheticals_stay_weak():
    base = dict(by_interviewer=False, verification="verified", evidence_type="hypothetical")
    s = score_theme([dict(base, interview_id=x) for x in "abc"], 4)
    assert s["level"] == "weak" and s["only_soft_evidence"]


def test_interview_stats():
    from app.transcript import interview_stats
    t = parse_transcript("lena", "Lena", (SAMPLES / "03_lena_ux_freelancer.txt").read_text(encoding="utf-8"))
    st = interview_stats(t, flag_interviewer_questions(t))
    assert st["future_questions"] >= 3 and st["past_questions"] >= 2 and 0 < st["interviewer_talk_share"] < 1


# ------------------------------------------------------------ fabricated quotes

def test_quote_stitched_across_speakers_is_not_verified():
    # interviewer question + customer answer glued together is not something either person said
    t = maya()
    r = verify_quote(t, "Walk me through the last time a client paid you late. Last month, actually.")
    assert r["status"] != "verified"


def test_quote_with_changed_number_is_not_verified():
    t = maya()
    assert verify_quote(t, "A bakery owed me 1,800 euros for a full rebrand")["status"] == "verified"
    assert verify_quote(t, "A bakery owed me 9,000 euros for a full rebrand")["status"] != "verified"


def test_too_short_quote_is_not_found():
    assert verify_quote(maya(), "ok")["status"] == "not_found"


class _FakeLLM:
    """Stands in for a model that invents one of its two quotes."""

    def json_call(self, system, user):
        return {"insights": [
            {"kind": "pain", "summary": "Chasing late payments", "quote": "I have a column for the due date",
             "line": 6, "evidence_type": "past_behavior", "intensity": 3},
            {"kind": "spend", "summary": "Would pay a lot", "quote": "I would gladly pay 80 euros a month for a fix",
             "line": 10, "evidence_type": "hypothetical", "intensity": 5},
        ], "interviewer_issues": []}


def test_extract_interview_flags_invented_quote():
    from app.pipeline import extract_interview
    out = extract_interview(_FakeLLM(), maya(), "")
    real, fake = out["insights"]
    assert real["verification"] == "verified" and not real["warnings"]
    assert fake["verification"] == "not_found"
    assert any("not found" in w for w in fake["warnings"])
    # and an invented quote never counts towards a theme's strength
    s = score_theme([dict(fake, interview_id="a"), dict(fake, interview_id="b")], 2)
    assert s["level"] == "weak"
