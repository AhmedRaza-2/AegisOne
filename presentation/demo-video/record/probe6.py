import json, urllib.parse as u
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":1920,"height":1080})
    pg = ctx.new_page()
    def onreq(r):
        if "/setup/execute" in r.url and r.method=="POST":
            open("shots/execute_payload.json","w").write(r.post_data or "")
    pg.on("request", onreq)
    pg.goto("http://localhost:3002/login", wait_until="domcontentloaded"); pg.wait_for_timeout(2500)
    pg.fill("input[type=email]","sana.malik@novalogistics.pk"); pg.fill("input[type=password]","AegisDemo#2026")
    pg.click("button[type=submit]"); pg.wait_for_timeout(5000)
    pg.goto("http://localhost:3002/dashboard/admin/setup?fromLanding=true&orgName=Nova+Logistics&adminEmail=sana.malik%40novalogistics.pk&adminName=Sana+Malik", wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
    def snap(n):
        pg.screenshot(path=f"shots/wiz_{n}.png"); 
        print("=== ",n, [x.inner_text() for x in pg.query_selector_all("button") if x.is_visible()][:25])
    snap("a_welcome")
    pg.get_by_text("Start Setup Engine Now").click(); pg.wait_for_timeout(1500); snap("b_after_start")
    b.close()
