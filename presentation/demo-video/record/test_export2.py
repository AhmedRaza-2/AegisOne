from playwright.sync_api import sync_playwright
import pathlib
f = pathlib.Path(r"D:\downloads\AegisOne Zindigi Pitch (with video).html").as_uri()
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_page(viewport={"width":1920,"height":1080})
    errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:200])); pg.on("console", lambda m: errs.append("console:"+m.text[:150]) if m.type=="error" else None)
    pg.goto(f, wait_until="load"); pg.wait_for_timeout(2500)
    print("errors:", errs[:5])
    print("slides:", pg.evaluate("document.querySelectorAll('.slide').length"), "deck-scaler:", pg.evaluate("document.querySelectorAll('.deck-scaler').length"))
    print("demo count:", pg.evaluate("document.querySelectorAll('.aegis-demo').length"), "data present:", pg.evaluate("(document.getElementById('aegis-demo-data')||{textContent:''}).textContent.length"))
    pg.evaluate("document.querySelector('.aegis-demo').scrollIntoView({block:'center'})"); pg.wait_for_timeout(800)
    print(pg.evaluate("""(()=>{const e=document.elementFromPoint(960,540); const chain=[]; let n=e; for(let i=0;i<6&&n;i++){chain.push(n.tagName+'.'+(n.className&&n.className.baseVal===undefined?n.className:'')+(n.getAttribute&&n.getAttribute('data-frame-id')?'[frame]':'')); n=n.parentElement}; return chain.join(' < ')})()"""))
    print("scroll container:", pg.evaluate("[document.scrollingElement.scrollTop, document.body.scrollHeight, window.innerHeight]"))
    b.close()
