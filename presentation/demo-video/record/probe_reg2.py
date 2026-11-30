from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1440,"height":810})
    pg.goto("http://localhost:3000/register", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    pg.fill("#org-name","Nova Logistics (Pvt) Ltd")
    pg.select_option("#industry","Retail & E-Commerce") if False else None
    print([o for o in pg.eval_on_selector("#industry","e=>[...e.options].map(o=>o.value+'/'+o.text)")])
    pg.click("#country-selector-btn"); pg.wait_for_timeout(800); pg.screenshot(path="shots/reg_country.png")
    print([x.evaluate("e=>e.tagName+'|'+e.type+'|'+e.placeholder") for x in pg.query_selector_all("input") if x.is_visible()])
    pg.keyboard.type("Pakistan"); pg.wait_for_timeout(600); pg.screenshot(path="shots/reg_country2.png")
    print(pg.inner_text("body")[-700:])
    b.close()
