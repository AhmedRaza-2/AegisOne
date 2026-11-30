"""Scene 1 - the public landing page, the package picker, and the registration form (never submitted).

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
    h.scroll_to(0, 1.0)
    h.wait(0.3)
    h.click(pg.get_by_text("Get Started").first, dur=0.8, pause=0.2)
    pg.get_by_text("Select AegisOne Security Package").wait_for(timeout=15000)
    h.wait(0.9)
    rec.mark("packages")
    for name in ("Starter Shield", "Growth Defense", "Enterprise Guardian"):
        box = pg.get_by_text(name, exact=True).first.bounding_box()
        h.move(box["x"] + 120, box["y"] + 200, 0.55)
        h.wait(0.25)
    rec.mark("packages_done")
    h.click(pg.get_by_text("Choose Growth & Register"), dur=0.7, pause=0.2)
    pg.wait_for_selector("#org-name", timeout=20000)
    h.wait(0.7)
    rec.mark("register")
    h.type(pg.locator("#org-name"), "Nova Logistics (Pvt) Ltd", delay=32)
    h.click(pg.locator("#industry"), dur=0.4, pause=0.1)
    pg.select_option("#industry", "Retail & E-Commerce")
    h.click(pg.locator("#country-selector-btn"), dur=0.4, pause=0.15)
    pg.keyboard.type("Pak", delay=50)
    h.click(pg.get_by_text("Pakistan").last, dur=0.35, pause=0.2)
    rec.mark("step1_filled")
    h.click(pg.get_by_role("button", name="Continue"), dur=0.5, pause=0.15)
    pg.wait_for_selector("#admin-name")
    h.type(pg.locator("#admin-name"), "Sana Malik", delay=35)
    h.type(pg.locator("#admin-email"), "sana.malik@novalogistics.pk", delay=24)
    h.type(pg.locator("#phone"), "3001234567", delay=30)
    rec.mark("step2_filled")
    h.click(pg.get_by_role("button", name="Continue"), dur=0.5, pause=0.15)
    h.wait(1.4)
    rec.mark("end")
    rec.stop(trim_start=0.2)
    b.close()
