import asyncio
import logging as _logging
import os
import smtplib
import uuid
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, HTTPException, BackgroundTasks, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import delete, update
from api.database.db import get_db
from api.database.models import User, Organization, Department, SetupSession
from api.auth.password import hash_password
from api.auth.roles import require_role, Role
from api.services.email_service import send_unified_email, get_dynamic_dashboard_url

_log = _logging.getLogger("aegisone.setup")

router = APIRouter(
    prefix="/setup",
    tags=["setup"]
)

# Every endpoint below manages an organization's structure/users/telemetry and is only ever
# called from the admin dashboard, which already holds a real JWT by the time the wizard runs
# (RegisterPage bootstraps the first admin via /auth/send-admin-credentials, logs them in, and
# only THEN sends them into this wizard - see session.ts::installAuthFetch, which attaches
# "Authorization: Bearer <token>" to every API call automatically). So these require an actual
# authenticated admin instead of a shared setup-key header, which is both stronger (can't be
# guessed/leaked as a static string) and removes the need to distribute a secret at all.
_require_admin = require_role(Role.ADMIN)


def _admin_org(user) -> str:
    return getattr(user, "organization_id", None) or "org_default"


def _org_for(user, org_id: Optional[str]) -> str:
    """The wizard still sends the placeholder 'org_default'; that means "my organization"."""
    if not org_id or (org_id == "org_default" and getattr(user, "role", "") != "global_admin"):
        return _admin_org(user)
    return org_id


def _check_org_access(user, org_id: str) -> None:
    """An admin may only manage their own organization (global_admin may manage any)."""
    if getattr(user, "role", "") == "global_admin":
        return
    if org_id != _admin_org(user):
        raise HTTPException(status_code=403, detail="You can only manage your own organization")


# In-memory store of per-email dispatch results, keyed by run_id.
# Used by the frontend to poll real delivery status instead of assuming success.
_email_dispatch_results: Dict[str, Dict] = {}

class Employee(BaseModel):
    firstName: str
    lastName: str
    email: str
    departmentCode: str
    role: str
    designation: Optional[str] = None
    generatedPassword: Optional[str] = None

class SetupExecuteRequest(BaseModel):
    employees: List[Employee]
    orgId: Optional[str] = "org_default"
    smtpUser: Optional[str] = None
    smtpPass: Optional[str] = None
    smtpHost: Optional[str] = None
    smtpPort: Optional[int] = None
    serverHost: Optional[str] = None  # IP/domain entered in the setup wizard (e.g. "192.168.1.50")


class DepartmentItem(BaseModel):
    id: Optional[str] = None
    name: str
    code: str
    managerEmail: Optional[str] = None


class OrgStructureSaveRequest(BaseModel):
    orgId: str
    orgName: Optional[str] = None
    departmentCount: Optional[int] = None
    departments: List[DepartmentItem] = []
    employees: List[Employee]


class BulkReassignRequest(BaseModel):
    employeeIds: List[str]
    targetDepartmentCode: str

class MergeDepartmentRequest(BaseModel):
    sourceDeptCode: str
    targetDeptCode: str

class OrgStructureResponse(BaseModel):
    orgId: str
    orgName: str
    departments: List[Dict[str, Any]]
    employees: List[Dict[str, Any]]

class SmtpTestRequest(BaseModel):
    smtpUser: str
    smtpPass: str
    smtpHost: str = "smtp.gmail.com"
    smtpPort: int = 587

class SetupSessionSaveRequest(BaseModel):
    sessionId: str
    state: dict

