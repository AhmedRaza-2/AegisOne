"""Tiny screen recorder for the AegisOne demo video.

Chrome DevTools screencast -> JPEG frames with timestamps -> constant-30fps H.264 clip.
A DOM cursor and click ripple are injected so the viewer can follow what is being clicked.
"""
import base64
import math
import os
import shutil
import subprocess
import time

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

# Page-side cursor: follows real mouse events, ripples on click. Pointer-events none, top-most.
# The cursor is no longer drawn into the footage (screen capture is only ~10-20 fps, so it would stutter).
# Hand logs every mouse position instead and the edit redraws the cursor at a smooth 30 fps.
CURSOR_JS = "void 0;"
HANDS = []


class Recorder:
    def __init__(self, ctx, page, name, out_dir, quality=88):
        self.ctx, self.page, self.name, self.quality = ctx, page, name, quality
        self.out_dir = os.path.abspath(out_dir)
        self.frames = []  # (timestamp, jpeg bytes)
        self.marks = {}   # name -> wall-clock seconds, converted to clip offsets in stop()
        self.cdp = None

    def mark(self, name):
        self.marks[name] = time.time()
        return self

    def start(self):
        self.cdp = self.ctx.new_cdp_session(self.page)

        def on_frame(ev):
            self.frames.append((ev["metadata"]["timestamp"], base64.b64decode(ev["data"])))
            try:
                self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
            except Exception:
                pass

        self.cdp.on("Page.screencastFrame", on_frame)
        # without maxWidth/maxHeight Chrome sends frames at CSS-pixel size, silently throwing away the 2x device pixels
        vp = self.page.viewport_size or dict(zip(("width", "height"), self.page.evaluate("[innerWidth, innerHeight]")))
        dpr = self.page.evaluate("window.devicePixelRatio") or 1
        self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": self.quality, "everyNthFrame": 1,
                                               "maxWidth": int(vp["width"] * dpr), "maxHeight": int(vp["height"] * dpr)})
        # A still page emits no frame until something changes, which would clip the opening
        # seconds of the clip: force one repaint so frame 0 is the page as it is right now.
        self.page.evaluate("document.documentElement.style.opacity='0.999';"
                           "requestAnimationFrame(()=>requestAnimationFrame(()=>document.documentElement.style.opacity=''))")
        self.page.wait_for_timeout(250)
        return self

    def stop(self, trim_start=0.0):
        try:
            self.cdp.send("Page.stopScreencast")
        except Exception:
            pass
        os.makedirs(self.out_dir, exist_ok=True)
        tmp = os.path.join(self.out_dir, f"_{self.name}_frames")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        if len(self.frames) < 2:
            raise RuntimeError(f"{self.name}: only {len(self.frames)} frames captured")
        t0 = self.frames[0][0] + trim_start
        lines = []
        kept = [(t, b) for t, b in self.frames if t >= t0] or self.frames
        before = [(t, b) for t, b in self.frames if t < t0]
        if before and kept and kept[0][0] > t0:
            kept.insert(0, (t0, before[-1][1]))  # still page: carry the last frame across the cut
        for i, (t, b) in enumerate(kept):
            fp = os.path.join(tmp, f"{i:06d}.jpg")
            with open(fp, "wb") as f:
                f.write(b)
            dur = (kept[i + 1][0] - t) if i + 1 < len(kept) else 0.5
            lines.append(f"file '{fp.replace(os.sep, '/')}'\nduration {max(dur, 0.001):.5f}")
        lines.append(f"file '{os.path.join(tmp, f'{len(kept)-1:06d}.jpg').replace(os.sep, '/')}'")
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as f:
            f.write("\n".join(lines))
        out = os.path.join(self.out_dir, f"{self.name}.mp4")
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                        "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                        "-movflags", "+faststart", out], check=True)
        span = kept[-1][0] - kept[0][0]
        n = len(kept)
        import json
        offs = {k: round(v - kept[0][0], 2) for k, v in self.marks.items()}
        offs["_duration"] = round(span, 2)
        hand = next((h for h in HANDS if h.page is self.page), None)
        if hand:
            t0c = kept[0][0]
            pts = [[round(t - t0c, 3), round(x, 1), round(y, 1), d] for t, x, y, d in hand.track if t >= t0c - 0.5]
            with open(os.path.join(self.out_dir, f"{self.name}.cursor.json"), "w") as f:
                json.dump(pts, f, separators=(",", ":"))
        with open(os.path.join(self.out_dir, f"{self.name}.marks.json"), "w") as f:
            json.dump(offs, f, indent=1)
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"[rec] {self.name}: {n} frames over {span:.1f}s ({n / max(span, 0.01):.1f} fps captured) -> {out}")
        return out


# ---- human-ish input helpers ------------------------------------------------------------
def ease(t):
    return 0.5 - 0.5 * math.cos(math.pi * t)


class Hand:
    """Moves the mouse along a smooth eased path and types at a readable speed."""

    def __init__(self, page):
        self.page, self.x, self.y = page, 700, 500
        self.down = 0
        self.track = [(time.time(), 700.0, 500.0, 0)]
        HANDS.append(self)

    def move(self, x, y, dur=0.7):
        # Time-based, so a slow page can't stretch the move: the path is sampled as fast as the
        # browser accepts mouse events and always ends exactly at (x, y) after `dur` seconds.
        x0, y0 = self.x, self.y
        t0 = time.time()
        while True:
            f = (time.time() - t0) / dur
            if f >= 1:
                break
            e = ease(f)
            px, py = x0 + (x - x0) * e, y0 + (y - y0) * e
            self.page.mouse.move(px, py)
            self.track.append((time.time(), px, py, self.down))
        self.page.mouse.move(x, y)
        self.track.append((time.time(), x, y, self.down))
        self.x, self.y = x, y

    def center(self, locator):
        box = locator.bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def click(self, locator, dur=0.7, pause=0.25):
        locator.scroll_into_view_if_needed()
        x, y = self.center(locator)
        self.move(x, y, dur)
        self.page.wait_for_timeout(120)
        self.press()
        self.page.wait_for_timeout(int(pause * 1000))

    def press(self, hold=0.09):
        """A real mouse click at the current position, logged so the edit can draw the click ripple."""
        self.page.mouse.down()
        self.down = 1
        self.track.append((time.time(), self.x, self.y, 1))
        self.page.wait_for_timeout(int(hold * 1000))
        self.page.mouse.up()
        self.down = 0
        self.track.append((time.time(), self.x, self.y, 0))

    def type(self, locator, text, delay=55):
        self.click(locator, dur=0.5, pause=0.1)
        self.page.keyboard.type(text, delay=delay)

    def scroll_to(self, y, dur=1.2):
        """Eased, time-based scroll so the footage glides instead of jumping."""
        y0 = self.page.evaluate("window.scrollY")
        t0 = time.time()
        while True:
            f = (time.time() - t0) / dur
            if f >= 1:
                break
            self.page.evaluate(f"window.scrollTo(0, {y0 + (y - y0) * ease(f)})")
        self.page.evaluate(f"window.scrollTo(0, {y})")

    def wait(self, s):
        self.page.wait_for_timeout(int(s * 1000))
