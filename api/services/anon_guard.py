"""
AegisOne — limits for requests that carry no sign-in (docs/SECURITY_REVIEW.md, finding "anonymous traffic").

The extension must protect people even before they sign in, so the SCAN routes accept anonymous calls. Two rules keep
that from being abused by anyone else on the network:

  1. Anonymous scans are rate-limited per real client address (AEGIS_ANON_SCANS_PER_MIN, default 120/minute).
     Behind the TLS proxy every request comes from the proxy's container address, so the client is taken from the
     X-Forwarded-For header - but ONLY when the direct peer is a private/loopback address (the proxy on the compose
     network). A client on the internet cannot spoof its address by sending the header itself.
  2. Anonymous calls may never WRITE (events, telemetry, threat reports, device records): they get 401, the extension
     keeps the data queued and sends it after sign-in. Before this, anyone on the network could fill an
     unlicensed install's dashboard with invented events.

Signed-in users are not limited here (the extension scans every link on busy pages; a limit would switch protection off).
"""
import ipaddress
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

_LIMIT = int(os.environ.get("AEGIS_ANON_SCANS_PER_MIN", "120"))
_WINDOW = 60.0
_hits: dict = defaultdict(deque)
_lock = threading.Lock()


def _private(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return False


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else ""
    if _private(peer):
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            # Caddy replaces untrusted incoming X-Forwarded-For, so the last hop it appended is the real client
            last = fwd.split(",")[-1].strip()
            if last:
                return last
    return peer or "unknown"


def check_anonymous_scan(request: Request) -> None:
    """Raise 429 when this client has made more than the allowed anonymous scans in the last minute."""
    if _LIMIT <= 0:
        return
    key = client_ip(request)
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > _WINDOW:
            q.popleft()
        if len(q) >= _LIMIT:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                detail="Too many scans without signing in. Sign in to the AegisOne extension.",
                                headers={"Retry-After": "60"})
        q.append(now)
        if len(_hits) > 50_000:                     # bound memory: drop idle clients
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > _WINDOW][:10_000]:
                _hits.pop(k, None)


def require_signed_in_writer(user) -> None:
    """Anonymous callers may not write records (401 keeps the extension's queue for after sign-in)."""
    if getattr(user, "id", None) is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Sign in to the AegisOne extension to record this.",
                            headers={"WWW-Authenticate": "Bearer"})
