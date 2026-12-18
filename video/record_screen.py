"""Record the demo on the live site with an automated browser.

Captures 1080p frames over the Chrome DevTools screencast, draws a visible cursor with click ripples,
and writes video/work/screen.mp4 plus video/work/beats.json (the time each scripted step happened),
which edit.py uses to line the screen up with the narration.

  python video/record_screen.py [URL]
"""
import base64
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import edit  # same folder: ffmpeg helpers

URL = sys.argv[1] if len(sys.argv) > 1 else "https://signalsift.onrender.com/"
WORK = Path(__file__).resolve().parent / "work"
FRAMES = WORK / "frames"
VW, VH, SCALE = 1280, 720, 1.5  # CSS viewport x scale = 1920x1080; text 50% larger so it reads on YouTube

CURSOR_JS = """
(() => {
  const add = () => {
    if (document.getElementById('__cur')) return;
    const st = document.createElement('style');
    st.textContent = `#__cur{position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;width:26px;height:26px;
      transform:translate(-3px,-2px);transition:transform .08s} #__cur svg{filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))}
      .__rip{position:fixed;z-index:2147483646;pointer-events:none;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;
      background:rgba(47,93,80,.35);border:2px solid rgba(47,93,80,.8);animation:__r .55s ease-out forwards}
      @keyframes __r{from{transform:scale(.3);opacity:1}to{transform:scale(1.6);opacity:0}}`;
    document.head.appendChild(st);
    const c = document.createElement('div'); c.id = '__cur';
    c.innerHTML = '<svg viewBox="0 0 24 24" width="26" height="26"><path d="M3 2l7.5 19 2.6-7.9L21 10.5z" fill="#1b1d21" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.body.appendChild(c);
    addEventListener('mousemove', e => { const h = document.querySelector('dialog[open]') || document.body;
      if (c.parentNode !== h) h.appendChild(c); c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
    addEventListener('mousedown', e => { const r = document.createElement('div'); r.className = '__rip';
      r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px'; document.body.appendChild(r); setTimeout(() => r.remove(), 600); }, true);
  };
  if (document.body) add(); else addEventListener('DOMContentLoaded', add);
})();
"""


