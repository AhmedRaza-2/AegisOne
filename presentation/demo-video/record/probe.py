import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto("http://localhost:3002/login"); pg.wait_for_timeout(3500)
    pg.screenshot(path="shots/login.png")
    print(pg.url)
    print(pg.inner_text("body")[:800])
    b.close()
