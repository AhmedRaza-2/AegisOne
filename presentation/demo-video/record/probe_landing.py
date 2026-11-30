from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium")
    pg = b.new_page(viewport={"width":1440,"height":810})
    pg.goto("http://localhost:3000/", wait_until="domcontentloaded"); pg.wait_for_timeout(6000)
    h = pg.evaluate("document.documentElement.scrollHeight"); print("page height", h)
    for i,y in enumerate(range(0,min(h,6000),810)):
        pg.evaluate(f"window.scrollTo(0,{y})"); pg.wait_for_timeout(900); pg.screenshot(path=f"shots/land_{i}.png")
    print([ (a.inner_text()[:30], a.get_attribute('href')) for a in pg.query_selector_all('a,button') if a.is_visible()][:20])
    b.close()