class Recorder:
    def __init__(self, page):
        self.page, self.cdp = page, page.context.new_cdp_session(page)
        self.frames, self.beats, self.t0 = [], [], None
        self.mx, self.my = VW / 2, VH / 2
        FRAMES.mkdir(parents=True, exist_ok=True)
        for f in FRAMES.glob("*.jpg"):
            f.unlink()
        self.cdp.on("Page.screencastFrame", self._frame)

    def _frame(self, ev):
        ts = ev["metadata"]["timestamp"]  # epoch seconds, same clock as time.time()
        p = FRAMES / f"{len(self.frames):06}.jpg"
        p.write_bytes(base64.b64decode(ev["data"]))
        self.frames.append((ts - self.wall0, p))
        try:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:
            pass

    def start(self):
        self.wall0 = time.time()
        self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 1920, "maxHeight": 1080,
                                               "everyNthFrame": 1})
        self.wait(0.5)

    def now(self):
        return time.time() - self.wall0

    def beat(self, name):
        self.beats.append({"name": name, "t": round(self.now(), 2)})
        print(f"{self.now():6.1f}s  {name}", flush=True)

    def wait(self, s):
        self.page.wait_for_timeout(int(s * 1000))

    # --- cursor and input helpers
    def move(self, x, y, secs=0.6):
        steps = max(8, int(secs * 60))
        self.page.mouse.move(x, y, steps=steps)
        self.mx, self.my = x, y

    def show(self, loc, block="center"):
        loc.evaluate(f"e => e.scrollIntoView({{behavior:'smooth', block:'{block}'}})")
        self.wait(0.9)

    def point(self, loc, secs=0.6, dx=0.5, dy=0.5, scroll=True):
        if scroll:
            self.show(loc)
        b = loc.bounding_box()
        self.move(b["x"] + b["width"] * dx, b["y"] + b["height"] * dy, secs)
        return b

    def click(self, loc, pause=0.5, **kw):
        self.point(loc, **kw)
        self.wait(0.15)
        self.page.mouse.down()
        self.page.mouse.up()
        self.wait(pause)

    def type(self, loc, text, delay=38):
        self.click(loc, pause=0.2)
        loc.press_sequentially(text, delay=delay)

    def scroll_by(self, px, secs=1.5):
        self.page.evaluate(f"window.scrollBy({{top:{px}, behavior:'smooth'}})")
        self.wait(secs)

    def stop_and_encode(self):
        self.wait(0.6)
        t_end = self.now()
        self.cdp.send("Page.stopScreencast")
        self.wait(0.3)
        self.frames = [(max(t, 0.0), p) for t, p in self.frames if t <= t_end]
        self.frames[0] = (0.0, self.frames[0][1])  # hold the first frame from time zero
        # frames arrive only when the screen changes: give each its real on-screen duration
        lst = WORK / "frames.txt"
        with open(lst, "w", encoding="utf-8") as f:
            for (t, p), nxt in zip(self.frames, self.frames[1:] + [(t_end, None)]):
                f.write(f"file '{p.as_posix()}'\nduration {max(nxt[0] - t, 0.001):.4f}\n")
            f.write(f"file '{self.frames[-1][1].as_posix()}'\n")
        out = WORK / "screen.mp4"
        edit.run(["-f", "concat", "-safe", "0", "-i", lst, "-vf", "scale=1920:1080:flags=lanczos,fps=30,format=yuv420p",
                  "-c:v", "libx264", "-preset", "medium", "-crf", "16", out])
        # beats are wall-clock; screencast time 0 is the first frame (~the same moment as wall0)
        (WORK / "beats.json").write_text(json.dumps(self.beats, indent=1), encoding="utf-8")
        print(f"wrote {out} ({edit.duration(out):.1f}s, {len(self.frames)} frames) and beats.json")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        ctx = browser.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=SCALE)
        ctx.add_init_script(CURSOR_JS)
        page = ctx.new_page()
        page.goto(URL, wait_until="networkidle", timeout=120000)
        page.evaluate("localStorage.clear()")
        page.reload(wait_until="networkidle")
        page.wait_for_selector("#demoBtn")
        page.evaluate("document.querySelector('#confBefore').value=50;document.querySelector('#confBefore').dispatchEvent(new Event('input',{bubbles:true}))")
        r = Recorder(page)
        r.start()
        S = page.locator

        # ---- Scene 1: landing
        r.beat("s1_landing")
        r.move(VW * 0.55, VH * 0.45, 1.2)
        r.wait(2.5)
        r.point(S("#demoBtn"), 1.0, scroll=False)
        r.wait(1.0)

        # ---- Scene 2: setup
        r.beat("s2_demo_click")
        r.click(S("#demoBtn"), pause=1.2, scroll=False)
        r.beat("s2_hypothesis")
        r.point(S("#hypothesis"), 0.8, dx=0.3)
        r.move(r.mx + 300, r.my, 1.2)
        r.wait(0.8)
        r.beat("s2_confidence")
        sl = S("#confBefore")
        b = r.point(sl, 0.7, dx=0.5)
        r.page.mouse.down()
        r.move(b["x"] + b["width"] * 0.70, r.my, 0.8)
        r.page.mouse.up()
        page.evaluate("const s=document.querySelector('#confBefore');s.value=70;s.dispatchEvent(new Event('input',{bubbles:true}))")
        r.wait(0.8)
        r.beat("s2_privacy")
        r.point(S("#privacy"), 0.8)
        r.wait(1.8)
        r.beat("s2_interviews")
        r.point(S("#ivList"), 0.8, dy=0.2)
        r.wait(1.5)

        # ---- Scene 3: run + prediction
        r.beat("s3_run_click")
        r.click(S("#runBtn"), pause=0.8)
        r.beat("s3_prediction")
        if S("#prediction").is_visible():
            r.type(S("#prediction"), "They'll say they'd pay for reminders.", delay=55)
            r.move(VW * 0.3, VH * 0.35, 1.0)
        r.beat("s3_waiting")
        page.wait_for_selector("#view-review:not(.hidden):not([hidden])", timeout=240000)
        r.wait(1.2)

        # ---- Scene 4: review
        r.beat("s4_review_top")
        info = page.evaluate("""() => state.themes.map((t, i) => ({i, id: t.id, title: t.title, stance: t.stance,
            level: t.strength.level, score: t.strength.score, people: t.strength.interviewees}))""")
        print(json.dumps(info, indent=1))
        first = S("article.theme").first
        r.point(first.locator(".badge").first, 0.8)
        r.wait(1.2)
        r.point(first.locator(".meter"), 0.7)
        r.wait(1.0)
        r.point(first.locator(".ev li").first, 0.7, dx=0.3)
        r.wait(1.5)

        r.beat("s4_context")
        r.click(first.locator(".ctxBtn").first, pause=0.3)
        page.wait_for_selector("#ctxDialog[open]", timeout=5000)
        r.wait(0.6)
        mark = page.locator("#hl")
        if mark.count():
            r.point(mark, 0.8, dx=0.25, scroll=False)
        r.wait(3.2)
        r.click(S("#ctxClose"), pause=0.6, scroll=False)

        con = sorted([t for t in info if t["stance"] == "contradict"], key=lambda t: -t["score"])
        sup = sorted([t for t in info if t["stance"] == "support"], key=lambda t: t["score"])
        top_con = con[0] if con else max(info, key=lambda t: t["score"])
        r.beat("s4_contradict")
        card = S(f"article.theme[id='{top_con['id']}']")
        r.show(card.locator(".theme-head"), block="start")
        r.point(card.locator(".badge").nth(1), 0.8, scroll=False)
        r.wait(1.6)
        r.point(card.locator(".counter"), 0.8)
        r.wait(1.6)
        weak_sup = [t for t in sup if t["level"] == "weak"]
        r.beat("s4_weak_support")
        if weak_sup:
            wc = S(f"article.theme[id='{weak_sup[0]['id']}']")
            r.show(wc.locator(".theme-head"), block="start")
            r.point(wc.locator(".badge").first, 0.8, scroll=False)
            r.wait(1.8)
            soft = wc.locator(".b-soft")
            if soft.count():
                r.point(soft, 0.6, scroll=False)
                r.wait(1.2)

        r.beat("s4_challenge")
        form = card.locator(".chal-form")
        r.type(form.locator(".chal-in"), "This is just one or two people being dramatic.", delay=40)
        r.wait(0.4)
        r.click(form.locator("button"), pause=0.5, scroll=False)
        page.wait_for_function(f"(state.reviews['{top_con['id']}']?.challenges || []).length > 0", timeout=120000)
        r.wait(0.8)
        r.beat("s4_challenge_answer")
        ans = card.locator(".chal-item").last
        r.show(ans)
        r.point(ans.locator(".bot"), 0.8, dx=0.3, scroll=False)
        r.wait(2.5)
        r.point(ans.locator(".sides"), 0.8, dx=0.3, scroll=False)
        r.wait(2.2)

        r.beat("s4_matrix")
        r.click(S(".tab[data-tab='matrix']"), pause=0.5)
        r.page.evaluate("window.scrollTo({top: document.querySelector('#tab-matrix').offsetTop - 120, behavior:'smooth'})")
        r.wait(1.0)
        r.point(S("#matrix"), 1.0, scroll=False)
        r.wait(2.4)
        r.click(S(".tab[data-tab='themes']"), pause=0.5)

        # ---- Scene 5: biased founder
        r.beat("s5_biased")
        for t in info:
            c = S(f"article.theme[id='{t['id']}']")
            if t["stance"] == "support":
                v = "accept"
            elif t["id"] == top_con["id"]:
                v = "reject"
            else:
                v = "needs_evidence"
            r.show(c.locator(".verdict"))
            r.click(c.locator(f".vbtn[data-v='{v}']"), pause=0.5, secs=0.5, scroll=False)
            req = c.locator(".note-req")
            if v == "accept" and req.count():
                if not any(b["name"] == "s5_note_required" for b in r.beats):
                    r.beat("s5_note_required")
                r.wait(1.2)
                r.type(c.locator("textarea.note"), "I just feel it's true.", delay=45)
                r.wait(0.4)
        r.beat("s5_continue")
        r.click(S("#toDecide"), pause=1.2)
        r.beat("s5_bias_check")
        r.point(S("#mirror"), 0.8, dx=0.3, dy=0.2)
        r.wait(1.0)
        for li in S("#mirror li").all()[:2]:
            r.point(li, 0.7, dx=0.6, scroll=False)
            r.wait(1.8)
        r.beat("s5_prediction_compare")
        r.point(S("#predCompare"), 0.8, dx=0.3, dy=0.3)
        r.wait(2.5)

        r.beat("s5_revisit")
        rv = S(f"#mirror .revisit[data-id='{top_con['id']}']")
        if not rv.count():
            rv = S("#mirror .revisit").first
        if rv.count():
            r.click(rv, pause=1.2)
        else:
            r.click(S("#backToReview"), pause=1.2)
        card = S(f"article.theme[id='{top_con['id']}']")
        r.click(card.locator(".vbtn[data-v='accept']"), pause=0.6)
        if card.locator(".note-req").count():
            r.type(card.locator("textarea.note"), "Strong pattern across interviews.", delay=35)
        r.click(S("#toDecide"), pause=1.0)
        r.beat("s5_confidence_after")
        sl = S("#confAfter")
        b = r.point(sl, 0.7, dx=0.70)
        r.page.mouse.down()
        r.move(b["x"] + b["width"] * 0.40, r.my, 1.0)
        r.page.mouse.up()
        page.evaluate("const s=document.querySelector('#confAfter');s.value=40;s.dispatchEvent(new Event('input',{bubbles:true}))")
        r.wait(1.0)
        r.point(S("#confDelta"), 0.6)
        r.wait(1.2)
        r.beat("s5_decision")
        r.type(S("#decision"), "Reposition around cash-flow stress. Test price with a real pre-order, not a survey.", delay=30)
        r.wait(0.8)

        # ---- Scene 6: report
        r.beat("s6_report")
        r.click(S("#reportBtn"), pause=1.5)
        r.point(S("#savings"), 0.8, dy=0.4)
        r.wait(2.0)
        r.beat("s6_scroll")
        for _ in range(9):
            r.scroll_by(420, 1.6)
        r.beat("s7_close")
        r.page.evaluate("window.scrollTo({top:0, behavior:'smooth'})")
        r.wait(3.0)
        r.beat("end")
        r.stop_and_encode()
        (WORK / "themes.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
        report = page.locator("#reportOut").inner_text()
        (WORK / "report.txt").write_text(report, encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
