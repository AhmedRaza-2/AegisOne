import tempfile
from playwright.sync_api import sync_playwright
EXT = r"D:\Coding Projects\AegisOne\Extension"
ud = tempfile.mkdtemp(prefix="aegis_ud_")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(ud, channel="chromium", headless=True,
        viewport={"width":1440,"height":810}, device_scale_factor=1,
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--host-resolver-rules=MAP hbl-corp-verify.info 127.0.0.1, MAP tracker.novalogistics.pk 127.0.0.1"])
    sw = ctx.service_workers or [ctx.wait_for_event("serviceworker", timeout=15000)]
    eid = sw[0].url.split("/")[2]
    pop = ctx.new_page(); pop.goto(f"chrome-extension://{eid}/popup/popup.html"); pop.wait_for_timeout(2000)
    pop.fill("#authEmail","hina.raza@novalogistics.pk"); pop.fill("#authPassword","Welcome#2026"); pop.click("#authSubmit"); pop.wait_for_timeout(4000)
    pop.screenshot(path="shots/popup_signed.png")
    pg = ctx.new_page()
    pg.on("console", lambda m: print("CONSOLE", m.text[:160]) if "egis" in m.text else None)
    pg.goto("http://tracker.novalogistics.pk:8099/docs.html"); pg.wait_for_timeout(5000)
    pg.screenshot(path="shots/safe_page.png")
    pg.goto("http://hbl-corp-verify.info:8099/login.html"); pg.wait_for_timeout(9000)
    pg.screenshot(path="shots/phish_page.png")
    print("URL now:", pg.url)
    print("HAS AEGIS NODES:", pg.evaluate("[...document.querySelectorAll('*')].filter(e=>(e.id||'').toLowerCase().includes('aegis')||(e.tagName||'').toLowerCase().includes('aegis')).map(e=>e.tagName+'#'+e.id).slice(0,12)"))
    ctx.close()
