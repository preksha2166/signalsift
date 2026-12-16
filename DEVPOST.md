# SignalSift: Devpost submission text

> Copy each section into the Devpost project page. Lines marked **[FILL]** need a real number or link
> from you before you submit.

**Tagline:** Customer interviews turned into evidence you can check. You decide what it means.

**Team:** Preksha Dewoolkar, Chirag Patankar

**Links:** Live demo: **[FILL Render URL]** · Code: https://github.com/preksha2166/signalsift · Video: **[FILL YouTube URL]**

---

## Inspiration

The founder step we picked is **customer discovery synthesis**: what happens *after* the interviews.
Founders are told to talk to customers, and most do. Then the transcripts pile up. Turning six
30-minute calls into "what did we learn?" takes an afternoon of re-reading and highlighting, and
the founder ends up remembering the quotes that agreed with them. "I'd totally pay for that!" counts as
validation, and the customer who said "honestly, that's not my problem" gets forgotten.

An AI that just summarises the interviews makes this worse: it sounds confident, it can invent quotes,
and it lets the founder skip the thinking. We wanted an agent that does the slow work and
then makes the founder **think harder**, not less.

## What it does

1. The founder pastes or uploads transcripts, a one-line description of the startup, and **the
   hypothesis they are testing**.
2. **Extract** (Llama 3.3 70B): for each interview, the pains, workarounds, current spending and
   requests, each with a **verbatim quote and line number**, and an honest evidence label:
   past behaviour > current behaviour > opinion > hypothetical.
3. **Verify** (plain code): every quote is searched for in the original transcript.
   ✓ verified / ≈ near match / ✕ not found. Quotes actually said by the *interviewer* are caught.
   Rules flag the founder's own leading questions ("Would you use…?", "Don't you think…?").
4. **Cluster** (Llama 3.3 70B): themes written as claims that can be proven wrong, each with **devil's-advocate
   counter-evidence** and a question to ask next time.
5. **Score** (plain code): evidence strength from *how many people* said it × *how strong* the
   evidence is. Unverified quotes count for zero. The breakdown is always visible.
6. **Human checkpoint**: the founder accepts, rejects, or marks "needs more evidence" on every theme,
   can untick quotes, opens any quote in its original context, and **has to justify accepting
   a theme built on weak evidence**. Then the founder writes their own decision. Until then the
   report cannot be created, and the server checks this as well.
7. **Report**: a Markdown file with only the founder's decisions, the sources behind them, what was
   rejected, and feedback on interview technique.

In the demo data (a fictional invoice-reminder startup) the founder's hypothesis is "designers lose hours
chasing invoices and would pay €15/month". The agent surfaces that the eager "I'd pay €20!" comes
from hypothetical questions, that one interviewee doesn't have the problem at all, and that the
strongest pain (from people who had actually paid for tools, debt collectors and late-fee clauses) is
**knowing who to chase and the awkwardness of it**, not writing reminders. The agent only
points this out. The founder decides.

## How we built it

- **Backend:** Python + FastAPI, stateless (nothing a founder pastes is stored).
- **Model:** Meta Llama 3.3 70B (open weights) on the **Groq free tier**, with Llama 3.1 8B as a
  backup model. Any OpenAI-compatible endpoint works, including **Ollama on a laptop with no account**.
- **Frontend:** one HTML page with plain JavaScript and no build step, so anyone can read and change it.
- **Design principle:** *the model proposes, code checks, the human decides.* Only two kinds of LLM call
  exist (extract, cluster). Verification, scoring, the checkpoint rules and the report are deterministic code.
