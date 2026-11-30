import tempfile
from playwright.sync_api import sync_playwright
EXT = r"D:\Coding Projects\AegisOne\Extension"
with sync_playwright() as p:
    for signed in (False, True):
        ctx = p.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="aegis_ud_"), channel="chromium", headless=True,
            viewport={"width":1440,"height":810},
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--host-resolver-rules=MAP tracker.novalogistics.pk 127.0.0.1"])
        sw = ctx.service_workers or [ctx.wait_for_event("serviceworker", timeout=20000)]
        if signed:
            pg = ctx.new_page(); pg.goto("http://localhost:3002/login", wait_until="domcontentloaded"); pg.wait_for_timeout(1500)
            pg.fill("input[type=email]","hina.raza@novalogistics.pk"); pg.fill("input[type=password]","Welcome#2026"); pg.click("button[type=submit]"); pg.wait_for_timeout(5000); pg.close()
        pg = ctx.new_page(); pg.goto("http://tracker.novalogistics.pk/docs.html", wait_until="domcontentloaded"); pg.wait_for_timeout(9000)
        print("signed" if signed else "anon", "|", pg.inner_text("#aegis-widget-v2").replace("\n"," ")[:120])
        pg.screenshot(path=f"shots/safe_{'signed' if signed else 'anon'}.png")
        ctx.close()
