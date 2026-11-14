"""
AegisOne — adaptive awareness scheduling (scope 8.13 "Adaptive Security Awareness & Simulation").

  * Scheduled exercises: a campaign created with scheduled_at in the future waits as "scheduled" and is launched by the
    loop below when its time comes (by e-mail through the organisation's SMTP when chosen, otherwise links are ready
    for the mail-merge export and the admins are notified).
  * Recurring programmes (monthly / quarterly): when a recurring exercise has run for its period, it is closed and the
    next one is created for the CURRENT audience. Adaptive difficulty: if 10% or fewer clicked last time the next
    template is harder, if 30% or more clicked it is easier, otherwise the same level - and templates used in the last
    three rounds are avoided, so people cannot learn one message by heart.
  * Repeat clickers (handled where the click is recorded, api/routers/awareness.py): clicking in two or more exercises
    within 180 days assigns the reporting module as well and tells the admins, so coaching goes where it is needed.
"""
import asyncio
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from typing import List, Optional

from api.services import awareness_content as content

logger = logging.getLogger("aegisone.awareness")

PERIOD = {"monthly": timedelta(days=30), "quarterly": timedelta(days=91)}
LOOP_SECONDS = 300


def next_difficulty(last_difficulty: int, last_click_rate: Optional[float]) -> int:
    if last_click_rate is None:
        return last_difficulty
    if last_click_rate <= 0.10:
        return min(3, last_difficulty + 1)
    if last_click_rate >= 0.30:
        return max(1, last_difficulty - 1)
    return last_difficulty


def pick_next_template(history: List[str], last_difficulty: int, last_click_rate: Optional[float]) -> dict:
    """history: template keys of this programme, oldest first."""
    target = next_difficulty(last_difficulty, last_click_rate)
    recent = set(history[-3:])
    used = {k: history.count(k) for k in history}
    for pool in ([t for t in content.TEMPLATES if t["difficulty"] == target and t["key"] not in recent],
                 [t for t in content.TEMPLATES if t["key"] not in recent],
                 list(content.TEMPLATES)):
        if pool:
            return min(pool, key=lambda t: (used.get(t["key"], 0), abs(t["difficulty"] - target), t["key"]))
    raise RuntimeError("no awareness templates")


async def _audience(db, org: str, department_id, exclude_user_id=None):
    from sqlalchemy.future import select
    from api.database.models import User
    q = select(User).where(User.organization_id == org, User.is_active == True,  # noqa: E712
                           User.account_status.in_(["approved", "active"]),
                           User.role.in_(["employee", "manager", "office_admin", "department_admin"]))
    if exclude_user_id is not None:
        q = q.where(User.id != exclude_user_id)
    if department_id is not None:
        q = q.where(User.department_id == department_id)
    return (await db.execute(q)).scalars().all()


async def _notify_admins(db, org: str, title: str, body: str):
    from sqlalchemy.future import select
    from api.database.models import Notification, User
    admins = (await db.execute(select(User).where(User.organization_id == org, User.role.in_(["admin", "super_admin"]),
                                                  User.is_active == True))).scalars().all()  # noqa: E712
    for a in admins:
        db.add(Notification(organization_id=org, user_id=a.id, kind="awareness", severity="low", title=title, body=body,
                            link="/dashboard/admin/awareness"))


