"""
AegisOne API — Public Router
"""
import logging as _logging
import os
import logging
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr
from email.message import EmailMessage

try:
    import aiosmtplib
except ImportError:
    aiosmtplib = None

logger = logging.getLogger("aegisone.public")

router = APIRouter(prefix="/public", tags=["Public"])

class ContactRequest(BaseModel):
    name: str
    email: EmailStr
    location: str
    message: str

@router.post("/contact")
async def contact_form(req: ContactRequest):
    if aiosmtplib is None:
        logger.warning("aiosmtplib package not installed. Contact request logged to console.")
        _log.info("CONTACT form received (%d chars)", len(req.message or ""))
        return {"status": "success", "message": "Contact request received"}

    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASS")
    
    if not smtp_user or not smtp_pass:
        return {"status": "success", "message": "Contact request received (SMTP unconfigured)"}
    # Gmail app passwords contain spaces when displayed — strip them before auth.
    smtp_user = smtp_user.strip()
    smtp_pass = smtp_pass.replace(" ", "")
        
    msg = EmailMessage()
    msg["From"] = smtp_user
    msg["To"] = "araza2125012.pgc@gmail.com"
    msg["Subject"] = f"AegisOne Contact Form: {req.name}"
    
    body = f"""
New Contact Request from AegisOne Landing Page:

Name: {req.name}
Email: {req.email}
Location: {req.location}

Message:
{req.message}
    """
    msg.set_content(body)
    
    try:
        await aiosmtplib.send(
            msg,
            hostname="smtp.gmail.com",
            port=587,
            start_tls=True,
            username=smtp_user,
            password=smtp_pass,
        )
        return {"status": "success", "message": "Email sent successfully"}
    except Exception as e:
        logger.error(f"SMTP Error: {e}")
        return {"status": "success", "message": "Contact request received"}

import io
import zipfile
import json
from fastapi.responses import StreamingResponse
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from api.database.db import get_db
from api.database.models import User
from api.dependencies import get_optional_user
from api.auth.jwt_handler import create_refresh_token

_log = _logging.getLogger("aegisone.public")

# Files in Extension/ that are for developers, not for the employee's browser: never put them in the package.
_DEV_ONLY = {"tests", "__pycache__", "debug.html", "test_runner.html", "test_runner.js", "generate_icons.py", "config.json"}

@router.get("/download/extension")
async def download_extension(request: Request, email: str = None, user: User | None = Depends(get_optional_user)):
    """Extension package. When the caller is signed in (Authorization: Bearer ...), the bundle is
    personalised: config.json carries that user's identity and a renewable credential, so the
    extension signs itself in on first start - no typing, no separate sign-in.

    Personalisation is never driven by an `email` query parameter (that was a public, unauthenticated
    way to obtain a bundle "for" anyone); it comes only from the verified token. An anonymous
    download is a generic bundle, and the extension then offers its own email + password sign-in."""
    config_data = {}
    if user is not None and user.id is not None:
        config_data = {
            "email": user.email,
            "user_id": user.id,
            "organization_id": user.organization_id or "org_default",
            "full_name": user.full_name,
            "refresh_token": create_refresh_token({"sub": user.email, "role": user.role}),
        }
        _log.info("EXT   personalised extension bundle issued to %s", user.email)

    # The address this download came through: it is the one that demonstrably works from this employee's PC. The
    # admin's saved address was used before, and when it was stale (laptop on a new network, panel not yet updated)
    # every new install pointed at a dead address - it could not sign itself in and asked for the IP and a password.
    # A download made on the server itself (localhost) carries the saved address, since localhost means nothing on
    # another PC.
    from api.services import server_address as _sa
    host_hdr = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    scheme = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
    hostname = (request.url.hostname or "").lower()
    local = hostname in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal") or hostname.startswith("127.")
    came_through = f"{scheme}://{host_hdr}" if host_hdr else str(request.base_url).rstrip('/')
    config_data["api_base"] = (_sa.server_url() or came_through) if local else came_through
    # The server's identity key: lets the extension find this server again by itself if its address changes.
    from api.services.secret_store import instance_public_jwk
    if instance_public_jwk():
        config_data["instance_key"] = instance_public_jwk()

    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    extension_dir = os.path.join(project_root, "Extension")

    zip_buffer = io.BytesIO()

    if not os.path.isdir(extension_dir):
        raise HTTPException(status_code=500, detail="The extension files are missing from this server.")
    # Packed from the files on disk, so the download is always the current extension.
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for root, dirs, files in os.walk(extension_dir):
            dirs[:] = [d for d in dirs if d not in _DEV_ONLY]
            for file in files:
                if file in _DEV_ONLY or file.endswith(".md"):
                    continue
                file_path = os.path.join(root, file)
                zip_file.write(file_path, os.path.relpath(file_path, extension_dir))
        if config_data:
            zip_file.writestr("config.json", json.dumps(config_data, indent=2).encode("utf-8"))

    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=aegisone-extension.zip", "Cache-Control": "no-store"}
    )

