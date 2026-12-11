"""
AegisOne Unified Phishing Detection API
Entry point for the FastAPI application.

Production-grade configuration:
- SlowAPI rate limiting (60 req/s default)
- GZip response compression
- ORjson serialization (~10x faster than stdlib json)
- Structured logging
- Multi-worker support via uvicorn
"""
import os
import sys
import platform
import logging
import asyncio

# A Windows console or redirected stdout is often cp1252: a stray emoji in any library's print() would
# raise UnicodeEncodeError mid-request. Make the real streams lossy instead of fatal.
for _stream in (getattr(sys, "__stdout__", None), getattr(sys, "__stderr__", None), sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass
from concurrent.futures import ThreadPoolExecutor
import contextlib
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import ORJSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
import uvicorn

# Add the parent directory to sys.path to allow running `python main.py` directly
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from api.config import (
    API_HOST, API_PORT, API_WORKERS, MAX_CONCURRENCY,
    GZIP_MIN_SIZE, LOG_LEVEL, PROJECT_ROOT,
)
from api.database.db import init_db
from api.services.model_orchestrator import load_all_models

from api.routers import (
    auth, scan, admin, health, compatibility, setup, public,
    communication, email_analytics, reports, incidents, incident_response, manager_incidents, training, global_learning, notifications, license_status, model_updates, integrations_admin, awareness
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi import Request

# ═══════════════════════════════════════════════════════════════
# LOGGING
# ═══════════════════════════════════════════════════════════════

from api.logs import setup_logging
setup_logging(LOG_LEVEL)
logger = logging.getLogger("aegisone")

# ═══════════════════════════════════════════════════════════════
# RATE LIMITER
# ═══════════════════════════════════════════════════════════════
# Defined in api/rate_limiter.py (not here) so routers can import it for
# per-route limits without a circular import.
from api.rate_limiter import limiter

# ═══════════════════════════════════════════════════════════════
# APP LIFECYCLE
# ═══════════════════════════════════════════════════════════════


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Initializing AegisOne API...")

    # Expand the default thread pool for asyncio.to_thread()
    # Default is ~5 threads — far too few for 60+ concurrent inference requests
    thread_pool = ThreadPoolExecutor(
        max_workers=32,
        thread_name_prefix="aegis-inference"
    )
    asyncio.get_running_loop().set_default_executor(thread_pool)
    logger.info(f"Thread pool configured: 32 workers")

    await init_db()

    # Postgres' own password is set once, at container creation (docker-compose), and can't be
    # rotated by this app the way the generated secrets below can - just warn loudly so an
    # operator who never set DB_PASSWORD notices before relying on the deployment, especially
    # since the compose file also publishes 5432 on the host for psql/pgAdmin access.
    from api.config import DATABASE_URL
    if "aegisone_secret" in DATABASE_URL:
        logger.warning("=" * 60)
        logger.warning("DATABASE IS USING THE DEFAULT PASSWORD (aegisone_secret).")
        logger.warning("Set DB_PASSWORD in your .env before exposing this deployment.")
        logger.warning("=" * 60)

    # Make sure there is a stable token-signing secret before any request is served.
    from api.services.secret_store import ensure_jwt_secret, ensure_setup_key, ensure_pseudonym_key, ensure_instance_key
    await ensure_jwt_secret()
    await ensure_setup_key()
    await ensure_pseudonym_key()
    await ensure_instance_key()

    # Addresses the extensions and email links use (Admin -> Settings -> Server address)
    from api.services import server_address as _server_address
    await _server_address.load()

    import shutil
    # Copy a local logo when both the source and frontend public folders exist.
    # PROJECT_ROOT keeps this portable across developer machines and containers.
    try:
        frontend_dir = PROJECT_ROOT / "frontend"
        logo = frontend_dir / "logo.png"
        if logo.is_file():
            for app_name in ("landing", "dashboard"):
                public_dir = frontend_dir / app_name / "public"
                if public_dir.is_dir():
                    shutil.copy(logo, public_dir / "logo.png")
    except Exception as e:
        logger.warning(f"Could not copy logo: {e}")

    from api.database.db import async_session, engine
    from api.database.models import Organization, Department, WebsiteScan, Device, AuditLog, Message, ThreatReport
    from sqlalchemy.future import select
    from sqlalchemy import delete, update, text

    # Ensure missing columns (e.g. SMTP fields on organizations) are auto-migrated dynamically
    async with engine.begin() as conn:
        dialect_name = engine.dialect.name
        for table_name, col_name, col_type in [
            ("organizations", "smtp_host", "VARCHAR(255) DEFAULT 'smtp.gmail.com'"),
            ("organizations", "smtp_port", "INTEGER DEFAULT 587"),
            ("organizations", "smtp_user", "VARCHAR(255)"),
            ("organizations", "smtp_pass", "VARCHAR(255)"),
            ("website_scans",  "department_id", "VARCHAR(64)"),
            ("incidents", "incident_id", "VARCHAR(100)"),
            ("incidents", "organization_id", "VARCHAR(64) DEFAULT 'org_default'"),
            ("incidents", "report_type", "VARCHAR(50) DEFAULT 'false_positive'"),
            ("incidents", "detection_event_ref", "VARCHAR(255)"),
            ("incidents", "model_version", "VARCHAR(50)"),
            ("incidents", "predicted_class", "VARCHAR(50)"),
            ("incidents", "risk_score", "INTEGER"),
            ("incidents", "admin_decision", "VARCHAR(50)"),
            ("incidents", "admin_notes", "TEXT"),
            ("incidents", "verified_by_id", "INTEGER"),
            ("incidents", "verified_at", "TIMESTAMP"),
            ("simulation_campaigns", "scheduled_at", "TIMESTAMP"),
            ("simulation_campaigns", "recurrence", "VARCHAR(20) DEFAULT 'none'"),
            ("simulation_campaigns", "send_email", "BOOLEAN DEFAULT FALSE"),
            ("simulation_campaigns", "parent_campaign_id", "VARCHAR(40)"),
            ("simulation_campaigns", "link_base", "VARCHAR(255)"),
        ]:
            if dialect_name == "postgresql":
                await conn.execute(text(f"""
                    DO $$
                    BEGIN
                        IF NOT EXISTS (
                            SELECT 1 FROM information_schema.columns 
                            WHERE table_name='{table_name}' AND column_name='{col_name}'
                        ) THEN
                            ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type};
                        END IF;
                    END $$;
                """))
            else:
                try:
                    await conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type};"))
                except Exception:
                    pass

        # Create organization_analytics_state table if not existing
        if dialect_name == "postgresql":
            await conn.execute(text("""
                CREATE TABLE IF NOT EXISTS organization_analytics_state (
                    organization_id VARCHAR(64) PRIMARY KEY,
                    revision BIGINT DEFAULT 1 NOT NULL,
                    updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now()
                );
            """))
        else:
            await conn.execute(text("""
                CREATE TABLE IF NOT EXISTS organization_analytics_state (
                    organization_id VARCHAR(64) PRIMARY KEY,
                    revision INTEGER DEFAULT 1 NOT NULL,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """))

    async with async_session() as db:
        from api.database.models import OrganizationAnalyticsState
        # ── Ensure org_default exists (PostgreSQL enforces FKs — orgs row must exist before departments)
        org_exists = (await db.execute(select(Organization).where(Organization.id == "org_default"))).scalars().first()
        if not org_exists:
            db.add(Organization(id="org_default", name="AegisOne", domain=None, plan="standard", timezone="UTC"))
            await db.flush()

        from api.services import license as _license
        if _license.licensed_org():
            lic_org = (await db.execute(select(Organization).where(Organization.id == _license.licensed_org()))).scalars().first()
            if not lic_org:
                db.add(Organization(id=_license.licensed_org(), name=_license.licensed_org(), domain=None, plan="standard", timezone="UTC"))
                await db.flush()

        rev_exists = (await db.execute(select(OrganizationAnalyticsState).where(OrganizationAnalyticsState.organization_id == "org_default"))).scalars().first()
        if not rev_exists:
            db.add(OrganizationAnalyticsState(organization_id="org_default", revision=1))
            await db.flush()

        # Dev-only: wiping telemetry on every start destroys a customer's analytics, audit trail and chat,
        # so it only runs when explicitly requested.
        if os.getenv("AEGIS_RESET_TELEMETRY_ON_START", "false").lower() == "true":
            await db.execute(update(Department).values(manager_id=None))
            await db.execute(delete(WebsiteScan))
            await db.execute(delete(Device))
            await db.execute(delete(AuditLog))
            await db.execute(delete(Message))
            await db.execute(delete(ThreatReport))
            logger.warning("AEGIS_RESET_TELEMETRY_ON_START=true: stale telemetry cleared.")
        await db.commit()
        logger.info("Database startup: org_default ensured, SMTP columns verified.")

    load_all_models()

    # Open-source URL second opinion: restore the admin's chosen mode, then load the model (local cache only).
    try:
        from api.services import second_opinion as _so
        from api.database.models import AppSecret as _AppSecret
        async with async_session() as _db:
            _row = await _db.get(_AppSecret, _so.STATE_KEY)
            if _row and _row.value in _so.MODES:
                _so.set_mode(_row.value)
        _so.warm()
    except Exception as _e:
        logger.warning("Second-opinion setup skipped: %s", _e)

    # Re-apply each organisation's active local-learning adapter (a small correction layer on top
    # of the unchanged base models) - previously these were lost on every restart.
    from api.services.calibration import restore_active_calibrations
    await restore_active_calibrations()
    from api.services.weights_pipeline import restore_active_heads
    await restore_active_heads()

    # Fire-and-forget: checks/pulls the local Ollama XAI model and warms the HuggingFace
    # fallback in the background. Does not block startup or readiness — if Ollama isn't
    # running, this just logs and the XAI endpoint falls back to its fast, non-LLM tier.
    import asyncio as _asyncio
    from api.services.xai_engine import ensure_ollama_model_ready
    _asyncio.create_task(ensure_ollama_model_ready())

    from api.services import license as _license
    _asyncio.create_task(_license.refresh_loop())

    # Escalate incidents nobody has responded to within their severity's response target (incident_ops.SLA_MINUTES).
    if os.environ.get("AEGIS_SLA_WATCH", "1") != "0":
        from api.services.incident_ops import sla_watch_loop
        _asyncio.create_task(sla_watch_loop())
    # Scheduled and recurring (adaptive) phishing-awareness exercises (8.13)
    if os.environ.get("AEGIS_AWARENESS_SCHEDULER", "1") != "0":
        from api.services.awareness_scheduler import awareness_loop
        _asyncio.create_task(awareness_loop())

    app.state.startup_complete = True
    logger.info("AegisOne API ready — accepting requests")
    yield
    # Shutdown
    logger.info("Shutting down AegisOne API...")
    thread_pool.shutdown(wait=False)


app = FastAPI(
    title="AegisOne Unified API",
    description="Unified phishing detection gateway across Email, Text, URL, Image, and Document models.",
    version="3.0.0",
    lifespan=lifespan,
    default_response_class=ORJSONResponse,  # ~10x faster JSON serialization
)

# ═══════════════════════════════════════════════════════════════
# MIDDLEWARE STACK (order matters — outermost runs first)
# ═══════════════════════════════════════════════════════════════

# 1. Rate Limiter
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# 2. GZip Compression
app.add_middleware(GZipMiddleware, minimum_size=GZIP_MIN_SIZE)

# 3. CORS
cors_allowed_origins = os.environ.get("AEGIS_ALLOWED_ORIGINS", "").split(",")
cors_allowed_origins = [o.strip() for o in cors_allowed_origins if o.strip()]

if cors_allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    # Allow any HTTP/HTTPS or Chrome Extension origin for seamless local Wi-Fi & extension access.
    # No credentials: the API authenticates with a Bearer header, never cookies, so a foreign page gains nothing,
    # and browsers will not attach cookies cross-origin (set AEGIS_ALLOWED_ORIGINS to pin exact origins).
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^(https?://.*|chrome-extension://.*)$",
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # Was re-reading the request body here for debug logging. Combined with the
    # BaseHTTPMiddleware below, re-reading an already-consumed/malformed body stream
    # could itself raise, which Starlette's BaseHTTPMiddleware then surfaces as a raw
    # 500 instead of this handler's intended 422 — turning validation errors on certain
    # malformed bodies into unhandled server errors. Logging exc.errors() is enough.
    # Only loc/msg/type go back to the client. The raw `input` and request body are never
    # echoed: for login/register/reset forms they contain the user's password. (`ctx` can hold
    # exception objects that are not JSON serializable, which used to turn a 422 into a 500.)
    errors = [
        {"loc": e.get("loc", []), "msg": str(e.get("msg", "")).replace("Value error, ", ""), "type": e.get("type", "")}
        for e in exc.errors()
    ]
    logger.debug("Validation error on %s %s: %s", request.method, request.url.path, errors)
    return JSONResponse(status_code=422, content={"detail": errors})


# 4. Request ID + timing middleware + security headers
@app.middleware("http")
async def add_request_metadata(request: Request, call_next):
    """Inject X-Request-ID and X-Process-Time headers for traceability."""
    import uuid
    import time

    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:12])
    start = time.perf_counter()

    from api.services import license as _license
    blocked, why = _license.is_blocked(request.url.path)
    if blocked and request.method != "OPTIONS":
        return JSONResponse(status_code=402, content={"detail": why, "license": _license.current()["status"]})

    response: Response = await call_next(request)

    process_time = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = str(process_time)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    return response