async def run_due(db, now: Optional[datetime] = None) -> dict:
    """Launch due scheduled exercises and roll recurring programmes over. Returns what it did (for tests and logs)."""
    from sqlalchemy.future import select
    from api.database.models import AuditLog, Organization, SimulationCampaign, SimulationTarget
    now = now or datetime.utcnow()
    done = {"launched": [], "rolled_over": []}

    due = (await db.execute(select(SimulationCampaign).where(SimulationCampaign.status == "scheduled",
                                                             SimulationCampaign.scheduled_at <= now))).scalars().all()
    to_email = []
    for c in due:
        c.status, c.launched_at = "active", now
        org = (await db.execute(select(Organization).where(Organization.id == c.organization_id))).scalar_one_or_none()
        can_email = bool(c.send_email and org and org.smtp_user and org.smtp_pass)
        db.add(AuditLog(organization_id=c.organization_id, actor_email="scheduler", action="SIMULATION_LAUNCHED", module="awareness",
                        target=f"{c.campaign_id} '{c.name}' scheduled send_email={can_email}", result="success", ip_address="127.0.0.1"))
        if can_email:
            to_email.append((c.campaign_id, c.organization_id, c.link_base or ""))
        else:
            await _notify_admins(db, c.organization_id, "Scheduled phishing exercise started",
                                 f"'{c.name}' is active. Export its links from Awareness to send them"
                                 + (" (no SMTP account is set up)." if c.send_email else "."))
        done["launched"].append(c.campaign_id)

    recurring = (await db.execute(select(SimulationCampaign).where(SimulationCampaign.status == "active",
                                                                   SimulationCampaign.recurrence.in_(list(PERIOD))))).scalars().all()
    for c in recurring:
        if not c.launched_at or c.launched_at + PERIOD[c.recurrence] > now:
            continue
        child = (await db.execute(select(SimulationCampaign).where(SimulationCampaign.parent_campaign_id == c.campaign_id))).scalars().first()
        if child:
            continue
        # programme history (this campaign and its ancestors), oldest first
        chain, cur = [c], c
        while cur.parent_campaign_id and len(chain) < 24:
            cur = (await db.execute(select(SimulationCampaign).where(SimulationCampaign.campaign_id == cur.parent_campaign_id))).scalar_one_or_none()
            if not cur:
                break
            chain.append(cur)
        history = [x.template_key for x in reversed(chain)]
        targets = (await db.execute(select(SimulationTarget).where(SimulationTarget.campaign_id == c.campaign_id))).scalars().all()
        rate = (sum(1 for t in targets if t.clicked_at) / len(targets)) if targets else None
        last_tpl = content.get_template(c.template_key) or {"difficulty": 1}
        tpl = pick_next_template(history, last_tpl["difficulty"], rate)
        audience = c.audience or {}
        people = await _audience(db, c.organization_id, audience.get("department_id"))
        c.status, c.closed_at = "closed", now
        if not people:
            continue
        cid = f"SIM-{uuid.uuid4().hex[:8].upper()}"
        base_name = c.name.split(" · round ")[0]
        db.add(SimulationCampaign(campaign_id=cid, organization_id=c.organization_id, name=f"{base_name} · round {len(chain) + 1}",
                                  template_key=tpl["key"], audience=audience, status="scheduled", created_by="scheduler",
                                  scheduled_at=now, recurrence=c.recurrence, send_email=c.send_email, parent_campaign_id=c.campaign_id,
                                  link_base=c.link_base))
        for u in people:
            db.add(SimulationTarget(campaign_id=cid, organization_id=c.organization_id, user_id=u.id, token=secrets.token_urlsafe(24)))
        db.add(AuditLog(organization_id=c.organization_id, actor_email="scheduler", action="SIMULATION_CREATED", module="awareness",
                        target=f"{cid} next round of {c.campaign_id}: {tpl['key']} (difficulty {tpl['difficulty']}, last click rate "
                               f"{'n/a' if rate is None else f'{rate:.0%}'})", result="success", ip_address="127.0.0.1"))
        done["rolled_over"].append({"from": c.campaign_id, "to": cid, "template": tpl["key"], "difficulty": tpl["difficulty"],
                                    "last_click_rate": rate})
    await db.commit()

    if to_email:
        from api.routers.awareness import _send_campaign_emails
        for cid, org_id, base in to_email:
            asyncio.create_task(_send_campaign_emails(cid, org_id, base))
    return done


async def awareness_loop():
    from api.database.db import get_background_db
    await asyncio.sleep(30)
    while True:
        db = None
        try:
            db = await get_background_db()
            res = await run_due(db)
            if res["launched"] or res["rolled_over"]:
                logger.info("awareness scheduler: %s", res)
        except Exception:
            logger.exception("awareness scheduler run failed")
        finally:
            if db is not None:
                await db.close()
        await asyncio.sleep(LOOP_SECONDS)
