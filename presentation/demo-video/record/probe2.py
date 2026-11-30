from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto("http://localhost:3000/register", wait_until="domcontentloaded"); pg.wait_for_timeout(6000)
    pg.screenshot(path="shots/register.png")
    print(pg.inner_text("body")[:1200])
    for el in pg.query_selector_all("input,select,textarea,button"):
        print(el.evaluate("e=>[e.tagName,e.type,e.name,e.placeholder,e.id].join('|')"))
    b.close()
