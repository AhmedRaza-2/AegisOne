from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium")
    pg = b.new_page(viewport={"width":1440,"height":810})
    pg.goto("http://localhost:3000/", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    try: pg.get_by_role("button", name="Accept").click(); pg.wait_for_timeout(600)
    except Exception as e: print("no cookie btn")
    pg.get_by_text("Get Started").first.click(); pg.wait_for_timeout(2500)
    print("url:", pg.url); pg.screenshot(path="shots/gs_after.png")
    print(pg.evaluate("localStorage.length"), [k for k in pg.evaluate("Object.keys(localStorage)")])
    b.close()
