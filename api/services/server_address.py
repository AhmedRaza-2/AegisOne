"""
AegisOne — Server address
==========================
The ONE address everything uses to reach this server. A laptop server gets a new IP on every network
(home Wi-Fi, university), so the admin sets it by hand in Admin -> Settings -> Server Address and
saving it changes, at once:

  * the address in every extension package downloaded from now on (config.json),
  * links in emails, alerts and awareness exercises (its dashboard, port 3002),
  * GET /discovery, from which every extension that can still reach the server learns the new
    address and moves to it (after checking it answers).

An extension that can no longer reach the old address shows a box in its popup asking for the new
one. Nothing is guessed. Stored in app_secrets (key/value), so no schema migration is needed.
"""
import json
import logging
import os
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from sqlalchemy.future import select

logger = logging.getLogger("aegisone.server_address")

KEY = "server_addresses"

_cache: Dict[str, Any] = {"server_url": None, "updated_at": None}


def normalise_api_url(raw: str) -> str:
    """'10.0.0.5' -> 'http://10.0.0.5:8000'; keeps scheme/port when given; refuses paths, credentials."""
    s = (raw or "").strip().rstrip("/")
    if not s:
        raise ValueError("Enter the server's IP address or host name.")
    had_scheme = "://" in s
    if not had_scheme:
        s = "http://" + s
    p = urlsplit(s)
    if p.scheme not in ("http", "https"):
        raise ValueError(f"{raw}: only http:// or https:// addresses are allowed.")
    if not p.hostname:
        raise ValueError(f"{raw}: no host name or IP address.")
    if p.username or p.password or p.query or p.fragment or (p.path not in ("", "/")):
        raise ValueError(f"{raw}: give only the IP or host (and port), no path.")
    try:
        port = p.port
    except ValueError:
        raise ValueError(f"{raw}: invalid port.")
    host = p.hostname
    if ":" in host:          # IPv6 literal
        host = f"[{host}]"
    if port is None and had_scheme and p.scheme == "https":
        return f"https://{host}"
    if port is None:
        port = 8000 if p.scheme == "http" else 8443
    return f"{p.scheme}://{host}:{port}"


def dashboard_url_for(api_url: str) -> str:
    """The dashboard next to an API address: :8000 -> :3002, https/:8443 (TLS proxy) -> :443."""
    p = urlsplit(api_url)
    host = p.hostname or "localhost"
    if ":" in host:
        host = f"[{host}]"
    if p.scheme == "https":
        return f"https://{host}" if p.port in (None, 443, 8443) else f"https://{host}:{p.port}"
    return f"http://{host}:3002" if p.port in (None, 8000) else f"http://{host}:{p.port}"


def server_url() -> Optional[str]:
    return _cache["server_url"]


# Names kept for the callers (email links, awareness links, extension package)
def primary_api_url() -> Optional[str]:
    return _cache["server_url"]


def primary_dashboard_url() -> Optional[str]:
    u = _cache["server_url"]
    return dashboard_url_for(u) if u else None


def snapshot() -> Dict[str, Any]:
    return {
        "server_url": server_url(),
        "dashboard_url": primary_dashboard_url(),
        "updated_at": _cache.get("updated_at"),
    }


def _apply(data: Dict[str, Any]) -> None:
    raw = data.get("server_url")
    if not raw and data.get("addresses"):          # saved by the short-lived list version
        first = data["addresses"][0]
        raw = first.get("url") if isinstance(first, dict) else first
    try:
        _cache["server_url"] = normalise_api_url(raw) if raw else None
    except ValueError:
        _cache["server_url"] = None
    _cache["updated_at"] = data.get("updated_at")


async def load(db=None) -> None:
    """Read the saved address at start-up; with none saved, start from SERVER_HOST when it is a real address."""
    from api.database.db import get_background_db
    from api.database.models import AppSecret
    own = db is None
    if own:
        db = await get_background_db()
    try:
        row = (await db.execute(select(AppSecret).where(AppSecret.key == KEY))).scalar_one_or_none()
        if row and row.value:
            _apply(json.loads(row.value))
        else:
            host = (os.getenv("SERVER_HOST") or "").strip()
            if host and host not in ("localhost", "127.0.0.1", "0.0.0.0"):
                _apply({"server_url": host})
        logger.info("Server address: %s", server_url() or "(not set)")
    except Exception as e:  # never stop start-up over this
        logger.warning("Could not load the server address: %s", e)
    finally:
        if own:
            await db.close()


async def save(db, raw: str) -> Dict[str, Any]:
    from datetime import datetime
    from api.database.models import AppSecret
    url = normalise_api_url(raw)
    data = {"server_url": url, "updated_at": datetime.utcnow().isoformat() + "Z"}
    row = (await db.execute(select(AppSecret).where(AppSecret.key == KEY))).scalar_one_or_none()
    if row is None:
        db.add(AppSecret(key=KEY, value=json.dumps(data)))
    else:
        row.value = json.dumps(data)
    await db.commit()
    _apply(data)
    return snapshot()
