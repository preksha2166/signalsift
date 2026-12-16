"""Transcript parsing and deterministic (no-LLM) checks.

Everything in this file runs locally without any model call. It is what lets the
founder *check* the agent instead of trusting it:
  - every quote the model cites is searched for in the original transcript;
  - quotes that were actually said by the interviewer are caught;
  - leading / hypothetical interviewer questions are flagged by rules.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

INTERVIEWER_LABELS = {"interviewer", "q", "me", "founder", "i", "int", "host", "moderator"}
SPEAKER_RE = re.compile(r"^\s*\[?(?:\d{1,2}:\d{2}(?::\d{2})?\]?\s*)?([A-Za-z][\w .'-]{0,30}?)\s*:\s*(.*)$")


@dataclass
class Line:
    no: int            # 1-based line number in the original transcript
    speaker: str
    text: str
    is_interviewer: bool


@dataclass
class Transcript:
    id: str
    name: str
    lines: list[Line] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return sum(len(l.text.split()) for l in self.lines)

    def numbered(self) -> str:
        """Text sent to the model: line numbers + speaker role, so it can cite."""
        out = []
        for l in self.lines:
            role = "INTERVIEWER" if l.is_interviewer else "INTERVIEWEE"
            out.append(f"L{l.no} [{role}] {l.speaker}: {l.text}")
        return "\n".join(out)


def parse_transcript(tid: str, name: str, raw: str, interviewer_label: str | None = None) -> Transcript:
    labels = set(INTERVIEWER_LABELS)
    if interviewer_label:
        labels.add(interviewer_label.strip().lower())
    t = Transcript(id=tid, name=name)
    last_speaker, last_is_int = "Unknown", False
    for i, raw_line in enumerate(raw.splitlines(), start=1):
        if not raw_line.strip():
            continue
        m = SPEAKER_RE.match(raw_line)
        if m and len(m.group(1).split()) <= 3:
            speaker, text = m.group(1).strip(), m.group(2).strip()
            is_int = speaker.lower() in labels
        else:  # continuation of the previous speaker's turn
            speaker, text, is_int = last_speaker, raw_line.strip(), last_is_int
        t.lines.append(Line(i, speaker, text, is_int))
        last_speaker, last_is_int = speaker, is_int
    # If nobody matched an interviewer label, assume the first speaker is the interviewer.
    if t.lines and not any(l.is_interviewer for l in t.lines):
        first = t.lines[0].speaker
        for l in t.lines:
            l.is_interviewer = l.speaker == first
    return t


def chunk_lines(t: Transcript, max_chars: int = 9000) -> list[list[Line]]:
    chunks, cur, size = [], [], 0
    for l in t.lines:
        n = len(l.text) + 40
        if cur and size + n > max_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(l)
        size += n
    if cur:
        chunks.append(cur)
    return chunks


# ---------------------------------------------------------------- quote checks

def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[^\w\s']", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def verify_quote(t: Transcript, quote: str, hint_line: int | None = None) -> dict:
    """Locate a quote in the transcript.

    status: "verified"  - found verbatim (ignoring case/punctuation)
            "close"     - >= 85% similar to a passage (model paraphrased slightly)
            "not_found" - could not locate it: treat as unsupported
    Also reports whether the matched line was spoken by the interviewer.
    """
    q = _norm(quote)
    if len(q) < 4:
        return {"status": "not_found", "line": None, "speaker": None, "by_interviewer": False, "score": 0.0}

    # 1) exact match on single lines, then on pairs of adjacent lines
    windows = [(l, l, _norm(l.text)) for l in t.lines]
    windows += [(a, b, _norm(a.text + " " + b.text)) for a, b in zip(t.lines, t.lines[1:]) if a.speaker == b.speaker]
    for a, _b, text in windows:
        if q in text:
            return {"status": "verified", "line": a.no, "speaker": a.speaker,
                    "by_interviewer": a.is_interviewer, "score": 1.0}

    # 2) fuzzy: best partial match of the quote inside any window
    best = (0.0, None)
    for a, _b, text in windows:
        if not text:
            continue
        sm = SequenceMatcher(None, q, text, autojunk=False)
        blocks = sm.get_matching_blocks()
        matched = sum(b.size for b in blocks)
        score = matched / len(q)
        if hint_line and a.no == hint_line:
            score += 0.02
        if score > best[0]:
            best = (score, a)
    score, line = best
    if line is not None and score >= 0.85:
        return {"status": "close", "line": line.no, "speaker": line.speaker,
                "by_interviewer": line.is_interviewer, "score": round(min(score, 1.0), 2)}
    return {"status": "not_found", "line": None, "speaker": None, "by_interviewer": False,
            "score": round(score, 2)}


# ------------------------------------------------------- interviewer-bias rules
# Based on well-known customer-discovery guidance ("talk about their life, not
# your idea; ask about the past, not the future; don't fish for compliments").
LEADING_RULES = [
    (r"\bhow much would you pay\b", "hypothetical",
     "Price answers to hypotheticals are unreliable. Ask what they currently spend on this problem."),
    (r"\b(would|will) you (use|pay|buy|try|switch|sign up|recommend)\b", "hypothetical",
     "Asks about future behaviour, which people over-promise. Ask what they did last time instead."),
    (r"\b(don'?t|wouldn'?t|isn'?t|aren'?t|doesn'?t) (you|it|that|this)\b.*\?", "leading",
     "Negative-question form pushes towards 'yes'. Ask an open question."),
    (r"\b(do|did) you (like|love)\b", "compliment",
     "Fishing for compliments produces polite, meaningless answers."),
    (r"\bif (we|i|there was|there were|someone) (built|made|had|offered|created)\b", "pitching",
     "Pitching the idea mid-interview biases the rest of the conversation."),
    (r"\b(would|could) (it|that|this) be (useful|helpful|valuable|great|nice)\b", "hypothetical",
     "Almost everyone says 'yes' to 'would it be useful'. Ask how they solve it today."),
    (r"\b(our|my) (app|product|tool|idea|solution)\b", "pitching",
     "Mentioning your product shifts the interview from their problem to your solution."),
]


def flag_interviewer_questions(t: Transcript) -> list[dict]:
    flags = []
    for l in t.lines:
        if not l.is_interviewer:
            continue
        low = l.text.lower()
        for pattern, kind, advice in LEADING_RULES:
            if re.search(pattern, low):
                flags.append({"line": l.no, "question": l.text, "issue": kind,
                              "advice": advice, "source": "rule"})
                break
    return flags


# ------------------------------------------------------ interview quality stats
PAST_Q = re.compile(r"\b(last time|when did|did you|have you|tell me about|walk me through|what happened|how did|how do you|what do you (use|do)|when was)\b")
FUTURE_Q = re.compile(r"\b(would|will|could) you\b|\bif (we|i|there|you|someone)\b|\bwhat would\b")


def interview_stats(t: Transcript, flags: list[dict]) -> dict:
    """Deterministic interview-technique metrics (good discovery interviews: customer talks most,
    questions are about the past, few leading questions)."""
    w_int = sum(len(l.text.split()) for l in t.lines if l.is_interviewer)
    w_cus = sum(len(l.text.split()) for l in t.lines if not l.is_interviewer)
    qs = [l.text.lower() for l in t.lines if l.is_interviewer and "?" in l.text]
    future = sum(1 for q in qs if FUTURE_Q.search(q))
    past = sum(1 for q in qs if PAST_Q.search(q) and not FUTURE_Q.search(q))
    return {"interviewer_words": w_int, "customer_words": w_cus,
            "interviewer_talk_share": round(w_int / max(w_int + w_cus, 1), 2),
            "questions": len(qs), "past_questions": past, "future_questions": future,
            "leading_questions": len(flags)}
