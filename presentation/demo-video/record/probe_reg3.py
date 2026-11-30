from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1440,"height":810})
    pg.goto("http://localhost:3000/register", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    pg.fill("#org-name","Nova Logistics (Pvt) Ltd"); pg.select_option("#industry","Retail & E-Commerce")
    pg.click("#country-selector-btn"); pg.keyboard.type("Pakistan"); pg.wait_for_timeout(500)
    pg.get_by_text("Pakistan").last.click(); pg.wait_for_timeout(500)
    pg.get_by_text("Continue").click(); pg.wait_for_timeout(1500)
    pg.screenshot(path="shots/reg_step2.png")
    print([x.evaluate("e=>e.tagName+'|'+e.type+'|'+(e.placeholder||'')+'|'+(e.id||'')+'|'+(e.name||'')") for x in pg.query_selector_all("input,button") if x.is_visible()])
    b.close()
