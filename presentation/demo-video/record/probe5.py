import urllib.parse as u
from playwright.sync_api import sync_playwright
nxt = "/dashboard/admin/setup?" + u.urlencode({"fromLanding":"true","adminEmail":"sana.malik@novalogistics.pk","adminName":"Sana Malik","orgName":"Nova Logistics"})
url = "http://localhost:3002/login?next=" + u.quote(nxt, safe="")
PW = "AegisDemo#2026"
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto(url, wait_until="domcontentloaded"); pg.wait_for_timeout(3500)
    pws = pg.query_selector_all("input[type=password]")
    pws[0].fill(PW); pws[1].fill(PW)
    pg.click("button[type=submit]")
    pg.wait_for_timeout(7000)
    print(pg.url)
    pg.screenshot(path="shots/setup1.png")
    print(pg.inner_text("body")[:1500])
    b.close()
