import tempfile
from playwright.sync_api import sync_playwright
EXT = r"D:\Coding Projects\AegisOne\Extension"
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="aegis_ud_"), channel="chromium", headless=True,
        viewport={"width":1440,"height":810},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--host-resolver-rules=MAP tracker.novalogistics.pk 127.0.0.1"])
    sw = ctx.service_workers or [ctx.wait_for_event("serviceworker", timeout=20000)]
    pg = ctx.new_page()
    reqs=[]
    pg.context.on("request", lambda r: reqs.append((r.method, r.url[:110])) if ":8000" in r.url else None)
    pg.goto("http://tracker.novalogistics.pk/docs.html", wait_until="domcontentloaded"); pg.wait_for_timeout(8000)
    pg.click("#aegis-action-xai"); pg.wait_for_timeout(6000)
    print(pg.inner_text("#aegis-widget-v2").replace("\n"," | ")[:1500])
    print(reqs[:12])
    ctx.close()
