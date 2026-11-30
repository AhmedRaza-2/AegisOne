from playwright.sync_api import sync_playwright
PAGES = ["analytics","communication","email","awareness","models","audit","integrations","scan","whatsapp","settings","departments","browser"]
with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium")
    ctx = b.new_context(viewport={"width":1440,"height":810})
    pg = ctx.new_page()
    pg.goto("http://localhost:3002/login", wait_until="domcontentloaded"); pg.wait_for_timeout(2000)
    pg.fill("input[type=email]","sana.malik@novalogistics.pk"); pg.fill("input[type=password]","AegisDemo#2026")
    pg.click("button[type=submit]"); pg.get_by_text("Already Installed").wait_for(timeout=30000); pg.get_by_text("Already Installed / Don't Show Again").click(); pg.wait_for_timeout(1500)
    for n in PAGES:
        pg.goto(f"http://localhost:3002/dashboard/admin/{n}", wait_until="domcontentloaded"); pg.wait_for_timeout(4500)
        pg.screenshot(path=f"shots/feat_{n}.png")
        t = pg.inner_text("main").replace("\n"," | ")[:260] if pg.query_selector("main") else pg.inner_text("body").replace("\n"," | ")[:260]
        print(f"## {n}: {t}")
    b.close()
