"""SignalSift web server. Stateless: the browser holds the run, so it deploys
on any free host and nothing a founder pastes is stored on the server."""
from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv()

from app import pipeline  # noqa: E402
from app.llm import LLMClient, LLMError, config  # noqa: E402
from app.transcript import parse_transcript  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAX_INTERVIEWS = 8
MAX_CHARS = 40_000
RATE_PER_HOUR = int(os.getenv("RATE_LIMIT_PER_HOUR", "60"))  # protects the shared free key

app = FastAPI(title="SignalSift", docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
_hits: dict[str, deque] = defaultdict(deque)


def _rate_limit(request: Request, own_key: str | None):
    if own_key:  # people using their own free key are not limited by us
        return
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0]
    q, now = _hits[ip], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= RATE_PER_HOUR:
        raise HTTPException(429, "Demo rate limit reached for the shared free key. Paste your own free Groq key in Settings, or try again in an hour.")
    q.append(now)


def _client(own_key: str | None) -> LLMClient:
    return LLMClient(api_key=(own_key or "").strip() or None)


class Interview(BaseModel):
    id: str
    name: str = Field(max_length=80)
    text: str = Field(max_length=MAX_CHARS)


class ExtractReq(BaseModel):
    interview: Interview
    context: str = Field("", max_length=1000)
    interviewer_label: str = Field("", max_length=30)


class ThemesReq(BaseModel):
    insights: list[dict] = Field(max_length=200)
    context: str = Field("", max_length=1000)
    hypothesis: str = Field("", max_length=1000)
    total_interviews: int = Field(ge=1, le=MAX_INTERVIEWS)
    words: int = 0


class ChallengeReq(BaseModel):
    theme: dict
    challenge: str = Field(min_length=3, max_length=600)
    insights: list[dict] = Field(max_length=200)
    context: str = Field("", max_length=1000)


@app.exception_handler(LLMError)
async def llm_error(_req, exc: LLMError):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/health")
def health():
    c = config()
    return {"ok": True, "model": c["model"], "fallback_model": c["fallback_model"],
            "provider_url": c["base_url"], "server_key": bool(c["api_key"]) or c["provider"] == "mock",
            "max_interviews": MAX_INTERVIEWS}


@app.get("/api/samples")
def samples():
    out = []
    for p in sorted((ROOT / "samples").glob("*.txt")):
        out.append({"name": p.stem.replace("_", " ").title(), "text": p.read_text(encoding="utf-8")})
    meta = (ROOT / "samples" / "CONTEXT.md").read_text(encoding="utf-8").split("\n---\n")
    return {"context": meta[0].strip(), "hypothesis": meta[1].strip() if len(meta) > 1 else "", "interviews": out}


@app.post("/api/extract")
def extract(req: ExtractReq, request: Request, x_llm_key: str | None = Header(None)):
    _rate_limit(request, x_llm_key)
    t = parse_transcript(pipeline.slug(req.interview.id), req.interview.name, req.interview.text,
                         req.interviewer_label or None)
    if len(t.lines) < 3:
        raise HTTPException(422, f"'{req.interview.name}' is too short to analyse (need a few speaker turns).")
    llm = _client(x_llm_key)
    result = pipeline.extract_interview(llm, t, req.context)
    result["usage"] = llm.usage.as_dict()
    return result


@app.post("/api/themes")
def themes(req: ThemesReq, request: Request, x_llm_key: str | None = Header(None)):
    _rate_limit(request, x_llm_key)
    if not req.insights:
        raise HTTPException(422, "No insights to cluster. Every interview came back empty.")
    llm = _client(x_llm_key)
    result = pipeline.build_themes(llm, req.insights, req.context, req.hypothesis, req.total_interviews)
    result["usage"] = llm.usage.as_dict()
    result["manual_estimate"] = pipeline.manual_minutes_estimate(req.words, req.total_interviews)
    return result


@app.post("/api/challenge")
def challenge(req: ChallengeReq, request: Request, x_llm_key: str | None = Header(None)):
    _rate_limit(request, x_llm_key)
    llm = _client(x_llm_key)
    result = pipeline.challenge_theme(llm, req.theme, req.challenge.strip(), req.insights, req.context)
    result["usage"] = llm.usage.as_dict()
    return result


@app.post("/api/report", response_class=PlainTextResponse)
def report(payload: dict):
    themes_ = payload.get("themes", [])
    reviews = payload.get("reviews", {})
    pending = [t["title"] for t in themes_ if not reviews.get(t["id"], {}).get("verdict")]
    if pending:  # the checkpoint is enforced on the server too, not only in the UI
        raise HTTPException(409, f"Review every theme first. Still undecided: {', '.join(pending)}")
    return pipeline.build_report(payload)
