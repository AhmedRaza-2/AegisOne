import tempfile
from playwright.sync_api import sync_playwright
from rec import CURSOR_JS
EXT = r"D:\Coding Projects\AegisOne\Extension"
ud = tempfile.mkdtemp(prefix="aegis_ud_")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(ud, channel="chromium", headless=True,
        viewport={"width":1440,"height":810}, device_scale_factor=1,
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--host-resolver-rules=MAP hbl-corp-verify.info 127.0.0.1, MAP tracker.novalogistics.pk 127.0.0.1"])
    sw = ctx.service_workers or [ctx.wait_for_event("serviceworker", timeout=15000)]
    eid = sw[0].url.split("/")[2]
    pop = ctx.new_page(); pop.goto(f"chrome-extension://{eid}/popup/popup.html"); pop.wait_for_timeout(1500)
    pop.fill("#authEmail","hina.raza@novalogistics.pk"); pop.fill("#authPassword","Welcome#2026"); pop.click("#authSubmit"); pop.wait_for_timeout(3500)
    pg = ctx.new_page()
    pg.goto("http://hbl-corp-verify.info/login.html"); pg.wait_for_timeout(7000)
    pg.click("#aegis-action-xai"); pg.wait_for_timeout(6000)
    pg.screenshot(path="shots/phish_explain.png")
    pg.click("#aegis-xai-report"); pg.wait_for_timeout(3000)
    pg.screenshot(path="shots/phish_report.png")
    pg.fill("input[name=user]","hina.raza@novalogistics.pk"); pg.fill("input[name=pass]","Hina#Bank2026"); pg.wait_for_timeout(2500)
    pg.click("button"); pg.wait_for_timeout(3500)
    pg.screenshot(path="shots/phish_submit.png")
    ctx.close()
