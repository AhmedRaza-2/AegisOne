import json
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
    def info(n):
        pg.wait_for_timeout(1200)
        pg.screenshot(path=f"shots/wiz_{n}.png")
        print("===",n)
        print("BTN", [x.inner_text().replace("\n"," ") for x in pg.query_selector_all("button") if x.is_visible() and x.inner_text().strip()][:30])
        print("INP", [x.evaluate("e=>[e.type,e.placeholder,e.value].join('|')") for x in pg.query_selector_all("input,select") if x.is_visible()][:20])
    pg.get_by_text("Start Setup Engine Now").click(); pg.wait_for_timeout(1000)
    pg.get_by_text("Already Installed").click(); pg.wait_for_timeout(1000)
    info("1_org")
    # industry select
    pg.fill("input[placeholder^='e.g. Technology']","Logistics & Supply Chain")
    pg.select_option("select","UTC+05:00 (PKT - Pakistan Standard Time)")
    pg.get_by_text("Verify & Continue").click(); info("2_structure")
    pg.set_input_files("input[type=file]","Nova_Logistics_Employees.csv"); info("2b_after_csv")
    pg.get_by_role("button", name="3. Validation").click(); info("3_validation")
    pg.get_by_text("Import 10 Valid Employees").click(); info("4_security")
    pg.fill("input[value='smtp.gmail.com']","mail.novalogistics.local")
    pg.fill("input[placeholder='e.g. admin@company.com']","it@novalogistics.pk")
    pg.fill("input[placeholder^='Enter 16']","demo-placeholder-0000")
    pg.get_by_text("Continue to Rollout").click(); info("5_rollout")
    pg.wait_for_timeout(1000)
    pg.get_by_text("Start Dispatch & Provision Accounts").click(); pg.wait_for_timeout(1500); info("6_dispatching")
    pg.wait_for_timeout(9000); info("7_done")
    b.close()
