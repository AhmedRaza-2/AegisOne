"""
AegisOne API — Admin Router
============================
Real-time and pre-aggregated statistics for the dashboard.
Uses DashboardStatistic for fast today-view; falls back to live queries.
"""
import logging as _logging
import json
from datetime import date, datetime, timezone
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from fastapi import APIRouter, Depends, BackgroundTasks, Query, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, cast, Date, or_, and_, case, String

from api.services.security_score import compute_security_score
from api.services.redaction import redact_text
from api.auth.password import validate_password_strength
from api.database.db import get_db, get_background_db
from api.services.email_service import send_unified_email, get_dynamic_dashboard_url
from api.database.models import (
    Organization,
    Department,
    User,
    Device,
    WebsiteScan,
    SecurityEvent,
    DownloadEvent,
    CredentialEvent,
    ManualScan,
    ThreatReport,
    DashboardStatistic,
    AuditLog,
    Policy,
)
from api.database.schemas import AdminStatsResponse
from api.auth.roles import require_role, Role
from api.auth.password import hash_password
from api.services.model_orchestrator import get_model_status
from api.services.revision_service import get_org_revision, increment_org_revision
from api.services.scope_resolver import resolve_analytics_scope
from api.services.analytics_rebuilder import rebuild_dashboard_statistics
from pydantic import BaseModel

class ResetPasswordRequest(BaseModel):
    new_password: str

router = APIRouter(prefix="/admin", tags=["Admin"])


# ── Shared scope helper ───────────────────────────────────────────────────────

def _org_scope(query, model, user):
    """Restrict a query to the user's org unless they're super_admin."""
    if user.role != Role.SUPER_ADMIN.value:
        org_id = getattr(user, "organization_id", None) or "org_default"
        query = query.where(getattr(model, "organization_id") == org_id)

        # RBAC: Manager can only access their own department
        if user.role == Role.MANAGER.value:
            dept_id = getattr(user, "department_id", None)
            dept_str = getattr(user, "department", None)
            org_id = getattr(user, "organization_id", None) or "org_default"
            
            # Models that belong to a user (scans, events...) are scoped through that user's
            # department further below. Only the User-like models, which carry the department
            # themselves, use this branch - a scan's own department_id column is mostly empty,
            # which used to make managers see zero scans, devices and events.
            if (hasattr(model, "department_id") or hasattr(model, "department")) and not hasattr(model, "user_id"):
                conditions = []
                if hasattr(model, "department_id") and dept_id is not None:
                    conditions.append(cast(getattr(model, "department_id"), String) == str(dept_id))
                if hasattr(model, "department") and dept_str:
                    conditions.append(getattr(model, "department") == dept_str)
                # Always include manager themselves by ID
                if hasattr(model, "id"):
                    conditions.append(getattr(model, "id") == user.id)
                    
                if conditions:
                    query = query.where(or_(*conditions))
                    if hasattr(model, "role"):
                        query = query.where(getattr(model, "role").in_([Role.EMPLOYEE.value, Role.MANAGER.value]))
            
            # If the model has user_id (like WebsiteScan, SecurityEvent)
            # filter by users in manager's department only
            elif hasattr(model, "user_id"):
                from sqlalchemy import select as sa_select
                
                # Build dept user conditions — do NOT include org_id here
                # (org_id as OR would match everyone in org, defeating dept filter)
                user_conditions = [User.id == user.id]  # always include manager
                if dept_id is not None:
                    user_conditions.append(User.department_id == dept_id)
                if dept_str:
                    user_conditions.append(User.department == dept_str)
                
                dept_user_ids_subq = sa_select(cast(User.id, String)).where(
                    User.organization_id == org_id,
                    or_(*user_conditions)
                )
                
                query = query.where(
                    cast(getattr(model, "user_id"), String).in_(dept_user_ids_subq)
                )
            elif hasattr(model, "organization_id") and org_id:
                query = query.where(getattr(model, "organization_id") == org_id)

    return query


# ── Daily stats aggregation ───────────────────────────────────────────────────

async def _compute_and_store_daily_stats(db: AsyncSession, org_id: str, target_date: date):
    """
    Compute real aggregates from the event tables for `target_date`
    and upsert them into dashboard_statistics.
    Called as a background task from /admin/stats/refresh.
    """
    def today_filter(col):
        return cast(col, Date) == target_date

    # Scan counts
    total_scans = await db.scalar(
        select(func.count(WebsiteScan.id))
        .where(WebsiteScan.organization_id == org_id)
        .where(today_filter(WebsiteScan.created_at))
    ) or 0

    threats_blocked = await db.scalar(
        select(func.count(WebsiteScan.id))
        .where(WebsiteScan.organization_id == org_id)
        .where(WebsiteScan.decision == "block")
        .where(today_filter(WebsiteScan.created_at))
    ) or 0

    threats_warned = await db.scalar(
        select(func.count(WebsiteScan.id))
        .where(WebsiteScan.organization_id == org_id)
        .where(WebsiteScan.decision == "warn")
        .where(today_filter(WebsiteScan.created_at))
    ) or 0

    safe_scans = total_scans - threats_blocked - threats_warned

    # Module-specific
    cred_attempts = await db.scalar(
        select(func.count(CredentialEvent.id))
        .where(CredentialEvent.organization_id == org_id)
        .where(today_filter(CredentialEvent.created_at))
    ) or 0

    dl_blocked = await db.scalar(
        select(func.count(DownloadEvent.id))
        .where(DownloadEvent.organization_id == org_id)
        .where(DownloadEvent.decision == "block")
        .where(today_filter(DownloadEvent.created_at))
    ) or 0

    dl_scanned = await db.scalar(
        select(func.count(DownloadEvent.id))
        .where(DownloadEvent.organization_id == org_id)
        .where(today_filter(DownloadEvent.created_at))
    ) or 0

    manual_count = await db.scalar(
        select(func.count(ManualScan.id))
        .where(ManualScan.organization_id == org_id)
        .where(today_filter(ManualScan.created_at))
    ) or 0

    reports_today = await db.scalar(
        select(func.count(ThreatReport.id))
        .where(ThreatReport.organization_id == org_id)
        .where(today_filter(ThreatReport.created_at))
    ) or 0

    # Top threat type for the day
    top_row = (await db.execute(
        select(SecurityEvent.event_type, func.count(SecurityEvent.id).label("cnt"))
        .where(SecurityEvent.organization_id == org_id)
        .where(today_filter(SecurityEvent.timestamp))
        .where(SecurityEvent.severity.in_(["medium", "high"]))
        .group_by(SecurityEvent.event_type)
        .order_by(func.count(SecurityEvent.id).desc())
        .limit(1)
    )).first()
    top_threat = top_row[0] if top_row else None

    # Upsert
    existing = await db.scalar(
        select(DashboardStatistic)
        .where(DashboardStatistic.organization_id == org_id)
        .where(DashboardStatistic.date == target_date)
    )
    if existing:
        existing.total_scans         = total_scans
        existing.threats_blocked     = threats_blocked
        existing.threats_warned      = threats_warned
        existing.safe_scans          = max(safe_scans, 0)
        existing.credential_attempts = cred_attempts
        existing.downloads_blocked   = dl_blocked
        existing.downloads_scanned   = dl_scanned
        existing.manual_scans        = manual_count
        existing.threat_reports      = reports_today
        existing.top_threat_type     = top_threat
    else:
        db.add(DashboardStatistic(
            organization_id    = org_id,
            date               = target_date,
            total_scans        = total_scans,
            threats_blocked    = threats_blocked,
            threats_warned     = threats_warned,
            safe_scans         = max(safe_scans, 0),
            credential_attempts= cred_attempts,
            downloads_blocked  = dl_blocked,
            downloads_scanned  = dl_scanned,
            manual_scans       = manual_count,
            threat_reports     = reports_today,
            top_threat_type    = top_threat,
        ))

    await db.commit()


# ── /stats ────────────────────────────────────────────────────────────────────

