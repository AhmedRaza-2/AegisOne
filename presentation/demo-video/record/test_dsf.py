import base64, struct, time
from playwright.sync_api import sync_playwright
def jpeg_size(b):
    i=2
    while i < len(b):
        if b[i]!=0xFF: i+=1; continue
        m=b[i+1]
        if m in (0xC0,0xC1,0xC2): return struct.unpack(">HH", b[i+5:i+9])[::-1]
        i += 2 + struct.unpack(">H", b[i+2:i+4])[0]
with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium", args=["--force-device-scale-factor=2", "--window-size=1456,905"])
    ctx = b.new_context(no_viewport=True)
    pg = ctx.new_page(); pg.goto("http://localhost:3000/", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    print("dpr", pg.evaluate("window.devicePixelRatio"), "inner", pg.evaluate("[innerWidth, innerHeight]"))
    cdp = ctx.new_cdp_session(pg); frames=[]
    cdp.on("Page.screencastFrame", lambda ev: (frames.append(ev["data"]), cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})))
    cdp.send("Page.startScreencast", {"format":"jpeg","quality":92,"everyNthFrame":1,"maxWidth":2880,"maxHeight":1620})
    t0=time.time()
    while time.time()-t0<4:
        pg.evaluate(f"window.scrollTo(0,{((time.time()-t0)*600)%3000})")
    print("fps", len(frames)/4, "frames", len(frames), "size", jpeg_size(base64.b64decode(frames[-1])))
    b.close()
