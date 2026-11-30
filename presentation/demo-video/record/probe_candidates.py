import tempfile
from playwright.sync_api import sync_playwright
EXT = r"D:\Coding Projects\AegisOne\Extension"
LOCAL = ["portal.novalogistics.pk","www.novalogistics.com","intranet.novalogistics.com","tracker.novalogistics.com","novalogistics.com","orders.novalogistics.pk","shipments.novalogistics.com"]
CAND = [f"http://{h}/docs.html" for h in LOCAL] + ["https://en.wikipedia.org/wiki/Karachi","https://www.microsoft.com/","https://github.com/","https://www.dawn.com/","https://www.bbc.com/news"]
rules = ",".join(f"MAP {h} 127.0.0.1" for h in LOCAL)
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="aegis_ud_"), channel="chromium", headless=True,
        viewport={"width":1440,"height":810},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", f"--host-resolver-rules={rules}"])
    ctx.service_workers or ctx.wait_for_event("serviceworker", timeout=20000)
    for u in CAND:
        pg = ctx.new_page()
        try:
            pg.goto(u, wait_until="domcontentloaded", timeout=25000); pg.wait_for_timeout(7000)
            t = pg.inner_text("#aegis-widget-v2").replace("\n"," ")
            print(f"{u[:52]:54}", t.replace("🛡️ AegisOne — ✕","").strip()[:50])
        except Exception as e:
            print(f"{u[:52]:54} ERR {str(e)[:40]}")
        pg.close()
    ctx.close()
