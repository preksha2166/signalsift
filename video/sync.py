"""Put the narrator's voice over the automated screen recording, in sync.

The narration is split into chunks; each chunk starts at a "beat" logged by record_screen.py
(e.g. the moment "see in context" is clicked). Whisper finds where each chunk starts in the voice
recording, and every stretch of screen between two beats is sped up, or held on its last frame with
a slow zoom, so the click happens as the words are said. Where the screen needs more time than the
words take, a short silence is added instead of rushing it.

  python video/sync.py script               -> video/VOICE_SCRIPT.md (the reading copy)
  python video/sync.py tts                  -> video/work/voice_tts.wav (placeholder voice, Windows SAPI)
  python video/sync.py build VOICE_FILE     -> video/out/signalsift_demo.mp4
"""
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

import edit
from edit import CARDS, FF, FPS, OUT, WORK, duration, run, write_srt

HERE = Path(__file__).resolve().parent
LIMIT = 179.0                       # YouTube length cap is 3:00; keep a second spare
TITLE_S, ARCH_S, END_S = 3.5, 3.5, 4.5
MAX_SPEED = {"s3_waiting": 10.0, "s6_scroll": 3.0}   # per screen stretch; default below
# Where a long hold zooms to: (x, y) in the 1920x1080 frame and the final zoom. Others get a gentle centre zoom.
HOLD_FOCUS = {"s1_landing": (700, 400, 1.22), "s2_demo_click": (1650, 330, 1.3), "s2_hypothesis": (420, 780, 1.4),
              "s4_review_top": (1100, 560, 1.3), "s4_weak_support": (1150, 400, 1.15), "s7_close": (1440, 520, 1.3)}
DEFAULT_MAX_SPEED = 2.0
LABEL_AT = {"s2_demo_click": "1", "s3_run_click": "2", "s4_review_top": "3", "s4_challenge": "4",
            "s5_bias_check": "5", "s6_report": "6"}

# (beat, narration). A chunk is spoken while the screen shows that beat. Must match the recording.
CHUNKS = [
    ("s1_landing", "Every founder is told: go talk to customers. So you do. And then you're stuck with hours of "
                   "transcripts, and a hypothesis you want to be true. SignalSift turns interviews into evidence "
                   "you can check, and keeps the founder as the one who decides."),
    ("s2_demo_click", "This is a fictional startup, PayNudge, with four customer interviews."),
    ("s2_hypothesis", "My hypothesis: freelancers lose hours chasing late invoices, and would pay fifteen euros "
                      "a month to automate it."),
    ("s2_confidence", "I'm seventy percent sure."),
    ("s2_privacy", "Privacy mode is on. Names, emails and phone numbers are replaced in the browser, before "
                   "anything reaches the AI."),
    ("s3_run_click", "While the agent works, it asks for my prediction first, so I can't fool myself later."),
    ("s3_waiting", "It runs on gpt-oss, an open-weight model, on Groq's free tier. Five calls, about twelve "
                   "thousand tokens, zero dollars."),
    ("s4_review_top", "Now the human checkpoint. Nothing goes into the report until I judge every theme. Each one "
                      "shows how strong the evidence is, who said it, and how it relates to my hypothesis. "
                      "The strongest theme surprised me: freelancers already have workarounds."),
    ("s4_context", "Every quote is checked by plain code against the transcript, not by the AI. Here's the exact "
                   "line: Maya asks for fifty percent upfront."),
    ("s4_contradict", "And this theme goes against me: automated reminders feel robotic, and get ignored."),
    ("s4_weak_support", "Willingness to pay scores zero. It's all 'maybe twenty euros' hypotheticals, which the "
                        "agent rates low on purpose."),
    ("s4_challenge", "I can push back."),
    ("s4_challenge_answer", "The agent answers only from the interviews, with quotes on both sides. It doesn't "
                            "just agree with me."),
    ("s4_matrix", "The matrix shows who said what, and which themes rest on one person."),
    ("s5_biased", "Now let me play a biased founder. Accept what agrees with me, reject what doesn't."),
    ("s5_note_required", "It makes me justify accepting weak evidence."),
    ("s5_bias_check", "And the bias check catches me: I accepted a weak theme that agrees with me, and rejected "
                      "one that doesn't."),
    ("s5_prediction_compare", "My prediction sits right next to what the evidence actually said."),
    ("s5_revisit", "So I fix it."),
    ("s5_confidence_after", "And my confidence drops, from seventy to forty."),
    ("s5_decision", "That's the point. The agent changed my mind with evidence. It didn't decide for me."),
    ("s6_report", "The report shows what's validated, what needs more evidence, what I rejected and why, and how "
                  "my confidence moved."),
    ("s6_scroll", "Plus a guide for the next interviews. Every claim traces back to a real quote."),
    ("s7_close", "SignalSift. The model proposes, code checks, and the founder decides. Free, open-weight, and "
                 "live at signalsift dot onrender dot com."),
]
SCENES = [("1. The problem", "s1_landing"), ("2. Setup", "s2_demo_click"), ("3. The agent works", "s3_run_click"),
          ("4. The human checkpoint", "s4_review_top"), ("5. Playing a biased founder", "s5_biased"),
          ("6. The report", "s6_report"), ("7. Close", "s7_close")]


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen " \
       "seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


