"""Deterministic fake model for automated tests and offline UI development.
Never used in a real run (the UI shows the model name, so a mock run is obvious)."""
import re


def mock_response(system: str, user: str) -> dict:
    if "pushing back on a theme" in system:
        ids = re.findall(r"^(\S+-\d+) \|", user, re.M)
        return {"response": f"Partly. {ids[0]} agrees with you.", "agrees_ids": ids[:1],
                "disagrees_ids": ids[1:2] + ["bogus"], "missing": "Nobody described paying."}
    if "Group them into themes" in system:
        ids = re.findall(r"^(\S+-\d+) \|", user, re.M)
        half = max(1, len(ids) // 2)
        return {"themes": [
            {"title": "Mock theme A", "claim": "Customers report problem A.", "stance": "support", "supporting_ids": ids[:half], "contradicting_ids": ids[half:half + 1],
             "reasoning": "Grouped by mock.", "counter_evidence": "Mock data only.",
             "next_question": "When did this last happen?"},
            {"title": "Mock theme B", "claim": "Customers report problem B.", "stance": "sideways", "supporting_ids": ids[half:] + ["bogus-id"],
             "reasoning": "Grouped by mock.", "counter_evidence": "", "next_question": "What did you try?"},
        ]}
    lines = re.findall(r"^L(\d+) \[INTERVIEWEE\] [^:]+: (.+)$", user, re.M)
    insights = []
    for n, (no, text) in enumerate(lines[:4]):
        words = text.split()
        insights.append({"kind": "pain", "summary": "Mock insight", "quote": " ".join(words[:12]),
                         "line": int(no), "evidence_type": ["past_behavior", "opinion", "hypothetical", "current_behavior"][n % 4],
                         "intensity": 3, "reasoning": "mock"})
    insights.append({"kind": "pain", "summary": "Invented", "quote": "this sentence was never said by anyone at all",
                     "line": 1, "evidence_type": "past_behavior", "intensity": 5, "reasoning": "mock hallucination"})
    return {"insights": insights, "interviewer_issues": []}
