"""
AegisOne API — Server address (admin setting + discovery for extensions)
=========================================================================
GET  /discovery               public: this server's organisation and the address the admin set.
                              Extensions read it on every check and move to a changed address.
                              ?nonce=... adds a signature by the server's identity key, so an extension
                              whose server moved can tell its own server from an imposter.
GET  /admin/server-address    admin: the saved address + the address this request came in on.
PUT  /admin/server-address    admin: save a new address (one field).
"""
import os
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth.roles import Role, require_role
from api.database.db import get_db
from api.database.models import User
from api.services import license as _license
from api.services import server_address as sa
from api.services import secret_store

public_router = APIRouter(tags=["System"])
admin_router = APIRouter(prefix="/admin/server-address", tags=["Admin"])


_NONCE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")


@public_router.get("/discovery")
async def discovery(nonce: str | None = None):
    snap = sa.snapshot()
    out = {
        "service": "aegisone",
        "org_id": _license.licensed_org(),
        "server_url": snap["server_url"],
        "dashboard_url": snap["dashboard_url"],
        "updated_at": snap["updated_at"],
        "instance_key": secret_store.instance_public_jwk(),
        # The server PC's network name (docker-compose passes the host's COMPUTERNAME): unlike its IP address it
        # survives a move to another network, so extensions try it when their saved address stops answering.
        "host_name": (os.environ.get("AEGIS_HOST_NAME") or "").strip() or None,
    }
    if nonce is not None:
        if not _NONCE.match(nonce):
            raise HTTPException(status_code=400, detail="nonce must be 16-128 base64url characters")
        out["proof"] = secret_store.instance_proof(nonce)
    return out


class AddressIn(BaseModel):
    server_url: str = Field(..., max_length=300)


def _seen(request: Request) -> dict:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    return {"request_api_url": str(request.base_url).rstrip("/"), "request_host": host}


@admin_router.get("")
async def get_server_address(request: Request, admin: User = Depends(require_role(Role.ADMIN))):
    return {**sa.snapshot(), "seen": _seen(request)}


@admin_router.put("")
async def put_server_address(body: AddressIn, request: Request, db: AsyncSession = Depends(get_db),
                             admin: User = Depends(require_role(Role.ADMIN))):
    previous = sa.server_url()
    try:
        snap = await sa.save(db, body.server_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    try:
        from api.database.models import AuditLog
        db.add(AuditLog(organization_id=admin.organization_id, actor_email=admin.email,
                        action="server_address_updated", module="settings",
                        target=f"{previous or '(none)'} -> {snap['server_url']}"[:512]))
        await db.commit()
    except Exception:
        await db.rollback()
    return {**snap, "seen": _seen(request)}
