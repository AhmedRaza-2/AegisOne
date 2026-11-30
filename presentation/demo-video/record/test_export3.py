from playwright.sync_api import sync_playwright
import pathlib
f = pathlib.Path(r"D:\downloads\AegisOne Zindigi Pitch (with video).html").as_uri()
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto(f, wait_until="load"); pg.wait_for_timeout(2500)
    def where():
        return pg.evaluate("""(()=>{const r=document.querySelector('.aegis-demo').getBoundingClientRect(); const e=document.elementFromPoint(960,540); return {demoRect:[Math.round(r.x),Math.round(r.y),Math.round(r.width)], topIsDemo: !!(e&&e.closest('.aegis-demo')), top: e? e.tagName+':'+(e.className||''):null}})()""")
    print("initial:", where())
    for i in range(9):
        pg.keyboard.press("ArrowRight"); pg.wait_for_timeout(350)
    pg.wait_for_timeout(800)
    print("after 9x ArrowRight:", where())
    pg.screenshot(path="shots/export_s10.png")
    if where()["topIsDemo"]:
        pg.mouse.click(960,540); pg.wait_for_timeout(3500)
        print("after click:", pg.evaluate("(()=>{const v=document.querySelector('.aegis-demo-video');return {t:v.currentTime,paused:v.paused,ready:v.readyState,w:v.videoWidth,shown:getComputedStyle(v).display}})()"))
        pg.screenshot(path="shots/export_playing.png")
        pg.mouse.click(960,540); pg.wait_for_timeout(400)
        print("after 2nd click paused:", pg.evaluate("document.querySelector('.aegis-demo-video').paused"))
    b.close()
