"""ffmpeg/Whisper helpers for the demo video (sync.py does the real edit), plus a simple cut-list editor.

  python video/edit.py transcribe RAW.mp4     -> video/work/raw_transcript.txt (timestamps, for choosing cuts)
  python video/edit.py build video/edit.json  -> video/out/signalsift_demo.mp4

edit.json:
{
  "source": "C:/.../recording.mp4",
  "segments": [                       # kept pieces of the raw video, in order (seconds in the raw file)
    {"start": 3.2, "end": 18.0},
    {"start": 41.0, "end": 55.0, "speed": 3, "mute": true},       # sped-up silent waiting
    {"start": 60.0, "end": 72.0, "zoom": [600, 200, 1100, 619]}   # crop x, y, w, h (16:9), scaled to 1080p
  ],
  "labels": [{"name": "1", "at": 4.5, "dur": 4}],                 # times on the EDITED timeline
  "title_secs": 3.5, "arch_secs": 4.0, "end_secs": 5.0, "captions": true
}
"""
import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

FF = imageio_ffmpeg.get_ffmpeg_exe()
HERE = Path(__file__).resolve().parent
WORK, OUT, CARDS = HERE / "work", HERE / "out", HERE / "cards"
W, H, FPS = 1920, 1080, 30


def run(args):
    r = subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr[-3000:])


