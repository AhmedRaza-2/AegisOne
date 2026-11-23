"""
AegisOne — demo data for a demo or video environment (NEVER for a customer's real server).

Fills one organisation with 30 days of realistic activity so every dashboard has something to show: departments,
staff, devices, browsing scans, warnings and blocks, sign-in forms stopped on flagged pages, suspicious e-mails,
incidents (some resolved) and a finished phishing exercise.

Honesty rules this script keeps:
  * every verdict comes from the REAL models on this server (each demo URL / message is scored once by the URL and
    text models; nothing is hard-coded as "phishing");
  * every row it creates is marked (ids start with "demo-", people use the @demo.aegisone.local domain), and
    --remove deletes exactly those rows and nothing else.

Run inside the backend container:
    docker exec -it aegisone-backend python -m api.tools.seed_demo --org <ORG_ID> [--days 30] [--people 24]
    docker exec -it aegisone-backend python -m api.tools.seed_demo --org <ORG_ID> --existing   # use the real people already in the org
    docker exec -it aegisone-backend python -m api.tools.seed_demo --org <ORG_ID> --remove
"""
import argparse
import asyncio
import random
import secrets
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlparse

DEMO_DOMAIN = "demo.aegisone.local"
DEPARTMENTS = ["Finance", "Human Resources", "Sales", "IT", "Operations"]
FIRST = ["Ayesha", "Bilal", "Sana", "Usman", "Hira", "Fahad", "Maryam", "Ali", "Zainab", "Hamza", "Noor", "Omar", "Iqra",
         "Saad", "Fatima", "Ahmed", "Mahnoor", "Hassan", "Rabia", "Danish", "Amna", "Kashif", "Sadia", "Talha", "Mehwish"]
LAST = ["Khan", "Malik", "Ahmed", "Raza", "Qureshi", "Siddiqui", "Butt", "Chaudhry", "Sheikh", "Javed", "Iqbal", "Hussain"]

# Ordinary work browsing (deep links of real popular services)
NORMAL_URLS = [
    "https://mail.google.com/mail/u/0/#inbox", "https://docs.google.com/spreadsheets/d/1AbC/edit", "https://drive.google.com/drive/my-drive",
    "https://outlook.office.com/mail/inbox", "https://teams.microsoft.com/v2/", "https://www.linkedin.com/feed/",
    "https://github.com/pulls", "https://stackoverflow.com/questions/tagged/python", "https://www.dawn.com/news/business",
    "https://www.daraz.pk/smartphones/", "https://www.hbl.com/personal", "https://www.meezanbank.com/consumer-banking/",
    "https://www.youtube.com/results?search_query=excel+pivot", "https://en.wikipedia.org/wiki/Phishing", "https://www.fbr.gov.pk/",
    "https://www.nadra.gov.pk/", "https://zoom.us/j/9876543210", "https://slack.com/intl/en-gb/", "https://www.canva.com/design/",
    "https://www.amazon.com/gp/your-account/order-history", "https://www.bbc.com/news/technology", "https://chat.openai.com/",
    "https://www.atlassian.com/software/jira", "https://trello.com/b/AbC123/marketing", "https://www.olx.com.pk/cars_c84",
]
# Phishing-style links (the same shapes as real feeds; scored by the model, not assumed)
RISKY_URLS = [
    "http://secure-update-billing.xyz/wp/includes/auth.php", "https://paypa1-account-verify.top/login",
    "https://microsoft365-verify.signin-portal.click/owa/", "http://hbl-account-unlock.online/verify.php",
    "https://jazzcash-reward.site/claim?ref=88231", "https://login-office365.secure-docs.cfd/onedrive/",
    "http://meezan-bank-ebanking.support/login.html", "https://dhl-parcel-redelivery.info/track?id=PK44821",
    "https://easypaisa-bonus.live/apply", "https://wellsfargo-secure.account-review.top/signin",
    "https://appleid.apple.com.verify-session.icu/", "https://docs-sharepoint-invoice.web.app/view.html",
]
MESSAGES = [
    ("URGENT: Your HBL account is blocked. Verify your PIN at http://hbl-verify.top or it will be closed today.", "Account block"),
    ("Your parcel is held at customs. Pay Rs 350 fee here: https://dhl-parcel-redelivery.info/track?id=PK44821", "Fake delivery"),
    ("Hi, are you at your desk? I need you to buy 5 Google Play gift cards for a client. Keep it confidential. - CEO", "CEO fraud"),
    ("Team lunch moved to 1:30pm in the 3rd floor meeting room.", None),
    ("Your Daraz order #44821 has been dispatched and will arrive on Thursday.", None),
    ("Mubarak ho! Jeeto Pakistan mein aap ka 1 lakh ka inam nikla hai. PIN is number par bhejein: 03001234567", "Prize scam"),
]


def _score_urls(urls):
    from api.services import model_orchestrator as mo
    out = {}
    for u in urls:
        r = mo._predict_url_sync(u)
        out[u] = float(r.get("phishing_probability") or 0.0)
    return out


def _score_messages(msgs):
    from api.services import model_orchestrator as mo
    return {t: float(mo._predict_text_sync(t).get("phishing_probability") or 0.0) for t, _ in msgs}


