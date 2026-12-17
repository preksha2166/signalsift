"""Render the video's title card, end card and scene labels as 1920x1080 PNGs.

Full-screen cards are HTML rendered by headless Edge; the small scene labels are drawn with
Pillow so they can have a transparent background. Run: python video/make_cards.py
"""
import base64
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "cards"
OUT.mkdir(exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
FONTS = Path(r"C:\Windows\Fonts")
ACCENT = (47, 93, 80)

LOGO = """<svg viewBox="0 0 34 34" width="120" height="120"><rect width="34" height="34" rx="8" fill="#2f5d50"/>
<path d="M8 12h18M11 17h12M14 22h6" stroke="#fff" stroke-width="2.5" fill="none" stroke-linecap="round"/></svg>"""

BASE_CSS = """
*{box-sizing:border-box;margin:0}
body{width:1920px;height:1080px;background:#f5f4ef;color:#1b1d21;font-family:'Segoe UI',system-ui,sans-serif;
 display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;overflow:hidden}
.k{font-size:30px;letter-spacing:.18em;text-transform:uppercase;color:#2f5d50;font-weight:600}
h1{font-size:150px;letter-spacing:-.03em;font-weight:700;margin:24px 0 10px}
.tag{font-size:50px;color:#3b3f46;max-width:1500px;line-height:1.3}
.pills{display:flex;gap:22px;margin-top:60px}
.pill{font-size:30px;background:#e5efeb;color:#2f5d50;padding:14px 30px;border-radius:999px;font-weight:600}
.big{font-size:64px;font-weight:700;margin:34px 0 18px;letter-spacing:-.01em}
.url{font-size:56px;color:#2f5d50;font-weight:700;margin:14px 0}
.sub{font-size:34px;color:#6b6f76;margin-top:12px}
.flow{display:flex;align-items:center;gap:26px;margin:50px 0 10px;font-size:44px;font-weight:600}
.flow span{background:#fff;border:2px solid #e4e1d9;border-radius:18px;padding:18px 34px}
.flow i{color:#2f5d50;font-style:normal}
"""

CARDS = {
    "title": f"""{LOGO}<div class="k" style="margin-top:40px">AI Agents for Founders · HETIC 2026</div>
<h1>SignalSift</h1>
<div class="tag">Customer interviews turned into evidence you can check.<br>You stay the one who decides.</div>""",
    "end": f"""{LOGO}<div class="big">The model proposes. Code checks. <span style="color:#2f5d50">You decide.</span></div>
<div class="url">signalsift.onrender.com</div>
<div class="sub">github.com/preksha2166/signalsift</div>
<div class="pills"><div class="pill">Open-weight gpt-oss</div><div class="pill">Groq free tier · $0</div>
<div class="pill">Human checkpoint</div><div class="pill">Bias check</div></div>
<div class="sub" style="margin-top:60px">Preksha Dewoolkar &amp; Chirag Patankar</div>""",
}


def render_html(name: str, body: str, extra_css: str = "") -> None:
    html = HERE / f"_{name}.html"
    html.write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{BASE_CSS}{extra_css}</style></head>"
                    f"<body>{body}</body></html>", encoding="utf-8")
    png = OUT / f"{name}.png"
    subprocess.run([EDGE, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    f"--screenshot={png}", "--window-size=1920,1080", html.as_uri()],
                   check=True, capture_output=True)
    html.unlink()
    print("wrote", png)


def architecture_card() -> None:
    """The architecture diagram centred on the page background, with a heading."""
    b64 = base64.b64encode((HERE.parent / "docs" / "architecture.png").read_bytes()).decode()
    body = (f"<div class='k'>How it works</div>"
            f"<img src='data:image/png;base64,{b64}' style='width:1820px;max-height:930px;object-fit:contain;margin-top:18px;"
            f"border-radius:16px;box-shadow:0 6px 30px rgba(0,0,0,.08)'>")
    render_html("architecture", body)


def label(name: str, step: str, text: str) -> None:
    """A top-centre scene label on a transparent 1920x1080 canvas."""
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f_step = ImageFont.truetype(str(FONTS / "seguibl.ttf"), 34)
    f_text = ImageFont.truetype(str(FONTS / "seguisb.ttf"), 34)
    sw = d.textlength(step, font=f_step)
    tw = d.textlength(text, font=f_text)
    h, pad, y = 74, 26, 96
    x = int((1920 - (pad + sw + 22 + tw + pad)) / 2)
    d.rounded_rectangle((x, y, x + pad + sw + 22 + tw + pad, y + h), radius=18, fill=(255, 255, 255, 240),
                        outline=(228, 225, 217, 255), width=2)
    d.rounded_rectangle((x + 10, y + 10, x + pad + sw + 8, y + h - 10), radius=12, fill=ACCENT + (255,))
    d.text((x + pad - 2, y + h / 2), step, font=f_step, fill="white", anchor="lm")
    d.text((x + pad + sw + 22, y + h / 2), text, font=f_text, fill=(27, 29, 33), anchor="lm")
    img.save(OUT / f"label_{name}.png")
    print("wrote", OUT / f"label_{name}.png")


LABELS = {
    "1": ("1", "Interviews + hypothesis in · privacy mode on"),
    "2": ("2", "Agent runs · open-weight gpt-oss · Groq free tier"),
    "3": ("3", "Human checkpoint · every quote verified by code"),
    "4": ("4", "Challenge the agent"),
    "5": ("5", "Bias check · prediction vs. evidence"),
    "6": ("6", "Report · traceable to real quotes"),
}

if __name__ == "__main__":
    for n, body in CARDS.items():
        render_html(n, body)
    architecture_card()
    for k, (s, t) in LABELS.items():
        label(k, s, t)
