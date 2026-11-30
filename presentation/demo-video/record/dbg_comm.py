from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium")
    pg = b.new_context(viewport={"width":1440,"height":810}).new_page()
    pg.goto("http://localhost:3002/login", wait_until="domcontentloaded"); pg.wait_for_timeout(1500)
    pg.fill("input[type=email]","sana.malik@novalogistics.pk"); pg.fill("input[type=password]","AegisDemo#2026"); pg.click("button[type=submit]")
    pg.get_by_text("Already Installed").wait_for(timeout=30000); pg.get_by_text("Already Installed / Don't Show Again").click(); pg.wait_for_timeout(2500)
    links = pg.get_by_role("link", name="Communication", exact=True)
    print("count", links.count(), [ (links.nth(i).get_attribute("href"), links.nth(i).is_visible()) for i in range(links.count())])
    links.first.click(); pg.wait_for_timeout(5000)
    print(pg.url); pg.screenshot(path="shots/dbg_comm.png"); print(pg.inner_text("main")[:200].replace("\n"," | "))
    b.close()
