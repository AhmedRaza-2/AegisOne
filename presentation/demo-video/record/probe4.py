import urllib.parse as u
from playwright.sync_api import sync_playwright
nxt = "/dashboard/admin/setup?" + u.urlencode({"fromLanding":"true","adminEmail":"sana.malik@novalogistics.pk","adminName":"Sana Malik","orgName":"Nova Logistics"})
url = "http://localhost:3002/login?next=" + u.quote(nxt, safe="")
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto(url, wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
    pg.screenshot(path="shots/firstadmin.png")
    print(pg.inner_text("body")[:600])
    for el in pg.query_selector_all("input,button"):
        print(el.evaluate("e=>[e.tagName,e.type,e.name,e.placeholder].join('|')"))
    b.close()