def send_welcome_email(employee: Employee, smtp_user: str, smtp_pass: str, smtp_host: str = "smtp.gmail.com", smtp_port: int = 587, dashboard_url: str = "http://localhost:3002"):
    """
    Sends a formatted Welcome Email to the user with their credentials using unified MIME.
    """
    try:
        role_display = "Administrator" if employee.role.lower() == "admin" else employee.role.title()
        dept_display = "IT" if employee.departmentCode == "Information Technology" else employee.departmentCode
        subject = "Welcome to AegisOne — Complete Your Account Setup"

        text_content = f"""Hello {employee.firstName},

Welcome to AegisOne Unified Threat Management!

Your enterprise account has been provisioned. Below are your login credentials:

Role: {role_display}
Department: {dept_display}
Email: {employee.email}
Temporary Password: {employee.generatedPassword}

Log in to your AegisOne Portal at: {dashboard_url}/login

Security Note: For security reasons, please change your temporary password immediately after logging in.

Best regards,
AegisOne Security Team
"""

        html = f"""<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
    <style>
      body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; color: #1e293b; margin: 0; padding: 20px; }}
      .container {{ max-width: 600px; margin: 0 auto; background: #ffffff; border-radius: 12px; padding: 36px; border: 1px solid #e2e8f0; }}
      .header {{ text-align: center; padding-bottom: 24px; border-bottom: 1px solid #f1f5f9; }}
      .logo {{ font-size: 24px; font-weight: bold; color: #0A5ED6; }}
      .title {{ font-size: 20px; font-weight: 700; color: #0f172a; margin-top: 20px; margin-bottom: 8px; }}
      .badge {{ display: inline-block; background: #eff6ff; color: #1d4ed8; font-size: 11px; font-weight: 700; padding: 4px 10px; border-radius: 20px; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 16px; }}
      .credentials-box {{ background-color: #f8fafc; border: 1px solid #e2e8f0; padding: 20px; border-radius: 8px; font-size: 14px; margin: 24px 0; }}
      .btn-container {{ text-align: center; margin: 32px 0; }}
      .btn {{ background-color: #0A5ED6; color: #ffffff !important; padding: 14px 32px; border-radius: 8px; font-weight: 600; text-decoration: none; display: inline-block; font-size: 15px; }}
      .security-note {{ background-color: #f0f9ff; border-left: 4px solid #0284c7; padding: 16px; border-radius: 4px; font-size: 13px; color: #0369a1; margin: 24px 0; }}
      .footer {{ text-align: center; margin-top: 32px; padding-top: 20px; border-top: 1px solid #f1f5f9; font-size: 12px; color: #94a3b8; }}
    </style>
  </head>
  <body>
    <div class="container">
      <div class="header">
        <div class="logo">🛡️ AegisOne</div>
      </div>
      <h2 class="title">Welcome, {employee.firstName}!</h2>
      <div class="badge">{role_display} | {dept_display}</div>
      <p style="font-size: 15px; color: #475569; line-height: 1.6;">
        Your enterprise account for <strong>AegisOne Unified Threat Management</strong> has been provisioned.
        Here are your login credentials:
      </p>
      
      <div class="credentials-box" style="background-color: #f8fafc; border: 1px solid #e2e8f0; border-left: 4px solid #0A5ED6; padding: 22px; border-radius: 10px; font-size: 14px; margin: 24px 0;">
        <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; color: #64748b; margin-bottom: 16px;">ACCOUNT CREDENTIALS</div>
        
        <div style="background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 16px; margin-bottom: 12px;">
          <div style="font-size: 11px; font-weight: 700; color: #64748b; text-transform: uppercase; margin-bottom: 6px;">Email Address</div>
          <div style="font-family: Consolas, Monaco, monospace; font-size: 14px; font-weight: bold; color: #0f172a; word-break: break-all; -webkit-user-select: all; -moz-user-select: all; -ms-user-select: all; user-select: all; background: #f1f5f9; padding: 8px 12px; border-radius: 6px; border: 1px solid #cbd5e1; display: block;">{employee.email}</div>
        </div>

        <div style="background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 16px;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
            <span style="font-size: 11px; font-weight: 700; color: #64748b; text-transform: uppercase;">Temporary Password</span>
            <span style="font-size: 10px; color: #2563eb; font-weight: 600;">(Click text to select all)</span>
          </div>
          <div style="font-family: Consolas, Monaco, monospace; font-size: 15px; font-weight: bold; color: #1d4ed8; word-break: break-all; -webkit-user-select: all; -moz-user-select: all; -ms-user-select: all; user-select: all; background: #eff6ff; padding: 8px 12px; border-radius: 6px; border: 1px solid #bfdbfe; display: block;">{employee.generatedPassword}</div>
        </div>
      </div>

      <div class="security-note">
        <strong>Security note:</strong> For security reasons, please change this temporary password immediately after logging in from your account settings.
      </div>
      
      <div class="btn-container">
        <a href="{dashboard_url}/login" class="btn">Log In to AegisOne</a>
      </div>
      
      <p style="font-size: 13px; color: #475569;">If you need assistance, contact your IT Administrator.</p>
      <div class="footer">
        <p>&copy; 2026 AegisOne Unified Threat Management. All rights reserved.</p>
        <p>This is an automated administrative message. Please do not reply to this email.</p>
      </div>
    </div>
  </body>
</html>"""

        org_smtp = {
            "smtp_user": smtp_user,
            "smtp_pass": smtp_pass,
            "smtp_host": smtp_host,
            "smtp_port": smtp_port,
        }
        res = send_unified_email(
            to_email=employee.email,
            subject=subject,
            html_content=html,
            text_content=text_content,
            org_smtp=org_smtp,
            sender_name="AegisOne Security"
        )
        return {"email": employee.email, "sent": res["sent"], "error": res["error"]}
    except Exception as e:
        _log.warning("SETUP could not email %s: %s", employee.email, e)
        return {"email": employee.email, "sent": False, "error": str(e)}

