"""Scene 1 - a company fills in the real AegisOne registration form (never submitted).

Steps 1 and 2 of the form are local-only. The one outside call (a DNS check that the email
domain has a mail server) is answered locally so a demo domain passes. Nothing reaches Supabase.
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
    pg.goto("http://localhost:3000/register", wait_until="domcontentloaded")
    pg.wait_for_selector("#org-name")
    pg.wait_for_timeout(2500)  # fonts + background settle before the camera rolls

    rec = Recorder(ctx, pg, "portal", "clips").start()
    h.wait(0.6)
    rec.mark("start")
    h.type(pg.locator("#org-name"), "Nova Logistics (Pvt) Ltd", delay=45)
    h.wait(0.2)
    h.click(pg.locator("#industry"), dur=0.5, pause=0.1)
    pg.select_option("#industry", "Retail & E-Commerce")
    h.wait(0.3)
    h.click(pg.locator("#country-selector-btn"), dur=0.5, pause=0.2)
    pg.keyboard.type("Pak", delay=70)
    h.wait(0.3)
    h.click(pg.get_by_text("Pakistan").last, dur=0.4, pause=0.3)
    rec.mark("step1_filled")
    h.click(pg.get_by_role("button", name="Continue"), dur=0.6, pause=0.2)
    pg.wait_for_selector("#admin-name")
    h.wait(0.4)
    rec.mark("step2")
    h.type(pg.locator("#admin-name"), "Sana Malik", delay=50)
    h.type(pg.locator("#admin-email"), "sana.malik@novalogistics.pk", delay=35)
    h.type(pg.locator("#phone"), "3001234567", delay=45)
    rec.mark("step2_filled")
    h.click(pg.get_by_role("button", name="Continue"), dur=0.6, pause=0.2)
    h.wait(1.6)  # step 3 (password) appears; we stop here and never submit
    rec.mark("step3")
    h.wait(0.6)
    rec.stop(trim_start=0.4)
    b.close()