# ═══════════════════════════════════════════════════════════════
# ROUTERS
# ═══════════════════════════════════════════════════════════════
app.include_router(health.router)
app.include_router(health.ready_router)
app.include_router(auth.router)
app.include_router(scan.router)
app.include_router(admin.router)
app.include_router(compatibility.router)
app.include_router(setup.router)
app.include_router(public.router)
app.include_router(communication.router)
app.include_router(email_analytics.router)
app.include_router(reports.router)
app.include_router(incident_response.router)  # before incidents: its /export must win over /{incident_id}
app.include_router(incidents.router)
app.include_router(notifications.router)
app.include_router(license_status.router)
app.include_router(model_updates.router)
app.include_router(integrations_admin.admin_router)
app.include_router(integrations_admin.api_router)
app.include_router(awareness.admin_router)
app.include_router(awareness.staff_router)
app.include_router(awareness.public_router)
if os.environ.get("AEGIS_VENDOR_MODE", "0") == "1":
    # Only the vendor runs the Model Hub; customer deployments never expose it.
    from api.routers import vendor_hub
    app.include_router(vendor_hub.router)
app.include_router(manager_incidents.router)
app.include_router(training.router)
app.include_router(global_learning.router)
from api.routers import behavior as _behavior
app.include_router(_behavior.router)
from api.routers import second_opinion as _second_opinion
app.include_router(_second_opinion.router)
from api.routers import benchmarks as _benchmarks
app.include_router(_benchmarks.router)
from api.routers import attribution as _attribution
app.include_router(_attribution.router)
from api.routers import executive as _executive
app.include_router(_executive.router)
from api.routers import server_address as _server_address_router
app.include_router(_server_address_router.public_router)
app.include_router(_server_address_router.admin_router)


