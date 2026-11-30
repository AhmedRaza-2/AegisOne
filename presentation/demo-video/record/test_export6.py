from playwright.sync_api import sync_playwright
import pathlib, json
f = pathlib.Path(r"D:\downloads\AegisOne Zindigi Pitch (with video).html").as_uri()
ST = "(()=>{const v=document.querySelector('.aegis-demo-video');return {t:+v.currentTime.toFixed(2),paused:v.paused,ready:v.readyState,w:v.videoWidth,dur:+(v.duration||0).toFixed(1),shown:getComputedStyle(v).display}})()"
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True, args=["--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto(f, wait_until="load"); pg.wait_for_timeout(2500)
    pg.mouse.click(300,300); pg.keyboard.press("End"); pg.wait_for_timeout(1200)
    pg.screenshot(path="shots/export_s10.png")
    pg.mouse.click(960,540); pg.wait_for_timeout(4000)
    print("after click:", json.dumps(pg.evaluate(ST)))
    pg.screenshot(path="shots/export_playing.png")
    pg.mouse.click(960,540); pg.wait_for_timeout(500)
    print("after 2nd click:", json.dumps(pg.evaluate(ST)))
    b.close()