def duration(path) -> float:
    r = subprocess.run([FF, "-i", str(path)], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "Duration:" in line:
            h, m, s = line.split("Duration:")[1].split(",")[0].strip().split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    raise RuntimeError(f"no duration for {path}")


def whisper_segments(path, word_level=False):
    import numpy as np
    import whisper
    # whisper shells out to "ffmpeg" on PATH, which this machine lacks: decode with our own binary
    pcm = subprocess.run([FF, "-nostdin", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
    model = whisper.load_model("small.en")
    return model.transcribe(audio, language="en", word_timestamps=word_level, fp16=False,
                            initial_prompt="SignalSift, PayNudge, gpt-oss, Groq, onrender, hypothesis, freelancers.")["segments"]


def transcribe(raw):
    WORK.mkdir(exist_ok=True)
    segs = whisper_segments(raw)
    lines = [f"[{s['start']:7.2f} - {s['end']:7.2f}] {s['text'].strip()}" for s in segs]
    (WORK / "raw_transcript.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nraw duration {duration(raw):.1f}s -> {WORK / 'raw_transcript.txt'}")


def fmt(t):
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02}:{int(m):02}:{s:06.3f}".replace(".", ",")


def write_srt(segs, path, offset=0.0, max_chars=64):
    """Captions, split so no cue is longer than about two short lines."""
    cues = []
    for s in segs:
        words = s.get("words") or []
        if not words:
            cues.append((s["start"], s["end"], s["text"].strip()))
            continue
        cur, start = [], None
        for w in words:
            if start is None:
                start = w["start"]
            cur.append(w)
            text = "".join(x["word"] for x in cur).strip()
            if len(text) >= max_chars or text.endswith((".", "?", "!")):
                cues.append((start, w["end"], text))
                cur, start = [], None
        if cur:
            cues.append((start, cur[-1]["end"], "".join(x["word"] for x in cur).strip()))
    with open(path, "w", encoding="utf-8") as f:
        for i, (a, b, t) in enumerate(cues, 1):
            f.write(f"{i}\n{fmt(a + offset)} --> {fmt(b + offset)}\n{t}\n\n")


def build(cfg_path):
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    WORK.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    src = cfg["source"]

    # 1. cut, speed up and zoom each kept segment into a uniform 1080p30 clip
    parts = []
    for i, s in enumerate(cfg["segments"]):
        sp, mute = float(s.get("speed", 1)), bool(s.get("mute", False))
        vf = []
        if s.get("zoom"):
            x, y, w, h = s["zoom"]
            vf.append(f"crop={w}:{h}:{x}:{y}")
        vf += [f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos",
               f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0xf5f4ef", f"setpts=PTS/{sp}", f"fps={FPS}", "format=yuv420p"]
        out = WORK / f"seg{i:02}.mp4"
        dur = (s["end"] - s["start"]) / sp
        if mute:
            run(["-ss", s["start"], "-to", s["end"], "-i", src, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                 "-vf", ",".join(vf), "-map", "0:v", "-map", "1:a", "-t", f"{dur:.3f}",
                 "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-c:a", "aac", "-ar", "48000", "-ac", "2", out])
        else:
            af = [f"atempo={sp}"] if sp != 1 else []
            af += ["afade=t=in:d=0.04", f"afade=t=out:st={max(dur - 0.06, 0):.3f}:d=0.06"]
            run(["-ss", s["start"], "-to", s["end"], "-i", src, "-vf", ",".join(vf), "-af", ",".join(af),
                 "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-c:a", "aac", "-ar", "48000", "-ac", "2", out])
        parts.append(out)

    # 2. join them, then clean the voice: cut rumble, light denoise, YouTube loudness
    lst = WORK / "parts.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    body = WORK / "body.mp4"
    run(["-f", "concat", "-safe", "0", "-i", lst, "-c:v", "copy",
         "-af", "highpass=f=80,afftdn=nf=-25,loudnorm=I=-15:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", body])
    body_d = duration(body)

    # 3. hold the last frame long enough for the architecture slide and the end card
    arch_s, end_s, title_s = cfg.get("arch_secs", 4.0), cfg.get("end_secs", 5.0), cfg.get("title_secs", 3.5)
    tail = arch_s + end_s
    total = body_d + tail
    padded = WORK / "padded.mp4"
    run(["-i", body, "-vf", f"tpad=stop_mode=clone:stop_duration={tail}", "-af", f"apad=pad_dur={tail}",
         "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-c:a", "aac", "-b:a", "192k", padded])

    # 4. captions from the edited audio, so their timing matches the final cut
    srt = WORK / "captions.srt"
    if cfg.get("captions", True):
        write_srt(whisper_segments(body, word_level=True), srt)

    # 5. overlays: title card fades out, scene labels fade in/out, slides at the end, captions on top
    inputs, chain, last = ["-i", padded], [], "0:v"

    def overlay(png, a, b, fade=0.35):
        nonlocal last
        inputs.extend(["-loop", "1", "-t", f"{total:.2f}", "-i", str(png)])
        k = inputs.count("-i") - 1  # input index of the PNG just added
        fade_in = f"fade=t=in:st={a:.2f}:d={fade}:alpha=1," if a > 0 else ""
        chain.append(f"[{k}:v]format=rgba,{fade_in}fade=t=out:st={b - fade:.2f}:d={fade}:alpha=1[o{k}]")
        chain.append(f"[{last}][o{k}]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[v{k}]")
        last = f"v{k}"

    overlay(CARDS / "title.png", 0, title_s, 0.5)
    for lab in cfg.get("labels", []):
        overlay(CARDS / f"label_{lab['name']}.png", lab["at"], lab["at"] + lab.get("dur", 4))
    overlay(CARDS / "architecture.png", body_d, body_d + arch_s, 0.4)
    overlay(CARDS / "end.png", body_d + arch_s, total + 1, 0.4)
    if cfg.get("captions", True):
        style = ("FontName=Segoe UI Semibold,FontSize=17,PrimaryColour=&H00FFFFFF,BackColour=&H50201D1B,"
                 "BorderStyle=4,Outline=0,Shadow=0,MarginV=34,Alignment=2")
        srt_arg = str(srt).replace("\\", "/").replace(":", "\\:")
        # captions only over the screen recording, not over the cards at the end
        chain.append(f"[{last}]subtitles='{srt_arg}':force_style='{style}'[vout]")
        last = "vout"

    final = OUT / "signalsift_demo.mp4"
    run([*inputs, "-filter_complex", ";".join(chain), "-map", f"[{last}]", "-map", "0:a", "-t", f"{total:.2f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", FPS,
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final])
    d = duration(final)
    print(f"wrote {final}  {d:.1f}s  ({'OK' if d <= 180 else 'OVER 3:00!'})")


if __name__ == "__main__":
    {"transcribe": transcribe, "build": build}[sys.argv[1]](sys.argv[2])