def background_email_task(run_id: str, employees: List[Employee],
                          smtp_user_override: Optional[str] = None,
                          smtp_pass_override: Optional[str] = None,
                          smtp_host_override: Optional[str] = None,
                          smtp_port_override: Optional[int] = None,
                          request: Optional[Request] = None,
                          server_host: Optional[str] = None):
    # Credentials come from the setup page first, then fall back to environment.
    smtp_user = (smtp_user_override or os.getenv("SMTP_USER") or "").strip()
    smtp_pass = (smtp_pass_override or os.getenv("SMTP_PASS") or "").replace(" ", "")
    smtp_host = smtp_host_override or os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = smtp_port_override or int(os.getenv("SMTP_PORT", "587"))

    # Priority: explicit serverHost from setup form > request host header > env vars > localhost
    if server_host and server_host.strip() not in ["", "localhost", "127.0.0.1", "0.0.0.0"]:
        dashboard_url = f"http://{server_host.strip()}:3002"
    else:
        dashboard_url = get_dynamic_dashboard_url(request)

    if not smtp_user or not smtp_pass:
        msg = "SMTP credentials (SMTP_USER, SMTP_PASS) are missing. Emails cannot be sent."
        _log.error("SETUP %s", msg)
        _email_dispatch_results[run_id] = {
            "done": True,
            "results": [{"email": emp.email, "sent": False, "error": msg} for emp in employees],
        }
        return

    _log.info("SETUP sending welcome emails to %d people", len(employees))
    results = []
    for emp in employees:
        results.append(send_welcome_email(emp, smtp_user, smtp_pass, smtp_host, smtp_port, dashboard_url))
    _email_dispatch_results[run_id] = {"done": True, "results": results}



async def _get_or_create_org(db: AsyncSession, org_id: str, org_name: Optional[str] = None) -> Organization:
    org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalars().first()
    if not org:
        org = Organization(id=org_id, name=org_name or org_id, domain=None, plan="standard", timezone="UTC")
        db.add(org)
        await db.flush()
    elif org_name and org.name != org_name:
        org.name = org_name
    return org


def _dept_code_from_name(name: str) -> str:
    tokens = [t for t in name.replace("/", " ").replace("-", " ").split() if t]
    if not tokens:
        return "GEN"
    if len(tokens) == 1:
        return tokens[0][:4].upper()
    return "".join(token[0] for token in tokens[:4]).upper()


