import math, time, sys
from playwright.sync_api import sync_playwright
from rec import Recorder, CURSOR_JS
def run(label, launch_kw, dsf, q):
    with sync_playwright() as p:
        b = p.chromium.launch(**launch_kw)
        ctx = b.new_context(viewport={"width":1440,"height":810}, device_scale_factor=dsf)
        ctx.add_init_script(CURSOR_JS)
        pg = ctx.new_page(); pg.goto("http://localhost:3000/register", wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
        r = Recorder(ctx, pg, "bench", "clips", quality=q).start()
        t0=time.time()
        while time.time()-t0<4:
            a=(time.time()-t0)*3; pg.mouse.move(720+300*math.cos(a), 400+200*math.sin(a))
        n=len(r.frames); r.frames=r.frames  # count only
        print(f"{label}: {n/4:.1f} fps")
        b.close()
run("old-headless dsf2 q88", {}, 2, 88)
run("old-headless dsf1.5 q85", {}, 1.5, 85)
run("new-headless dsf2 q88", {"channel":"chromium"}, 2, 88)
run("new-headless dsf1.5 q85", {"channel":"chromium"}, 1.5, 85)
run("new-headless dsf1 q90", {"channel":"chromium"}, 1, 90)
