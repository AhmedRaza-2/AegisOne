from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":1440,"height":810})
    pg = ctx.new_page()
    pg.goto("http://localhost:3002/login", wait_until="domcontentloaded"); pg.wait_for_timeout(2000)
    pg.fill("input[type=email]","sana.malik@novalogistics.pk"); pg.fill("input[type=password]","AegisDemo#2026")
    pg.click("button[type=submit]"); pg.wait_for_timeout(6000)
    pg.screenshot(path="shots/adm_home.png")
    for name, path in [("incidents","/dashboard/admin/incidents"),("users","/dashboard/admin/users"),("departments","/dashboard/admin/departments"),("analytics","/dashboard/admin/analytics"),("audit","/dashboard/admin/audit")]:
        pg.goto("http://localhost:3002"+path, wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
        pg.screenshot(path=f"shots/adm_{name}.png")
        print(name, pg.url, [x.inner_text().replace("\n"," ") for x in pg.query_selector_all("button") if x.is_visible() and x.inner_text().strip()][:14])
    b.close()
