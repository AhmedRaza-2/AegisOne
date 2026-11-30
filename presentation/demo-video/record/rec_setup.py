"""Scene 4 - the first administrator sets up the whole company in the real setup wizard.

Needs a fresh instance (env/reset_demo.py). Stops recording as soon as provisioning starts;
the red 'delivery failed' list that follows is only because this demo server has no mail relay.
"""
import urllib.parse as u
from pathlib import Path

from playwright.sync_api import sync_playwright

from rec import CURSOR_JS, Hand, Recorder

HERE = Path(__file__).parent
CSV = str(HERE / "Nova_Logistics_Employees.csv")
PW = "AegisDemo#2026"
NEXT = "/dashboard/admin/setup?" + u.urlencode(
    {"fromLanding": "true", "adminEmail": "sana.malik@novalogistics.pk", "adminName": "Sana Malik", "orgName": "Nova Logistics"})
URL = "http://localhost:3002/login?next=" + u.quote(NEXT, safe="")

with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium", args=["--force-device-scale-factor=2", "--window-size=1456,905"])
    ctx = b.new_context(no_viewport=True)
    ctx.add_init_script(CURSOR_JS)
    pg = ctx.new_page()
    h = Hand(pg)
    pg.goto(URL, wait_until="domcontentloaded")
    pg.get_by_text("Create first administrator").wait_for()
    pg.wait_for_timeout(1800)

    rec = Recorder(ctx, pg, "setup", "clips").start()
    h.wait(0.8)
    rec.mark("start")
    pws = pg.locator("input[type=password]")
    h.type(pws.nth(0), PW, delay=26)
    h.type(pws.nth(1), PW, delay=26)
    rec.mark("create_admin")
    h.click(pg.get_by_role("button", name="Create Administrator & Continue"), pause=0.1)
    pg.get_by_text("Start Setup Engine Now").wait_for(timeout=40000)
    h.wait(1.2)
    rec.mark("welcome")
    h.click(pg.get_by_text("Start Setup Engine Now"), pause=0.2)
    pg.get_by_text("Already Installed").wait_for()
    h.wait(0.5)
    h.click(pg.get_by_text("Already Installed / Don't Show Again"), pause=0.5)
    rec.mark("step1")
    h.type(pg.locator("input[placeholder^='e.g. Technology']"), "Logistics & Supply Chain", delay=22)
    h.click(pg.get_by_role("button", name="Verify & Continue"), pause=0.4)
    pg.locator("#setup-csv-import").wait_for()
    h.wait(0.6)
    rec.mark("step2")
    with pg.expect_file_chooser() as fc:
        h.click(pg.locator("#setup-csv-import"), dur=0.8, pause=0.1)
    fc.value.set_files(CSV)
    pg.get_by_text("Uploaded CSV").wait_for(timeout=10000)
    rec.mark("csv_loaded")
    h.wait(1.8)
    for _ in range(4):  # glide down the staff table
        pg.mouse.wheel(0, 90)
        h.wait(0.25)
    h.wait(0.8)
    h.click(pg.get_by_role("button", name="Verify & Continue"), pause=0.3)
    pg.get_by_text("Preview Import").wait_for()
    h.wait(2.4)
    rec.mark("step3")
    h.click(pg.get_by_text("Import 10 Valid Employees"), pause=0.3)
    pg.get_by_role("heading", name="Security & SMTP Credentials").wait_for()
    h.wait(0.5)
    rec.mark("step4")
    host = pg.query_selector("input[value='smtp.gmail.com']")
    host.fill("mail.novalogistics.local")  # never a real mail server
    h.type(pg.locator("input[placeholder='e.g. admin@company.com']"), "it@novalogistics.pk", delay=22)
    h.type(pg.locator("input[placeholder^='Enter 16']"), "demo-placeholder-0000", delay=18)
    h.click(pg.get_by_text("Continue to Rollout"), pause=0.3)
    pg.get_by_role("heading", name="Send Credentials to All Employees").wait_for()
    h.wait(1.2)
    rec.mark("step5")
    h.click(pg.get_by_text("Start Dispatch & Provision Accounts"), pause=0.2)
    rec.mark("dispatch")
    h.wait(2.2)
    rec.stop(trim_start=0.3)

    # let provisioning finish off-camera so the accounts exist for the next scenes
    pg.get_by_text("Go to Admin Dashboard").wait_for(timeout=60000)
    b.close()