async def seed(org: str, days: int, people: int, rng: random.Random, existing: bool = False):
    from sqlalchemy.future import select
    from api.database.db import async_session
    from api.database.models import (CredentialEvent, Department, Device, EmailSecurityEvent, Incident, Organization,
                                     SecurityEvent, SimulationCampaign, SimulationTarget, User, WebsiteScan)
    from api.auth.password import hash_password
    from api.services import model_orchestrator as mo

    print("loading the models (the demo verdicts come from them) ...", flush=True)
    mo.load_all_models()
    url_scores = await asyncio.to_thread(_score_urls, NORMAL_URLS + RISKY_URLS)
    msg_scores = await asyncio.to_thread(_score_messages, MESSAGES)
    print("scored:", {urlparse(u).hostname: round(p, 2) for u, p in url_scores.items() if u in RISKY_URLS})

    async with async_session() as db:
        if not (await db.execute(select(Organization).where(Organization.id == org))).scalar_one_or_none():
            raise SystemExit(f"Organisation {org!r} does not exist on this server.")
        deps = {}
        for name in ([] if existing else DEPARTMENTS):
            d = (await db.execute(select(Department).where(Department.organization_id == org, Department.name == name))).scalar_one_or_none()
            if not d:
                d = Department(organization_id=org, name=name, code=f"demo-{name[:3].upper()}")
                db.add(d)
                await db.flush()
            deps[name] = d
        staff = []
        pw = hash_password(secrets.token_urlsafe(24))      # demo people cannot sign in
        if existing:
            # attach the activity to the people who are already in this organisation (everyone except the admin)
            staff = list((await db.execute(select(User).where(User.organization_id == org, User.role != "admin", User.is_active == True,  # noqa: E712
                                                              ~User.email.like(f"%@{DEMO_DOMAIN}")))).scalars())
            if not staff:
                raise SystemExit("No existing employees or managers in this organisation.")
            print(f"using the {len(staff)} existing people:", ", ".join(u.email for u in staff), flush=True)
            for u in staff:
                db.add(Device(device_id=f"demo-dev-{u.id}", organization_id=org, user_id=u.id, browser="Chrome",
                              browser_version="131", os=rng.choice(["Windows 11", "Windows 10", "macOS 15"]), extension_version="2.4.0",
                              status="active", last_seen=datetime.utcnow()))
        for i in range(0 if existing else people):
            first, last = FIRST[i % len(FIRST)], rng.choice(LAST)
            dep = DEPARTMENTS[i % len(DEPARTMENTS)]
            email = f"{first.lower()}.{last.lower()}{i}@{DEMO_DOMAIN}"
            u = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if not u:
                u = User(organization_id=org, email=email, password_hash=pw, full_name=f"{first} {last}",
                         role="manager" if i < len(DEPARTMENTS) else "employee", department_id=deps[dep].id, department=dep,
                         account_status="approved", is_active=True)
                db.add(u)
                await db.flush()
            staff.append(u)
            db.add(Device(device_id=f"demo-dev-{u.id}", organization_id=org, user_id=u.id, browser="Chrome",
                          browser_version="131", os=rng.choice(["Windows 11", "Windows 10", "macOS 15"]), extension_version="2.4.0",
                          status="active", last_seen=datetime.utcnow()))
        await db.flush()

        now = datetime.utcnow()
        n_scan = n_block = n_warn = 0
        risky_seen = []
        for day in range(days, -1, -1):
            for u in staff:
                for _ in range(rng.randint(12, 45)):
                    t = now - timedelta(days=day, hours=rng.randint(0, 9), minutes=rng.randint(0, 59))
                    risky = rng.random() < 0.012
                    url = rng.choice(RISKY_URLS if risky else NORMAL_URLS)
                    p = url_scores[url]
                    decision = "block" if p >= 0.60 else "warn" if p >= 0.35 else "allow"
                    sid = f"demo-{uuid.uuid4().hex[:16]}"
                    db.add(WebsiteScan(scan_id=sid, organization_id=org, department_id=str(u.department_id), user_id=u.id,
                                       device_id=f"demo-dev-{u.id}", url=url, domain=urlparse(url).hostname, scan_type="navigation",
                                       risk_score=int(round(p * 100)), confidence=round(max(p, 1 - p), 3),
                                       threat_type="phishing" if decision != "allow" else None,
                                       verdict="danger" if decision == "block" else "warning" if decision == "warn" else "safe",
                                       decision=decision, created_at=t))
                    n_scan += 1
                    if decision != "allow":
                        n_block += decision == "block"
                        n_warn += decision == "warn"
                        risky_seen.append((u, url, p, t, sid))
                        db.add(SecurityEvent(event_id=f"demo-ev-{uuid.uuid4().hex[:12]}", organization_id=org, user_id=str(u.id),
                                             device_id=f"demo-dev-{u.id}", website_scan_id=sid,
                                             event_type="PHISHING_BLOCKED" if decision == "block" else "PHISHING_WARNING",
                                             severity="high" if decision == "block" else "medium", module="url_model",
                                             decision=decision, risk_score=int(round(p * 100)), url=url, domain=urlparse(url).hostname,
                                             threat_type="phishing", details='{"demo": true}', timestamp=t))
                        if rng.random() < 0.35:
                            db.add(CredentialEvent(credential_event_id=f"demo-cred-{uuid.uuid4().hex[:12]}", organization_id=org,
                                                   user_id=str(u.id), website_scan_id=sid, domain=urlparse(url).hostname,
                                                   form_action=url, credential_type="password", blocked=decision == "block",
                                                   user_action="blocked" if decision == "block" else "warned", created_at=t))
                if rng.random() < 0.5:
                    text, _ = rng.choice(MESSAGES)
                    p = msg_scores[text]
                    db.add(EmailSecurityEvent(scan_id=f"demo-mail-{uuid.uuid4().hex[:12]}", user_id=u.id, organization_id=org,
                                              department_id=u.department_id,
                                              scanned_at=now - timedelta(days=day, hours=rng.randint(0, 9)), risk_score=int(round(p * 100)),
                                              verdict="phishing" if p >= 0.51 else "safe", decision="warn" if p >= 0.51 else "allow",
                                              severity="high" if p >= 0.76 else "medium" if p >= 0.51 else "low",
                                              threat_type="phishing" if p >= 0.51 else None, model_version="m1",
                                              subject_preview=text[:60], sender_preview="demo sender"))
        # incidents from a sample of the blocks/warnings (the newest still open)
        risky_seen.sort(key=lambda r: r[3])
        for k, (u, url, p, t, sid) in enumerate(risky_seen[:: max(1, len(risky_seen) // 14)]):
            resolved = t < now - timedelta(days=3)
            db.add(Incident(incident_id=f"demo-INC-{uuid.uuid4().hex[:6].upper()}", scan_id=None, reported_by_id=u.id,
                            severity="high" if p >= 0.6 else "medium", status="resolved" if resolved else "open",
                            notes=f"Reported from the browser: {urlparse(url).hostname}", created_at=t + timedelta(minutes=5),
                            resolved_at=t + timedelta(hours=rng.randint(1, 20)) if resolved else None,
                            organization_id=org, report_type="phishing_report", predicted_class="phishing",
                            risk_score=int(round(p * 100)), evidence={"url": url, "demo": True}))
        # a finished phishing exercise
        cid = f"demo-SIM-{uuid.uuid4().hex[:6].upper()}"
        db.add(SimulationCampaign(campaign_id=cid, organization_id=org, name="Password-expiry exercise (demo)",
                                  template_key="it_password_expiry", audience={"type": "all"}, status="closed",
                                  created_by="demo-seed", launched_at=now - timedelta(days=12), closed_at=now - timedelta(days=5)))
        for u in staff:
            clicked = rng.random() < 0.21
            reported = (not clicked) and rng.random() < 0.45
            db.add(SimulationTarget(campaign_id=cid, organization_id=org, user_id=u.id, token=f"demo{secrets.token_urlsafe(18)}",
                                    sent_at=now - timedelta(days=12), clicked_at=now - timedelta(days=11) if clicked else None,
                                    click_count=1 if clicked else 0, reported_at=now - timedelta(days=11) if reported else None))
        await db.commit()
    print(f"demo data: {people} people, {n_scan} scans ({n_block} blocked, {n_warn} warned), incidents and one exercise -> org {org}")


async def remove(org: str):
    from sqlalchemy import delete
    from sqlalchemy.future import select
    from api.database.db import async_session
    from api.database.models import (CredentialEvent, Department, Device, EmailSecurityEvent, Incident, SecurityEvent,
                                     SimulationCampaign, SimulationTarget, User, WebsiteScan)
    async with async_session() as db:
        ids = [u for u in (await db.execute(select(User.id).where(User.organization_id == org, User.email.like(f"%@{DEMO_DOMAIN}")))).scalars()]
        for model, col in ((WebsiteScan, WebsiteScan.scan_id), (SecurityEvent, SecurityEvent.event_id), (CredentialEvent, CredentialEvent.credential_event_id),
                           (EmailSecurityEvent, EmailSecurityEvent.scan_id), (Incident, Incident.incident_id), (Device, Device.device_id),
                           (SimulationTarget, SimulationTarget.campaign_id), (SimulationCampaign, SimulationCampaign.campaign_id)):
            await db.execute(delete(model).where(model.organization_id == org, col.like("demo-%")))
        if ids:
            await db.execute(delete(User).where(User.id.in_(ids)))
        await db.execute(delete(Department).where(Department.organization_id == org, Department.code.like("demo-%")))
        await db.commit()
    print(f"removed the demo data from org {org} ({len(ids)} demo people)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--people", type=int, default=24)
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--existing", action="store_true", help="put the activity on the organisation's existing employees instead of creating demo people")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    async def run():
        from api.database.db import engine
        try:
            await (remove(a.org) if a.remove else seed(a.org, a.days, a.people, random.Random(a.seed), a.existing))
        finally:
            await engine.dispose()      # otherwise the driver's thread keeps the process alive
    asyncio.run(run())


if __name__ == "__main__":
    main()