@app.get("/")       
async def root():
    return {
        "message": "Welcome to AegisOne Unified API",
        "docs": "/docs",
        "health": "/health",
        "ready": "/ready"
    }

from fastapi import Depends
from api.database.models import User
from api.auth.roles import require_role, Role

@app.get("/debug/roles")
async def debug_roles(current_user: User = Depends(require_role(Role.SUPER_ADMIN))):
    from api.database.db import async_session
    from api.database.models import User
    from sqlalchemy.future import select
    async with async_session() as db:
        result = await db.execute(select(User.email, User.role, User.department, User.department_id))
        users = result.all()
        return [{"email": u.email, "role": u.role, "department": u.department, "department_id": u.department_id} for u in users]

# ═══════════════════════════════════════════════════════════════
# SERVER ENTRYPOINT
# ═══════════════════════════════════════════════════════════════

def start():
    """
    Start the server with uvicorn.

    Architecture note:
    On Windows, uvicorn workers>1 uses multiprocessing.spawn which re-imports
    the entire module (including torch, transformers, ~2GB) in each child process.
    This is extremely slow and crashes. Instead, we run a single process with:
    - A 32-thread pool for asyncio.to_thread() (handles concurrent inference)
    - Semaphore-guarded model access (prevents OOM)
    - All async I/O (DB, OCR, etc.) via the event loop

    This single-process async architecture easily handles 60+ req/s.
    """
    is_dev = os.environ.get("AEGIS_DEV", "0") == "1"
    is_windows = platform.system() == "Windows"

    # On Windows: always 1 worker (multiprocessing + torch is broken)
    # On Linux: can use multiple workers safely (fork, not spawn)
    workers = 1 if is_windows else API_WORKERS

    if is_windows and API_WORKERS > 1:
        logger.info(
            f"Windows detected — using 1 process + 32-thread pool "
            f"(multiprocessing with torch is unsupported on Windows)"
        )

    uvicorn.run(
        "api.main:app",
        host=API_HOST,
        port=API_PORT,
        workers=workers,
        reload=is_dev,
        limit_concurrency=MAX_CONCURRENCY,
        access_log=is_dev,
        log_level=LOG_LEVEL.lower(),
    )


if __name__ == "__main__":
    start()
