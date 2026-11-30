"""Scenes 6 - an employee logs in, signs the extension in, and browses.

Three clips, all real: the dashboard login, the extension popup sign-in, and the extension
protecting a browsing session (a normal page, then a fake bank page).
Needs the 9 demo accounts (setup wizard) with known passwords (env/set_demo_passwords.py).
"""
import tempfile

from playwright.sync_api import sync_playwright

from rec import CURSOR_JS, Hand, Recorder

EXT = r"D:\Coding Projects\AegisOne\Extension"
EMAIL, PW = "hina.raza@novalogistics.pk", "Welcome#2026"
SAFE = "http://portal.novalogistics.pk/docs.html"
PHISH = "http://hbl-corp-verify.info/login.html"

ud = tempfile.mkdtemp(prefix="aegis_demo_profile_")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        ud, channel="chromium", headless=True,
        no_viewport=True,
        args=["--force-device-scale-factor=2", "--window-size=1456,905", f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--host-resolver-rules=MAP hbl-corp-verify.info 127.0.0.1, MAP portal.novalogistics.pk 127.0.0.1"])
    ctx.add_init_script(CURSOR_JS)
    sw = ctx.service_workers or [ctx.wait_for_event("serviceworker", timeout=20000)]
    ext_id = sw[0].url.split("/")[2]

    # ---- clip 1: employee logs in to the company dashboard (plain browser: the extension is not
    # installed yet at this point of the story, and it must not be loaded here)
    plain = p.chromium.launch(channel="chromium", args=["--force-device-scale-factor=2", "--window-size=1456,905"])
    pctx = plain.new_context(no_viewport=True)
    pctx.add_init_script(CURSOR_JS)
    pg = pctx.new_page()
    h = Hand(pg)
    pg.goto("http://localhost:3002/login", wait_until="domcontentloaded")
    pg.locator("input[type=email]").wait_for()
    pg.wait_for_timeout(1500)
    rec = Recorder(pctx, pg, "emp_login", "clips").start()
    h.wait(0.5)
    h.type(pg.locator("input[type=email]"), EMAIL, delay=38)
    h.type(pg.locator("input[type=password]"), PW, delay=40)
    rec.mark("submit")
    h.click(pg.locator("button[type=submit]"), pause=0.1)
    pg.get_by_text("Install Extension Now").wait_for(timeout=30000)
    h.wait(2.4)
    rec.mark("modal")
    rec.stop(trim_start=0.2)
    pctx.close()
    plain.close()

    # ---- clip 2: the extension popup, signing in --------------------------------------------
    pop = ctx.new_page()
    ph = Hand(pop)
    pop.goto(f"chrome-extension://{ext_id}/popup/popup.html")
    pop.locator("#authEmail").wait_for()
    pop.wait_for_timeout(1200)
    rec = Recorder(ctx, pop, "emp_popup", "clips").start()
    ph.wait(0.5)
    ph.type(pop.locator("#authEmail"), EMAIL, delay=36)
    ph.type(pop.locator("#authPassword"), PW, delay=40)
    rec.mark("submit")
    ph.click(pop.locator("#authSubmit"), pause=0.1)
    pop.get_by_text("Signed in as").wait_for(timeout=20000)
    ph.wait(1.6)
    rec.mark("linked")
    rec.stop(trim_start=0.2)
    pop.close()

    # ---- clip 3: browsing, protected by the extension -------------------------------------
    pg = ctx.new_page()
    h = Hand(pg)
    pg.goto(SAFE, wait_until="domcontentloaded")
    pg.locator("#aegis-widget-v2").wait_for(timeout=20000)
    pg.wait_for_timeout(3500)
    rec = Recorder(ctx, pg, "emp_browse", "clips").start()
    h.wait(1.8)
    rec.mark("safe")
    h.move(700, 380, 0.8)
    pg.goto(PHISH, wait_until="domcontentloaded")
    rec.mark("nav_phish")
    pg.locator("#aegis-s-title", has_text="Phishing").wait_for(timeout=30000)
    h.wait(1.6)
    rec.mark("detected")
    h.click(pg.locator("#aegis-action-xai"), dur=0.9, pause=0.2)
    pg.locator("#aegis-xai-report").wait_for(timeout=30000)
    h.wait(1.0)
    rec.mark("explain")
    box = pg.locator("#aegis-xai-report").bounding_box()
    h.move(box["x"] + 80, box["y"] - 200, 0.5)
    for _ in range(5):  # read down the reasons
        pg.mouse.wheel(0, 90)
        h.wait(0.35)
    h.wait(1.0)
    h.click(pg.locator("#aegis-xai-report"), dur=0.7, pause=0.1)
    pg.get_by_text("Reported!").wait_for(timeout=15000)
    h.wait(1.4)
    rec.mark("reported")
    h.click(pg.locator("#aegis-xai-close"), dur=0.6, pause=0.4)
    h.type(pg.locator("input[name=user]"), EMAIL, delay=35)
    h.type(pg.locator("input[name=pass]"), "Hina#Bank2026", delay=45)
    rec.mark("typed_creds")
    pg.get_by_text("Unsafe Login Form Detected").wait_for(timeout=15000)
    h.wait(2.4)
    rec.mark("alert")
    rec.stop(trim_start=0.3)
    ctx.close()
