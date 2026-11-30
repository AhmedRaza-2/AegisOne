"""Scene 7/8 - the administrator tour: live stats, a real-time attack, incidents, chat, AI learning,
awareness drills, audit trail, manual scan, and finally adding/disabling a person.

Needs the seeded instance (env/bootstrap_api.py or the full pipeline). Sign-in and the one-off
extension prompt happen off camera. Add User goes LAST: in this build it also resets the
organization's departments (a product bug found while recording).
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent.parent / "env"))
import livelib  # noqa: E402

from rec import CURSOR_JS, Hand, Recorder  # noqa: E402

SCAN_TEXT = "URGENT: Your Meezan Bank account is suspended. Verify your PIN at http://meezan-verify-secure.top/login within 1 hour or lose access."

with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium", args=["--force-device-scale-factor=2", "--window-size=1456,905"])
    ctx = b.new_context(no_viewport=True)
    ctx.add_init_script(CURSOR_JS)
    pg = ctx.new_page()
    pg.on("dialog", lambda d: d.accept())  # native 'are you sure?' confirms
    h = Hand(pg)

    def nav(name, expect):
        """Click a sidebar link; if an overlay swallowed the click, click once more."""
        h.click(pg.get_by_role("link", name=name, exact=True), dur=0.7, pause=0.15)
        try:
            pg.get_by_text(expect).first.wait_for(timeout=4000)
        except Exception:
            h.click(pg.get_by_role("link", name=name, exact=True), dur=0.4, pause=0.15)
            try:
                pg.get_by_text(expect).first.wait_for(timeout=15000)
            except Exception:
                pg.screenshot(path="shots/admin_nav_fail.png")
                print("NAV FAIL", name, pg.url, " | ".join(pg.inner_text("body")[:200].splitlines()))
                raise

    # --- off camera: sign in, dismiss the first-visit extension prompt, let data load
    pg.goto("http://localhost:3002/login", wait_until="domcontentloaded")
    pg.locator("input[type=email]").wait_for()
    pg.fill("input[type=email]", "sana.malik@novalogistics.pk")
    pg.fill("input[type=password]", "AegisDemo#2026")
    pg.click("button[type=submit]")
    pg.get_by_text("Already Installed").wait_for(timeout=30000)
    pg.get_by_text("Already Installed / Don't Show Again").click()
    pg.get_by_text("Organization Admin Center").wait_for()
    pg.wait_for_timeout(4500)

    rec = Recorder(ctx, pg, "admin", "clips").start()
    h.move(960, 250, 0.01)
    h.wait(1.6)
    rec.mark("home")
    for x in (300, 560, 820, 1080, 1330):          # sweep the five stat cards
        h.move(x, 250, 0.45)
        h.wait(0.12)
    rec.mark("stats_swept")
    h.wait(0.3)
    # ---- real time: two employees get hit while the admin is looking
    rec.mark("inject")
    livelib.inject()
    h.click(pg.get_by_role("button", name="Refresh"), dur=0.6, pause=0.2)
    h.wait(1.8)
    rec.mark("live")
    h.scroll_to(560, 1.1)
    h.wait(0.9)
    rec.mark("depts")
    h.wait(1.2)
    h.scroll_to(0, 0.9)

    nav("Incidents", "Incidents Queue")
    pg.locator("text=INC-").first.wait_for(timeout=20000)
    h.wait(1.0)
    rec.mark("incidents")
    h.click(pg.locator("text=INC-").first, dur=0.8, pause=0.2)
    pg.get_by_text("Detection reference", exact=False).first.wait_for(timeout=15000)
    h.wait(1.8)
    rec.mark("detail")
    rb = pg.get_by_role("button", name="Report", exact=True).bounding_box()   # the popup's close "x" sits right of it
    h.move(rb["x"] + rb["width"] + 36, rb["y"] + rb["height"] / 2, 0.6)
    h.press()
    h.wait(0.6)

    nav("Communication", "Admin Communication")
    h.wait(0.7)
    rec.mark("comm")
    h.click(pg.get_by_text("Ayesha Khan").first, dur=0.7, pause=0.3)
    h.type(pg.locator("input[placeholder^='Message'], textarea[placeholder^='Message']").first, "Heads up: 'account suspended' bank emails are fake. Do not click.", delay=26)
    pg.keyboard.press("Enter")
    h.wait(1.5)
    rec.mark("chat_sent")

    nav("AI Models", "AI Models & Learning")
    h.wait(1.4)
    rec.mark("models")
    h.scroll_to(430, 1.0)
    h.wait(1.6)
    rec.mark("models2")
    h.scroll_to(0, 0.7)

    nav("Awareness", "Security awareness")
    h.wait(1.0)
    rec.mark("awareness")
    h.click(pg.get_by_role("button", name="New exercise"), dur=0.7, pause=0.3)
    h.wait(1.7)
    rec.mark("exercise")
    pg.keyboard.press("Escape")
    h.wait(0.4)

    nav("Audit Logs", "System Audit Trail")
    h.wait(1.8)
    rec.mark("audit")

    nav("Manual Scan", "Manual Scan Center")
    h.wait(0.6)
    rec.mark("scan")
    h.type(pg.locator("textarea").first, SCAN_TEXT, delay=14)
    h.click(pg.get_by_role("button", name="Run Intelligent Scan"), dur=0.7, pause=0.2)
    h.wait(5.5)
    rec.mark("scan_done")

    # ---- last: add a person, then disable them
    pg.goto("http://localhost:3002/dashboard/admin/users", wait_until="domcontentloaded")
    pg.get_by_role("button", name="Add User").wait_for(timeout=20000)
    h.wait(0.9)
    rec.mark("users")
    h.click(pg.get_by_role("button", name="Add User"), dur=0.8, pause=0.3)
    h.type(pg.locator("input[placeholder='e.g. Asma Jamil']"), "Imran Qadir", delay=34)
    h.type(pg.locator("input[placeholder='e.g. supervisor@company.com']"), "imran.qadir@novalogistics.pk", delay=22)
    sel = pg.locator("select").nth(1)
    h.click(sel, dur=0.4, pause=0.1)
    sel.select_option(index=1)
    h.wait(0.4)
    rec.mark("add_filled")
    h.click(pg.get_by_role("button", name="Create User"), dur=0.6, pause=0.5)
    h.wait(1.0)
    rec.mark("user_created")
    h.type(pg.locator("input[placeholder='Search users...']"), "Imran", delay=55)
    pg.get_by_text("Imran Qadir").first.wait_for(timeout=10000)
    h.wait(0.9)
    h.click(pg.get_by_title("Disable User").first, dur=0.7, pause=0.4)
    h.wait(1.6)
    rec.mark("user_disabled")
    rec.stop(trim_start=0.2)
    b.close()