@router.get("/stats", response_model=AdminStatsResponse)
async def get_stats(
    time_range: str = Query("24h"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """
    Real-time admin statistics.
    Today's view reads from dashboard_statistics (fast pre-aggregate).
    All-time totals are computed live from the event tables.
    """
    org_id   = getattr(current_user, "organization_id", None) or "org_default"
    is_super = current_user.role == Role.SUPER_ADMIN.value
    is_manager = current_user.role == Role.MANAGER.value

    from datetime import datetime, timedelta, date
    now = datetime.utcnow()
    
    if time_range == "24h":
        start_time = now - timedelta(hours=24)
    elif time_range == "7d":
        start_time = now - timedelta(days=7)
    elif time_range == "30d":
        start_time = now - timedelta(days=30)
    elif time_range == "90d":
        start_time = now - timedelta(days=90)
    else:
        start_time = None

    import asyncio
    
    # Execute independent queries concurrently
    scans_q = select(func.count(WebsiteScan.id))
    ev_q = select(func.count(SecurityEvent.id))
    threats_q = select(func.count(WebsiteScan.id)).where(WebsiteScan.decision.in_(["warn", "block"]))
    total_users_q = select(func.count(User.id))
    total_scans_q = select(func.count(WebsiteScan.id))
    threats_det_q = select(func.count(WebsiteScan.id)).where(WebsiteScan.decision.in_(["warn", "block"]))
    active_dev_q = select(func.count(Device.id)).where(Device.status == "active")
    reports_pend_q = select(func.count(ThreatReport.id)).where(ThreatReport.status == "submitted")
    cred_q = select(func.count(CredentialEvent.id))
    dl_q = select(func.count(DownloadEvent.id))

    if start_time:
        scans_q = scans_q.where(WebsiteScan.created_at >= start_time)
        ev_q = ev_q.where(SecurityEvent.timestamp >= start_time)
        threats_q = threats_q.where(WebsiteScan.created_at >= start_time)
        cred_q = cred_q.where(CredentialEvent.created_at >= start_time)
        dl_q = dl_q.where(DownloadEvent.created_at >= start_time)

    (
        scans_count_res,
        ev_today_res,
        threats_today_res,
        total_users_res,
        total_scans_res,
        threats_detected_res,
        active_devices_res,
        threat_reports_pending_res,
        cred_total_res,
        dl_total_res
    ) = await asyncio.gather(
        db.scalar(_org_scope(scans_q, WebsiteScan, current_user)),
        db.scalar(_org_scope(ev_q, SecurityEvent, current_user)),
        db.scalar(_org_scope(threats_q, WebsiteScan, current_user)),
        db.scalar(_org_scope(total_users_q, User, current_user)),
        db.scalar(_org_scope(total_scans_q, WebsiteScan, current_user)),
        db.scalar(_org_scope(threats_det_q, WebsiteScan, current_user)),
        db.scalar(_org_scope(active_dev_q, Device, current_user)),
        db.scalar(_org_scope(reports_pend_q, ThreatReport, current_user)),
        db.scalar(_org_scope(cred_q, CredentialEvent, current_user)),
        db.scalar(_org_scope(dl_q, DownloadEvent, current_user))
    )

    scans_today = scans_count_res or 0  # SecurityEvent rows are a different signal; don't fold into scan counts
    threats_today = threats_today_res or 0
    total_users = total_users_res or 0
    total_scans = total_scans_res or 0
    threats_detected = threats_detected_res or 0
    active_devices = active_devices_res or 0
    threat_reports_pending = threat_reports_pending_res or 0
    cred_total = cred_total_res or 0
    dl_total = dl_total_res or 0

    # ── Threat Distribution & Severity Distribution ──────────────────────────
    from sqlalchemy import case
    threat_dist_q = select(
        func.sum(case(((WebsiteScan.decision.in_(["safe", "allow"])), 1), else_=0)).label("safe"),
        func.sum(case(((WebsiteScan.decision.in_(["warn", "block", "suspicious"])) & (~WebsiteScan.threat_type.in_(["malware", "defacement", "malicious"])), 1), else_=0)).label("phishing"),
        func.sum(case(((WebsiteScan.decision.in_(["warn", "block", "suspicious"])) & (WebsiteScan.threat_type.in_(["malware", "defacement", "malicious"])), 1), else_=0)).label("malware")
    )
    sev_q = select(SecurityEvent.severity, func.count(SecurityEvent.id).label("cnt")).group_by(SecurityEvent.severity)

    if start_time:
        threat_dist_q = threat_dist_q.where(WebsiteScan.created_at >= start_time)
        sev_q = sev_q.where(SecurityEvent.timestamp >= start_time)

    threat_res, sev_rows_res = await asyncio.gather(
        db.execute(_org_scope(threat_dist_q, WebsiteScan, current_user)),
        db.execute(_org_scope(sev_q, SecurityEvent, current_user))
    )

    threat_row = threat_res.first()
    top_threat_types = {
        "Safe Scans": getattr(threat_row, "safe", 0) or 0 if threat_row else 0,
        "Phishing": getattr(threat_row, "phishing", 0) or 0 if threat_row else 0,
        "Malware": getattr(threat_row, "malware", 0) or 0 if threat_row else 0
    }

    sev_rows = sev_rows_res.all()
    events_by_severity: dict[str, int] = {row[0]: row[1] for row in sev_rows if row[0]}

    # ── 6. Model status ───────────────────────────────────────────────────────
    statuses     = get_model_status()
    model_status = {k: v["loaded"] for k, v in statuses.items()}

    # ── 7. Daily Trend (Dynamic based on time_range) ──────────────────────────
    daily_trend = []
    if time_range == "24h":
        start_time = datetime.utcnow() - timedelta(hours=24)
        trend_q = select(
            WebsiteScan.created_at,
            WebsiteScan.decision
        ).where(WebsiteScan.created_at >= start_time)
        trend_q = _org_scope(trend_q, WebsiteScan, current_user)
        scans_list = (await db.execute(trend_q)).all()

        # No unscoped fallback: an empty scope must show empty, never other departments/orgs.

        # Pre-populate 24 hourly buckets
        hourly_buckets = {}
        for i in range(23, -1, -1):
            t = datetime.utcnow() - timedelta(hours=i)
            key = t.replace(minute=0, second=0, microsecond=0)
            hourly_buckets[key] = {"scans": 0, "threats": 0}

        for scan in scans_list:
            dt = scan.created_at.replace(minute=0, second=0, microsecond=0)
            if dt in hourly_buckets:
                hourly_buckets[dt]["scans"] += 1
                if scan.decision in ["warn", "block"]:
                    hourly_buckets[dt]["threats"] += 1

        for dt, bucket in sorted(hourly_buckets.items()):
            daily_trend.append({
                "date": dt.strftime("%I %p"),
                "scans": bucket["scans"],
                "safe": max(0, bucket["scans"] - bucket["threats"]),
                "threats": bucket["threats"],
                "phishing": bucket["threats"],
                "malware": 0
            })
    else:
        days_count = 7 if time_range == "7d" else (30 if time_range == "30d" else 90)
        start_date = date.today() - timedelta(days=days_count)
        from sqlalchemy import case

        trend_q = select(
            cast(WebsiteScan.created_at, Date).label("day"),
            func.count(WebsiteScan.id).label("scans"),
            func.sum(case((WebsiteScan.decision.in_(["warn", "block"]), 1), else_=0)).label("threats")
        ).where(cast(WebsiteScan.created_at, Date) >= start_date).group_by(cast(WebsiteScan.created_at, Date))
        
        trend_q = _org_scope(trend_q, WebsiteScan, current_user)
        trend_rows = (await db.execute(trend_q)).all()

        trend_map = {row.day: (row.scans, int(row.threats or 0)) for row in trend_rows}

        # Determine interval step for chart readability
        step_days = 1 if days_count <= 30 else 3
        for i in range(days_count - 1, -1, -step_days):
            target_d = date.today() - timedelta(days=i)
            scans_count, threats_count = trend_map.get(target_d, (0, 0))
            
            daily_trend.append({
                "date": target_d.strftime("%b %d") if days_count > 7 else target_d.strftime("%a"),
                "scans": scans_count,
                "safe": max(0, scans_count - threats_count),
                "threats": threats_count,
                "phishing": threats_count,
                "malware": 0
            })

    current_revision = await get_org_revision(db, org_id)
    scope_obj = await resolve_analytics_scope(db, current_user, time_range)

    return AdminStatsResponse(
        revision=current_revision,
        generated_at=datetime.utcnow().isoformat() + "Z",
        scope={
            "organization_id": scope_obj.org_id,
            "department_id": scope_obj.department_id,
            "role": scope_obj.role,
            "timezone": scope_obj.timezone,
        },
        period={
            "start": scope_obj.start_time.isoformat() + "Z" if scope_obj.start_time else None,
            "end": scope_obj.end_time.isoformat() + "Z",
            "time_range": scope_obj.time_range,
        },
        total_users=total_users,
        total_scans=total_scans,
        scans_today=scans_today,
        threats_detected=threats_detected,
        threats_today=threats_today,
        model_status=model_status,
        top_threat_types=top_threat_types,
        active_devices=active_devices,
        threat_reports_pending=threat_reports_pending,
        events_by_severity=events_by_severity,
        credential_events_total=cred_total,
        download_events_total=dl_total,
        hover_scans_total=0,  # queried separately via /admin/events
        daily_trend=daily_trend,
    )


# ── /stats/refresh ────────────────────────────────────────────────────────────

@router.post("/stats/refresh")
async def refresh_daily_stats(
    bg_tasks: BackgroundTasks,
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """
    Trigger re-computation of today's pre-aggregated DashboardStatistic row.
    Safe to call anytime — runs as a background task.
    """
    org_id = getattr(current_user, "organization_id", None) or "org_default"
    # Passing the request-scoped `db` straight into a BackgroundTasks callback works today, but
    # that session is tied to this request's lifecycle (newer FastAPI/Starlette close it before
    # background tasks run) - opening a fresh one here, the same way local_trainer.py already
    # does for its own background jobs, avoids depending on that timing.
    async def _run_daily_stats():
        bg_db = await get_background_db()
        try:
            await _compute_and_store_daily_stats(bg_db, org_id, date.today())
        finally:
            await bg_db.close()

    bg_tasks.add_task(_run_daily_stats)
    return {"status": "refresh queued", "date": date.today().isoformat(), "org_id": org_id}


@router.post("/stats/rebuild")
async def rebuild_stats(
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.ADMIN)),
):
    """
    Synchronously rebuilds derived dashboard_statistics explicitly from raw event tables.
    Guarantees aggregate recovery if pre-aggregated statistics ever drift.
    """
    org_id = getattr(current_user, "organization_id", None) or "org_default"
    start_d = datetime.utcnow().date() - timedelta(days=days)
    end_d = datetime.utcnow().date()
    
    rebuilt_days = await rebuild_dashboard_statistics(db, org_id, start_d, end_d)
    current_revision = await get_org_revision(db, org_id)
    
    return {
        "status": "success",
        "org_id": org_id,
        "rebuilt_days": rebuilt_days,
        "revision": current_revision,
        "rebuilt_at": datetime.utcnow().isoformat() + "Z"
    }


@router.get("/analytics/drilldown")
async def analytics_drilldown(
    metric: str = Query("threats_blocked", description="Metric type to drilldown into"),
    time_range: str = Query("24h"),
    department_id: str | None = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """
    Auditability API — returns exact constituent raw records behind any summary metric.
    Maps aggregate numbers directly to verified raw rows.
    """
    scope = await resolve_analytics_scope(db, current_user, time_range, department_id)
    offset = (page - 1) * limit
    
    if metric in ("threats_blocked", "phishing_scans", "suspicious_scans", "safe_scans"):
        q = select(WebsiteScan).where(WebsiteScan.organization_id == scope.org_id)
        if scope.start_time:
            q = q.where(WebsiteScan.created_at >= scope.start_time)
        if scope.department_id:
            q = q.where(WebsiteScan.department_id == str(scope.department_id))
            
        if metric == "threats_blocked":
            q = q.where(WebsiteScan.decision == "block")
        elif metric == "phishing_scans":
            q = q.where(or_(WebsiteScan.decision == "block", WebsiteScan.verdict == "danger"))
        elif metric == "suspicious_scans":
            q = q.where(WebsiteScan.decision == "warn")
        elif metric == "safe_scans":
            q = q.where(WebsiteScan.decision == "allow")
            
        count_q = select(func.count()).select_from(q.subquery())
        total_rows = (await db.execute(count_q)).scalar() or 0
        
        res = await db.execute(q.order_by(WebsiteScan.created_at.desc()).offset(offset).limit(limit))
        items = res.scalars().all()
        
        records = [
            {
                "id": scan.id,
                "scan_id": scan.scan_id,
                "timestamp": scan.created_at.isoformat() if scan.created_at else None,
                "url": scan.url,
                "domain": scan.domain,
                "risk_score": scan.risk_score,
                "verdict": scan.verdict,
                "decision": scan.decision,
                "threat_type": scan.threat_type,
                "user_id": scan.user_id,
                "device_id": scan.device_id,
            }
            for scan in items
        ]
    else:
        q = select(SecurityEvent).where(SecurityEvent.organization_id == scope.org_id)
        if scope.start_time:
            q = q.where(SecurityEvent.timestamp >= scope.start_time)
            
        if metric == "high_risk":
            q = q.where(SecurityEvent.severity == "high")
        elif metric == "credential_events":
            q = q.where(SecurityEvent.event_type == "credential_warning")
        elif metric == "download_events":
            q = q.where(SecurityEvent.event_type.in_(["download_blocked", "download_allowed"]))
            
        count_q = select(func.count()).select_from(q.subquery())
        total_rows = (await db.execute(count_q)).scalar() or 0
        
        res = await db.execute(q.order_by(SecurityEvent.timestamp.desc()).offset(offset).limit(limit))
        items = res.scalars().all()
        
        records = [
            {
                "id": ev.id,
                "event_id": ev.event_id,
                "timestamp": ev.timestamp.isoformat() if ev.timestamp else None,
                "event_type": ev.event_type,
                "severity": ev.severity,
                "risk_score": ev.risk_score,
                "decision": ev.decision,
                "url": ev.url,
                "domain": ev.domain,
                "user_id": ev.user_id,
                "device_id": ev.device_id,
            }
            for ev in items
        ]
        
    current_revision = await get_org_revision(db, scope.org_id)
    return {
        "organization_id": scope.org_id,
        "revision": current_revision,
        "metric": metric,
        "total_rows": total_rows,
        "page": page,
        "limit": limit,
        "records": records
    }


# ── /events ───────────────────────────────────────────────────────────────────

@router.get("/events")
async def get_events(
    page:       int       = 1,
    page_size:  int       = 50,
    severity:   str | None = None,
    event_type: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """Paginated security event timeline for the dashboard."""
    q = _org_scope(
        select(SecurityEvent).order_by(SecurityEvent.timestamp.desc()),
        SecurityEvent, current_user,
    )
    if severity:
        q = q.where(SecurityEvent.severity == severity)
    if event_type:
        q = q.where(SecurityEvent.event_type == event_type)

    rows = (await db.execute(q.offset((page - 1) * page_size).limit(page_size))).scalars().all()

    # Map user_id to user names
    user_ids = list(set([int(r.user_id) for r in rows if r.user_id and r.user_id.isdigit()]))
    user_map = {}
    if user_ids:
        users_q = select(User).where(User.id.in_(user_ids))
        users_rows = (await db.execute(users_q)).scalars().all()
        user_map = {u.id: u.full_name for u in users_rows}

    return {
        "page": page,
        "page_size": page_size,
        "events": [
            {
                "event_id":   r.event_id,
                "event_type": r.event_type,
                "severity":   r.severity,
                "module":     r.module,
                "decision":   r.decision,
                "risk_score": r.risk_score,
                "url":        r.url,
                "domain":     r.domain,
                "threat_type": r.threat_type,
                "timestamp":  str(r.timestamp),
                "device_id":  r.device_id,
                "user_name":  user_map.get(int(r.user_id)) if r.user_id and r.user_id.isdigit() else "System"
            }
            for r in rows
        ],
    }


# ── /scans ────────────────────────────────────────────────────────────────────

@router.get("/scans")
async def get_scans(
    page:      int       = 1,
    page_size: int       = 50,
    verdict:   str | None = None,   # safe | warning | danger
    scan_type: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """Paginated website scan history."""
    q = _org_scope(
        select(WebsiteScan).order_by(WebsiteScan.created_at.desc()),
        WebsiteScan, current_user,
    )
    if verdict:
        q = q.where(WebsiteScan.verdict == verdict)
    if scan_type:
        q = q.where(WebsiteScan.scan_type == scan_type)

    rows = (await db.execute(q.offset((page - 1) * page_size).limit(page_size))).scalars().all()

    return {
        "page": page,
        "page_size": page_size,
        "scans": [
            {
                "scan_id":    r.scan_id,
                "scan_type":  r.scan_type,
                "url":        r.url,
                "domain":     r.domain,
                "risk_score": r.risk_score,
                "confidence": r.confidence,
                "verdict":    r.verdict,
                "decision":   r.decision,
                "threat_type": r.threat_type,
                "top_factors": r.top_factors,
                "duration_ms": r.scan_duration_ms,
                "created_at":  str(r.created_at),
            }
            for r in rows
        ],
    }


# ── /devices ──────────────────────────────────────────────────────────────────

@router.get("/devices")
async def get_devices(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """Registered device roster with last-seen timestamps."""
    q = _org_scope(
        select(Device).order_by(Device.last_seen.desc()).limit(500),
        Device, current_user,
    )
    rows = (await db.execute(q)).scalars().all()
    return {
        "devices": [
            {
                "device_id":         r.device_id,
                "browser":           r.browser,
                "browser_version":   r.browser_version,
                "os":                r.os,
                "extension_version": r.extension_version,
                "status":            r.status,
                "last_seen":         str(r.last_seen),
                "organization_id":   r.organization_id,
            }
            for r in rows
        ]
    }


# ── /reports ──────────────────────────────────────────────────────────────────

@router.get("/reports")
async def get_threat_reports(
    status_filter: str | None = None,
    page:          int        = 1,
    page_size:     int        = 50,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """Paginated threat report queue (Module 15)."""
    q = _org_scope(
        select(ThreatReport).order_by(ThreatReport.created_at.desc()),
        ThreatReport, current_user,
    )
    if status_filter:
        q = q.where(ThreatReport.status == status_filter)

    rows = (await db.execute(q.offset((page - 1) * page_size).limit(page_size))).scalars().all()

    return {
        "page": page,
        "page_size": page_size,
        "reports": [
            {
                "report_id":       r.report_id,
                "website":         r.website,
                "domain":          r.domain,
                "reason":          r.reason,
                "status":          r.status,
                "analyst":         r.analyst,
                "resolution_note": r.resolution_note,
                "created_at":      str(r.created_at),
            }
            for r in rows
        ],
    }


# ── /policies ─────────────────────────────────────────────────────────────────

@router.get("/policies")
async def get_policies(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """Return the active policy list for the org (Module 16)."""
    org_id = getattr(current_user, "organization_id", None) or "org_default"
    rows = (await db.execute(
        select(Policy)
        .where(Policy.organization_id == org_id, Policy.enabled == True)  # noqa: E712
        .order_by(Policy.priority.asc())
    )).scalars().all()

    return {
        "policies": [
            {
                "id":           r.id,
                "policy_type":  r.policy_type,
                "value":        r.value,
                "action":       r.action,
                "scope":        r.scope,
                "scope_value":  r.scope_value,
                "priority":     r.priority,
                "created_at":   str(r.created_at),
            }
            for r in rows
        ]
    }


# ── /audit ────────────────────────────────────────────────────────────────────

@router.get("/audit")
async def get_audit_logs(
    page:      int = 1,
    page_size: int = 100,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """Immutable audit log for company admins and managers."""
    org_id = getattr(current_user, "organization_id", None) or "org_default"

    rows = (await db.execute(
        select(AuditLog)
        .where(AuditLog.organization_id == org_id)
        .order_by(AuditLog.timestamp.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()

    return {
        "page": page,
        "page_size": page_size,
        "logs": [
            {
                "actor":     r.actor_email,
                "action":    r.action,
                "module":    r.module,
                # Some action targets embed raw PII (e.g. "Employee a@b.com -> Incident INC-123"
                # written by the manager-escalation flow) — redact before this is shown to anyone
                # viewing another person's activity.
                "target":    redact_text(r.target),
                "result":    r.result,
                "timestamp": str(r.timestamp),
            }
            for r in rows
        ],
    }


@router.get("/audit/trace")
async def trace_audit_reference(
    ref: str = Query(..., min_length=3, max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(Role.MANAGER)),
):
    """Follow one reference (a scan_id, incident_id, report id, ...) through every audit
    entry that mentions it, oldest first, so an action can be back-traced end-to-end —
    e.g. a report being filed, correlated into an incident, escalated, then verified.
    Every target is redacted the same way the main audit listing is: this is a lookup
    tool, not a way to recover PII the listing already hides."""
    org_id = getattr(current_user, "organization_id", None) or "org_default"

    rows = (await db.execute(
        select(AuditLog)
        .where(AuditLog.organization_id == org_id, AuditLog.target.ilike(f"%{ref}%"))
        .order_by(AuditLog.timestamp.asc())
        .limit(200)
    )).scalars().all()

    return {
        "ref": ref,
        "count": len(rows),
        "trail": [
            {
                "actor":     r.actor_email,
                "action":    r.action,
                "module":    r.module,
                "target":    redact_text(r.target),
                "result":    r.result,
                "timestamp": str(r.timestamp),
            }
            for r in rows
        ],
    }


# ── User Approvals ────────────────────────────────────────────────────────────

from pydantic import BaseModel, Field, EmailStr, field_validator
from fastapi import HTTPException

class StatusUpdateRequest(BaseModel):
    status: str
    reason: str = None

@router.get("/users/pending")
async def get_pending_users(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role(Role.MANAGER))
):
    """Fetch all users awaiting approval."""
    # If the user is just an admin (not super_admin), restrict to their org
    query = select(User).where(User.account_status == "pending")
    query = _org_scope(query, User, user)
    
    result = await db.execute(query.order_by(User.created_at.desc()))
    users = result.scalars().all()
    
    return {
        "pending": [
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "department": u.department,
                "created_at": str(u.created_at)
            }
            for u in users
        ]
    }


@router.get("/system/status", dependencies=[Depends(require_role(Role.MANAGER))])
async def get_system_status(db: AsyncSession = Depends(get_db)):
    """Return system and container health metrics for dashboard."""
    # Check Postgres DB connection
    db_status = "offline"
    try:
        from sqlalchemy import text
        await db.execute(text("SELECT 1"))
        db_status = "online"
    except Exception:
        pass
        
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory().percent
    except ImportError:
        cpu = 0
        ram = 0
    
    return {
        "status": "ok",
        "backend": "online",
        "postgres": db_status,
        "cpu_utilization": cpu,
        "ram_utilization": ram,
        "docker_containers": {
            "aegisone-backend": "running",
            "aegisone-postgres": "running" if db_status == "online" else "exited"
        }
    }


@router.patch("/users/{user_id}/status")
async def update_user_status(
    user_id: int,
    req: StatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Approve, reject, or disable a user account."""
    if req.status not in ["approved", "rejected", "disabled", "pending"]:
        raise HTTPException(status_code=400, detail="Invalid status")
        
    admin_org_id = getattr(admin, "organization_id", None) or "org_default"
    stmt = select(User).where(User.id == user_id)
    if admin.role not in [Role.SUPER_ADMIN.value, Role.GLOBAL_ADMIN.value]:
        stmt = stmt.where(User.organization_id == admin_org_id)
    if admin.role == Role.MANAGER.value:
        dept_id = admin.department_id
        dept_str = admin.department
        conditions = []
        if dept_id is not None:
            conditions.append(User.department_id == dept_id)
        if dept_str:
            conditions.append(User.department == dept_str)
            
        if conditions:
            stmt = stmt.where(or_(*conditions))
        else:
            stmt = stmt.where(False)
            
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    
    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied")
        
    # Prevent standard admins from modifying super admins
    if user.role in ["super_admin", "global_admin"] and admin.role not in ["super_admin", "global_admin"]:
        raise HTTPException(status_code=403, detail="Cannot modify super_admin accounts")

    if req.status == "approved" and user.account_status not in ("approved", "active"):
        from api.services import license as _license
        ok, why = await _license.can_add_users(db, user.organization_id, 1)
        if not ok:
            raise HTTPException(status_code=402, detail=why)

    user.account_status = req.status
    user.status_reason = req.reason
    user.approved_by = admin.id
    
    await db.commit()
    
    return {"message": f"User account {req.status}", "user_id": user_id, "status": req.status}


# ── Phase 2: User & Department CRUD ──────────────────────────────────────────

from api.auth.password import hash_password

_log = _logging.getLogger("aegisone.admin")

class DepartmentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    manager_id: int | None = None

class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=8, max_length=512)
    role: Role
    department_id: int | None = None

    @field_validator("password")
    @classmethod
    def _password_policy(cls, v: str) -> str:
        return validate_password_strength(v)

@router.get("/departments")
async def get_departments(
    db: AsyncSession = Depends(get_db),
    manager: User = Depends(require_role(Role.MANAGER))
):
    """List departments with manager details and member counts."""
    org_id = getattr(manager, "organization_id", None) or "org_default"
    q = select(Department).where(Department.organization_id == org_id)
    rows = (await db.execute(q)).scalars().all()
    
    # Department code alias map
    code_map = {"Human Resources": "HR", "Finance": "FIN", "IT": "IT", "HR": "Human Resources", "FIN": "Finance"}

    depts_data = []
    for r in rows:
        mgr_name = "Unassigned"
        mgr_email = ""
        
        # 1. Try to find assigned manager or auto-discover department manager
        mgr = None
        if r.manager_id:
            m_res = await db.execute(select(User).where(User.id == r.manager_id))
            mgr = m_res.scalars().first()
            
        if not mgr:
            # Auto-discover manager assigned to this department
            m_res = await db.execute(
                select(User).where(
                    User.organization_id == org_id,
                    User.role.in_(["manager", "department_admin", "office_admin"]),
                    or_(
                        User.department_id == r.id,
                        User.department == r.name,
                        User.department == code_map.get(r.name, r.name)
                    )
                )
            )
            mgr = m_res.scalars().first()
            if mgr and not r.manager_id:
                r.manager_id = mgr.id
                await db.commit()

        if mgr:
            mgr_name = mgr.full_name
            mgr_email = mgr.email
                
        # 2. Query department members and calculate real-time analytics
        alias_code = code_map.get(r.name, r.name)
        dept_users = (await db.execute(
            select(User.id).where(
                User.organization_id == org_id,
                or_(
                    User.department_id == r.id,
                    User.department == r.name,
                    User.department == alias_code
                )
            )
        )).scalars().all()
        
        emp_count = len(dept_users)
        total_scans = 0
        threats_count = 0
        avg_risk_score = 0
        
        if dept_users:
            from api.database.models import WebsiteScan
            stats = (await db.execute(
                select(
                    func.count(WebsiteScan.id).label("total_scans"),
                    func.sum(case((WebsiteScan.decision.in_(["warn", "block"]), 1), else_=0)).label("threats"),
                    func.avg(WebsiteScan.risk_score).label("avg_risk")
                ).where(WebsiteScan.user_id.in_(dept_users))
            )).first()
            
            if stats:
                total_scans = stats.total_scans or 0
                threats_count = stats.threats or 0
                avg_risk_score = round(float(stats.avg_risk or 0), 1)
        
        depts_data.append({
            "id": r.id,
            "name": r.name,
            "manager_id": r.manager_id,
            "manager_name": mgr_name,
            "manager_email": mgr_email,
            "employee_count": emp_count,
            "total_scans": total_scans,
            "threats_count": threats_count,
            "avg_risk_score": avg_risk_score
        })
        
    return {"departments": depts_data}

@router.post("/departments")
async def create_department(
    req: DepartmentCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.ADMIN))
):
    """Create a department (Admin only)."""
    new_dept = Department(
        organization_id=admin.organization_id,
        name=req.name,
        manager_id=req.manager_id
    )
    db.add(new_dept)
    await db.flush()

    if req.manager_id:
        m_q = select(User).where(User.id == req.manager_id, User.organization_id == admin.organization_id)
        mgr_user = (await db.execute(m_q)).scalar_one_or_none()
        if mgr_user:
            mgr_user.department_id = new_dept.id
            mgr_user.department = req.name
            if mgr_user.role != Role.ADMIN.value and mgr_user.role != Role.SUPER_ADMIN.value:
                mgr_user.role = Role.MANAGER.value

    await db.commit()
    return {"status": "success", "department_id": new_dept.id}

@router.get("/users")
async def get_users(
    time_range: str = Query("24h"),
    db: AsyncSession = Depends(get_db),
    manager: User = Depends(require_role(Role.MANAGER))
):
    """List employees. Managers only see their own department (including themselves)."""
    org_id = getattr(manager, "organization_id", None) or "org_default"
    q = select(User).where(User.organization_id == org_id)
    if manager.role == Role.MANAGER.value:
        dept_id = manager.department_id
        dept_str = manager.department
        
        conditions = []
        if dept_id is not None:
            conditions.append(User.department_id == dept_id)
        if dept_str:
            conditions.append(User.department == dept_str)
        # Always include the manager themselves regardless of dept filter
        conditions.append(User.id == manager.id)
            
        if conditions:
            q = q.where(or_(*conditions))
        else:
            q = q.where(User.id == manager.id)
            
        q = q.where(User.role.in_([Role.EMPLOYEE.value, Role.MANAGER.value]))
    
    rows = (await db.execute(q)).scalars().all()
    
    # Fetch real stats for these users
    user_ids = [r.id for r in rows]
    scan_stats = {}
    creds_map = {}
    downloads_map = {}   # user_id -> (total, flagged, blocked)
    credevents_map = {}  # user_id -> (total, blocked)
    if user_ids:
        from sqlalchemy import func, case
        from api.database.models import WebsiteScan, SecurityEvent
        from datetime import datetime, timezone, timedelta
        
        now = datetime.utcnow()
        if time_range == "24h":
            start_time = now - timedelta(hours=24)
        elif time_range == "7d":
            start_time = now - timedelta(days=7)
        elif time_range == "30d":
            start_time = now - timedelta(days=30)
        else:
            start_time = None
            
        today_start = start_time if start_time else (now - timedelta(days=30))
        
        stats_q = select(
            WebsiteScan.user_id,
            func.count(WebsiteScan.id).label('total_scans'),
            func.sum(case((WebsiteScan.decision.in_(["warn", "block"]), 1), else_=0)).label('threats'),
            func.sum(case((WebsiteScan.risk_score >= 75, 1), else_=0)).label('critical_count'),
            func.sum(case(((WebsiteScan.created_at >= today_start) & (WebsiteScan.decision == "warn"), 1), else_=0)).label('today_warns')
        ).where(WebsiteScan.user_id.in_(user_ids))
        
        if start_time:
            stats_q = stats_q.where(WebsiteScan.created_at >= start_time)
            
        stats_q = stats_q.group_by(WebsiteScan.user_id)
        
        stats_rows = (await db.execute(stats_q)).all()
        for s in stats_rows:
            scan_stats[s.user_id] = {
                "total_scans": s.total_scans,
                "threats": s.threats or 0,
                "critical_count": s.critical_count or 0,
                "today_warns": s.today_warns or 0
            }
            
        creds_q = select(
            SecurityEvent.user_id,
            func.count(SecurityEvent.id).label('today_creds')
        ).where(
            SecurityEvent.timestamp >= today_start,
            SecurityEvent.event_type == "credential_intercept",
            SecurityEvent.user_id.in_([str(uid) for uid in user_ids])
        ).group_by(SecurityEvent.user_id)
        
        creds_rows = (await db.execute(creds_q)).all()
        creds_map = {int(row.user_id): row.today_creds for row in creds_rows if row.user_id and row.user_id.isdigit()}

        # Real per-user download / credential-warning counts and how often the user heeded warnings.
        from api.database.models import DownloadEvent, CredentialEvent
        uid_strs = [str(uid) for uid in user_ids]
        window = start_time or (now - timedelta(days=30))
        dl_rows = (await db.execute(
            select(DownloadEvent.user_id, func.count(DownloadEvent.id),
                   func.sum(case((DownloadEvent.decision.in_(["warn", "block"]), 1), else_=0)),
                   func.sum(case((DownloadEvent.decision == "block", 1), else_=0)))
            .where(DownloadEvent.user_id.in_(uid_strs), DownloadEvent.created_at >= window)
            .group_by(DownloadEvent.user_id))).all()
        for uid, total, flagged, blocked in dl_rows:
            if uid and uid.isdigit():
                downloads_map[int(uid)] = (total or 0, flagged or 0, blocked or 0)
        cr_rows = (await db.execute(
            select(CredentialEvent.user_id, func.count(CredentialEvent.id),
                   func.sum(case((CredentialEvent.blocked == True, 1), else_=0)))  # noqa: E712
            .where(CredentialEvent.user_id.in_(uid_strs), CredentialEvent.created_at >= window)
            .group_by(CredentialEvent.user_id))).all()
        for uid, total, blocked in cr_rows:
            if uid and uid.isdigit():
                credevents_map[int(uid)] = (total or 0, blocked or 0)

    users_response = []
    for r in rows:
        stats = scan_stats.get(r.id, {"total_scans": 0, "threats": 0, "critical_count": 0, "today_warns": 0})
        total_scans = stats["total_scans"]
        threats = stats["threats"]
        critical_count = stats["critical_count"]
        today_warns = stats["today_warns"]
        today_creds = creds_map.get(r.id, 0)
        
        security_score = compute_security_score(
            total_scans, max(0, total_scans - threats), critical_count, today_warns, today_creds
        )
        # Risk stays threat-driven (0 = no threats) so inactive users don't read as high-risk.
        risk_score = min(100, threats * 2)

        dl_total, dl_flagged, dl_blocked = downloads_map.get(r.id, (0, 0, 0))
        cr_total, cr_blocked = credevents_map.get(r.id, (0, 0))
        # Compliance = share of risky actions (warned/blocked downloads + credential warnings) where the
        # protection held (the file/credential was blocked rather than let through). None = no risky actions.
        risky_total = dl_flagged + cr_total
        compliance = round(100 * (dl_blocked + cr_blocked) / risky_total) if risky_total else None

        users_response.append({
            "id": r.id, 
            "email": r.email, 
            "full_name": r.full_name, 
            "role": r.role, 
            "department_id": r.department_id, 
            "department": r.department, 
            "account_status": r.account_status,
            "total_scans": total_scans,
            "threats": threats,
            "risk_score": risk_score,
            "security_score": security_score,
            "downloads_scanned": dl_total,
            "credential_events": cr_total,
            "compliance_rate": compliance,
        })
        
    return {"users": users_response}


def send_welcome_email(email: str, name: str, password: str, department: str, role: str, org_smtp: dict = None, request_host: str = None, request: Request = None):
    from api.services import server_address as _sa
    if request or _sa.primary_dashboard_url():
        portal_url = get_dynamic_dashboard_url(request, org_smtp)   # prefers the admin-set server address
    else:
        server_host = request_host or os.getenv("SERVER_HOST")
        if server_host and server_host not in ["localhost", "127.0.0.1", "0.0.0.0"]:
            portal_url = f"http://{server_host}:3002"
        else:
            portal_url = get_dynamic_dashboard_url(None, org_smtp)

    display_dept = "IT" if department == "Information Technology" else department
    display_role = role.capitalize()
    
    text_content = f"""Hello {name},

Welcome to AegisOne Enterprise Security!

Your administrator has created a new account for you. Below are your temporary credentials:

Role: {display_role}
Department: {display_dept}
Temporary Password: {password}

Log in to your AegisOne Portal at: {portal_url}/login

For security reasons, please change your password upon your first login.

Best regards,
AegisOne Security Team
"""

    html_content = f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Welcome to AegisOne Enterprise Security</title>
  </head>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; color: #0f172a; line-height: 1.6; padding: 20px; margin: 0;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width: 560px; margin: 0 auto; background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 32px;">
      <tr>
        <td style="text-align: center; padding-bottom: 24px; border-bottom: 1px solid #f1f5f9;">
          <div style="display: inline-block; background-color: #3b82f6; color: #ffffff; width: 44px; height: 44px; line-height: 44px; border-radius: 10px; font-weight: bold; font-size: 20px; text-align: center; margin-bottom: 8px;">Æ</div>
          <div style="font-size: 20px; font-weight: 700; color: #0f172a;">AegisOne Unified Security</div>
        </td>
      </tr>
      <tr>
        <td style="padding-top: 24px;">
          <h2 style="color: #0f172a; font-size: 18px; font-weight: 700; margin-top: 0; margin-bottom: 12px;">Welcome to the team, {name}!</h2>
          <p style="color: #475569; font-size: 14px; margin-bottom: 20px;">Your administrator has created a new account for you. Below are your account details and temporary login credentials:</p>
          
          <div style="background-color: #f8fafc; border: 1px solid #e2e8f0; border-left: 4px solid #3b82f6; padding: 20px; margin: 20px 0; border-radius: 8px;">
            <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; color: #64748b; margin-bottom: 14px;">ACCOUNT CREDENTIALS</div>
            <div style="font-size: 13px; margin-bottom: 8px; color: #334155;"><strong style="width: 130px; display: inline-block; color: #475569;">Allocated Role:</strong> <span style="font-family: monospace; background-color: #e2e8f0; padding: 3px 8px; border-radius: 4px; color: #0f172a; font-weight: 600;">{display_role}</span></div>
            <div style="font-size: 13px; margin-bottom: 14px; color: #334155;"><strong style="width: 130px; display: inline-block; color: #475569;">Department:</strong> <span style="font-family: monospace; background-color: #e2e8f0; padding: 3px 8px; border-radius: 4px; color: #0f172a; font-weight: 600;">{display_dept}</span></div>
            
            <div style="background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px; margin-bottom: 10px;">
              <div style="font-size: 11px; font-weight: 700; color: #64748b; text-transform: uppercase; margin-bottom: 4px;">Email Address</div>
              <div style="font-family: Consolas, Monaco, monospace; font-size: 14px; font-weight: bold; color: #0f172a; word-break: break-all; -webkit-user-select: all; -moz-user-select: all; -ms-user-select: all; user-select: all; background: #f1f5f9; padding: 6px 10px; border-radius: 6px; border: 1px solid #cbd5e1; display: block;">{email}</div>
            </div>

            <div style="background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px;">
              <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                <span style="font-size: 11px; font-weight: 700; color: #64748b; text-transform: uppercase;">Temporary Password</span>
                <span style="font-size: 10px; color: #2563eb; font-weight: 600;">(Click text to select all)</span>
              </div>
              <div style="font-family: Consolas, Monaco, monospace; font-size: 15px; font-weight: bold; color: #1d4ed8; word-break: break-all; -webkit-user-select: all; -moz-user-select: all; -ms-user-select: all; user-select: all; background: #eff6ff; padding: 6px 10px; border-radius: 6px; border: 1px solid #bfdbfe; display: block;">{password}</div>
            </div>
          </div>
          
          <div style="text-align: center; margin: 28px 0;">
            <a href="{portal_url}/login" style="display: inline-block; background-color: #2563eb; color: #ffffff !important; text-decoration: none; font-weight: 600; padding: 12px 24px; border-radius: 8px; font-size: 14px;">Log In to AegisOne Portal</a>
          </div>
          
          <p style="font-size: 13px; color: #64748b; margin-bottom: 24px;">For security reasons, you will be prompted to change this temporary password upon your first login.</p>

          <div style="text-align: center; font-size: 12px; color: #94a3b8; border-top: 1px solid #f1f5f9; padding-top: 16px;">
            <p style="margin: 4px 0;">&copy; 2026 AegisOne UTM. All rights reserved.</p>
            <p style="margin: 4px 0;">This is an automated system email. Please do not reply directly to this message.</p>
          </div>
        </td>
      </tr>
    </table>
  </body>
</html>"""

    send_unified_email(
        to_email=email,
        subject="Welcome to AegisOne Enterprise Security",
        html_content=html_content,
        text_content=text_content,
        org_smtp=org_smtp,
        sender_name="AegisOne Security"
    )


@router.post("/users")
async def create_user(
    request: Request,
    req: UserCreate,
    bg_tasks: BackgroundTasks,
    force_transfer: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Create a user. Managers can only create in their own department."""
    target_dept_id = req.department_id
    
    if admin.role == Role.MANAGER.value:
        target_dept_id = admin.department_id
        if req.role in [Role.ADMIN.value, Role.SUPER_ADMIN.value]:
            raise HTTPException(status_code=403, detail="Managers cannot create admin accounts.")
            
    # Resolve target department name
    target_dept_name = "General"
    if target_dept_id:
        dept_q = select(Department).where(Department.id == target_dept_id)
        dept = (await db.execute(dept_q)).scalar_one_or_none()
        if not dept:
            # Previously fell through with target_dept_id still set to the bogus id,
            # which failed the FK constraint on insert and surfaced as a raw 500.
            raise HTTPException(status_code=400, detail=f"Department {target_dept_id} does not exist.")
        target_dept_name = dept.name

    # Check duplicates
    q = select(User).where(User.email == req.email)
    existing_user = (await db.execute(q)).scalar_one_or_none()
    if existing_user:
        if existing_user.role in [Role.ADMIN.value, Role.SUPER_ADMIN.value]:
            raise HTTPException(status_code=403, detail="This email belongs to a system administrator. Access denied.")
            
        if existing_user.organization_id != admin.organization_id:
            raise HTTPException(status_code=400, detail="This email is registered under a different organization.")
            
        if existing_user.department_id == target_dept_id:
            raise HTTPException(status_code=400, detail="User is already registered in this department.")
            
        if not force_transfer:
            return {
                "status": "exists_elsewhere",
                "department": "IT" if existing_user.department == "Information Technology" else (existing_user.department or "Another Department"),
                "message": f"This employee is already registered in the '{existing_user.department or 'another'}' department."
            }
        else:
            # Transfer existing user to target department
            existing_user.department_id = target_dept_id
            existing_user.department = target_dept_name
            # If the user is suspended or disabled, reactivate them on transfer
            existing_user.account_status = "active"
            await db.commit()
            return {"status": "success", "user_id": existing_user.id, "transferred": True}

    from api.services import license as _license
    ok, why = await _license.can_add_users(db, admin.organization_id, 1)
    if not ok:
        raise HTTPException(status_code=402, detail=why)

    new_user = User(
        organization_id=admin.organization_id,
        email=req.email,
        full_name=req.full_name,
        password_hash=hash_password(req.password),
        role=req.role,
        department_id=target_dept_id,
        department=target_dept_name,
        account_status="active"
    )
    db.add(new_user)
    await db.commit()
    
    # Fetch Org SMTP settings if available
    org_stmt = select(Organization).where(Organization.id == admin.organization_id)
    org_obj = (await db.execute(org_stmt)).scalar_one_or_none()
    org_smtp = {
        "smtp_host": getattr(org_obj, "smtp_host", None),
        "smtp_port": getattr(org_obj, "smtp_port", None),
        "smtp_user": getattr(org_obj, "smtp_user", None),
        "smtp_pass": getattr(org_obj, "smtp_pass", None)
    } if org_obj else None

    # Send email notifications — moved off the request path. send_welcome_email() is a plain
    # (synchronous) function, so FastAPI's BackgroundTasks already runs it in a thread pool;
    # calling it directly here blocked the whole event loop for the full SMTP round-trip
    # (several seconds, longer if the SMTP server is slow) on every single user created.
    req_host = request.url.hostname
    bg_tasks.add_task(
        send_welcome_email, req.email, req.full_name, req.password, target_dept_name, req.role,
        org_smtp=org_smtp, request_host=req_host, request=request,
    )

    return {"status": "success", "user_id": new_user.id}

class UserDepartmentUpdate(BaseModel):
    department_id: int | None = None

@router.put("/users/{user_id}/department")
async def update_user_department(
    user_id: int,
    req: UserDepartmentUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.ADMIN))
):
    """Update user's department."""
    q = select(User).where(User.id == user_id, User.organization_id == admin.organization_id)
    target_user = (await db.execute(q)).scalar_one_or_none()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")
        
    dept_name = None
    if req.department_id is not None:
        dept_q = select(Department).where(Department.id == req.department_id)
        dept = (await db.execute(dept_q)).scalar_one_or_none()
        if dept:
            dept_name = dept.name
            
    target_user.department_id = req.department_id
    target_user.department = dept_name
    await db.commit()
    return {"status": "success", "department_id": req.department_id, "department": dept_name}

class SmtpSettingsUpdate(BaseModel):
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str
    smtp_pass: str

@router.get("/smtp-settings")
async def get_smtp_settings(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.ADMIN))
):
    """Fetch current organization's SMTP settings."""
    org_stmt = select(Organization).where(Organization.id == admin.organization_id)
    org_obj = (await db.execute(org_stmt)).scalar_one_or_none()
    smtp_pass = getattr(org_obj, "smtp_pass", None) or os.getenv("SMTP_PASS", "")
    masked_pass = "********" if smtp_pass else ""
    return {
        "smtp_host": getattr(org_obj, "smtp_host", None) or os.getenv("SMTP_HOST", "smtp.gmail.com"),
        "smtp_port": getattr(org_obj, "smtp_port", None) or int(os.getenv("SMTP_PORT", 587)),
        "smtp_user": getattr(org_obj, "smtp_user", None) or os.getenv("SMTP_USER", ""),
        "smtp_pass": masked_pass
    }

@router.put("/smtp-settings")
async def update_smtp_settings(
    req: SmtpSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.ADMIN))
):
    """Update organization SMTP settings."""
    org_stmt = select(Organization).where(Organization.id == admin.organization_id)
    org_obj = (await db.execute(org_stmt)).scalar_one_or_none()
    if not org_obj:
        org_obj = Organization(id=admin.organization_id, name="Organization", plan="standard")
        db.add(org_obj)
        
    org_obj.smtp_host = req.smtp_host
    org_obj.smtp_port = req.smtp_port
    org_obj.smtp_user = req.smtp_user.strip()
    org_obj.smtp_pass = req.smtp_pass.replace(" ", "")
    await db.commit()
    return {"status": "success"}

@router.post("/users/{user_id}/reset-password")
@router.put("/users/{user_id}/password")
async def reset_user_password(
    user_id: int,
    bg_tasks: BackgroundTasks,
    req: ResetPasswordRequest = None,
    new_password: str = Query(None),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Force reset user password. Accepts JSON body { new_password: '...' } or query parameter."""
    actual_password = req.new_password if (req and req.new_password) else new_password
    if not actual_password:
        raise HTTPException(status_code=400, detail="new_password is required in request body or query parameter")

    admin_org_id = getattr(admin, "organization_id", None) or "org_default"
    q = select(User).where(User.id == user_id)
    if admin.role not in [Role.SUPER_ADMIN.value, Role.GLOBAL_ADMIN.value]:
        q = q.where(User.organization_id == admin_org_id)
    if admin.role == Role.MANAGER.value:
        dept_id = admin.department_id
        dept_str = admin.department
        conditions = []
        if dept_id is not None:
            conditions.append(User.department_id == dept_id)
        if dept_str:
            conditions.append(User.department == dept_str)
            
        if conditions:
            q = q.where(or_(*conditions))
        else:
            q = q.where(False)
        
    user = (await db.execute(q)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied")
        
    try:
        validate_password_strength(actual_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    user.password_hash = hash_password(actual_password)
    user.password_changed_at = datetime.utcnow()   # signs the user out everywhere
    await db.commit()

    _log.info("ADMIN password reset for %s by %s", user.email, admin.email)

    # Dispatch email notification to the user in background
    from api.database.models import Organization
    res_org = await db.execute(select(Organization).where(Organization.id == user.organization_id))
    org = res_org.scalar_one_or_none()
    
    smtp_user = (org.smtp_user if org else None) or os.getenv("SMTP_USER") or ""
    smtp_pass = (org.smtp_pass if org else None) or os.getenv("SMTP_PASS") or ""
    smtp_host = (org.smtp_host if org else None) or os.getenv("SMTP_HOST") or "smtp.gmail.com"
    smtp_port = (org.smtp_port if org else None) or os.getenv("SMTP_PORT") or 587

    if smtp_user and smtp_pass:
        # This whole send used to run inline on the request - smtplib is synchronous, so the
        # event loop (and every other in-flight request on this worker) blocked for the full
        # connect+login+send round-trip, worse if the SMTP server was slow since SMTP_SSL had no
        # timeout at all. Moved to a background task; added a timeout to the SSL branch too.
        def _send_reset_notice():
            try:
                msg = MIMEMultipart("alternative")
                msg["Subject"] = "AegisOne — Your Password Has Been Updated"
                msg["From"] = f"AegisOne Security <{smtp_user}>"
                msg["To"] = user.email

                html = f"""
                <!DOCTYPE html>
                <html>
                  <body style="font-family: 'Segoe UI', Arial, sans-serif; padding: 20px; background-color: #f8fafc; color: #1e293b;">
                    <div style="max-width: 600px; margin: 0 auto; background: white; border-radius: 12px; padding: 30px; border: 1px solid #e2e8f0;">
                      <h2 style="color: #0A5ED6; margin-top: 0;">🛡️ AegisOne Security Update</h2>
                      <p>Hello <strong>{user.full_name}</strong>,</p>
                      <p>Your AegisOne enterprise login password has been updated by an administrator.</p>
                      <div style="background-color: #f8fafc; border: 1px solid #e2e8f0; padding: 16px; border-radius: 8px; font-family: monospace; font-size: 14px; margin: 20px 0; text-align: center;">
                        <strong>Temporary Password:</strong> <span style="color: #0A5ED6; font-weight: bold; font-size: 16px;">{actual_password}</span>
                      </div>
                      <p style="color: #64748b; font-size: 13px;">For security reasons, please log in and change this temporary password immediately inside your account settings.</p>
                      <hr style="border: 0; border-top: 1px solid #f1f5f9; margin: 24px 0;" />
                      <p style="font-size: 11px; color: #94a3b8; text-align: center;">&copy; 2026 AegisOne. All rights reserved.</p>
                    </div>
                  </body>
                </html>
                """
                msg.attach(MIMEText(html, "html"))

                if int(smtp_port) == 465:
                    server = smtplib.SMTP_SSL(smtp_host, int(smtp_port), timeout=10)
                else:
                    server = smtplib.SMTP(smtp_host, int(smtp_port), timeout=10)
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                server.login(smtp_user, smtp_pass.replace(" ", ""))
                server.sendmail(smtp_user, user.email, msg.as_string())
                server.quit()
                _log.info("MAIL  password-reset notice sent to %s", user.email)
            except Exception as e:
                _log.warning("MAIL  could not send password-reset notice to %s: %s", user.email, e)

        bg_tasks.add_task(_send_reset_notice)

    return {"status": "success"}

@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Delete a user. Managers can only delete in their own department."""
    admin_org_id = getattr(admin, "organization_id", None) or "org_default"
    q = select(User).where(User.id == user_id)
    if admin.role not in [Role.SUPER_ADMIN.value, Role.GLOBAL_ADMIN.value]:
        q = q.where(User.organization_id == admin_org_id)
    if admin.role == Role.MANAGER.value:
        dept_id = admin.department_id
        dept_str = admin.department
        conditions = []
        if dept_id is not None:
            conditions.append(User.department_id == dept_id)
        if dept_str:
            conditions.append(User.department == dept_str)
            
        if conditions:
            q = q.where(or_(*conditions))
        else:
            q = q.where(False)
        
    user = (await db.execute(q)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied")
        
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
        
    # Unset manager_id in departments where this user is currently the manager
    await db.execute(
        update(Department)
        .where(Department.manager_id == user.id)
        .values(manager_id=None)
    )
        
    # Incidents this user reported must survive them (reported_by_id is NOT NULL, so the
    # ORM's default "null it out" on delete raised a 500). Hand them to the deleting admin.
    from api.database.models import Incident
    await db.execute(
        update(Incident).where(Incident.reported_by_id == user.id).values(reported_by_id=admin.id)
    )
    db.expire_all()
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()

    await db.delete(user)
    await db.commit()
    return {"status": "success"}

@router.put("/users/{user_id}/promote")
async def promote_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Promote an employee to manager. Managers can only promote in their own department."""
    admin_org_id = getattr(admin, "organization_id", None) or "org_default"
    q = select(User).where(User.id == user_id)
    if admin.role not in [Role.SUPER_ADMIN.value, Role.GLOBAL_ADMIN.value]:
        q = q.where(User.organization_id == admin_org_id)
    if admin.role == Role.MANAGER.value:
        dept_id = admin.department_id
        dept_str = admin.department
        conditions = []
        if dept_id is not None:
            conditions.append(User.department_id == dept_id)
        if dept_str:
            conditions.append(User.department == dept_str)
            
        if conditions:
            q = q.where(or_(*conditions))
        else:
            q = q.where(False)
        
    user = (await db.execute(q)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied")
        
    user.role = Role.MANAGER.value
    await db.commit()
    return {"status": "success"}

@router.put("/users/{user_id}/demote")
async def demote_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Demote a manager/admin to employee."""
    admin_org_id = getattr(admin, "organization_id", None) or "org_default"
    q = select(User).where(User.id == user_id)
    if admin.role not in [Role.SUPER_ADMIN.value, Role.GLOBAL_ADMIN.value]:
        q = q.where(User.organization_id == admin_org_id)
    if admin.role == Role.MANAGER.value:
        dept_id = admin.department_id
        dept_str = admin.department
        conditions = []
        if dept_id is not None:
            conditions.append(User.department_id == dept_id)
        if dept_str:
            conditions.append(User.department == dept_str)
            
        if conditions:
            q = q.where(or_(*conditions))
        else:
            q = q.where(False)
    user = (await db.execute(q)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied")
    user.role = Role.EMPLOYEE.value
    await db.commit()
    return {"status": "success"}

@router.put("/users/{user_id}/status")
async def update_user_status(
    user_id: int,
    status: str = Query(...),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Enable/disable a user account. Managers can only modify their own department."""
    if status not in ["active", "suspended", "disabled"]:
        raise HTTPException(status_code=400, detail="Invalid status")
        
    admin_org_id = getattr(admin, "organization_id", None) or "org_default"
    q = select(User).where(User.id == user_id)
    if admin.role not in [Role.SUPER_ADMIN.value, Role.GLOBAL_ADMIN.value]:
        q = q.where(User.organization_id == admin_org_id)
    if admin.role == Role.MANAGER.value:
        dept_id = admin.department_id
        dept_str = admin.department
        condition = None
        if dept_str:
            condition = User.department == dept_str
        elif dept_id is not None:
            condition = User.department_id == dept_id
            
        if condition is not None:
            q = q.where(condition)
        else:
            q = q.where(False)
        
    user = (await db.execute(q)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied")
        
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot disable your own account")
        
    user.account_status = status
    await db.commit()
    return {"status": "success", "account_status": status}

@router.put("/users/{user_id}/role")
async def update_user_role(
    user_id: int,
    role: str = Query(...),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.MANAGER))
):
    """Update user role. Managers can only modify their own department."""
    if role not in ["employee", "manager"]:
        raise HTTPException(status_code=400, detail="Invalid role")
        
    admin_org_id = getattr(admin, "organization_id", None) or "org_default"
    q = select(User).where(User.id == user_id)
    if admin.role not in [Role.SUPER_ADMIN.value, Role.GLOBAL_ADMIN.value]:
        q = q.where(User.organization_id == admin_org_id)
    if admin.role == Role.MANAGER.value:
        dept_id = admin.department_id
        dept_str = admin.department
        condition = None
        if dept_str:
            condition = User.department == dept_str
        elif dept_id is not None:
            condition = User.department_id == dept_id
            
        if condition is not None:
            q = q.where(condition)
        else:
            q = q.where(False)
        
    user = (await db.execute(q)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied")
        
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot modify your own role")
        
    user.role = role
    await db.commit()
    return {"status": "success", "role": role}

@router.get("/organizations")
async def get_all_organizations(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.GLOBAL_ADMIN))
):
    """Every tenant organization with REAL figures (users by role, activity, alerts). Nothing is invented:
    fields the platform does not know are simply absent."""
    from datetime import datetime, timedelta
    from api.database.models import Organization, Notification, WebsiteScan
    from api.services import license as _license
    orgs = (await db.execute(select(Organization).order_by(Organization.created_at.desc()))).scalars().all()

    role_rows = (await db.execute(select(User.organization_id, User.role, func.count(User.id))
                                  .where(User.account_status.in_(["approved", "active"])).group_by(User.organization_id, User.role))).all()
    roles: dict = {}
    for oid, role, n in role_rows:
        roles.setdefault(oid or "org_default", {})[role] = n

    since = datetime.utcnow() - timedelta(days=30)
    scan_rows = (await db.execute(select(WebsiteScan.organization_id, func.count(WebsiteScan.id))
                                  .where(WebsiteScan.created_at >= since).group_by(WebsiteScan.organization_id))).all()
    scans = {oid: n for oid, n in scan_rows}
    week = datetime.utcnow() - timedelta(days=7)
    alert_rows = (await db.execute(select(Notification.organization_id, func.count(Notification.id))
                                   .where(Notification.created_at >= week, Notification.severity.in_(["high", "critical"]))
                                   .group_by(Notification.organization_id))).all()
    alerts = {oid: n for oid, n in alert_rows}

    lic = _license.current()
    out = []
    for o in orgs:
        r = roles.get(o.id, {})
        row = {
            "id": o.id, "org_id": o.id, "name": o.name, "domain": o.domain, "plan": o.plan,
            "status": "active" if o.is_active else "suspended",
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "users_total": sum(r.values()),
            "users_by_role": {"admins": r.get("admin", 0) + r.get("super_admin", 0), "managers": r.get("manager", 0) + r.get("office_admin", 0) + r.get("department_admin", 0),
                              "employees": r.get("employee", 0)},
            "scans_30d": scans.get(o.id, 0), "high_alerts_7d": alerts.get(o.id, 0),
        }
        if o.id == lic["org_id"]:   # only this deployment's own organization has a verified license
            row["license"] = {"status": lic["status"], "valid": lic["valid"], "allowed_users": lic["allowed_users"], "expires_at": lic["expires_at"]}
        out.append(row)
    return out


class OrgCreate(BaseModel):
    name: str
    domain: str | None = None
    plan: str = "standard"


@router.post("/organizations", status_code=201)
async def create_organization(
    body: OrgCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.GLOBAL_ADMIN))
):
    """Create a tenant organization record (its first administrator is provisioned through setup)."""
    import re as _re
    from api.database.models import Organization
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Organization name is required.")
    if body.plan not in ("standard", "professional", "enterprise"):
        raise HTTPException(status_code=400, detail="plan must be standard, professional or enterprise")
    slug = _re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "org"
    org_id = slug
    n = 1
    while (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none():
        n += 1
        org_id = f"{slug}_{n}"
    db.add(Organization(id=org_id, name=name, domain=(body.domain or "").strip().lower() or None, plan=body.plan, timezone="UTC"))
    await db.commit()
    return {"id": org_id, "name": name, "plan": body.plan}


class OrgBroadcast(BaseModel):
    message: str
    severity: str = "medium"


@router.post("/organizations/{org_id}/broadcast")
async def broadcast_to_org_admins(
    org_id: str,
    body: OrgBroadcast,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.GLOBAL_ADMIN))
):
    """Send a platform notice to every administrator of one organization (appears in their dashboard bell)."""
    from api.database.models import Organization, Notification
    if not (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Organization not found")
    msg = body.message.strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Message is required.")
    admins = (await db.execute(select(User).where(User.organization_id == org_id, User.role.in_(["admin", "super_admin"]),
                                                  User.account_status.in_(["approved", "active"])))).scalars().all()
    for a in admins:
        db.add(Notification(organization_id=org_id, user_id=a.id, kind="platform_notice",
                            severity=body.severity if body.severity in ("low", "medium", "high", "critical") else "medium",
                            title="Notice from the AegisOne platform team", body=msg[:2000], link=None))
    await db.commit()
    return {"status": "sent", "recipients": len(admins)}


@router.put("/organizations/{org_id}/status")
async def update_organization_status(
    org_id: str,
    status: str = Query(...),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.GLOBAL_ADMIN))
):
    """Update organization status in local PostgreSQL database."""
    from api.database.models import Organization
    res = await db.execute(select(Organization).where(Organization.id == org_id))
    org = res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    
    org.is_active = (status == "active")
    await db.commit()
    return {"status": "success", "org_status": status}

@router.delete("/organizations/{org_id}")
async def delete_organization(
    org_id: str,
    confirm: str = Query("", description="Must equal the organization id"),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role(Role.GLOBAL_ADMIN))
):
    """Delete an organization and (through database cascades) its data. Irreversible, so the caller must
    repeat the organization id in `confirm`, and an administrator cannot delete their own organization."""
    from api.database.models import Organization
    res = await db.execute(select(Organization).where(Organization.id == org_id))
    org = res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if confirm != org_id:
        raise HTTPException(status_code=400, detail="Confirmation does not match the organization id.")
    if org_id == (admin.organization_id or "org_default"):
        raise HTTPException(status_code=400, detail="You cannot delete the organization you are signed in to.")
    
    await db.delete(org)
    await db.commit()
    return {"status": "success"}

class SmtpUpdateReq(BaseModel):
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_pass: str

#
# NOTE: a second /smtp-settings GET+PUT pair used to be defined here, duplicating the one
# near the top of this file. FastAPI only ever dispatches to the first route it matches, so
# this second copy was permanently dead code - worse, the dead GET version returned the raw
# unmasked smtp_pass (the live version correctly masks it as "********"). Removed rather than
# risk a future edit landing in the unreachable copy.
