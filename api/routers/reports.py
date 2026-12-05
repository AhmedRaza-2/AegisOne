"""
AegisOne API — Employee Reporting Router (Phase 1)
=================================================
Allows employees to report incorrect detections, false positives, false negatives,
phishing, or benign findings. Correlates employee feedback into Incident records
scoped strictly by organization.
"""
import uuid
import logging
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, text
import hashlib

from api.database.db import get_db
from api.database.models import User, Incident, IncidentReport, AuditLog
from api.database.schemas import EmployeeReportCreate, IncidentReportResponse
from api.dependencies import get_current_user
from api.services.evidence import build_report_evidence
from api.services.alerts import raise_alert, fire_and_forget

logger = logging.getLogger("aegisone.reports")

router = APIRouter(prefix="/reports", tags=["Employee Reporting"])


@router.post("", response_model=IncidentReportResponse, status_code=status.HTTP_201_CREATED)
async def submit_report(
    payload: EmployeeReportCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Employee submits feedback for a detection or security event.
    Automatically correlates with an Incident within the user's organization.
    """
    if not current_user.id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to submit security reports."
        )

    org_id = current_user.organization_id or "org_default"

    # A reported phishing SIMULATION is the behaviour we want: thank the employee, record it, no incident.
    import re as _re
    _m = _re.search(r"/sim/([A-Za-z0-9_-]{20,64})", f"{payload.target_ref or ''} {payload.user_notes or ''}")
    if _m:
        from api.database.models import SimulationTarget
        _t = (await db.execute(select(SimulationTarget).where(SimulationTarget.token == _m.group(1),
                                                              SimulationTarget.user_id == current_user.id))).scalar_one_or_none()
        if _t:
            if not _t.reported_at:
                _t.reported_at = datetime.utcnow()
                await db.commit()
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=200, content={
                "simulation": True,
                "message": "Great catch! This was a phishing exercise set by your organisation, and reporting it is exactly the right move."})

    report_id = f"REP-{uuid.uuid4().hex[:8].upper()}"
    target_ref = payload.target_ref or payload.scan_id or payload.event_id or "Unknown Target"
    evidence = await build_report_evidence(db, org_id, payload.scan_id, payload.evidence, target_ref, payload.risk_score)

    # A pasted e-mail / message is kept (redacted, clipped) so that when an admin verifies the report it
    # can become a training example for the organisation's e-mail/text detector (routers/incidents.py
    # reads evidence["subject"/"body"]). Before this, no client path ever stored the message, so the
    # e-mail model could never collect usable examples. Only for message reports; never for pages.
    if (payload.target_type or "").lower() in ("email", "text") and isinstance(payload.evidence, dict):
        from api.services.redaction import redact_text
        for key, limit in (("subject", 300), ("body", 4000), ("sender", 200)):
            val = payload.evidence.get(key)
            if isinstance(val, str) and val.strip():
                evidence[key] = (redact_text(val.strip()) or "")[:limit]

    # Correlation check: look for an existing OPEN or INVESTIGATING incident in the same org with matching reference
    existing_incident = None
    if target_ref and target_ref != "Unknown Target":
        # Serialize concurrent reports on the same target so simultaneous submissions
        # join one incident instead of each creating their own.
        lock_key = int.from_bytes(hashlib.sha256(f"{org_id}|{target_ref}".encode()).digest()[:8], "big", signed=True)
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})
        query = (
            select(Incident)
            .where(
                Incident.organization_id == org_id,
                Incident.status.in_(["open", "investigating", "escalated"]),
                Incident.detection_event_ref == target_ref
            )
            .order_by(Incident.created_at.asc())
        )
        result = await db.execute(query)
        existing_incident = result.scalars().first()

    new_incident = False
    if not existing_incident:
        new_incident = True
        incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
        severity = "high" if (payload.risk_score and payload.risk_score >= 75) else ("medium" if (payload.risk_score and payload.risk_score >= 40) else "low")
        
        incident = Incident(
            incident_id=incident_id,
            organization_id=org_id,
            reported_by_id=current_user.id,
            severity=severity,
            status="open",
            report_type=payload.report_type,
            detection_event_ref=target_ref,
            model_version=payload.model_version,
            predicted_class=payload.predicted_class,
            risk_score=payload.risk_score,
            notes=payload.user_notes,
            evidence=evidence,
        )
        db.add(incident)
        await db.flush()  # get incident.id
        existing_incident = incident

    # Create IncidentReport
    report = IncidentReport(
        report_id=report_id,
        incident_id=existing_incident.id,
        user_id=current_user.id,
        organization_id=org_id,
        department_id=current_user.department_id,
        report_type=payload.report_type,
        target_type=payload.target_type,
        target_ref=target_ref,
        scan_id=payload.scan_id,
        event_id=payload.event_id,
        model_version=payload.model_version,
        predicted_class=payload.predicted_class,
        risk_score=payload.risk_score,
        user_notes=payload.user_notes,
        status="submitted",
        evidence=evidence,
    )
    db.add(report)

    # Audit log
    audit_entry = AuditLog(
        organization_id=org_id,
        actor_email=current_user.email,
        action="REPORT_SUBMITTED",
        module="reporting",
        target=f"Report {report_id} -> Incident {existing_incident.incident_id or existing_incident.id}",
        result="success",
        ip_address="127.0.0.1"
    )
    db.add(audit_entry)

    await db.commit()
    await db.refresh(report)

    if new_incident and existing_incident.severity in ("high", "critical") and payload.report_type != "false_positive":
        fire_and_forget(raise_alert(
            org_id, kind="new_incident", severity=existing_incident.severity,
            title=f"New {existing_incident.severity}-severity incident {existing_incident.incident_id}",
            body=f"{current_user.full_name or current_user.email} reported: {target_ref[:200]}",
            link="/dashboard/admin/incidents", dedupe_key=f"new:{existing_incident.incident_id}",
            event_payload={"incident_id": existing_incident.incident_id}))

    logger.info(f"Report {report_id} submitted by {current_user.email} (Org: {org_id})")
    return report


@router.get("/my-reports", response_model=List[IncidentReportResponse])
async def get_my_reports(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Allows employee to view the status of their own submitted reports.
    Strictly isolated to current_user.id.
    """
    if not current_user.id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required."
        )

    query = (
        select(IncidentReport)
        .where(
            IncidentReport.user_id == current_user.id,
            IncidentReport.organization_id == (current_user.organization_id or "org_default")
        )
        .order_by(IncidentReport.created_at.desc())
    )
    result = await db.execute(query)
    return result.scalars().all()