# Whisper mishearings of product names and words from the script, fixed in the burned-in captions
CAPTION_FIXES = [(r"\bSignal ?Shift\b", "SignalSift"), (r"signal ?s(h)?ift\.(on)?render\.com", "signalsift.onrender.com"),
                 (r"\bchanging late\b", "chasing late"), (r"\bExcept what\b", "Accept what"),
                 (r"\bmetric shows\b", "matrix shows"), (r"\bbiased check\b", "bias check"),
                 (r"\breads low\b", "rates low"), (r"\bPay ?nudge\b", "PayNudge"),
                 (r"\bmay be 20 euros\b", "'maybe 20 euros'"), (r"\bGPT[- ]?OSS\b", "gpt-oss"),
                 (r"\bEvery code is checked\b", "Every quote is checked"), (r"\breal code\.", "real quote."),
                 (r"\bopen read\b", "open-weight"), (r"\breads (low )?on purpose\b", "rates low on purpose"),
                 (r"\bIt all 'maybe", "It's all 'maybe"), (r"\bwhat's validates\b", "what's validated"),
                 (r"\bmodel proposed\b", "model proposes"), (r"\bFree open-weight\b", "Free, open-weight")]


def fix_captions(srt):
    text = srt.read_text(encoding="utf-8")
    for pat, rep in CAPTION_FIXES:
        text = re.sub(pat, rep, text, flags=re.I)
    srt.write_text(text, encoding="utf-8")


