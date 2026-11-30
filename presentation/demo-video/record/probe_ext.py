import tempfile, os
from playwright.sync_api import sync_playwright
EXT = r"D:\Coding Projects\AegisOne\Extension"
ud = tempfile.mkdtemp(prefix="aegis_ud_")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(ud, channel="chromium", headless=True,
        viewport={"width":1440,"height":810}, device_scale_factor=2,
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
    sw = ctx.service_workers
    print("SW at start:", [s.url for s in sw])
    if not sw:
        try: sw = [ctx.wait_for_event("serviceworker", timeout=15000)]
        except Exception as e: print("no sw", e)
    ext_id = sw[0].url.split("/")[2] if sw else None
    print("EXT ID", ext_id)
    pg = ctx.new_page()
    pg.goto(f"chrome-extension://{ext_id}/popup/popup.html"); pg.wait_for_timeout(3000)
    pg.screenshot(path="shots/popup.png")
    print(pg.inner_text("body")[:700])
    print([x.evaluate("e=>[e.id,e.type,e.placeholder].join('|')") for x in pg.query_selector_all("input,button")][:25])
    ctx.close()
