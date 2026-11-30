from playwright.sync_api import sync_playwright
import pathlib
f = pathlib.Path(r"D:\downloads\AegisOne Zindigi Pitch (with video).html").as_uri()
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_page(viewport={"width":1920,"height":1080})
    pg.goto(f, wait_until="load"); pg.wait_for_timeout(2500)
    print(pg.evaluate("""(()=>{const out=[]; for (const id of ['1','2','10']) {const s=document.getElementById(id); const r=s.getBoundingClientRect(); const cs=getComputedStyle(s); out.push([id, Math.round(r.y), Math.round(r.height), cs.position, cs.display, cs.overflow]);} const m=document.querySelector('main'); const cm=getComputedStyle(m); out.push(['main', m.scrollHeight, m.clientHeight, cm.overflowY, cm.scrollSnapType]); out.push(['html', document.documentElement.scrollHeight, getComputedStyle(document.documentElement).overflowY]); return JSON.stringify(out)})()"""))
    pg.evaluate("document.getElementById('10').scrollIntoView()"); pg.wait_for_timeout(1000)
    print(pg.evaluate("""(()=>{const s=document.getElementById('10').getBoundingClientRect(); const d=document.querySelector('.aegis-demo').getBoundingClientRect(); const e=document.elementFromPoint(960,540); return JSON.stringify({sec10:[Math.round(s.y),Math.round(s.height)], demo:[Math.round(d.x),Math.round(d.y),Math.round(d.width),Math.round(d.height)], top:e.tagName+':'+e.className, inDemo: !!e.closest('.aegis-demo'), winScroll:[scrollX,scrollY, document.documentElement.scrollTop, document.querySelector('main').scrollTop]})})()"""))
    b.close()
