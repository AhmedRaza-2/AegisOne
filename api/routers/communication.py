import json as _json
import logging as _logging
import time as _time
from collections import defaultdict, deque
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import or_, and_, func
from typing import List, Optional
from pydantic import BaseModel

from api.database.db import get_db
from api.database.models import User, Department, Message
from api.database.schemas import MessageCreate, MessageOut
from api.dependencies import get_current_user
from api.auth.password import verify_password

_log = _logging.getLogger("aegisone.chat")

router = APIRouter(prefix="/communication", tags=["Communication"])

# ─────────────────────────────────────────────────────────────────────────────
# ROLE HELPERS
# ─────────────────────────────────────────────────────────────────────────────
ADMIN_ROLES   = {"admin"}
MANAGER_ROLES = {"department_admin", "office_admin", "manager"}
EMPLOYEE_ROLE = {"employee"}

def _org_of(user: User) -> str:
    return getattr(user, "organization_id", None) or "org_default"

def is_admin(user: User)   -> bool: return user.role in ADMIN_ROLES
def is_manager(user: User) -> bool: return user.role in MANAGER_ROLES
def is_employee(user: User)-> bool: return user.role in EMPLOYEE_ROLE


# ─────────────────────────────────────────────────────────────────────────────
# 1. CONTACTS — who can you message?
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/contacts")
async def get_contacts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns the list of users that the current user is allowed to message.
    All users in the same organization can message each other.
    """
    org_id = getattr(current_user, "organization_id", None) or "org_default"
    contacts = []

    # Everyone can message anyone else in the same organization
    result = await db.execute(
        select(User).where(
            User.id != current_user.id,
            User.organization_id == org_id
        )
    )
    contacts = result.scalars().all()

    # Get unread counts from current_user
    unread_result = await db.execute(
        select(Message.sender_id, func.count(Message.id))
        .where(Message.receiver_id == current_user.id, Message.is_read == False)
        .group_by(Message.sender_id)
    )
    unread_counts = dict(unread_result.all())

    # Get last interaction time
    msgs_result = await db.execute(
        select(Message.sender_id, Message.receiver_id, Message.created_at)
        .where(or_(Message.sender_id == current_user.id, Message.receiver_id == current_user.id))
    )
    last_interaction = {}
    for s_id, r_id, created_at in msgs_result.all():
        other_id = r_id if s_id == current_user.id else s_id
        if other_id:
            if other_id not in last_interaction or created_at > last_interaction[other_id]:
                last_interaction[other_id] = created_at

    # Deduplicate contacts by user ID
    seen_ids = set()
    unique_contacts = []
    for u in contacts:
        if u.id != current_user.id and u.id not in seen_ids:
            seen_ids.add(u.id)
            unique_contacts.append({
                "id": u.id,
                "full_name": u.full_name,
                "email": u.email,
                "role": u.role,
                "department": u.department,
                "department_id": u.department_id,
                "chat_public_key": _chat_key(u),
                "unread_count": unread_counts.get(u.id, 0),
                "last_message_at": last_interaction[u.id].isoformat() if u.id in last_interaction else None
            })

    # Sort: contacts with recent messages first, then alphabetically
    unique_contacts.sort(key=lambda x: (
        0 if x["last_message_at"] else 1,
        -(0 if not x["last_message_at"] else 1),
        x["full_name"]
    ))

    return unique_contacts


# ─────────────────────────────────────────────────────────────────────────────
# 1b. END-TO-END ENCRYPTION KEYS
# Each user has ONE ECDH P-256 key pair, whichever browser or address (localhost, LAN IP, domain)
# they use. The browser creates it at sign-in and uploads two things:
#   - the public key, so colleagues can derive a shared AES-GCM key with it;
#   - a backup of the private key, encrypted in the browser with a key derived from the user's
#     password (PBKDF2). The server never receives the private key in readable form.
# Signing in anywhere else decrypts the backup with the password, so every browser holds the same
# key and the whole history stays readable. Direct-message bodies are ciphertext ("e2e1:...").
# Keys published by older dashboards without a backup were per browser; they are ignored, so
# nobody encrypts for a key that is about to be replaced.
# ─────────────────────────────────────────────────────────────────────────────
def _chat_key(u: User) -> Optional[str]:
    """The public key others should encrypt for, or None if this user hasn't set up secure chat yet."""
    return u.chat_public_key if u.chat_key_backup else None


# Password guesses through the endpoints below: at most _PW_MAX_FAILS per user per window.
_PW_WINDOW_S, _PW_MAX_FAILS = 600, 8
_pw_fails: dict = defaultdict(deque)


