from playwright.sync_api import sync_playwright
import pathlib, json
f = pathlib.Path(r"D:\downloads\AegisOne Zindigi Pitch (with video).html").as_uri()
JS = """(()=>[...document.querySelectorAll('section.deck-slide')].map(s=>{const c=getComputedStyle(s);return [s.id,c.visibility,c.opacity,c.pointerEvents,c.zIndex,s.hasAttribute('hidden'),s.getAttribute('aria-hidden')||'']}))()"""
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto(f, wait_until="load"); pg.wait_for_timeout(2500)
    print("initial:", json.dumps(pg.evaluate(JS)))
    pg.mouse.click(300,300); pg.keyboard.press("ArrowRight"); pg.wait_for_timeout(900)
    print("after right:", json.dumps(pg.evaluate(JS)))
    pg.keyboard.press("End"); pg.wait_for_timeout(900)
    print("after End:", json.dumps(pg.evaluate(JS)))
    pg.screenshot(path="shots/export_after_end.png")
    b.close()