- **Reliability:** JSON mode, an automatic "repair" retry when the JSON is invalid, rate-limit backoff that
  honours `Retry-After`, the backup model, chunking for long transcripts, insight ids invented by the model are
  dropped, every interview is handled separately (one failure doesn't stop the run), and automated tests
  with a mock model that deliberately makes up quotes.

## Architecture diagram

![Architecture](docs/architecture.png) (upload `docs/architecture.png` to the Devpost gallery)

## Challenges

- **Models paraphrase "verbatim" quotes.** We stopped asking the model to be honest and started *checking*:
  fuzzy matching separates exact quotes, light paraphrases and inventions.
- **The free-tier limit on tokens per minute.** We keep calls small (one per interview, one to cluster) and
  added backoff plus a backup model, so a run gets through slowly instead of failing.
- **Not letting the AI decide.** Early versions gave a "validated: yes/no" verdict. We removed it: the
  agent now gives strength *with a breakdown* and counter-evidence, and the founder writes the conclusion.

## What we learned

The most useful thing an agent can do for critical thinking is make weak evidence *visible* and stop
the user before they skip past it: labelling hypotheticals, refusing invented quotes, and asking "why do you
accept this?" exactly when the evidence is thin.

## What's next

Direct import from Otter/Zoom/Meet transcripts, tracking themes across interview rounds, and
anonymising names automatically before anything is sent to a model.

---

## AI Disclosure Statement

### Models used by the agent at runtime

| Model | Provider | Role in the agent | Plan | Calls per run |
|---|---|---|---|---|
| Llama 3.3 70B Versatile (`llama-3.3-70b-versatile`), open weights (Meta Llama 3.3 Community License) | Groq API | Extracts insights + quotes from each interview; clusters themes with counter-evidence | **Free tier** (no card) | 1 per interview (+1 per extra 9k-character chunk) + 1 for clustering |
| Llama 3.1 8B Instant (`llama-3.1-8b-instant`), open weights | Groq API | Backup only: used if the main model is rate-limited or fails | **Free tier** | 0 in a normal run |
| Optional: any Ollama model (e.g. `llama3.1`) | Local, self-hosted | Same roles, fully offline | Open weights, free | Same |

**Measured on the 4-interview demo:** **[FILL]** calls, **[FILL]** tokens in total (about **[FILL]** in /
**[FILL]** out). The app prints these numbers on the review screen and in the report of every run.
Rough guide: about 1,500–2,500 tokens per short interview plus about 2,000–3,000 for clustering. A 4-interview
run uses well under the free tier's daily allowance.

No paid credits, paid plans or premium subscriptions are used at runtime.

### Non-AI components
Quote verification (Python `difflib`), leading-question rules (regular expressions), evidence
scoring, checkpoint enforcement and report generation are deterministic code.

### AI used while building (declared)
- **Claude Code (Anthropic, Claude Opus 5.5)** helped write the code, prompts, tests, sample
  transcripts, architecture diagram and the first drafts of this documentation. The team reviewed,
  tested and edited the output. Claude is **not** used anywhere in the running agent.
- **[FILL any other tool you used, e.g. ChatGPT for the video script, or delete this line]**

### Secrets
No API keys are in the repository, video or exports. The server reads `GROQ_API_KEY` from the
environment. A key a user pastes into Settings is kept in that browser tab's session storage only, and is
sent per request and never stored.

---

## Time-Saved Report

**Task:** turning a round of customer-discovery interviews into a synthesis a founder can act on
and share with co-founders or advisors.

### Before (manual)
1. Re-read each transcript and highlight quotes (often twice: once to read, once to tag).
2. Write notes per interview.
3. Copy quotes onto sticky notes or a spreadsheet and cluster them (affinity mapping).
4. Write a summary.

Our time model (also shown live in the app, from the actual word count):

| Step | Estimate |
|---|---|
| Read + tag | 2 × words ÷ 150 words/min |
| Per-interview notes | 10 min × interviews |
| Cross-interview clustering | 20 min + 5 min × interviews |
| Summary write-up | 15 min |

For a **typical round of 5 interviews of 30 minutes (about 22,500 words)** this gives about **6.8 hours**:
300 min of reading/tagging + 50 notes + 45 clustering + 15 write-up. That is in line with the common UX-research rule of
thumb that analysis takes 2–3× the interview time.

For the **4 short demo interviews (1,075 words)** the model gives about **109 min**.

### After (with SignalSift)
| Step | Time |
|---|---|
| Paste/upload transcripts + hypothesis | ~2 min |
| Agent run | **[FILL measured, e.g. 20–40 s]** |
| Founder review at the checkpoint (reading themes, opening quotes in context, notes, decision) | **[FILL measured]** min |
| Report | instant |

**Measured trial:** **[FILL: e.g. "Chirag synthesised the 4 demo interviews by hand in __ min; Preksha did it
with SignalSift in __ min including the full review."]**

**Estimated saving:** about **70–85% of synthesis time** for a real interview round, mostly from
not having to re-read everything to find and copy quotes. We deliberately do **not** count the review time as
saved: the checkpoint is meant to take a few minutes of real thinking.

Saving that is hard to put in minutes: the interview-technique feedback improves the *next* round of
interviews, and the evidence labels stop a founder building on "I'd totally pay for that".

---

## Human Judgment

| The agent does | The founder decides | Why |
|---|---|---|
| Finds candidate pains, workarounds and spending, with quotes | Which quotes to trust (each can be unticked or opened in context) | The model can misread sarcasm, context or a polite "yes" |
| Labels evidence type and checks quotes exist | Whether a near-match quote still means the same thing | Verification can't judge meaning, only wording |
| Proposes themes, with counter-evidence and a strength breakdown | **Accept / Needs more evidence / Reject** for every theme | Which pattern matters depends on the founder's market, strategy and appetite for risk |
| Flags weak or soft evidence | Must **write a reason** to accept a theme built on weak or soft evidence | This adds friction exactly where confirmation bias does most damage |
| Suggests a next interview question per theme | What to do next, **written by the founder**: the agent never drafts it | The decision (pivot, keep going, interview more) is the founder's job |
| Builds the report from those decisions | Whether and with whom to share it | The agent takes no outside action |

**Why this design:** an agent that says "validated ✅" replaces judgment. Ours shows *why* a claim might be
true (quotes, reasoning), *why it might not be* (counter-evidence, weak-evidence labels, the founder's own
leading questions), and then makes the founder take a position. The checkpoint is enforced in the UI and
again on the server, so it can't be skipped.

---

## Responsible AI

**Data used.** Only the transcripts and context the founder provides. The demo interviews are
**synthetic**, written for this project (fictional startup "PayNudge"); no real person's data is included.

**Privacy.** SignalSift's server is stateless: it stores no transcripts, results or keys and has no
database. Transcripts **are sent to the model provider** (Groq) to be processed and fall under that provider's
terms. The UI warns about this before a run and suggests removing names. For sensitive interviews, run with
**Ollama** locally and nothing leaves the laptop. Founders should get interviewees' consent before running recordings through
any AI tool.

**Known limitations.**
- Transcripts need one speaker turn per line. Poorly formatted exports can mislabel who is speaking.
- English-first: the prompts and leading-question rules are written in English. Other languages work less reliably
  and the rules will miss non-English leading questions.
- Quote verification checks *wording*, not *meaning*: a real quote can still be taken out of context.
  That's why "see in context" is one click away.
- The strength score is a simple, transparent rule (number of people × evidence type). It ignores who the
  interviewee is, so five people outside the target market still score "strong".
- The time-saved model is an estimate. Your times will vary.
- Free-tier rate limits: a large batch can slow down, or need the user's own free key.

**Bias and failure cases.**
- LLMs tend to agree with the user. We tell the model not to bend data to the hypothesis and require
  counter-evidence, but it can still over-cluster around the founder's framing.
- The model may label evidence wrongly (e.g. call an opinion "past behaviour"). The quote is always shown so
  the founder can check.
- Outspoken interviewees produce more quotes and can dominate themes. Scoring counts *people*, not quotes,
  to soften this.
- If the model returns broken output, the app retries, switches to the backup model, and shows a clear error
  for that interview while still processing the others.
- Insight ids the model invents are dropped, and quotes it invents are marked ✕ and given zero weight.

**Human oversight.** No action is taken outside the app. The only output is a report the founder chooses to download.
