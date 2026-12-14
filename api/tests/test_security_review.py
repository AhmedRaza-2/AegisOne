"""Security review regression tests (docs/SECURITY_REVIEW.md). No models or database needed."""
import time

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from starlette.requests import Request

# Routes that are public on purpose. Anything else must have an authentication dependency; a new route without one
# fails this test until it is either protected or added here with a reason.
PUBLIC_ROUTES = {
    "/", "/health", "/health/", "/ready",
    "/auth/login", "/auth/refresh", "/auth/register", "/auth/forgot-password", "/auth/verify-reset-otp",
    "/auth/reset-password", "/auth/setup-state", "/auth/check-role",
    "/auth/send-admin-credentials",          # first administrator only; bound to ADMIN_EMAIL / setup key
    "/public/contact",                        # rate-limited contact form
    "/sim/{token}",                           # awareness-simulation tracking link (random token)
    "/policy/current",                        # the default protection policy the extension starts with
}
AUTH_DEPENDENCY_HINTS = ("current_user", "require_role", "require_admin", "scan_user", "optional_user", "api_key", "dep",
                         "verify_", "license", "setup_key", "auth")


def _dependency_names(dependant, out):
    for d in dependant.dependencies:
        out.append(getattr(d.call, "__name__", type(d.call).__name__))
        _dependency_names(d, out)
    return out


def test_every_route_is_authenticated_or_explicitly_public():
    from api.main import app
    unprotected = []
    for r in app.routes:
        if not isinstance(r, APIRoute) or r.path in PUBLIC_ROUTES:
            continue
        names = [n.lower() for n in _dependency_names(r.dependant, [])]
        if not any(h in n for n in names for h in AUTH_DEPENDENCY_HINTS):
            unprotected.append(f"{sorted(r.methods)[0]} {r.path}")
    assert unprotected == [], f"routes without authentication: {unprotected}"


def _request(peer="10.0.0.5", xff=None):
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "method": "POST", "path": "/scan/url", "headers": headers, "client": (peer, 1234)})


def test_forwarded_for_is_trusted_only_from_the_private_proxy():
    from api.services.anon_guard import client_ip
    assert client_ip(_request("172.18.0.4", "203.0.113.9")) == "203.0.113.9"      # via the compose proxy
    assert client_ip(_request("8.8.4.4", "1.2.3.4")) == "8.8.4.4"              # spoofed header from the internet


def test_anonymous_scans_are_rate_limited_per_client(monkeypatch):
    from api.services import anon_guard
    monkeypatch.setattr(anon_guard, "_LIMIT", 3)
    anon_guard._hits.clear()
    for _ in range(3):
        anon_guard.check_anonymous_scan(_request("172.18.0.4", "203.0.113.50"))
    with pytest.raises(HTTPException) as e:
        anon_guard.check_anonymous_scan(_request("172.18.0.4", "203.0.113.50"))
    assert e.value.status_code == 429
    anon_guard.check_anonymous_scan(_request("172.18.0.4", "203.0.113.51"))       # another person is unaffected
    anon_guard._hits.clear()


def test_anonymous_callers_cannot_write_records():
    from api.dependencies import _anonymous_user
    from api.services.anon_guard import require_signed_in_writer
    with pytest.raises(HTTPException) as e:
        require_signed_in_writer(_anonymous_user())
    assert e.value.status_code == 401


def test_write_routes_refuse_anonymous_callers_in_code():
    import inspect
    from api.routers import compatibility as c
    for fn in (c.register_device, c.heartbeat_device, c.ingest_security_events, c.report_threat,
               c.ingest_script_telemetry, c.ingest_cookie_telemetry, c.ingest_hover_scan):
        assert "require_signed_in_writer(current_user)" in inspect.getsource(fn), fn.__name__


def test_jwt_rejects_unsigned_and_foreign_algorithm_tokens():
    import jwt
    from api import config
    from api.auth import jwt_handler
    config.JWT_SECRET_KEY = config.JWT_SECRET_KEY or "unit-test-secret-0123456789abcdef"
    good = jwt_handler.create_access_token({"sub": "a@b.c", "role": "admin"})
    assert jwt_handler.decode_access_token(good)["sub"] == "a@b.c"
    payload = {"sub": "a@b.c", "role": "admin", "token_type": "access", "exp": int(time.time()) + 600}
    none_token = jwt.encode(payload, None, algorithm="none")
    assert jwt_handler.decode_access_token(none_token) is None                      # alg=none never accepted
    hs512 = jwt.encode(payload, config.JWT_SECRET_KEY, algorithm="HS512")
    assert jwt_handler.decode_access_token(hs512) is None                           # only the pinned algorithm
    assert jwt_handler.decode_refresh_token(good) is None                           # access != refresh


def test_model_files_are_never_unpickled():
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parents[1]
    offenders = []
    for p in list(root.rglob("*.py")) + [root.parent / "AIML" / "attachements" / "attachment_orchestrator.py"]:
        if "tests" in p.parts:
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if re.search(r"torch\.load\(", line) and "weights_only=True" not in line:
                offenders.append(f"{p.name}:{i}")
    assert offenders == [], offenders


def test_no_default_administrator_credentials_ship():
    from api import config
    assert not hasattr(config, "DEFAULT_ADMIN_PASSWORD")
