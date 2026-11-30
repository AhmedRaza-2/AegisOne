from playwright.sync_api import sync_playwright
import pathlib
f = pathlib.Path(r"D:\downloads\AegisOne Zindigi Pitch (with video).html").as_uri()
with sync_playwright() as p:
    for ch in ("chrome", "msedge"):
        try:
            b = p.chromium.launch(channel=ch, headless=True); print("browser:", ch); break
        except Exception as e:
            b = None
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto(f, wait_until="load"); pg.wait_for_timeout(2500)
    pg.evaluate("document.querySelector('.aegis-demo').scrollIntoView({block:'center'})"); pg.wait_for_timeout(800)
    print("demo box visible:", pg.evaluate("(()=>{const r=document.querySelector('.aegis-demo').getBoundingClientRect();return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]})()"))
    box = pg.locator(".aegis-demo").bounding_box()
    pg.mouse.click(box["x"]+box["width"]/2, box["y"]+box["height"]/2)
    pg.wait_for_timeout(3500)
    st = pg.evaluate("(()=>{const v=document.querySelector('.aegis-demo-video');return {t:v.currentTime, paused:v.paused, ready:v.readyState, w:v.videoWidth, dur:v.duration, shown:getComputedStyle(v).display}})()")
    print("after click:", st)
    pg.screenshot(path="shots/export_test.png")
    pg.mouse.click(box["x"]+box["width"]/2, box["y"]+box["height"]/2); pg.wait_for_timeout(500)
    print("after 2nd click paused:", pg.evaluate("document.querySelector('.aegis-demo-video').paused"))
    b.close()