@router.get("/structure/{org_id}", response_model=OrgStructureResponse)
async def get_structure(org_id: str, db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    org_id = _org_for(admin, org_id)
    _check_org_access(admin, org_id)
    org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalars().first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    departments = (await db.execute(
        select(Department, User.full_name, User.email).join(User, Department.manager_id == User.id, isouter=True).where(Department.organization_id == org_id)
    )).all()

    users = (await db.execute(select(User).where(User.organization_id == org_id))).scalars().all()

    return {
        "orgId": org.id,
        "orgName": org.name,
        "departments": [
            {
                "id": d.Department.id,
                "name": d.Department.name,
                "code": d.Department.code or _dept_code_from_name(d.Department.name),
                "managerId": d.Department.manager_id,
                "managerName": d.full_name,
                "managerEmail": d.email,
            } for d in departments
        ],
        "employees": [
            {
                "id": u.id,
                "email": u.email,
                "name": u.full_name,
                "role": u.role,
                "departmentId": u.department_id,
                "department": u.department,
            } for u in users
        ],
    }


@router.post("/structure/save")
async def save_structure(request: OrgStructureSaveRequest, db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    request.orgId = _org_for(admin, request.orgId)
    _check_org_access(admin, request.orgId)
    org = await _get_or_create_org(db, request.orgId, request.orgName)

    existing_departments = (await db.execute(select(Department).where(Department.organization_id == org.id))).scalars().all()
    existing_by_name = {d.name.lower(): d for d in existing_departments}
    existing_users = (await db.execute(select(User).where(User.organization_id == org.id))).scalars().all()
    users_by_email = {u.email.lower(): u for u in existing_users}

    dept_map: dict[str, Department] = {}
    for dept in request.departments:
        dept_row = existing_by_name.get(dept.name.lower())
        if not dept_row:
            dept_row = Department(organization_id=org.id, name=dept.name, code=dept.code, manager_id=None)
            db.add(dept_row)
            await db.flush()
        else:
            dept_row.name = dept.name
            dept_row.code = dept.code
        dept_map[dept.code.upper()] = dept_row

    for emp in request.employees:
        if emp.role.lower() == "admin":
            dept_row = None
        else:
            dept_row = dept_map.get(emp.departmentCode.upper())
        user = users_by_email.get(emp.email.lower())
        if not user:
            # hash_password is bcrypt (~200-300ms of CPU each); run in a worker thread so this
            # loop doesn't freeze the whole server for the duration of every employee in a batch.
            user = User(
                email=emp.email,
                password_hash=await asyncio.to_thread(hash_password, emp.generatedPassword or uuid.uuid4().hex),
                full_name=f"{emp.firstName} {emp.lastName}",
                role=emp.role.lower(),
                department=dept_row.name if dept_row else "General",
                department_id=dept_row.id if dept_row else None,
                account_status="approved",
                organization_id=org.id,
            )
            db.add(user)
            await db.flush()
            users_by_email[emp.email.lower()] = user
        else:
            user.full_name = f"{emp.firstName} {emp.lastName}"
            user.role = emp.role.lower()
            user.department = dept_row.name if dept_row else "General"
            user.department_id = dept_row.id if dept_row else None
            user.account_status = "approved"

    for dept in request.departments:
        dept_row = dept_map.get(dept.code.upper())
        if dept_row and dept.managerEmail:
            mgr = users_by_email.get(dept.managerEmail.lower())
            if mgr:
                dept_row.manager_id = mgr.id

    await db.commit()
    return {"status": "success", "orgId": org.id}

@router.post("/structure/bulk-reassign")
async def bulk_reassign(request: BulkReassignRequest, db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    """Bulk reassigns users to a new department (within the admin's own organization)."""
    org_id = _admin_org(admin)
    target_code = request.targetDepartmentCode.upper()
    dept = None
    if target_code and target_code != "NONE":
        dept = (await db.execute(select(Department).where(Department.code == target_code, Department.organization_id == org_id))).scalars().first()
        if not dept:
            raise HTTPException(status_code=404, detail="Target department not found")
            
    await db.execute(
        update(User)
        .where(User.id.in_(request.employeeIds), User.organization_id == org_id)
        .values(
            department_id=dept.id if dept else None,
            department=dept.name if dept else "General"
        )
    )
    await db.commit()
    return {"status": "success", "reassigned_count": len(request.employeeIds)}

@router.post("/structure/merge")
async def merge_departments(request: MergeDepartmentRequest, db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    """Merges source department into target department, moving all users."""
    org_id = _admin_org(admin)
    src_code = request.sourceDeptCode.upper()
    tgt_code = request.targetDeptCode.upper()
    
    src_dept = (await db.execute(select(Department).where(Department.code == src_code, Department.organization_id == org_id))).scalars().first()
    if not src_dept:
        raise HTTPException(status_code=404, detail="Source department not found")
        
    tgt_dept = (await db.execute(select(Department).where(Department.code == tgt_code, Department.organization_id == org_id))).scalars().first()
    if not tgt_dept:
        raise HTTPException(status_code=404, detail="Target department not found")

    await db.execute(
        update(User)
        .where(User.department_id == src_dept.id)
        .values(department_id=tgt_dept.id, department=tgt_dept.name)
    )
    
    await db.execute(delete(Department).where(Department.id == src_dept.id))
    await db.commit()
    return {"status": "success"}


@router.get("/email-status/{run_id}", dependencies=[Depends(_require_admin)])
async def email_status(run_id: str):
    """
    Returns the per-email delivery results for a setup/execute run.
    The /execute endpoint dispatches emails in the background, so the UI
    polls this endpoint to reflect the real send/fail status.
    """
    entry = _email_dispatch_results.get(run_id)
    if entry is None:
        return {"run_id": run_id, "done": False, "results": []}
    return {"run_id": run_id, "done": entry["done"], "results": entry["results"]}

@router.post("/execute")
async def execute_setup(body: SetupExecuteRequest, http_request: Request, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    """
    Executes the final setup steps:
    1. Saves employees to DB with hashed passwords.
    2. Dispatches Welcome Emails via background task.
    """

    # Alias body to request for all existing references below
    request = body
    request.orgId = _org_for(admin, request.orgId)
    _check_org_access(admin, request.orgId)

    # Licensed seat limit: count the accounts this run would add
    from api.services import license as _license
    existing_emails = {e.lower() for (e,) in (await db.execute(select(User.email).where(User.organization_id == request.orgId))).all()}
    new_accounts = len({e.email.lower() for e in request.employees} - existing_emails)
    ok_seats, why_seats = await _license.can_add_users(db, request.orgId, new_accounts)
    if not ok_seats:
        raise HTTPException(status_code=402, detail=why_seats)

    # Save employees/admins to DB
    emails_to_send = []
    try:
        import secrets
        import string

        for emp in request.employees:
            stmt = select(User).where(User.email == emp.email)
            result = await db.execute(stmt)
            existing = result.scalars().first()
            dept_val = None if emp.role.lower() == "admin" else emp.departmentCode
            
            # Generate a secure 10-character temporary password if not provided
            if not emp.generatedPassword:
                random_digits = ''.join(secrets.choice(string.digits) for _ in range(4))
                emp.generatedPassword = f"AegisPass{random_digits}!"
            
            pwd_raw = emp.generatedPassword
            # Same reasoning as the hash in save_structure() above: bcrypt is CPU-bound, run it
            # off the event loop so a big employee batch doesn't freeze the whole server.
            hashed_pwd = await asyncio.to_thread(hash_password, pwd_raw)
            
            if existing and (existing.organization_id or "org_default") != request.orgId:
                # Never overwrite (or reset the password of) an account that belongs to another organization.
                raise HTTPException(status_code=409, detail=f"{emp.email} already belongs to another organization")
            if not existing:
                db_user = User(
                    email=emp.email,
                    password_hash=hashed_pwd,
                    full_name=f"{emp.firstName} {emp.lastName}",
                    role=emp.role.lower(),
                    department=dept_val,
                    account_status="approved",
                    organization_id=request.orgId or "org_default"
                )
                db.add(db_user)
                emails_to_send.append(emp)
            elif (existing.role or "").lower() in ("admin", "super_admin", "global_admin"):
                # A roster row must never demote an administrator or reset their password
                # (e.g. the admin's own address listed again as an employee).
                continue
            else:
                # Update user info and set password
                existing.full_name = f"{emp.firstName} {emp.lastName}"
                existing.role = emp.role.lower()
                existing.department = dept_val
                existing.account_status = "approved"
                existing.password_hash = hashed_pwd
                emails_to_send.append(emp)

        # Persistent Organization SMTP storage
        org_id_val = request.orgId or "org_default"
        # No name here: passing one renamed the customer's organisation (set by /structure/save) on every run.
        org = await _get_or_create_org(db, org_id_val)

        for target_org in [org]:
            if request.smtpHost:
                target_org.smtp_host = request.smtpHost
            if request.smtpPort:
                target_org.smtp_port = request.smtpPort
            if request.smtpUser:
                target_org.smtp_user = request.smtpUser.strip()
            if request.smtpPass:
                target_org.smtp_pass = request.smtpPass.replace(" ", "")

        # Departments are merged, never rebuilt: adding one person (the admin "Add user" flow also calls this
        # endpoint) must not delete the organization's departments or unlink everyone else from theirs.
        existing_depts = (await db.execute(select(Department).where(Department.organization_id == org_id_val))).scalars().all()
        by_key: dict[str, Department] = {}
        for d in existing_depts:
            by_key[(d.code or "").upper()] = d
            by_key.setdefault((d.name or "").upper(), d)
        dept_rows: dict[str, Department] = {}
        dept_names: dict[str, str] = {}
        for emp in request.employees:
            if emp.role.lower() == "admin":
                continue
            dept_code = (emp.departmentCode or "GENERAL").upper()
            if dept_code not in dept_rows:
                dept = by_key.get(dept_code)
                if dept is None:
                    dept_name = dept_code if dept_code != "IT" else "Information Technology"
                    if dept_code == "HR":
                        dept_name = "Human Resources"
                    elif dept_code == "FIN":
                        dept_name = "Finance"
                    dept = Department(organization_id=org_id_val, name=dept_name, code=dept_code, manager_id=None)
                    db.add(dept)
                    await db.flush()
                    by_key[dept_code] = dept
                dept_rows[dept_code] = dept
                dept_names[dept_code] = dept.name

        for emp in request.employees:
            if emp.role.lower() == "admin":
                continue
            user = (await db.execute(select(User).where(User.email == emp.email))).scalars().first()
            if user:
                dept = dept_rows.get((emp.departmentCode or "GENERAL").upper())
                user.department_id = dept.id if dept else None
                user.department = dept_names.get((emp.departmentCode or "GENERAL").upper(), emp.departmentCode)
        await db.commit()
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        _log.error("SETUP could not save users: %s", e)
        raise HTTPException(status_code=500, detail="Database write failed")
    
    # The address typed in the setup wizard becomes the server address (Admin -> Settings -> Server Address)
    from api.services import server_address as _sa
    if request.serverHost and request.serverHost.strip() not in ("", "localhost", "127.0.0.1", "0.0.0.0"):
        try:
            await _sa.save(db, request.serverHost)
        except Exception as e:
            await db.rollback()
            _log.warning("SETUP server address not saved: %s", e)

    # 2. We schedule the email sending to happen in the background so the UI doesn't hang.
    run_id = uuid.uuid4().hex
    _email_dispatch_results[run_id] = {"done": False, "results": []}
    background_tasks.add_task(
        background_email_task,
        run_id,
        emails_to_send,
        request.smtpUser,
        request.smtpPass,
        request.smtpHost,
        request.smtpPort,
        http_request,         # FastAPI Request object — for host-header fallback
        request.serverHost,   # Explicit IP/domain from the setup wizard form
    )
    
    # Generate a fresh valid access token for the admin session to avoid 401 unauthorized errors on redirect
    admin_user = (await db.execute(select(User).where(User.id == admin.id))).scalars().first()
    admin_email = admin_user.email if admin_user else admin.email
    
    from api.auth.jwt_handler import create_access_token, create_refresh_token
    fresh_token = create_access_token(data={"sub": admin_email, "role": "admin"})
    fresh_refresh = create_refresh_token(data={"sub": admin_email, "role": "admin"})

    return {
        "status": "success",
        "run_id": run_id,
        "access_token": fresh_token,
        "refresh_token": fresh_refresh,
        "admin_email": admin_email,
        "message": f"Setup executed. {len(request.employees)} users processed, {len(emails_to_send)} emails dispatching in background."
    }

@router.get("/dispatch-status/{run_id}", dependencies=[Depends(_require_admin)])
async def get_dispatch_status(run_id: str):
    """Retrieves real-time progress and status of background email dispatch."""
    if run_id not in _email_dispatch_results:
        return {"done": False, "results": [], "message": "Dispatch run_id pending or not found"}
    return _email_dispatch_results[run_id]

def _test_smtp_sync(host: str, port: int, user: str, password: str) -> None:
    if int(port) == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=10)
    else:
        server = smtplib.SMTP(host, port, timeout=10)
        server.ehlo()
        server.starttls()
        server.ehlo()
    server.login(user, password)
    server.quit()


@router.post("/smtp/test", dependencies=[Depends(_require_admin)])
async def test_smtp(request: SmtpTestRequest):
    """Test SMTP connection without sending an email.

    Unlike the other SMTP call sites in this codebase, this one has to report success/failure
    back in the response itself, so it can't just be handed to BackgroundTasks - it still needs
    to block, just not the whole event loop while it does: asyncio.to_thread() runs the
    synchronous smtplib work on a worker thread so other requests keep being served while this
    one waits. (SMTP_SSL also had no timeout before - added one, matching the other branch.)"""
    try:
        await asyncio.to_thread(_test_smtp_sync, request.smtpHost, request.smtpPort, request.smtpUser, request.smtpPass)
        return {"status": "success", "message": "SMTP connection successful."}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"SMTP Error: {str(e)}")

@router.post("/session")
async def save_session(request: SetupSessionSaveRequest, db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    """Saves the current setup wizard state as a draft."""
    session_id = f"{_admin_org(admin)}:{request.sessionId}"[:64]
    session = (await db.execute(select(SetupSession).where(SetupSession.id == session_id))).scalars().first()
    if session:
        session.state_json = request.state
    else:
        session = SetupSession(id=session_id, state_json=request.state)
        db.add(session)
    await db.commit()
    return {"status": "success"}

@router.get("/session/{session_id}")
async def get_session(session_id: str, db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    """Retrieves a saved setup wizard state."""
    session_id = f"{_admin_org(admin)}:{session_id}"[:64]
    session = (await db.execute(select(SetupSession).where(SetupSession.id == session_id))).scalars().first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "success", "state": session.state_json}


@router.post("/reset-organization")
async def reset_organization(db: AsyncSession = Depends(get_db), admin=Depends(_require_admin)):
    """Hard reset of the CALLER'S organization only: purges its non-admin accounts, departments, security telemetry,
    incidents and reports, notifications, awareness campaigns and the training examples built from those reports.
    Kept on purpose: audit log, security policies (block/allow lists), integrations, and trained model versions
    (an admin can revert those to base on the AI Models page)."""
    org_id = _admin_org(admin)
    try:
        from api.database.models import (
            WebsiteScan, SecurityEvent, DownloadEvent, CredentialEvent,
            ManualScan, LoginHistory, Device,
            EmailSecurityEvent, ThreatReport, DashboardStatistic,
            OrganizationAnalyticsState, HoverScan
        )
        from api.database.models import (
            TrainingCandidate, Incident, Notification, XAIReport,
            SimulationCampaign, SimulationTarget, TrainingAssignment,
        )
        # 1. Org-scoped telemetry / analytics (every table below carries organization_id).
        # Training examples go BEFORE incidents: their incident link is ON DELETE SET NULL, so they used to
        # survive the reset and feed the next retrain with data about people the reset had just deleted.
        # Deleting an incident cascades to its incident_reports in the database.
        for model in (TrainingCandidate, Incident, Notification, XAIReport,
                      SimulationTarget, SimulationCampaign, TrainingAssignment,
                      WebsiteScan, SecurityEvent, DownloadEvent, CredentialEvent, ManualScan,
                      EmailSecurityEvent, HoverScan, ThreatReport, DashboardStatistic,
                      OrganizationAnalyticsState, Device):
            if hasattr(model, "organization_id"):
                await db.execute(delete(model).where(model.organization_id == org_id))

        # 2. Login history has no org column - scope through this org's users
        org_user_ids = select(User.id).where(User.organization_id == org_id)
        if hasattr(LoginHistory, "user_id"):
            await db.execute(delete(LoginHistory).where(LoginHistory.user_id.in_(org_user_ids)))

        # 3. This org's wizard drafts only (ids are namespaced "<org>:<session>")
        await db.execute(delete(SetupSession).where(SetupSession.id.like(f"{org_id}:%")))

        # 4. Break FK references (departments <-> users) inside this org only
        await db.execute(update(Department).where(Department.organization_id == org_id).values(manager_id=None))
        await db.execute(update(User).where(User.organization_id == org_id).values(department_id=None, department=None))
        await db.flush()

        # 5. Delete this org's non-admin users, then its departments
        await db.execute(delete(User).where(User.organization_id == org_id,
                                            User.role.notin_(["admin", "super_admin", "global_admin"])))
        await db.execute(delete(Department).where(Department.organization_id == org_id))

        await db.commit()
        return {"status": "success", "message": "Hard reset completed for your organization. Non-admin users, departments and telemetry were erased."}
    except Exception as e:
        await db.rollback()
        _log.error("SETUP hard reset failed: %s", e)
        raise HTTPException(status_code=500, detail="Failed to reset organization")