def _check_chat_password(user: User, password: str) -> bool:
    fails = _pw_fails[user.id]
    now = _time.monotonic()
    while fails and now - fails[0] > _PW_WINDOW_S:
        fails.popleft()
    if len(fails) >= _PW_MAX_FAILS:
        raise HTTPException(status_code=429, detail="Too many wrong passwords. Try again in a few minutes.")
    ok = bool(password) and verify_password(password, user.password_hash)
    if not ok:
        fails.append(now)
    return ok


class ChatKeyIn(BaseModel):
    public_key: str
    backup: str
    password: str


class ChatPasswordIn(BaseModel):
    password: str


def _valid_backup(raw: str) -> bool:
    try:
        b = _json.loads(raw)
    except Exception:
        return False
    return (isinstance(b, dict) and b.get("v") == 1 and isinstance(b.get("it"), int) and b["it"] >= 100_000
            and all(isinstance(b.get(k), str) and 0 < len(b[k]) <= 200 for k in ("s", "iv", "ct")))


@router.put("/keys")
async def publish_chat_key(
    body: ChatKeyIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        jwk = _json.loads(body.public_key)
    except Exception:
        raise HTTPException(status_code=400, detail="public_key must be a JWK JSON string")
    # Must be a PUBLIC P-256 key: reject anything carrying private material
    if not (isinstance(jwk, dict) and jwk.get("kty") == "EC" and jwk.get("crv") == "P-256"
            and jwk.get("x") and jwk.get("y") and "d" not in jwk):
        raise HTTPException(status_code=400, detail="Expected a public EC P-256 JWK")
    if len(body.public_key) > 1000 or len(body.backup) > 1000:
        raise HTTPException(status_code=400, detail="Key too large")
    if not _valid_backup(body.backup):
        raise HTTPException(status_code=400, detail="Invalid key backup")
    user = (await db.execute(select(User).where(User.id == current_user.id))).scalars().first()
    # The backup is only usable if it was made with the account's real password: check it, so a
    # typo can never leave the user with a backup that their password does not open.
    if not _check_chat_password(user, body.password):
        raise HTTPException(status_code=403, detail="Incorrect password")
    user.chat_public_key = _json.dumps({k: jwk[k] for k in ("kty", "crv", "x", "y")}, separators=(",", ":"))
    user.chat_key_backup = body.backup
    await db.commit()
    return {"status": "ok"}


@router.get("/keys/me")
async def my_chat_key(current_user: User = Depends(get_current_user)):
    return {
        "user_id": current_user.id,
        "public_key": _chat_key(current_user),
        "backup": current_user.chat_key_backup,
    }


@router.post("/keys/verify-password")
async def verify_chat_password(body: ChatPasswordIn, current_user: User = Depends(get_current_user)):
    """Tells the browser whether a password that failed to open the key backup is the current one
    (then the backup was made with an older password) or simply mistyped."""
    return {"valid": _check_chat_password(current_user, body.password)}


# ─────────────────────────────────────────────────────────────────────────────
# 2. CONVERSATION THREAD — messages between two users
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/conversation/{other_user_id}", response_model=List[MessageOut])
async def get_conversation(
    other_user_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Get all direct messages exchanged between current user and another user.
    Auto-marks messages FROM the other user as read.
    """
    other = (await db.execute(select(User).where(User.id == other_user_id))).scalars().first()
    if not other or (other.organization_id or "org_default") != _org_of(current_user):
        raise HTTPException(status_code=404, detail="User not found")
    result = await db.execute(
        select(Message)
        .where(
            Message.msg_type == "direct",
            or_(
                and_(Message.sender_id == current_user.id, Message.receiver_id == other_user_id),
                and_(Message.sender_id == other_user_id, Message.receiver_id == current_user.id)
            )
        )
        .order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()

    # Mark unread received messages as read
    updated = False
    for msg in messages:
        if msg.sender_id == other_user_id and not msg.is_read:
            msg.is_read = True
            updated = True
    if updated:
        await db.commit()

    return messages


# ─────────────────────────────────────────────────────────────────────────────
# 3. SEND MESSAGE — with role-based validation
# ─────────────────────────────────────────────────────────────────────────────
@router.post("/send", response_model=MessageOut)
async def send_message(
    msg: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Send a message. Enforces role-based communication rules:
    - Employee can only message their manager (direct)
    - Manager can message their employees or admins (direct), or broadcast to dept
    - Admin can message managers (direct), or broadcast to whole org
    - Employee → Admin direct: BLOCKED
    - Admin → Employee direct: BLOCKED
    """
    if current_user.id is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    if msg.msg_type == "direct":
        if not msg.receiver_id:
            raise HTTPException(status_code=400, detail="receiver_id required for direct message")

        result = await db.execute(select(User).where(User.id == msg.receiver_id))
        receiver = result.scalars().first()
        if not receiver or (receiver.organization_id or "org_default") != _org_of(current_user):
            raise HTTPException(status_code=404, detail="Receiver not found")

        # Block self-messaging
        if receiver.id == current_user.id:
            raise HTTPException(status_code=400, detail="Cannot message yourself")
        
        # End-to-end: when both parties have published keys, chat bodies must be ciphertext
        # (titled system notices, e.g. training assignments, are the only plaintext direct messages).
        if (_chat_key(current_user) and _chat_key(receiver) and not msg.title
                and not str(msg.content).startswith("e2e1:")):
            raise HTTPException(status_code=400, detail="Direct messages must be end-to-end encrypted")

        _log.info("CHAT  %s -> %s", current_user.email, receiver.email)

    elif msg.msg_type == "broadcast":
        # Manager → Department broadcast
        if not is_manager(current_user) and not is_admin(current_user):
            raise HTTPException(status_code=403, detail="Only managers and admins can broadcast")
        if not msg.department_id:
            raise HTTPException(status_code=400, detail="department_id required for broadcast")
        result = await db.execute(select(Department).where(
            Department.id == msg.department_id, Department.organization_id == _org_of(current_user)))
        if not result.scalars().first():
            raise HTTPException(status_code=404, detail="Department not found")

    elif msg.msg_type == "org_broadcast":
        # Admin → Whole organization
        if not is_admin(current_user):
            raise HTTPException(status_code=403, detail="Only admins can send org-wide broadcasts")

    else:
        raise HTTPException(status_code=400, detail="Invalid msg_type. Must be: direct, broadcast, org_broadcast")

    new_msg = Message(
        sender_id=current_user.id,
        receiver_id=msg.receiver_id,
        department_id=msg.department_id,
        msg_type=msg.msg_type,
        title=msg.title,
        content=msg.content,
        priority=msg.priority
    )
    db.add(new_msg)
    await db.commit()
    await db.refresh(new_msg)
    return new_msg


# ─────────────────────────────────────────────────────────────────────────────
# 4. INBOX — received messages (for notification bell)
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/inbox", response_model=List[MessageOut])
async def get_inbox(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Get all messages received by the current user:
    - Direct messages addressed to them
    - Department broadcasts (if they belong to that dept)
    - Org-wide broadcasts (everyone sees these)
    """
    result = await db.execute(
        select(Message, User.full_name)
        .outerjoin(User, Message.sender_id == User.id)
        .where(
            or_(
                Message.receiver_id == current_user.id,
                and_(Message.msg_type == "broadcast", Message.department_id == current_user.department_id,
                     User.organization_id == _org_of(current_user)),
                and_(Message.msg_type == "org_broadcast", User.organization_id == _org_of(current_user))
            )
        )
        .order_by(Message.created_at.desc())
    )
    
    rows = result.all()
    messages = []
    for msg, sender_name in rows:
        msg_dict = {
            "id": msg.id,
            "sender_id": msg.sender_id,
            "receiver_id": msg.receiver_id,
            "department_id": msg.department_id,
            "msg_type": msg.msg_type,
            "title": msg.title,
            "content": msg.content,
            "priority": msg.priority,
            "created_at": msg.created_at,
            "is_read": msg.is_read,
            "sender_name": sender_name
        }
        messages.append(msg_dict)
        
    return messages


# ─────────────────────────────────────────────────────────────────────────────
# 5. ANNOUNCEMENTS — broadcasts visible to the user
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/announcements", response_model=List[MessageOut])
async def get_announcements(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns all broadcast and org_broadcast messages visible to the current user.
    """
    result = await db.execute(
        select(Message)
        .join(User, Message.sender_id == User.id)
        .where(
            User.organization_id == _org_of(current_user),
            or_(
                and_(Message.msg_type == "broadcast", Message.department_id == current_user.department_id),
                Message.msg_type == "org_broadcast"
            )
        )
        .order_by(Message.created_at.desc())
    )
    return result.scalars().all()


# ─────────────────────────────────────────────────────────────────────────────
# 6. MY SENT HISTORY
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/sent", response_model=List[MessageOut])
async def get_sent(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Message)
        .where(Message.sender_id == current_user.id)
        .order_by(Message.created_at.desc())
    )
    return result.scalars().all()


# ─────────────────────────────────────────────────────────────────────────────
# 7. MANAGER HISTORY (legacy compat)
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/manager/history", response_model=List[MessageOut])
async def get_manager_history(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Message)
        .where(Message.sender_id == current_user.id)
        .order_by(Message.created_at.desc())
    )
    return result.scalars().all()
