"""
AegisOne API — executive summary (admin home): the week in plain numbers, compared with the week before.

  GET /admin/executive-summary?days=7

Everything is counted from what the protection recorded for THIS organisation; nothing is estimated or invented.
"""
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from api.auth.roles import Role, require_role
from api.database.db import get_db
from api.database.models import (CredentialEvent, Department, EmailSecurityEvent, Incident, SimulationTarget, User,
                                 WebsiteScan)

router = APIRouter(prefix="/admin", tags=["Executive summary"])


async def _period(db: AsyncSession, org: str, start: datetime, end: datetime) -> dict:
    scans = (await db.execute(select(WebsiteScan.decision, WebsiteScan.user_id, WebsiteScan.department_id, WebsiteScan.threat_type)
                              .where(WebsiteScan.organization_id == org, WebsiteScan.created_at >= start,
                                     WebsiteScan.created_at < end))).all()
    blocked = [s for s in scans if (s[0] or "").lower() in ("block", "blocked")]
    warned = [s for s in scans if (s[0] or "").lower() in ("warn", "warning")]
    creds = (await db.execute(select(CredentialEvent.blocked, CredentialEvent.user_action)
                              .where(CredentialEvent.organization_id == org, CredentialEvent.created_at >= start,
                                     CredentialEvent.created_at < end))).all()
    mails = (await db.execute(select(func.count()).select_from(EmailSecurityEvent)
                              .where(EmailSecurityEvent.organization_id == org, EmailSecurityEvent.scanned_at >= start,
                                     EmailSecurityEvent.scanned_at < end, EmailSecurityEvent.risk_score >= 51))).scalar() or 0
    inc = (await db.execute(select(Incident.status, Incident.created_at, Incident.resolved_at)
                            .where(Incident.organization_id == org, Incident.created_at >= start, Incident.created_at < end))).all()
    resolved_h = sorted(((r[2] - r[1]).total_seconds() / 3600) for r in inc if r[2] and r[1])
    sims = (await db.execute(select(SimulationTarget.clicked_at, SimulationTarget.reported_at)
                             .where(SimulationTarget.organization_id == org, SimulationTarget.sent_at >= start,
                                    SimulationTarget.sent_at < end))).all()
    dept = Counter(s[2] for s in blocked + warned if s[2])
    threats = Counter((s[3] or "phishing") for s in blocked + warned)
    return {
        "links_checked": len(scans),
        "dangerous_pages_blocked": len(blocked),
        "warnings_shown": len(warned),
        "people_protected": len({s[1] for s in scans if s[1] is not None}),
        "credential_entries_stopped": sum(1 for c in creds if c[0]),
        "credential_entries_after_warning": sum(1 for c in creds if not c[0] and (c[1] or "").lower() in ("proceeded", "proceed", "override", "submitted_anyway")),
        "suspicious_emails": int(mails),
        "incidents_opened": len(inc),
        "incidents_resolved": sum(1 for r in inc if (r[0] or "") in ("resolved", "false_positive")),
        "median_hours_to_resolve": round(resolved_h[len(resolved_h) // 2], 1) if resolved_h else None,
        "exercise_messages": len(sims),
        "exercise_click_rate": round(sum(1 for s in sims if s[0]) / len(sims), 3) if sims else None,
        "exercise_report_rate": round(sum(1 for s in sims if s[1]) / len(sims), 3) if sims else None,
        "top_department_id": dept.most_common(1)[0][0] if dept else None,
        "top_threats": [{"type": k, "count": v} for k, v in threats.most_common(3)],
    }


def _change(now, before):
    if now is None or before is None:
        return None
    if before == 0:
        return None if now == 0 else 1.0
    return round((now - before) / before, 3)


@router.get("/executive-summary")
async def executive_summary(days: int = Query(7, ge=1, le=90), user: User = Depends(require_role(Role.ADMIN)),
                            db: AsyncSession = Depends(get_db)):
    org = user.organization_id or "org_default"
    end = datetime.utcnow()
    cur = await _period(db, org, end - timedelta(days=days), end)
    prev = await _period(db, org, end - timedelta(days=2 * days), end - timedelta(days=days))
    dname = None
    if cur["top_department_id"]:
        d = (await db.execute(select(Department.name).where(Department.id == int(cur["top_department_id"])))).scalar_one_or_none() \
            if str(cur["top_department_id"]).isdigit() else None
        dname = d or str(cur["top_department_id"])
    keys = ("links_checked", "dangerous_pages_blocked", "warnings_shown", "credential_entries_stopped", "suspicious_emails",
            "incidents_opened")
    return {"days": days, "generated_at": end.isoformat() + "Z", "current": {**cur, "top_department": dname},
            "previous": prev, "change": {k: _change(cur[k], prev[k]) for k in keys}}
