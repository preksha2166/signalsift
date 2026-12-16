# SignalSift

**Customer-discovery interviews turned into evidence you can check. You stay the one who decides.**

Built for the *AI Agents for Founders Challenge, HETIC 2026*.

Founders run customer interviews, and then a pile of transcripts sits there. Turning them into
"what did we actually learn?" means hours of re-reading, highlighting quotes and sticky-note clustering,
and it is easy to see only what confirms the idea. SignalSift does the slow part (finding,
quoting, grouping and checking evidence) and hands every conclusion back to the founder at a
checkpoint that has to be completed.

![Architecture](docs/architecture.png)

## What it does

1. **Extract** (LLM, one call per interview): pains, workarounds, spending, requests, each with a
   verbatim quote, line number and evidence type (*past behaviour, current behaviour, opinion,
   hypothetical*).
2. **Verify** (code, no AI): every quote is searched for in the original transcript and marked
   ✓ verified, ≈ near match, or ✕ not found. Quotes that were actually said by the interviewer are
   caught. Rule-based checks flag leading, hypothetical and pitching questions.
3. **Cluster** (LLM, one call): themes written as claims that can be proven wrong, each with the agent's
   reasoning, the quotes that **support** it and the quotes that **contradict** it, devil's-advocate
   counter-evidence, and a past-focused question to ask next time.
4. **Score** (code, no AI): evidence strength = interviewees, each weighted by their strongest evidence
   (someone who paid for a fix counts more than three people saying "I'd pay"), minus 12 points for each
   interviewee who contradicts the theme. Unverified quotes count for nothing. The breakdown is shown,
   not just the number. Strong evidence that fits no theme triggers a warning.
5. **Human checkpoint**: for each theme the founder chooses *Accept / Needs more evidence / Reject*,
   can untick quotes they don't trust, opens any quote in context, and **must write a reason to
   accept a theme that rests on weak or soft evidence**. The founder also writes the decision
   themselves. The report button stays locked until this is done, and the server checks it again.
6. **Report** (code, no AI): Markdown containing only what the founder decided, with sources,
   rejected themes, interview-technique feedback, and the model calls and tokens used.

## Run it locally (about 2 minutes)

Requirements: Python 3.10+ and a free Groq API key (runs OpenAI's open-weight gpt-oss-120b) from <https://console.groq.com> (no card needed).

```bash
git clone https://github.com/preksha2166/signalsift.git
cd signalsift
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then paste your key after GROQ_API_KEY=
python -m uvicorn app.main:app --port 8765
```

Open <http://localhost:8765>, click **Load 4 demo interviews**, then **Run the agent**.

No key on the server? Paste your own free key under **Settings** in the app. It stays in that browser
tab only and is never stored.

### 100% local, with no account (Ollama)

```bash
ollama pull gpt-oss:20b
# in .env:
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=gpt-oss:20b
LLM_FALLBACK_MODEL=gpt-oss:20b
```

Transcripts then never leave your machine. gpt-oss-20b needs about 16 GB of memory and is weaker than gpt-oss-120b,
but the code checks (quote verification, scoring, the checkpoint) work the same way.

### Deploy for free (Render)

`render.yaml` is included: create a new Blueprint on Render, point it at this repo, and set
`GROQ_API_KEY` as a secret environment variable. The server is stateless and stores nothing.

## Transcript format

One speaker turn per line: `Interviewer: …` / `Maya: …`. The interviewer is recognised by name
(set it in the app) or by common labels (`Interviewer`, `Q`, `Me`, `Founder`). If none matches,
the first speaker is assumed to be the interviewer. Timestamps like `[00:12]` are ignored.

## Tests

```bash
python -m pytest -q
```

The tests use a mock model that deliberately makes up a quote in every interview, and check that the
verifier catches it, that ids the model invents are dropped, and that the report is refused (HTTP 409)
until every theme has a verdict.

## Project layout

```
app/transcript.py   parsing, quote verification, leading-question rules   (no AI)
app/llm.py          OpenAI-compatible client: JSON mode, retries, fallback, token counter
app/prompts.py      the two prompts
app/pipeline.py     agent steps, evidence scoring, time estimate, report builder
app/main.py         FastAPI routes, rate limit, server-side checkpoint check
static/             single-page UI (no framework, no build step)
samples/            4 synthetic demo interviews (fictional startup "PayNudge")
docs/               architecture diagram
DEVPOST.md          AI disclosure, time saved, human judgment, responsible AI
```

## License

MIT
