# SignalSift

[![CI](https://github.com/preksha2166/signalsift/actions/workflows/ci.yml/badge.svg)](https://github.com/preksha2166/signalsift/actions/workflows/ci.yml)

**Customer-discovery interviews turned into evidence you can check. You stay the one who decides.**

Built for the *AI Agents for Founders Challenge, HETIC 2026*.

**Demo video:** https://youtu.be/-vCXaGkDfvM · **Try it live:** https://signalsift.onrender.com (free tier; the first load may take ~40 s to wake up). Click **Try the demo** and run.

Founders run customer interviews, and then a pile of transcripts sits there. Turning them into
"what did we actually learn?" means hours of re-reading, highlighting quotes and sticky-note clustering,
and it is easy to see only what confirms the idea. SignalSift does the slow part (finding,
quoting, grouping and checking evidence) and hands every conclusion back to the founder at a
checkpoint that has to be completed.

![Architecture](docs/architecture.png)

## What it does

| Step | Who | What happens |
|---|---|---|
| 1. Set up | Founder | Transcripts, startup context, **hypothesis + confidence (0–100%)**. Privacy mode swaps names, emails and phone numbers for pseudonyms **in the browser**. |
| 2. Extract | LLM (1 call / interview) | Pains, workarounds, spending, each with a verbatim quote, line number and evidence type (*past behaviour > current behaviour > opinion > hypothetical*). |
| 3. Verify | Code | Every quote is found in the transcript (✓ / ≈ / ✕); interviewer quotes caught; leading questions, talk-time share and past-vs-future questions measured. |
| 4. Cluster | LLM (1 call) | Themes as claims that can be proven wrong, with **supporting and contradicting** quotes, devil's-advocate counter-evidence, a next question, and stance vs. the hypothesis. |
| 5. Score | Code | Each person counts by their strongest evidence; each contradicting person costs 12 points; unverified quotes count for nothing. Breakdown always shown. |
| 6. **Review (checkpoint)** | Founder | Accept / needs evidence / reject every theme, untick quotes, open quotes in context, **challenge the agent** (LLM answers from evidence only), evidence matrix, interview-technique tab. Weak evidence needs a written reason. |
| 7. **Decide** | Founder + code | **Bias check** from the founder's own choices, **prediction vs. evidence**, confidence before → after, and the decision written by the founder. |
| 8. Report | Code | Markdown/PDF: decision, reflection, themes with quotes and notes, **next interview guide**, technique table, measured time and token cost. |

Also: autosave and resume, export/import of a session (.json), keyboard shortcuts (J/K, A/N/R, C, ?), drag-and-drop
upload, mobile layout, and a server-side check that every theme has a decision (HTTP 409 otherwise).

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
verifier catches it, that ids the model invents are dropped, that contradictions and hypotheticals are scored
correctly, that challenge answers drop invented ids, and that the report is refused (HTTP 409) until every theme
has a verdict.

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
