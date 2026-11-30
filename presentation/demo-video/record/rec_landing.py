"""Scene 1 - the public landing page, scrolling the hero and the features (the package picker is skipped on purpose).

Registration steps 1-2 are local-only; the one outside call (an email-domain DNS check) is
answered locally so a demo domain passes. Nothing reaches Supabase.
"""
import json

from playwright.sync_api import sync_playwright

from rec import CURSOR_JS, Hand, Recorder

with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium", args=["--force-device-scale-factor=2", "--window-size=1456,905"])
    ctx = b.new_context(no_viewport=True)
    ctx.add_init_script(CURSOR_JS)
    ctx.route("https://dns.google/resolve*", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"Status": 0, "Answer": [{"name": "novalogistics.pk.", "type": 15, "data": "10 mail.novalogistics.pk."}]})))
    pg = ctx.new_page()
    h = Hand(pg)
    pg.goto("http://localhost:3000/", wait_until="domcontentloaded")
    pg.get_by_text("Get Started").first.wait_for(timeout=30000)
    pg.wait_for_timeout(3500)
    try:
        pg.get_by_role("button", name="Accept").click(timeout=4000)  # cookie banner, off camera
    except Exception:
        pass
    pg.wait_for_timeout(900)
    feat_top = pg.evaluate("document.querySelector('#services').getBoundingClientRect().top + window.scrollY")

    rec = Recorder(ctx, pg, "landing", "clips").start()
    h.move(760, 470, 0.01)
    h.wait(1.5)
    rec.mark("hero")
    h.scroll_to(feat_top - 90, 1.6)
    rec.mark("features")
    h.wait(1.3)
    h.wait(1.6)
    h.scroll_to(feat_top + 700, 1.6)
    rec.mark("more")
    h.wait(1.6)
    rec.mark("end")
    rec.stop(trim_start=0.2)
    b.close()
