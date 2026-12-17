# SignalSift demo video: script and recording guide

**Target length:** 2:45 to 2:55 after editing (the limit is 3:00).
**Your job:** record **one screen recording with your voice**, following the scenes below.
**My job:** cut the pauses and retakes, speed up the waiting, and add the title card, zoom-ins,
captions, the architecture slide and the end card. Then I export the final MP4.

Read the words in **"Say"** at a calm pace. Do the clicks in **"Do"** while you talk. The app is
the same on every run, but **the AI's themes and scores change a little each time**. If yours
differ, say what you actually see. Never read out a number that isn't on screen.

---

## Before you record (5 minutes)

1. **Wake the site:** open https://signalsift.onrender.com and wait until it loads, then close the tab.
2. Open a **new InPrivate window** in Edge (Ctrl+Shift+N). That way there's no saved session and no
   extensions. Go to https://signalsift.onrender.com
3. Press **F11** for full screen, and **Ctrl + plus** once (110%) so the text is readable on YouTube.
4. Turn on **Do Not Disturb** (Windows notifications) and close Slack, WhatsApp and so on.
5. Open **OBS Studio**:
   - Settings → Video: Base and Output **1920x1080**, **30 FPS**.
   - Settings → Output → Recording Format: **mp4** (or mkv, which I can convert).
   - Sources: **+ → Display Capture** (your screen). Under Audio Mixer, check your **Mic** moves when you talk.
   - Put on earphones with a mic if you have them. They sound better than a laptop mic.
   - *No OBS?* Press **Win + Alt + R** (Xbox Game Bar) to record the browser window. Turn the mic on with
     Win + G first.
6. Do **one practice run without recording**, so the clicks feel natural.

**Mistakes are fine.** If you stumble, stop, wait 2 seconds and say the sentence again. I'll cut the
bad take. Also pause about 2 seconds **between scenes**.

---

## Scene 1. The problem (about 0:00 to 0:15)

**Screen:** the SignalSift landing page, untouched. (I put the title card over the first 4 seconds.)

**Say:**
> "Every founder is told: go talk to customers. So you do. And then you're stuck with hours of
> transcripts, and a hypothesis you *want* to be true. SignalSift turns interviews into evidence you
> can check, and it keeps the founder as the one who decides."

---

## Scene 2. Setup (about 0:15 to 0:35)

**Do:**
1. Click **▶ Try the demo: 4 interviews**.
2. Move the mouse over the **hypothesis** text.
3. Drag the **"How confident are you"** slider to **70%**.
4. Point at the **privacy** toggle (leave it on).

**Say:**
> "This is a fictional startup, PayNudge, with four customer interviews. My hypothesis: freelancers
> lose hours chasing late invoices and would pay fifteen euros a month to automate it. I'm seventy
> percent sure. Privacy mode is on: names, emails and phone numbers are replaced in the browser,
> *before* anything reaches the AI."

---

## Scene 3. The agent works (about 0:35 to 0:55)

**Do:**
1. Click **Run the agent →**.
2. In **"While you wait: make a prediction"**, type:
   `They'll say they'd pay for reminders.`
3. Wait for it to finish (I'll speed this part up).

**Say (while it runs):**
> "The agent runs on gpt-oss, an open-weight model on Groq's free tier. About five calls, twelve
> thousand tokens, zero dollars. While it works, it asks me to write down my prediction, so I can't
> fool myself later."

---

## Scene 4. The human checkpoint (about 0:55 to 1:50). The most important part

**Do and say, in this order:**

**4a.** The review screen appears. Move slowly down the first theme card: the strength badge, the meter,
"supports" or "contradicts", and the quotes.
> "Now the human checkpoint. Nothing goes into the report until I judge every theme. Each one shows how
> strong the evidence is, who said it, and whether it supports or contradicts my hypothesis."

**4b.** Click **see in context** on one quote. The transcript opens at that line.
> "Every quote is checked by plain code against the real transcript, not by the AI. Here's the exact
> line it came from."

**4c.** Scroll to the theme that **contradicts** the hypothesis (usually the strongest, about cash-flow
stress), then to the weak **willingness to pay** theme.
> "And here's the surprise. The strongest theme goes *against* me: it's stress about cash flow, not lost
> time. Willingness to pay is weak: mostly 'I'd probably pay' hypotheticals, which the agent rates
> low on purpose."

**4d.** On the contradicting theme, find **"Disagree? Challenge the agent"**, type
`This is just one or two people being dramatic.` and click **Challenge**. Wait for the answer.
> "I can push back. The agent answers only from the interviews, with quotes on both sides. It doesn't
> just agree with me."

**4e.** Click the **Evidence matrix** tab for 2 seconds, then go back to **Themes**.
> "The matrix shows which themes rest on just one person."

---

## Scene 5. Play a biased founder (about 1:50 to 2:25)

**Do:**
1. Click **Accept** on the weak *supporting* themes (willingness to pay, hours spent).
   A red note appears: *"This theme rests on weak or soft evidence. Write why you accept it anyway."*
   Type: `I just feel it's true.`
2. Click **Reject** on the strong theme that *contradicts* the hypothesis.
3. Choose any verdict for the rest, then click **Continue to your decision →**.
4. Read the **Bias check** box on screen. Point at **Prediction vs. evidence**.

**Say:**
> "Now let me play a biased founder. I accept what agrees with me, and reject what doesn't. It makes me
> justify accepting weak evidence... and the bias check catches me: *'You accepted weak themes that
> agree with your hypothesis. Would you have accepted them if they disagreed?'* And my prediction sits
> right next to what the evidence actually said."

**Do:**
5. Click a **Revisit** link, change the contradicting theme to **Accept**, and click **Continue** again.
6. Drag **"After seeing the evidence"** confidence down to **40%**.
7. In **"What will you do next?"** type:
   `Reposition around cash-flow stress. Test price with a real pre-order, not a survey.`

**Say:**
> "So I fix it, and my confidence drops from seventy to forty. That's the point: the agent changed my
> mind with evidence. It didn't change it *for* me."

---

## Scene 6. The report (about 2:25 to 2:45)

**Do:** Click **Create report from my decisions →**. Scroll slowly through: the savings cards, Decision,
Reflection, Validated / Needs evidence / Rejected, Next interview guide, Interview technique, How this
was produced.

**Say:**
> "The report has what's validated, what needs more evidence, what I rejected and why, and how my
> confidence moved. It also gives a guide for the next interviews and tips to make my questions less
> leading. Every claim links back to a real quote, and it shows how long the agent took and how many
> tokens it used."

---

## Scene 7. Close (about 2:45 to 2:55)

**Screen:** stay on the report. (I put the architecture slide and the end card over this.)

**Say:**
> "SignalSift: the model proposes, code checks, and the founder decides. Free, open-weight, and live
> at signalsift dot onrender dot com."

Stop recording.

---

## Then send me

- The recording file path, e.g. `C:\Users\...\Videos\2026-12-17 14-02-11.mp4`
  (OBS saves to your **Videos** folder by default).
- The **review time** from the report's "How this was produced" section, for DEVPOST.md.

If the whole take runs over 3:30, that's fine. I'll cut it down to under 3:00.
