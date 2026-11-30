from playwright.sync_api import sync_playwright
from rec import Recorder, Hand, CURSOR_JS
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":1440,"height":810}, device_scale_factor=2)
    ctx.add_init_script(CURSOR_JS)
    pg = ctx.new_page(); h = Hand(pg)
    pg.goto("http://localhost:3002/login", wait_until="domcontentloaded"); pg.wait_for_timeout(2000)
    r = Recorder(ctx, pg, "test", "clips").start()
    h.type(pg.locator("input[type=email]"), "sana.malik@novalogistics.pk")
    h.type(pg.locator("input[type=password]"), "AegisDemo#2026")
    h.click(pg.locator("button[type=submit]"))
    pg.wait_for_timeout(5000)
    h.click(pg.get_by_text("Departments & Users").first)
    pg.wait_for_timeout(3000)
    r.stop()
    b.close()
