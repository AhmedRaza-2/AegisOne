import base64, time, sys
from playwright.sync_api import sync_playwright
def run(q, dsf, url, login):
    with sync_playwright() as p:
        w = int(1440*dsf/ dsf); 
        b = p.chromium.launch(channel="chromium", args=[f"--force-device-scale-factor={dsf}", "--window-size=1456,905"])
        ctx = b.new_context(no_viewport=True); pg = ctx.new_page()
        if login:
            pg.goto("http://localhost:3002/login", wait_until="domcontentloaded"); pg.wait_for_timeout(1500)
            pg.fill("input[type=email]","sana.malik@novalogistics.pk"); pg.fill("input[type=password]","AegisDemo#2026"); pg.click("button[type=submit]")
            pg.get_by_text("Already Installed").wait_for(timeout=40000); pg.get_by_text("Already Installed / Don't Show Again").click(); pg.wait_for_timeout(3000)
        else:
            pg.goto(url, wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
        cdp = ctx.new_cdp_session(pg); n=[0]
        def f(ev): n[0]+=1; cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        cdp.on("Page.screencastFrame", f)
        cdp.send("Page.startScreencast", {"format":"jpeg","quality":q,"everyNthFrame":1,"maxWidth":int(1440*dsf),"maxHeight":int(810*dsf)})
        t0=time.time()
        while time.time()-t0<4:
            y=((time.time()-t0)*500)%700; pg.evaluate(f"window.scrollTo(0,{y})"); pg.mouse.move(300+int(y), 300)
        print(f"{'dashboard' if login else 'landing'} dsf={dsf} q={q}: {n[0]/4:.1f} fps")
        b.close()
for dsf,q in [(2,90),(2,75),(1.5,85)]:
    run(q, dsf, None, True)
run(80, 2, "http://localhost:3000/", False)