def num_words(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    if n < 1000:
        return ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + num_words(n % 100))
    if n < 1_000_000:
        return num_words(n // 1000) + " thousand" + ("" if n % 1000 == 0 else " " + num_words(n % 1000))
    return str(n)


def norm(s):
    """Lowercase words with digits spelled out, so '70 %' matches 'seventy percent'."""
    s = s.lower().replace("-", " ").replace("%", " percent").replace("€", " euros ")
    s = re.sub(r"(\d),(\d{3})", r"\1\2", s)
    s = re.sub(r"\d+", lambda m: " " + num_words(int(m.group())) + " ", s)
    return re.sub(r"[^a-z ]", "", s).split()


# ---------------------------------------------------------------- reading copy and placeholder voice
def write_script():
    starts = {b: name for name, b in SCENES}
    lines = ["# Narration: read this aloud", "",
             "**How to record (10 minutes):**",
             "1. Use your phone's voice recorder, or **Sound Recorder** on Windows (Start → type *Sound Recorder*).",
             "   Earphones with a mic sound better than a laptop mic. Sit in a quiet room with soft things around you.",
             "2. Read at a calm, friendly pace, like explaining it to a friend. Smile while you talk: you can hear it.",
             "3. **Wait 2 seconds between scenes.** A short pause between sentences is fine. I tighten all pauses.",
             "4. Stumbled? Pause, then **say the whole sentence again**. I keep the last take.",
             "5. Send me the file (m4a, mp3 or wav all work). Aim for about 2 minutes 40 seconds of talking.",
             "",
             "The words match the screen recording I made, so please keep them as written. Small slips are fine.",
             ""]
    for beat, text in CHUNKS:
        if beat in starts:
            lines += ["", f"## {starts[beat]}", ""]
        lines.append(text + "  ")
    (HERE / "VOICE_SCRIPT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    words = sum(len(t.split()) for _, t in CHUNKS)
    print(f"wrote {HERE / 'VOICE_SCRIPT.md'}  ({words} words, ~{words / 2.45:.0f}s at a calm pace)")


def tts():
    WORK.mkdir(exist_ok=True)
    text = " ".join(t for _, t in CHUNKS).replace("'maybe twenty euros'", "maybe twenty euros")
    txt = WORK / "tts.txt"
    txt.write_text(text, encoding="utf-8")
    wav = WORK / "voice_tts.wav"
    ps = (f"Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          f"$s.Rate=1; $s.SetOutputToWaveFile('{wav}'); $s.Speak([IO.File]::ReadAllText('{txt}')); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    print(f"wrote {wav} ({duration(wav):.1f}s)")


# ---------------------------------------------------------------- voice: clean, transcribe, find chunk starts
def clean_voice(src, out, tempo=1.0):
    af = ["highpass=f=80", "lowpass=f=12000", "afftdn=nf=-25",
          # shorten every pause longer than 0.7 s to about 0.45 s
          "silenceremove=start_periods=1:start_threshold=-42dB:stop_periods=-1:stop_duration=0.7:"
          "stop_threshold=-42dB:stop_silence=0.45",
          "acompressor=threshold=-20dB:ratio=3:attack=10:release=200"]
    if tempo != 1.0:
        af.append(f"atempo={tempo:.4f}")
    af.append("loudnorm=I=-15:TP=-1.5:LRA=9")
    run(["-i", src, "-af", ",".join(af), "-ar", "48000", "-ac", "1", out])


def words_of(path):
    segs = edit.whisper_segments(path, word_level=True)
    return [{"w": w["word"], "n": norm(w["word"]), "start": w["start"], "end": w["end"]}
            for s in segs for w in s.get("words", [])]


def find_chunks(words):
    """Start time of each chunk in the voice. If a chunk was read twice (a retake), use the last take."""
    flat = []
    for i, w in enumerate(words):
        for tok in w["n"]:
            flat.append((tok, i))
    toks = [t for t, _ in flat]
    starts, pos = [], 0
    for k, (beat, text) in enumerate(CHUNKS):
        key = norm(text)[:8]
        nxt_key = norm(CHUNKS[k + 1][1])[:8] if k + 1 < len(CHUNKS) else None

        def best_from(p0, key, limit=None):
            best, bi = 0.0, None
            hi = len(toks) - len(key) + 1 if limit is None else min(limit, len(toks) - len(key) + 1)
            for i in range(p0, max(p0, hi)):
                r = difflib.SequenceMatcher(None, key, toks[i:i + len(key)]).ratio()
                if r > best + 1e-9:
                    best, bi = r, i
            return best, bi

        r, i = best_from(pos, key)
        if bi_ok := (i is not None and r >= 0.5):
            # retake: another good match of the same opening before the next chunk starts -> take the later one
            limit = None
            if nxt_key:
                rn, inext = best_from(i + 1, nxt_key)
                limit = inext if (inext is not None and rn >= 0.6) else None
            while True:
                r2, i2 = best_from(i + 1, key, limit)
                if i2 is not None and r2 >= 0.85:
                    i = i2
                else:
                    break
            starts.append({"beat": beat, "t": words[flat[i][1]]["start"], "word": flat[i][1], "score": round(r, 2)})
            pos = i + 1
        else:
            starts.append({"beat": beat, "t": None, "word": None, "score": round(r, 2)})
    missing = [s["beat"] for s in starts if s["t"] is None]
    if missing:
        sys.exit(f"Couldn't find these lines in the voice recording: {missing}. Check work/voice_words.txt")
    return starts


# ---------------------------------------------------------------- screen: plan each stretch
def plan(beats, starts, voice_end):
    """For each chunk: its screen stretch, its spoken length, and how long it lasts in the final cut."""
    bt = {b["name"]: b["t"] for b in beats}
    order = [b["name"] for b in beats]
    plans = []
    for k, s in enumerate(starts):
        b0 = s["beat"]
        b1 = starts[k + 1]["beat"] if k + 1 < len(starts) else "end"
        v_start = 0.0 if k == 0 else s["t"] - 0.12
        v_end = (starts[k + 1]["t"] - 0.12) if k + 1 < len(starts) else voice_end
        # sub-stretches between every logged beat (anchored or not) inside this chunk
        names = order[order.index(b0):order.index(b1) + 1]
        parts = [{"beat": a, "s0": bt[a], "s1": bt[b], "max": MAX_SPEED.get(a, DEFAULT_MAX_SPEED)}
                 for a, b in zip(names, names[1:])]
        v = v_end - v_start
        need_min = sum((p["s1"] - p["s0"]) / p["max"] for p in parts)
        out = max(v, need_min)
        normal = [p for p in parts if p["max"] <= DEFAULT_MAX_SPEED]
        fast = [p for p in parts if p["max"] > DEFAULT_MAX_SPEED]
        n_sc = sum(p["s1"] - p["s0"] for p in normal)
        f_sc = sum(p["s1"] - p["s0"] for p in fast)
        if fast:
            # normal parts play at real speed if they can; fast parts (waiting, scrolling) absorb the rest
            f_min = sum((p["s1"] - p["s0"]) / p["max"] for p in fast)
            n_out = min(n_sc, max(out - f_min, n_sc / DEFAULT_MAX_SPEED))
            f_out = min(out - n_out, f_sc)  # never slower than real time; any rest becomes a hold
            for p in normal:
                p["out"] = (p["s1"] - p["s0"]) * (n_out / n_sc if n_sc else 0)
            for p in fast:
                p["out"] = (p["s1"] - p["s0"]) * (f_out / f_sc if f_sc else 0)
        else:
            for p in parts:
                p["out"] = (p["s1"] - p["s0"]) * min(1.0, out / n_sc) if n_sc else 0
        # anything left over is a hold on the last frame of the chunk (slow zoom), mostly where talk > screen
        used = sum(p["out"] for p in parts)
        plans.append({"beat": b0, "v_start": v_start, "v_end": v_end, "v": v, "out": out, "parts": parts,
                      "hold": max(0.0, out - used), "pad": max(0.0, out - v)})
    return plans


# ---------------------------------------------------------------- render
def render_video(plans, screen, total_body):
    segs, t_out, frame_cursor, idx = [], 0.0, 0, 0
    vf_base = f"fps={FPS},format=yuv420p"

    def emit(args_in, vf, dur):
        nonlocal frame_cursor, t_out, idx
        t_out += dur
        n = round(t_out * FPS) - frame_cursor
        if n <= 0:
            return
        frame_cursor += n
        out = WORK / f"sv{idx:03}.mp4"
        idx += 1
        run([*args_in, "-vf", f"{vf},tpad=stop_mode=clone:stop_duration=2,{vf_base}", "-frames:v", n, "-an",
             "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-r", FPS, out])
        segs.append(out)

    for p in plans:
        for part in p["parts"]:
            sc = part["s1"] - part["s0"]
            if part["out"] <= 0.02 or sc <= 0.02:
                continue
            speed = sc / part["out"]
            emit(["-ss", f"{part['s0']:.3f}", "-t", f"{sc + 0.2:.3f}", "-i", screen],
                 f"setpts=(PTS-STARTPTS)/{speed:.5f}", part["out"])
        if p["hold"] > 0.02:
            last_t = max(p["parts"][-1]["s1"] - 0.05, 0) if p["parts"] else 0
            png = WORK / "hold.png"
            run(["-ss", f"{last_t:.3f}", "-i", screen, "-frames:v", 1, png])
            n = max(1, round(p["hold"] * FPS))
            cx, cy, z = HOLD_FOCUS.get(p["beat"], (960, 540, 1.04 if p["hold"] > 1.5 else 1.0))
            if p["hold"] < 2.0:
                z = min(z, 1.06)
            e = f"(3*pow(min(on/{n},1),2)-2*pow(min(on/{n},1),3))"  # smoothstep ease
            zx = f"(1+{z - 1:.4f}*{e})"
            x = f"max(0,min(iw-iw/zoom,(1920+({cx * 2}-1920)*{e})-iw/zoom/2))"
            y = f"max(0,min(ih-ih/zoom,(1080+({cy * 2}-1080)*{e})-ih/zoom/2))"
            emit(["-loop", "1", "-i", png],
                 f"scale=3840:2160,zoompan=z='{zx}':x='{x}':y='{y}':d={n}:s=1920x1080:fps={FPS}", p["hold"])
    lst = WORK / "sv.txt"
    lst.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs), encoding="utf-8")
    body = WORK / "video_body.mp4"
    run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", body])
    return body


def build(voice_src):
    WORK.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    beats = json.loads((WORK / "beats.json").read_text(encoding="utf-8"))
    screen = WORK / "screen.mp4"
    tail = ARCH_S + END_S

    tempo, voice = 1.0, WORK / "voice_clean.wav"
    for attempt in range(3):
        clean_voice(voice_src, voice, tempo)
        words = words_of(voice)
        (WORK / "voice_words.txt").write_text(
            "\n".join(f"{w['start']:7.2f} {w['w']}" for w in words), encoding="utf-8")
        starts = find_chunks(words)
        v_end = min(words[-1]["end"] + 0.5, duration(voice))
        plans = plan(beats, starts, v_end)
        body_len = sum(p["out"] for p in plans)
        print(f"voice {v_end:.1f}s, body {body_len:.1f}s + tail {tail}s = {body_len + tail:.1f}s (tempo {tempo:.3f})")
        if body_len + tail <= LIMIT or attempt == 2:
            break
        tempo *= min(1.12, (body_len + tail) / LIMIT * 1.01)
    if body_len + tail > LIMIT:
        print("WARNING: still over 3:00 - shorten the narration")

    # audio: each chunk of voice, followed by silence where the screen needs extra time
    pieces, shift, word_shift = [], 0.0, []
    for k, p in enumerate(plans):
        a = WORK / f"va{k:02}.wav"
        run(["-ss", f"{p['v_start']:.3f}", "-to", f"{p['v_end']:.3f}", "-i", voice,
             "-af", f"afade=t=in:d=0.02,apad=pad_dur={p['pad']:.3f}", "-t", f"{p['out']:.3f}",
             "-ar", "48000", "-ac", "1", a])
        pieces.append(a)
        word_shift.append((p["v_start"], p["v_end"], shift - p["v_start"]))
        shift += p["out"]
    lst = WORK / "va.txt"
    lst.write_text("".join(f"file '{x.as_posix()}'\n" for x in pieces), encoding="utf-8")
    audio = WORK / "voice_final.wav"
    run(["-f", "concat", "-safe", "0", "-i", lst, "-af", f"apad=pad_dur={tail}", "-t", f"{shift + tail:.3f}", audio])

    # captions: whisper's words moved to their place on the final timeline
    seg = {"words": []}
    for w in words:
        for a, b, d in word_shift:
            if a <= w["start"] < b:
                seg["words"].append({"word": w["w"], "start": w["start"] + d, "end": min(w["end"], b) + d})
                break
    srt = WORK / "captions.srt"
    write_srt([seg], srt)
    fix_captions(srt)

    body = render_video(plans, screen, shift)
    out_starts, acc = {}, 0.0
    for p in plans:
        out_starts[p["beat"]] = acc
        acc += p["out"]
    total = shift + tail

    # final: hold last frame under the end slides, overlay cards and labels, burn captions, add voice
    inputs = ["-i", body, "-i", audio]
    chain, last = [f"[0:v]tpad=stop_mode=clone:stop_duration={tail + 1}[b]"], "b"

    def overlay(png, a, b, fade=0.35):
        nonlocal last
        inputs.extend(["-loop", "1", "-t", f"{total + 1:.2f}", "-i", str(png)])
        k = inputs.count("-i") - 1
        fin = f"fade=t=in:st={a:.2f}:d={fade}:alpha=1," if a > 0 else ""
        chain.append(f"[{k}:v]format=rgba,{fin}fade=t=out:st={b - fade:.2f}:d={fade}:alpha=1[o{k}]")
        chain.append(f"[{last}][o{k}]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[v{k}]")
        last = f"v{k}"

    style = ("FontName=Segoe UI Semibold,FontSize=17,PrimaryColour=&H00FFFFFF,BackColour=&H50201D1B,"
             "BorderStyle=4,Outline=0,Shadow=0,MarginV=30,Alignment=2")
    srt_arg = str(srt).replace("\\", "/").replace(":", "\\:")
    chain.append(f"[{last}]subtitles='{srt_arg}':force_style='{style}'[cap]")
    last = "cap"
    overlay(CARDS / "title.png", 0, TITLE_S, 0.5)
    for beat, name in LABEL_AT.items():
        if beat in out_starts:
            a = out_starts[beat] + 0.3
            overlay(CARDS / f"label_{name}.png", a, a + 3.8)
    overlay(CARDS / "architecture.png", shift, shift + ARCH_S, 0.4)
    overlay(CARDS / "end.png", shift + ARCH_S, total + 1, 0.4)
    chain.append(f"[{last}]scale=in_range=full:out_range=tv,format=yuv420p[fin]")  # JPEG frames are full range
    last = "fin"
    final = OUT / "signalsift_demo.mp4"
    run([*inputs, "-filter_complex", ";".join(chain), "-map", f"[{last}]", "-map", "1:a", "-t", f"{total:.2f}",
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=9", "-color_range", "tv",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", FPS,
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", final])
    report = [{"beat": p["beat"], "voice_s": round(p["v"], 2), "final_s": round(p["out"], 2),
               "silence_added": round(p["pad"], 2), "hold": round(p["hold"], 2),
               "speeds": [round((x["s1"] - x["s0"]) / x["out"], 2) for x in p["parts"] if x["out"] > 0.02]}
              for p in plans]
    (WORK / "sync_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    d = duration(final)
    print(f"wrote {final}  {d:.1f}s  ({'OK, under 3:00' if d <= 180 else 'OVER 3:00!'})")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "script":
        write_script()
    elif cmd == "tts":
        tts()
    elif cmd == "build":
        build(sys.argv[2])
