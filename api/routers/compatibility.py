"""
AegisOne API — Compatibility & XAI Router
Exposes legacy /analyze/* and new /xai/* endpoints for full extension integration.
Also implements dashboard sync and policy fetching endpoints.
"""
import logging as _logging
import time
import tempfile
import os
import json
import uuid
import httpx
import asyncio
from fastapi import APIRouter, Form, UploadFile, File, HTTPException, Depends, Query, Body, Request
from typing import Dict, Any, List, Optional
from sqlalchemy import select, desc, func, update, cast, Date, or_, and_, String
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

from api.database.db import get_db
from api.services.anon_guard import require_signed_in_writer
from api.dependencies import get_current_user, get_scan_user
from api.config import MAX_FILE_SIZE_BYTES
import socket
import ipaddress
from urllib.parse import urlparse

def is_private_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False

def validate_url_for_ssrf(url: str, resolve: bool = False):
    """Reject non-http(s) schemes and, when `resolve=True` (i.e. the caller is about to
    make a live server-side request to this URL), reject hostnames that resolve to a
    private/loopback/link-local address — blocks SSRF against internal services and cloud
    metadata endpoints (169.254.169.254, localhost, Docker-internal hosts, etc.)."""
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty")
    url_lower = url.lower().strip()
    if url_lower.startswith("file://"):
        raise HTTPException(status_code=400, detail="Local file protocol is not allowed")
    
    parsed = urlparse(url)
    if parsed.scheme and parsed.scheme.lower() not in ("http", "https"):
        raise HTTPException(status_code=400, detail="Only HTTP/HTTPS protocols are allowed")
    
    hostname = parsed.hostname
    if not hostname:
        hostname = parsed.path.split('/')[0] if parsed.path else ""
    
    if not hostname:
        raise HTTPException(status_code=400, detail="Invalid URL hostname")

    if resolve:
        try:
            addrs = {info[4][0] for info in socket.getaddrinfo(hostname, None)}
        except socket.gaierror:
            raise HTTPException(status_code=400, detail="Could not resolve URL hostname")
        if any(is_private_ip(ip) for ip in addrs):
            raise HTTPException(status_code=400, detail="URL resolves to a private or internal address and cannot be fetched")

from api.database.models import (
    Device,
    Policy,
    SecurityEvent,
    ThreatReport,
    CredentialEvent,
    DownloadEvent,
    WebsiteScan,
    User,
    HoverScan,
    XAIReport,
)
from api.database.schemas import (
    DeviceHeartbeatRequest,
    DeviceRegisterRequest,
    PolicyResponse,
    SecurityEventIngestRequest,
    ThreatReportRequest,
    ThreatReportResponse,
)
from api.services.model_orchestrator import (
    predict_url, predict_text, predict_email, predict_image, process_attachment
)
from api.services.content_router import route_image_input_detailed
from api.services.xai_engine import (
    generate_tier1_explanation, generate_tier2_deep_explanation, build_grounded_findings, find_lure_phrases,
    llm_polish_available,
)
from api.services.redaction import redact_text
from api.logs import scan_log, event_log, short_target
import re as _re_mod
_re_sig = _re_mod.compile(r"^[^\w\"'(]+")
from api.services.security_score import compute_security_score
from api.services.revision_service import increment_org_revision, get_org_revision

router = APIRouter(tags=["Compatibility & XAI"])


def _to_builtin(value):
    """numpy scalars/arrays (float32 similarity scores, model probabilities) are not JSON
    serialisable; convert them so a scan never fails with HTTP 500 after the model has run."""
    if isinstance(value, dict):
        return {k: _to_builtin(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_builtin(v) for v in value]
    item = getattr(value, "item", None)
    if callable(item) and not isinstance(value, (str, bytes)):
        try:
            return item() if getattr(value, "ndim", 0) == 0 else _to_builtin(value.tolist())
        except Exception:
            return str(value)
    return value


def _scan_dept_id(user) -> str | None:
    """WebsiteScan.department_id is a plain String(64) (not an FK, unlike User.department_id's
    Integer), and the admin drilldown already compares against str(scope.department_id) - so the
    int id has to be stringified the same way on write, or a stored int-as-string would never
    match that comparison and department-scoped drilldowns would stay silently empty."""
    dept_id = getattr(user, "department_id", None)
    return str(dept_id) if dept_id is not None else None




DEFAULT_POLICY = {
    "org_id": "org_default",
    "org_name": "AegisOne Enterprise",
    "allowlist": ["localhost", "127.0.0.1"],
    "blocklist": ["phishsite.com", "malwaredownload.net"],
    "warninglist": [],
    "risk_thresholds": {"safe": 0.20, "warning": 0.50, "danger": 0.80},
}


from fastapi import APIRouter, Form, UploadFile, File, HTTPException, Depends, Query, Body, Request

async def _get_user_info(db: AsyncSession, user_email: str | None, request: Request | None = None):
    email = user_email
    if not email and request:
        email = request.headers.get("x-user-email") or request.headers.get("X-User-Email") or request.query_params.get("user_email")
    if not email:
        return None, "org_default"
    q = await db.execute(select(User).where(func.lower(User.email) == email.lower().strip()))
    u = q.scalar_one_or_none()
    if u:
        return u.id, getattr(u, "organization_id", "org_default") or "org_default"
    return None, "org_default"

# --- Compatibility Endpoints ---

from pydantic import BaseModel
from typing import Dict, Any, List

class ContextualScanRequest(BaseModel):
    url: str = ""
    text: str = ""
    urls: List[str] = []
    images: List[str] = []
    dom_signals: Dict[str, Any] = {}
    
class ContextualEnvelopeRequest(BaseModel):
    url: str = ""
    evidence: Dict[str, Any] = {}
    
from api.services.contextual_risk_engine import ContextualRiskEngine

_log = _logging.getLogger("aegisone.compat")
_contextual_engine = ContextualRiskEngine()

@router.post("/analyze/contextual")
async def api_contextual(request: ContextualEnvelopeRequest, current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    start = time.time()
    
    # Run contextual fusion with pure envelope
    contextual_result = _contextual_engine.resolve(request.evidence)
    
    # Extract final decision
    final_risk = contextual_result["final_risk"]
    decision = contextual_result["decision"]
    
    user_id = current_user.id
    org_id = current_user.organization_id or "org_default"
    
    scan = WebsiteScan(
        scan_id=f"scan_{uuid.uuid4().hex[:12]}",
        organization_id=org_id,
        user_id=user_id,
        department_id=_scan_dept_id(current_user),
        scan_type="contextual",
        url=request.url[:2048] if request.url else "Page Content",
        domain=request.url.split("/")[2] if "//" in request.url else "page_scan",
        risk_score=final_risk,
        threat_type=contextual_result["evidence_summary"]["semantic"],
        decision=decision.lower(),
        scan_duration_ms=round((time.time() - start) * 1000, 1),
        xai_explanation=json.dumps(contextual_result)
    )
    db.add(scan)
    await db.commit()
    
    contextual_result["latency_ms"] = scan.scan_duration_ms
    
    scan_log("fusion", current_user.email, request.url, final_risk, decision, scan.scan_duration_ms,
             f"corroboration={contextual_result['contextual_analysis']['corroboration_level']}")
    
    return contextual_result

@router.post("/analyze/full_page")
async def api_full_page(request: ContextualScanRequest, current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    start = time.time()
    
    text_result = {"phishing_probability": 0}
    if request.text and len(request.text.strip()) > 20:
        text_result = await predict_text(request.text[:3000])
        
    url_results = []
    page_url_result = None
    if request.url:
        u_res = await predict_url(request.url)
        if isinstance(u_res, dict):
            url_results.append(u_res)
            page_url_result = u_res

    if request.urls:
        tasks = []
        for u in request.urls[:30]:
            tasks.append(predict_url(u))
        res_list = await asyncio.gather(*tasks, return_exceptions=True)
        for u_res in res_list:
            if isinstance(u_res, dict):
                url_results.append(u_res)
                
    # Skipping images for brevity/performance unless provided
    image_results = []
    
    text_risk = text_result.get("phishing_probability", 0) * 100
    
    # The page is judged by ITS OWN address. Links on the page are reported (and badged one by one in the browser) but
    # do not make the page itself phishing: a search results page, a chat or a forum that links to a bad site is not a
    # bad site. Taking the worst link as the page's URL risk blocked google.com/search for one flagged result.
    url_risk = (page_url_result or {}).get("phishing_probability", 0) * 100 if page_url_result else 0.0

    evidence_envelope = {
        "url": { "available": page_url_result is not None, "risk": url_risk },
        "text": { "available": bool(request.text), "risk": text_risk },
        "visual": { "available": False, "risk": 0.0 },
        "dom": { "available": True, "signals": request.dom_signals }
    }
    
    # Run contextual fusion
    contextual_result = _contextual_engine.resolve(evidence_envelope)
    
    # Extract final decision
    final_risk = contextual_result["final_risk"]
    decision = contextual_result["decision"]
    
    user_id = current_user.id
    org_id = current_user.organization_id or "org_default"
    
    scan = WebsiteScan(
        scan_id=f"scan_{uuid.uuid4().hex[:12]}",
        organization_id=org_id,
        user_id=user_id,
        department_id=_scan_dept_id(current_user),
        scan_type="full_page",
        url=request.url[:2048] if request.url else "Page Content",
        domain=request.url.split("/")[2] if "//" in request.url else "page_scan",
        risk_score=final_risk,
        threat_type=contextual_result["evidence_summary"]["semantic"],
        decision=decision.lower(),
        scan_duration_ms=round((time.time() - start) * 1000, 1),
        xai_explanation=json.dumps(contextual_result)  # Storing the rich context in the DB
    )
    db.add(scan)
    await db.commit()
    
    contextual_result["latency_ms"] = scan.scan_duration_ms
    contextual_result["url_results"] = url_results
    contextual_result["image_results"] = image_results
    contextual_result["text_result"] = text_result
    
    scan_log("page", current_user.email, request.url, final_risk, decision, scan.scan_duration_ms,
             f"text={text_risk:.0f}%, corroboration={contextual_result['contextual_analysis']['corroboration_level']}")
    
    return contextual_result
@router.post("/analyze/url")
async def api_url(request: Request, url: str = Form(...), scan_type: str = Form("url"), form_actions: str = Form(None), dom_signals: str = Form(None), scan_id: str = Form(None), current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    validate_url_for_ssrf(url)
    start = time.time()
    
    target_scan_id = scan_id or request.headers.get("x-scan-id")
    if target_scan_id:
        existing = (await db.execute(select(WebsiteScan).where(WebsiteScan.scan_id == target_scan_id))).scalar_one_or_none()
        if existing and existing.xai_explanation:
            try:
                cached_res = json.loads(existing.xai_explanation)
                cached_res["latency_ms"] = existing.scan_duration_ms
                return cached_res
            except Exception:
                pass
    else:
        target_scan_id = f"scan_{uuid.uuid4().hex[:12]}"
        
    actions_list = None
    if form_actions:
        try:
            actions_list = json.loads(form_actions)
        except Exception:
            pass

    dom_signals_dict = {}
    if dom_signals:
        try:
            dom_signals_dict = json.loads(dom_signals)
        except Exception:
            pass

    page_signals = dict(dom_signals_dict) if isinstance(dom_signals_dict, dict) else {}
    if actions_list and not page_signals.get("form_actions"):
        page_signals["form_actions"] = actions_list
    result = await predict_url(url, actions_list, page_signals or None)

    if "error" in result:
        # PROCESSING_ERROR trace rather than inventing a score
        evidence_envelope = {
            "url": { "available": False, "risk": 0.0, "error": result["error"] },
            "text": { "available": False, "risk": 0.0 },
            "visual": { "available": False, "risk": 0.0 },
            "dom": { "available": bool(dom_signals_dict), "signals": dom_signals_dict }
        }
    else:
        score = result.get("phishing_probability", 0) * 100
        evidence_envelope = {
            "url": { 
                "available": True, 
                "risk": score,
                "confidence": result.get("confidence", 0.0),
                "source_type": "known_malicious" if result.get("evidence", {}).get("fusion_method", "").startswith("Cascade") else "heuristic_ml",
                "results": [{
                    "brand_impersonation": result.get("brand_impersonation", False),
                    "credential_lure_detected": result.get("credential_lure_detected", False),
                    "suspicious_tld": result.get("suspicious_tld", False),
                    "score": score,
                    # Full model evidence (target brand name, specific lexical anomalies, model
                    # explanation string) — previously discarded here and reduced to the three
                    # booleans above, which is why XAI explanations downstream had nothing
                    # specific to say. Kept alongside the summary booleans, not instead of them.
                    "model_evidence": result.get("evidence", {}),
                    "model_explanation": result.get("explanation", ""),
                }]
            },
            "text": { "available": False, "risk": 0.0 },
            "visual": { "available": False, "risk": 0.0 },
            "dom": { "available": bool(dom_signals_dict), "signals": dom_signals_dict }
        }
    
    contextual_result = _contextual_engine.resolve(evidence_envelope)
    final_risk = contextual_result["final_risk"]
    decision = contextual_result["decision"]
    
    user_id = current_user.id
    org_id = current_user.organization_id or "org_default"
    
    verdict_mapped = "safe" if decision.lower() in ("allow", "safe") else "warning" if decision.lower() in ("warn", "warning") else "danger"
    contextual_result["latency_ms"] = round((time.time() - start) * 1000, 1)
    contextual_result["phishing_probability"] = final_risk / 100.0
    contextual_result["prediction"] = "malicious" if decision == "BLOCK" else ("suspicious" if decision == "SUSPICIOUS" else "legitimate")
    contextual_result["category"] = result.get("category", "benign")
    contextual_result["top_words"] = result.get("top_words", [])
    contextual_result["scan_id"] = target_scan_id
    # Specific, grounded signals (target brand name, exact anomaly types, model's own
    # explanation string) for the XAI engine to quote directly instead of generic text.
    contextual_result["url_model_evidence"] = result.get("evidence", {})
    contextual_result["url_model_explanation"] = result.get("explanation", "")
    # plain sentences for the report (empty for a safe verdict: nothing to explain)
    try:
        from api.services.plain_reasons import url_reasons
        contextual_result["plain_reasons"] = url_reasons(url, result) if decision != "SAFE" and decision != "ALLOW" else []
    except Exception:
        contextual_result["plain_reasons"] = []
    contextual_result["target_url"] = url
    contextual_result["target_domain"] = url.split("/")[2] if "//" in url else url[:255]
    contextual_result = _to_builtin(contextual_result)

    # `category` from the URL model is a risk-severity label ("Safe"/"Suspicious"/"High Risk"),
    # not a threat classification — storing it as threat_type broke downstream analytics
    # bucketing and training-sample labels. Derive an actual threat_type from the decision instead.
    if decision == "BLOCK":
        threat_type = "credential_harvesting" if result.get("credential_lure_detected") else "phishing"
    elif decision == "SUSPICIOUS":
        threat_type = "phishing"
    else:
        threat_type = "benign"

    scan = WebsiteScan(
        scan_id=target_scan_id,
        organization_id=org_id,
        user_id=user_id,
        department_id=_scan_dept_id(current_user),
        scan_type=scan_type,
        url=url[:2048],
        domain=url.split("/")[2] if "//" in url else url[:255],
        risk_score=final_risk,
        threat_type=threat_type,
        verdict=verdict_mapped,
        decision=decision.lower(),
        scan_duration_ms=contextual_result["latency_ms"],
        xai_explanation=json.dumps(contextual_result)
    )
    db.add(scan)
    await increment_org_revision(db, org_id)
    await db.commit()
    
    contextual_result["latency_ms"] = scan.scan_duration_ms
    
    # Map back fields expected by old clients
    contextual_result["phishing_probability"] = final_risk / 100.0
    contextual_result["prediction"] = "malicious" if decision == "BLOCK" else ("suspicious" if decision == "SUSPICIOUS" else "legitimate")
    contextual_result["category"] = result.get("category", "benign")
    contextual_result["top_words"] = result.get("top_words", [])
    contextual_result["threat_type"] = threat_type
    
    scan_log("url", current_user.email, url, final_risk, decision, scan.scan_duration_ms,
             result.get('category', 'benign') if decision != 'ALLOW' else '')
    return contextual_result



def _context_around(text: str, phrase: str, radius: int = 60) -> str:
    """A short, redacted window of `text` around the first occurrence of `phrase`."""
    idx = text.lower().find(phrase.lower())
    if idx < 0:
        return ""
    snippet = text[max(0, idx - radius): idx + len(phrase) + radius]
    return redact_text(" ".join(snippet.split()))


def _safe_http_url(value: Optional[str]) -> Optional[str]:
    """Accept only a plain http(s) URL for the 'where did this come from' field."""
    if not value:
        return None
    value = value.strip()[:2048]
    return value if value.lower().startswith(("http://", "https://")) else None


@router.post("/analyze/text")
async def api_text(request: Request, text: str = Form(...), source_url: str = Form(None), current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    start = time.time()
    result = await predict_text(text)

    # Store the scan for dashboard analytics
    score = result.get("phishing_probability", 0) * 100
    decision = "block" if score >= 76 else "warn" if score >= 51 else "safe"

    user_id = current_user.id
    org_id = current_user.organization_id or "org_default"

    # What the text model actually keyed on — kept so the explanation can quote it later.
    # Only the matched scam phrases and a short redacted window around the first one are
    # stored, never the full text.
    lures = find_lure_phrases(text)
    top_words = [str(w) for w in (result.get("xai_words") or [])][:6]
    scan_id = f"scan_{uuid.uuid4().hex[:12]}"
    page_url = _safe_http_url(source_url)
    rich = {
        "scan_kind": "text",
        "final_risk": round(score, 1),
        "decision": decision.upper(),
        "source_model": "Text phishing model",
        "target_url": page_url or "Selected text",
        "target_domain": (page_url.split("/")[2] if page_url else "text_scan"),
        "text_evidence": {
            "probability": round(float(result.get("phishing_probability", 0) or 0), 3),
            "lures": lures,
            "top_words": top_words,
            "context": _context_around(text, lures[0]) if lures else "",
            "length": len(text),
            "model_note": result.get("explanation", ""),
        },
    }

    scan = WebsiteScan(
        scan_id=scan_id,
        organization_id=org_id,
        user_id=user_id,
        department_id=_scan_dept_id(current_user),
        scan_type="text",
        url="Text Snippet: " + text[:100],
        domain="text_scan",
        risk_score=score,
        threat_type=result.get("prediction", "benign"),
        decision=decision,
        scan_duration_ms=round((time.time() - start) * 1000, 1),
        xai_explanation=json.dumps(rich),
    )
    db.add(scan)
    await db.commit()

    result["latency_ms"] = scan.scan_duration_ms
    result["scan_id"] = scan_id
    # The extension reads `top_words` everywhere; the text model emits `xai_words`.
    result.setdefault("top_words", top_words)
    result["lures"] = lures
    scan_log("text", current_user.email, page_url or f"text ({len(text)} chars)", score, decision, scan.scan_duration_ms,
             ", ".join(lures[:2]))
    return result

_ACTION_WORDS = _re_mod.compile(
    r"sign in|log in|login|verify|confirm|refund|claim|payment|pay now|invoice|password|shared with you|"
    r"view (?:the )?(?:document|recording|invoice|file)|update your|unlock|re-?activate|within \d+ hours|expires?",
    _re_mod.I)


@router.post("/analyze/email")
async def api_email(
    request: Request,
    sender: str = Form(""),
    subject: str = Form(""),
    body: str = Form(""),
    thread_url: str = Form(""),
    scan_id: str = Form(None),
    link_signals: str = Form(None),
    attach_signals: str = Form(None),
    reply_to: str = Form(""),
    current_user: User = Depends(get_scan_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Email phishing analysis endpoint.

    Privacy contract:
    - Email body and thread_url are used transiently for ML inference ONLY.
    - They are discarded immediately after inference and NEVER persisted.
    - Only security telemetry (risk score, verdict, factor codes) is stored.
    - subject_preview / sender_preview are stored for the employee's own reference
      and are NEVER returned to admin or supervisor analytics scopes.
    """
    from api.database.models import EmailSecurityEvent

    start = time.time()

    # Idempotency: if this scan_id was already processed, return cached result
    target_scan_id = scan_id or request.headers.get("x-scan-id")
    if target_scan_id:
        existing = (
            await db.execute(
                select(EmailSecurityEvent).where(EmailSecurityEvent.scan_id == target_scan_id)
            )
        ).scalar_one_or_none()
        if existing:
            return {
                "phishing_probability": existing.risk_score / 100.0,
                "prediction": existing.threat_type or ("phishing_email" if existing.risk_score >= 50 else "safe_email"),
                "verdict": existing.verdict,
                "decision": existing.decision,
                "top_words": existing.factor_codes or [],
                "latency_ms": existing.scan_duration_ms,
                "_cached": True,
            }
    else:
        target_scan_id = f"scan_{uuid.uuid4().hex[:12]}"

    # ── ML Inference (body used here only, immediately discarded) ───────────
    result = await predict_email(sender, subject, body)
    # Scam-style phrases are matched now, while the body is in memory, so the explanation can
    # quote them. Only the matched phrases from a fixed list are kept - never the text itself.
    email_lures = find_lure_phrases(f"{subject}\n{body}")
    raw_body_for_action = body[:6000]

    # Each link in the body is scored by the URL pipeline (bounded: 8 links, 6 s). Only the scores
    # are kept; the addresses are returned to the caller and never stored.
    from api.services.model_orchestrator import extract_urls_from_text
    body_urls = list(dict.fromkeys(extract_urls_from_text(f"{subject}\n{body}")))[:8]
    link_items = []
    if body_urls:
        try:
            link_preds = await asyncio.wait_for(asyncio.gather(*[predict_url(u) for u in body_urls], return_exceptions=True), timeout=6)
        except Exception as _e:
            _logging.getLogger("aegisone.email").warning("email link scoring failed: %r", _e)
            link_preds = []
        for u, lp in zip(body_urls, link_preds):
            if isinstance(lp, dict) and "error" not in lp:
                host = _event_host(u)
                link_items.append({"url": u[:200], "domain": host, "score": int(round(float(lp.get("phishing_probability", 0)) * 100)),
                                   "category": lp.get("category")})
    # body is no longer referenced after this point
    del body

    text_score = result.get("phishing_probability", 0) * 100
    link_max = max((i["score"] for i in link_items), default=0)
    # A link lifts the verdict when the URL pipeline is confident (newsletters are full of tracking links), or when
    # it is moderately suspicious AND the message asks the reader to sign in / verify / pay / claim something.
    asks_for_action = bool(_ACTION_WORDS.search(subject + " " + raw_body_for_action)) or bool(email_lures) or bool(result.get("scam_signals"))
    score = max(text_score, link_max) if (link_max >= 75 or (link_max >= 55 and asks_for_action)) else text_score
    # Business e-mail compromise: identity spoofing + a money request (often with no link at all). Only the matched
    # signal descriptions are kept, never the text. The floor applies only when both identity AND request are present.
    from api.services.bec import detect_bec
    _org_dom = (current_user.email or "").split("@")[-1] if getattr(current_user, "email", None) else None
    bec = detect_bec(sender, subject, raw_body_for_action, org_domain=_org_dom, reply_to=reply_to)
    if bec["floor"]:
        score = max(score, bec["floor"] * 100)
        result["prediction"] = "business_email_compromise"
        result["xai_words"] = (["business e-mail compromise pattern"] + list(result.get("xai_words") or []))[:20]
    decision = "block" if score >= 76 else "warn" if score >= 51 else "safe"
    verdict = "phishing" if score >= 75 else "suspicious" if score >= 35 else "safe"
    severity = "critical" if score >= 90 else "high" if score >= 75 else "medium" if score >= 50 else "low"

    user_id = current_user.id
    org_id = current_user.organization_id or "org_default"
    dept_id = getattr(current_user, "department_id", None)

    # Truncate subject/sender for employee reference only (max 200 chars)
    subj_preview = (subject.strip() or "")[:200] or None
    sndr_preview = (sender.strip() or "")[:200] or None

    # Raw XAI top-words from model (these are model-internal tokens, not email quotes)
    factor_codes = result.get("top_words") or result.get("xai_words") or []
    if isinstance(factor_codes, list):
        factor_codes = [str(w)[:40] for w in factor_codes[:20]]  # cap each word length

    model_ver = result.get("model_version", "email-v1")

    event = EmailSecurityEvent(
        scan_id=target_scan_id,
        user_id=user_id,
        organization_id=org_id,
        department_id=dept_id,
        risk_score=round(score),
        verdict=verdict,
        decision=decision,
        severity=severity,
        threat_type=result.get("prediction", "phishing_email" if score >= 50 else "safe_email"),
        factor_codes=factor_codes,
        model_version=model_ver,
        subject_preview=subj_preview,
        sender_preview=sndr_preview,
        scan_duration_ms=round((time.time() - start) * 1000, 1),
    )
    db.add(event)
    await increment_org_revision(db, org_id)
    await db.commit()

    # ── Safe console log (NO body content) ─────────────────────────────────
    scan_log("email", current_user.email, subj_preview or "email", score, decision, event.scan_duration_ms,
             ", ".join(str(c) for c in factor_codes[:3]))

    # Grounded explanation for this exact email (built in memory; not persisted).
    def _clean_list(raw):
        try:
            vals = json.loads(raw) if raw else []
        except Exception:
            vals = []
        out = []
        for v in vals[:8] if isinstance(vals, list) else []:
            t = _re_sig.sub("", str(v)).strip()[:200]
            if t:
                out.append(t[0].lower() + t[1:])
        return out

    # Rule-based signal labels travel in the same list as the model's attention words, but they are
    # not words the model "paid attention to" - keep them out of that sentence and list them as findings.
    _rule_signals = {str(x) for x in (result.get("scam_signals") or [])}
    rich = {
        "scan_kind": "email", "final_risk": round(score, 1), "source_model": "Email phishing model",
        "text_evidence": {"lures": email_lures, "top_words": [str(w) for w in factor_codes if str(w) not in _rule_signals][:6], "context": ""},
    }
    xai = generate_tier1_explanation(
        {"risk_score": round(score), "scan_type": "email", "url": subj_preview or "email", "domain": "email"},
        rich_evidence=rich,
    )
    extra = _clean_list(link_signals) + _clean_list(attach_signals)
    extra = [str(x) for x in (result.get("scam_signals") or [])] + extra
    if extra and score >= 20:
        xai["main_reasons"] = (xai["main_reasons"] + [e[0].upper() + e[1:] for e in extra])[:8]

    flagged_links = [i for i in link_items if i["score"] >= 50]
    components = {
        "text": {"score": int(round(text_score)), "label": "Message wording",
                 "signals": ([str(x) for x in (result.get("scam_signals") or [])] + email_lures)[:5]},
        "links": {"label": "Links", "count": len(link_items), "max_score": link_max, "flagged": len(flagged_links),
                  "items": sorted(link_items, key=lambda i: -i["score"])[:8]},
    }
    top = max((("links", link_max), ("text", int(round(text_score)))), key=lambda kv: kv[1])
    components["dominant"] = top[0] if top[1] >= 50 else None
    components["summary"] = (
        (f"{len(flagged_links)} of {len(link_items)} link(s) look dangerous" if flagged_links else "")
        + ("; " if flagged_links and text_score >= 50 else "")
        + ("the message wording matches phishing patterns" if text_score >= 50 else "")
    ) or "No component looked dangerous"

    return {
        "phishing_probability": score / 100.0,
        "prediction": event.threat_type,
        "verdict": verdict,
        "decision": decision,
        "components": components,
        "top_words": factor_codes,
        "lures": email_lures,
        "bec": {k: bec[k] for k in ("level", "score", "signals")},
        "xai": {
            "summary": xai["summary"],
            "main_reasons": xai["main_reasons"],
            "recommendations": xai["recommendations"],
            "scan_kind": "email",
        },
        "latency_ms": event.scan_duration_ms,
    }


@router.post("/analyze/image")
async def api_image(request: Request, file: UploadFile = File(...), source_url: str = Form(None), current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    start = time.time()
    data = await file.read()
    detailed = await route_image_input_detailed(data)
    results = detailed["results"]
    ocr_text = detailed["ocr_text"]
    qr_payloads = detailed.get("qr_payloads") or []

    overall_prob = 0.0
    predictions = []

    for r in results:
        overall_prob = max(overall_prob, r.get("phishing_probability", 0.0))
        predictions.append(r.get("prediction", "legitimate"))

    is_phish = overall_prob >= 0.5

    score = overall_prob * 100
    decision = "block" if score >= 76 else "warn" if score >= 51 else "safe"

    user_id = current_user.id
    org_id = current_user.organization_id or "org_default"

    # Record exactly what each stage saw so the explanation can say *why* — the picture
    # itself, the words written in it, or a link shown in it — instead of a bare score.
    visual = next((r for r in results if r.get("model") == "image"), {})
    ocr_text_results = [r for r in results if r.get("model") in ("text", "email")]
    ocr_url_results = [r for r in results if r.get("model") in ("url", "url_feature_extractor")]
    from api.services.model_orchestrator import extract_urls_from_text
    ocr_urls = extract_urls_from_text(ocr_text) if ocr_text else []
    embedded = []
    for i, ur in enumerate(ocr_url_results[:5]):
        embedded.append({
            "url": (ocr_urls[i] if i < len(ocr_urls) else "a link in the image")[:200],
            "risk": round(float(ur.get("phishing_probability", 0) or 0) * 100),
            "signals": [str(s) for s in ((ur.get("evidence") or {}).get("signals") or [])][:3],
        })
    qr_det = {d["payload"]: d for d in (detailed.get("qr_details") or [])}
    qr_scored = []
    for p in qr_payloads:
        d = qr_det.get(p[:300], {})
        risk = round(max((float(r.get("phishing_probability", 0) or 0) for r in results
                          if r.get("from_qr") and r.get("qr_payload") == p[:300]), default=0.0) * 100)
        qr_scored.append({"payload": redact_text(p)[:200], "risk": risk, "kind": d.get("kind", "text"),
                          "leads_to": redact_text(d.get("leads_to", p))[:200], "reasons": [str(x)[:160] for x in d.get("reasons", [])][:3]})
    ocr_lures = find_lure_phrases(ocr_text)
    ocr_text_prob = max((float(r.get("phishing_probability", 0) or 0) for r in ocr_text_results), default=0.0)
    visual_prob = float(visual.get("phishing_probability", 0) or 0)
    driver = max(
        [("the image itself", visual_prob), ("the text written in it", ocr_text_prob)]
        + [("a link shown in it", e["risk"] / 100.0) for e in embedded]
        + [("a QR code in it", q["risk"] / 100.0) for q in qr_scored],
        key=lambda x: x[1],
    )[0]
    page_url = _safe_http_url(source_url)
    scan_id = f"scan_{uuid.uuid4().hex[:12]}"
    image_evidence = {
        "visual_probability": round(visual_prob, 3),
        "visual_flagged": visual.get("prediction") == "phishing",
        "ocr_excerpt": redact_text(" ".join(ocr_text.split())[:160]) if ocr_text else "",
        "ocr_chars": len(ocr_text),
        "ocr_lures": ocr_lures,
        "ocr_text_probability": round(ocr_text_prob, 3),
        "embedded_urls": embedded,
        "qr_codes": qr_scored,
        "driver": driver,
    }
    rich = {
        "scan_kind": "image",
        "final_risk": round(score, 1),
        "decision": decision.upper(),
        "source_model": "Image model + OCR text/link models",
        "target_url": page_url or "Uploaded image",
        "target_domain": (page_url.split("/")[2] if page_url else "image_scan"),
        "image_evidence": image_evidence,
    }
    findings = build_grounded_findings({"scan_type": "image", "risk_score": round(score)}, rich)["findings"]

    scan = WebsiteScan(
        scan_id=scan_id,
        organization_id=org_id,
        user_id=user_id,
        department_id=_scan_dept_id(current_user),
        scan_type="image",
        url=page_url or ("Image Upload: " + (file.filename or "unknown")[:100]),
        domain=(page_url.split("/")[2] if page_url else "image_scan"),
        risk_score=score,
        threat_type="phishing" if is_phish else "benign",
        decision=decision,
        scan_duration_ms=round((time.time() - start) * 1000, 1),
        xai_explanation=json.dumps(rich),
    )
    db.add(scan)
    await db.commit()
    
    scan_log("image", current_user.email, page_url or (file.filename or "upload"), score, decision, scan.scan_duration_ms,
             f"driver={driver}")
    return {
        "prediction": "phishing" if is_phish else "legitimate",
        "confidence": round(overall_prob if is_phish else 1.0 - overall_prob, 4),
        "phishing_probability": round(overall_prob, 4),
        "model": "image_ocr_composite",
        "sub_results": results,
        "scan_id": scan_id,
        "score": round(score),
        "findings": findings,
        "image_evidence": image_evidence,
        "latency_ms": scan.scan_duration_ms
    }


@router.post("/analyze/document")
async def api_document(file: UploadFile = File(...), current_user: User = Depends(get_scan_user)):
    start = time.time()
    import tempfile
    raw = await file.read()
    if len(raw) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size: {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB",
        )
    # Size is checked before the temp file is even created - mkstemp()'s raw fd must be closed
    # (os.fdopen below does that) before the file can be deleted at all on Windows, so rejecting
    # early here means there's never an open, unclosed handle for the finally block to trip over.
    suffix = os.path.splitext(file.filename)[1] if file.filename else ""
    fd, temp_path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        raw_result = await process_attachment(temp_path)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
            
    # process_attachment() (model_orchestrator.py::_process_attachment_sync) already computes
    # the real verdict from macros + heuristic score + text model + any embedded URLs, and
    # returns it as raw_result["prediction"]/["phishing_probability"]. The check this replaced
    # compared raw_result["heuristic_risk"] (always a 0.0-1.0 float) to the string "high", which
    # can never be true, and then discarded the real computed probability for a hardcoded
    # 0.95/0.05 - this now uses what was already correctly computed instead of redoing it worse.
    is_phish = raw_result.get("prediction") == "phishing"
    prob = float(raw_result.get("phishing_probability", 0.95 if is_phish else 0.05))
    dur = round((time.time() - start) * 1000, 1)

    scan_log("doc", "-", file.filename or "document", prob * 100, "BLOCK" if is_phish else "SAFE", dur)

    return {
        "prediction": "phishing" if is_phish else "legitimate",
        "confidence": prob if is_phish else 1.0 - prob,
        "phishing_probability": prob,
        "model": "document_orchestrator",
        "sub_results": raw_result.get("sub_results", {}),
        "findings": raw_result.get("phishing_signals", []),
        "latency_ms": round((time.time() - start) * 1000, 1)
    }

@router.post("/analyze/download_url")
async def api_download_url(url: str = Form(...), current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    start = time.time()

    # This endpoint fetches `url` server-side and runs it through attachment analysis.
    # It previously also treated any string that matched a path on the server's own
    # filesystem (with or without a file:// prefix) as something to read and analyze
    # directly — meaning any caller could submit e.g. "/app/.env" or "/etc/passwd" and
    # get it processed. There is no legitimate caller that needs local-path support (the
    # extension always sends a real http(s) download URL it intercepted), so that branch
    # is removed outright rather than sandboxed. The remaining live-fetch path is guarded
    # against SSRF (private/loopback/link-local targets) below.
    validate_url_for_ssrf(url, resolve=True)

    from urllib.parse import urlparse
    parsed = urlparse(url)
    path_part = parsed.path
    suffix = os.path.splitext(path_part)[1] or ".bin"

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            MAX_BYTES = 10 * 1024 * 1024
            chunks = []
            total = 0
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                ct = response.headers.get("content-type", "")
                if suffix == ".bin":
                    ct_map = {
                        "application/pdf": ".pdf",
                        "application/zip": ".zip",
                        "text/html": ".html",
                        "application/msword": ".doc",
                        "application/vnd.openxmlformats": ".docx",
                        "text/plain": ".txt",
                    }
                    for mime, ext in ct_map.items():
                        if mime in ct:
                            suffix = ext
                            break
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    chunks.append(chunk)
                    total += len(chunk)
                    if total > MAX_BYTES:
                        break

        file_bytes = b"".join(chunks)
    except Exception as e:
        # predict_url is already an async function - wrapping it in asyncio.to_thread() would
        # just run the (synchronous) act of creating a coroutine object in a thread and return
        # that unawaited coroutine as url_pred, which has no .get() method, so this silently
        # always produced a 0.0 risk no matter what the URL check actually found.
        url_pred = await predict_url(url)
        results = {
            "source_url": url,
            "file_type": "unknown",
            "file_size_kb": 0.0,
            "macros_found": False,
            "heuristic_risk": url_pred.get("phishing_probability", 0.0) if isinstance(url_pred, dict) else 0.0,
            "vba_analysis": None,
            "sub_results": {},
            "note": f"Could not fetch file ({e}) — URL-only check"
        }
    else:
        fd, temp_path = tempfile.mkstemp(suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(file_bytes)
            extraction = await process_attachment(temp_path)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

        results = {
            "source_url": url,
            "file_type": extraction.get("file_type", "unknown"),
            "file_size_kb": round(len(file_bytes) / 1024, 1),
            "macros_found": extraction.get("macros_found", False),
            "heuristic_risk": extraction.get("heuristic_risk", 0.0),
            "vba_analysis": extraction.get("vba_analysis"),
            "sub_results": extraction.get("sub_results", {}),
        }

    sub_res = results.get("sub_results", {})
    text_pred = sub_res.get("text", {})
    url_results = sub_res.get("urls", [])
    
    is_phishing = False
    phishing_signals = []

    if results["heuristic_risk"] >= 0.5:
        is_phishing = True
        phishing_signals.append(f"Heuristic risk {results['heuristic_risk']:.0%}")
    if results["macros_found"]:
        is_phishing = True
        phishing_signals.append("Malicious macros found")
    if text_pred.get("prediction") == "phishing":
        is_phishing = True
        phishing_signals.append(f"Text AI: {text_pred.get('phishing_probability',0):.0%} risk")
    bad_urls = [u for u in url_results if u.get("phishing_probability", 0) > 0.5]
    if bad_urls:
        is_phishing = True
        phishing_signals.append(f"{len(bad_urls)} malicious URL(s) inside file")

    max_prob = max(
        results["heuristic_risk"],
        text_pred.get("phishing_probability", 0),
        max((u.get("phishing_probability", 0) for u in url_results), default=0),
    )

    results["prediction"] = "phishing" if is_phishing else "legitimate"
    results["final_prediction"] = results["prediction"]
    results["phishing_signals"] = phishing_signals
    results["phishing_probability"] = round(max_prob, 4)
    results["latency_ms"] = round((time.time() - start) * 1000, 1)
    
    # Store DownloadEvent in DB
    try:
        from urllib.parse import urlparse
        import uuid
        parsed = urlparse(url)
        filename = os.path.basename(parsed.path) or "unknown_file"
        file_ext = os.path.splitext(filename)[1][:32] or ""
        filename = filename[:512]
        
        db.add(DownloadEvent(
            download_id=f"dl-{uuid.uuid4()}",
            organization_id=current_user.organization_id if current_user.id else "org_default",
            user_id=str(current_user.id) if current_user.id else None,
            filename=filename,
            extension=file_ext,
            file_size_kb=results.get("file_size_kb", 0.0),
            risk_score=int(results["phishing_probability"] * 100),
            threat_type="Malicious File" if is_phishing else "Safe",
            decision="block" if results["phishing_probability"] >= 0.75 else ("warn" if is_phishing else "allow"),
            macros_found=results.get("macros_found", False)
        ))
        await db.commit()
    except Exception as e:
        _log.warning("Could not store download event: %s", e)
    
    return results


@router.post("/xai/explain")
async def api_explain(evidence: Dict[str, Any] = Body(...), current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    start = time.time()

    # Look up the full server-stored evidence for this exact scan (target brand name,
    # specific lexical tricks, model's own explanation string) rather than relying only
    # on the thin payload the caller reconstructed client-side — this is the ground truth.
    rich_evidence = None
    scan_id = evidence.get("scan_id")
    if scan_id:
        scan_row = (await db.execute(select(WebsiteScan).where(WebsiteScan.scan_id == scan_id))).scalar_one_or_none()
        if scan_row and scan_row.xai_explanation:
            try:
                rich_evidence = json.loads(scan_row.xai_explanation)
            except Exception:
                rich_evidence = None

    # Real domain age (RDAP, cached) for flagged page scans; short budget so the endpoint stays fast.
    try:
        _u = evidence.get("url") or evidence.get("domain") or ""
        if _u and int(evidence.get("risk_score") or 0) >= 20 and "domain_age_days" not in evidence:
            from api.services.domain_intel import lookup_domain_age
            _age = await asyncio.wait_for(lookup_domain_age(_u), timeout=1.5)
            if _age.get("age_days") is not None:
                evidence["domain_age_days"] = _age["age_days"]
    except Exception:
        pass

    tier1 = generate_tier1_explanation(evidence, rich_evidence=rich_evidence)

    # Opportunistically ask the LLM to polish the wording within a tight timeout so this
    # endpoint stays fast. On a cold Ollama instance the first call will time out here —
    # that's fine, Tier 1 is already a real, grounded explanation — but the background
    # task (shielded from cancellation) keeps running, so Ollama finishes loading and the
    # NEXT request completes within the timeout and gets the polished version.
    # Skipped entirely while Ollama is known to be unreachable, so a deployment without it
    # answers at Tier 1 speed (~1 ms) instead of always waiting out the timeout.
    if not llm_polish_available():
        bg_task = None
    else:
        bg_task = asyncio.create_task(generate_tier2_deep_explanation(tier1))
    try:
        if bg_task is None:
            raise asyncio.TimeoutError()
        tier2 = await asyncio.wait_for(asyncio.shield(bg_task), timeout=2.5)
        # Only adopt the Tier 2 result if an LLM actually polished it — its own final
        # fallback stage just echoes the Tier 1 summary back with a less informative
        # tier label, which would otherwise overwrite "tier1_fast" for no reason.
        if tier2.get("deep_explanation") and tier2.get("source") != "fallback":
            tier1["summary"] = tier2["deep_explanation"]
            tier1["xai_tier"] = tier2["xai_tier"]
            tier1["llm_model"] = tier2.get("model")
    except (asyncio.TimeoutError, Exception):
        pass  # bg_task keeps running in the background; Tier 1 summary stands for this call

    tier1["latency_ms"] = round((time.time() - start) * 1000, 1)

    target = evidence.get("url") or evidence.get("target") or "Page/Email Evidence"
    event_log("XAI", f"{tier1.get('scan_kind', 'page'):<5} {tier1.get('xai_tier', '')} "
                     f"{'grounded' if tier1.get('grounded_in_scan_record') else 'client-only'} "
                     f"{tier1['latency_ms']:.0f}ms  {short_target(str(target), 60)}")

    return tier1


# --- Policy & Ingest Endpoints ---

@router.get("/policy/current", response_model=PolicyResponse)
async def get_current_policy(
    device_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Returns the organization security policy for the requesting device."""
    org_id = DEFAULT_POLICY["org_id"]
    if device_id:
        device_res = await db.execute(select(Device).where(Device.device_id == device_id))
        device = device_res.scalar_one_or_none()
        if device and device.organization_id:
            org_id = device.organization_id

    rows = await db.execute(
        select(Policy).where(Policy.organization_id == org_id, Policy.enabled == True)  # noqa: E712
        .order_by(Policy.priority.asc())
    )
    policies = rows.scalars().all()
    if not policies:
        return PolicyResponse(**DEFAULT_POLICY)

    allowlist = []
    blocklist = []
    warninglist = []
    risk_thresholds = dict(DEFAULT_POLICY["risk_thresholds"])
    for policy in policies:
        value = policy.value.strip()
        if policy.policy_type == "allowlist":
            allowlist.append(value)
        elif policy.policy_type == "blocklist":
            blocklist.append(value)
        elif policy.policy_type == "warninglist":
            warninglist.append(value)
        elif policy.policy_type == "threshold":
            try:
                key, raw_value = value.split("=", 1)
                risk_thresholds[key.strip()] = float(raw_value.strip())
            except Exception:
                pass

    return PolicyResponse(
        org_id=org_id,
        org_name=DEFAULT_POLICY["org_name"],
        allowlist=allowlist or DEFAULT_POLICY["allowlist"],
        blocklist=blocklist or DEFAULT_POLICY["blocklist"],
        warninglist=warninglist,
        risk_thresholds=risk_thresholds,
    )


def _event_host(url) -> str:
    try:
        from urllib.parse import urlparse
        return (urlparse(url if "://" in str(url) else "http://" + str(url)).hostname or "").lower()
    except Exception:
        return ""


def _auth_org(user) -> str:
    """Tenant comes from the authenticated token, never from a client-supplied org id."""
    return getattr(user, "organization_id", None) or DEFAULT_POLICY["org_id"]


class AllowlistRequest(BaseModel):
    domain: str

@router.post("/policy/allowlist")
async def add_policy_allowlist(payload: AllowlistRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Adds a domain to the caller's organization allowlist (never to other orgs or a process-wide default)."""
    domain = payload.domain.strip().lower()
    if not domain:
        return {"ok": False, "reason": "empty domain"}
    org_id = getattr(current_user, "organization_id", None) or DEFAULT_POLICY["org_id"]

    existing = await db.execute(select(Policy).where(
        Policy.organization_id == org_id, Policy.policy_type == "allowlist", Policy.value == domain))
    if not existing.scalars().first():
        # Policy has no policy_id / name columns - passing them raised TypeError and made this endpoint always 500.
        db.add(Policy(
            organization_id=org_id,
            policy_type="allowlist",
            value=domain,
            action="allow",
            enabled=True,
            priority=10,
            created_by=current_user.email,
        ))
        await db.commit()

    return {"ok": True, "domain": domain}


@router.post("/devices/register")
async def register_device(payload: DeviceRegisterRequest, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_scan_user)):
    require_signed_in_writer(current_user)   # anonymous callers may scan, never write records (api/services/anon_guard.py)
    try:
        # Ownership comes from the signed-in token, never from an email the client claims.
        if current_user.id is not None:
            payload.user_id = current_user.id
            payload.organization_id = current_user.organization_id or payload.organization_id
        else:
            payload.user_id = None

        # Try to find existing device
        device = await db.scalar(select(Device).where(Device.device_id == payload.device_id))
        if device and current_user.id is not None and device.organization_id and device.organization_id != _auth_org(current_user):
            # A device id already registered to another organization can't be claimed from this one.
            raise HTTPException(status_code=409, detail="This device is registered to a different organization.")
        if not device:
            device = Device(
                device_id=payload.device_id,
                organization_id=_auth_org(current_user),
                user_id=payload.user_id,
                browser=payload.browser,
                browser_version=payload.browser_version,
                os=payload.os,
                status="active",
            )
            db.add(device)
        else:
            device.organization_id = device.organization_id or _auth_org(current_user)
            device.user_id = payload.user_id if payload.user_id is not None else device.user_id
            device.browser = payload.browser
            device.browser_version = payload.browser_version
            device.os = payload.os
            device.status = "active"
        await db.commit()
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        # Fetch the existing one again and update to handle concurrent race conditions
        device = await db.scalar(select(Device).where(Device.device_id == payload.device_id))
        if device:
            device.organization_id = device.organization_id or _auth_org(current_user)
            device.user_id = payload.user_id if payload.user_id is not None else device.user_id
            device.browser = payload.browser
            device.browser_version = payload.browser_version
            device.os = payload.os
            device.status = "active"
            await db.commit()
        else:
            raise e
            
    return {"ok": True, "device_id": payload.device_id, "organization_id": device.organization_id}


@router.post("/devices/heartbeat")
async def heartbeat_device(payload: DeviceHeartbeatRequest, current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    require_signed_in_writer(current_user)   # anonymous callers may scan, never write records (api/services/anon_guard.py)
    try:
        device = await db.scalar(select(Device).where(Device.device_id == payload.device_id))
        if device and current_user.id is not None and device.organization_id and device.organization_id != _auth_org(current_user):
            raise HTTPException(status_code=409, detail="This device is registered to a different organization.")
        if not device:
            device = Device(
                device_id=payload.device_id,
                organization_id=_auth_org(current_user) if current_user.id is not None else DEFAULT_POLICY["org_id"],
                browser=payload.browser,
                browser_version=payload.browser_version,
                os=payload.os,
                status="active",
            )
            db.add(device)
        else:
            device.browser = payload.browser
            device.browser_version = payload.browser_version
            device.os = payload.os
            device.status = "active"
        await db.commit()
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        device = await db.scalar(select(Device).where(Device.device_id == payload.device_id))
        if device:
            device.browser = payload.browser
            device.browser_version = payload.browser_version
            device.os = payload.os
            device.status = "active"
            await db.commit()
        else:
            raise e
    return {"ok": True, "device_id": payload.device_id, "status": "active"}


@router.post("/events/ingest")
async def ingest_security_events(payload: SecurityEventIngestRequest, request: Request, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_scan_user)):
    """
    Ingests batch security events from the browser extension.
    Persists them to the database.
    """
    require_signed_in_writer(current_user)   # anonymous callers may scan, never write records (api/services/anon_guard.py)
    persisted = 0
    # Every event is attributed to the authenticated caller (or to nobody), regardless of
    # the user_id / org_id / email values the client put inside the event.
    auth_user_id = current_user.id
    auth_org_id = current_user.organization_id if auth_user_id is not None else None

    for event in payload.events:
        event_id = event.id or str(uuid.uuid4())
        
        # Deduplication check to prevent UNIQUE constraint failures
        existing = await db.execute(select(SecurityEvent).where(SecurityEvent.event_id == event_id))
        if existing.scalar_one_or_none():
            continue
            
        details = event.details or {}
        
        # Privacy: NEVER store intercepted plaintext credentials
        safe_dump = event.model_dump()
        if safe_dump.get("details"):
            safe_dump["details"].pop("password", None)
            safe_dump["details"].pop("username", None)
            safe_dump["details"].pop("email", None)
            
        user_id_int = auth_user_id
        user_id_str = str(auth_user_id) if auth_user_id is not None else None

        entry = SecurityEvent(
            event_id=event_id,
            organization_id=auth_org_id or DEFAULT_POLICY["org_id"],
            user_id=user_id_str,
            device_id=event.device_id,
            event_type=event.type,
            severity="high" if (event.risk_score or 0) >= 80 else "medium" if (event.risk_score or 0) >= 50 else "low",
            module=details.get("module", "extension"),
            decision=details.get("decision", event.verdict or "allow"),
            risk_score=event.risk_score or 0,
            details=json.dumps(safe_dump),
        )
        db.add(entry)
        persisted += 1

        # Print debug log to console

        if event.type == "credential_warning":
            db.add(CredentialEvent(
                credential_event_id=event_id,
                # tenant and user come from the authenticated token, never from the event body
                organization_id=auth_org_id or DEFAULT_POLICY["org_id"],
                user_id=user_id_str,
                domain=(_event_host(event.url) or str(details.get("domain") or ""))[:255] or None,
                website_scan_id=details.get("website_scan_id"),
                form_action=details.get("form_action", ""),
                credential_type=details.get("credential_type", "unknown"),
                blocked=details.get("blocked", False),
                user_action=details.get("user_action", "warned"),
            ))
        elif event.type in {"download_blocked", "download_allowed"}:
            raw_filename = details.get("filename") or event.url or "unknown"
            db.add(DownloadEvent(
                download_id=event_id,
                organization_id=auth_org_id or DEFAULT_POLICY["org_id"],
                user_id=user_id_str,
                filename=str(raw_filename)[:500],
                extension=str(details.get("extension", ""))[:32],
                sha256=str(details.get("sha256", ""))[:64],
                file_size_kb=float(details.get("size", 0) or 0) / 1024,
                risk_score=event.risk_score or 0,
                decision=str(details.get("decision", event.verdict or "allow"))[:32],
            ))
        elif event.type in {"threat_report", "false_positive_reported"}:
            status_val = "false_positive" if event.type == "false_positive_reported" else "submitted"
            reason_val = details.get("user_note") or details.get("reason") or ("User reported False Positive" if event.type == "false_positive_reported" else "Threat reported by user")
            db.add(ThreatReport(
                report_id=event_id,
                organization_id=auth_org_id or DEFAULT_POLICY["org_id"],
                user_id=user_id_str,
                website=event.url or event.domain or "",
                reason=reason_val,
                status=status_val,
            ))
        elif event.type == "xai_session":
            db.add(XAIReport(
                xai_id=event_id,
                scan_id=details.get("scan_id", event_id),
                module=details.get("module", "extension"),
                summary=details.get("summary", ""),
                explanation=details.get("explanation", ""),
                recommendation=details.get("recommendation", ""),
                llm_model=details.get("llm_model", ""),
                response_time=float(details.get("response_time", 0.0) or 0.0),
            ))
        elif event.type in {"page_scan", "website_scan", "url_scan"}:
            decision = details.get("decision", event.verdict or "allow")
            verdict_mapped = "safe" if decision == "allow" else "warning" if decision == "warn" else "danger"
            db.add(WebsiteScan(
                scan_id=event_id,
                organization_id=auth_org_id or DEFAULT_POLICY["org_id"],
                user_id=user_id_int,
                device_id=event.device_id,
                url=event.url or event.domain or "unknown",
                domain=event.domain or "unknown",
                scan_type="navigation",
                risk_score=event.risk_score or 0,
                confidence=1.0,
                threat_type=details.get("threat_type", ""),
                verdict=verdict_mapped,
                decision=decision
            ))

    if persisted > 0:
        await db.commit()
        event_log("INGEST", f"{persisted} extension event(s) stored for {current_user.email if current_user.id else 'anonymous'}")
    return {"status": "success", "count": persisted}



@router.post("/reports/threat", response_model=ThreatReportResponse)
async def report_threat(payload: ThreatReportRequest, current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    require_signed_in_writer(current_user)   # anonymous callers may scan, never write records (api/services/anon_guard.py)
    report_id = f"report-{uuid.uuid4().hex[:12]}"
    row = ThreatReport(
        report_id=report_id,
        organization_id=_auth_org(current_user),
        user_id=payload.user_id,
        website=payload.website,
        reason=payload.reason,
        status="submitted",
    )
    db.add(row)
    await db.commit()
    return ThreatReportResponse(
        report_id=report_id,
        status="submitted",
        message="Report logged. Security team notified.",
    )


# ─── Module 7: JavaScript Analysis Telemetry ───────────────────────────────

class ScriptTelemetryRequest(BaseModel):
    website_scan_id: str | None = None
    script_count: int = 0
    obfuscated: bool = False
    eval_found: bool = False
    redirect_script: bool = False
    clipboard_access: bool = False
    risk_score: int = 0
    device_id: str | None = None
    org_id: str | None = None


@router.post("/telemetry/scripts")
async def ingest_script_telemetry(payload: ScriptTelemetryRequest, current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    """
    Module 7 — JavaScript Analysis.
    Content script sends extracted script metadata; we persist features + fire
    a security event when risk is meaningful.
    """
    require_signed_in_writer(current_user)   # anonymous callers may scan, never write records (api/services/anon_guard.py)
    from api.database.models import SecurityEvent as SecurityEventORM
    entry_id = str(uuid.uuid4())

    # Persist script analysis signals as a security event
    if payload.risk_score >= 30 or payload.obfuscated or payload.eval_found:
        severity = "high" if payload.risk_score >= 70 else "medium" if payload.risk_score >= 40 else "low"
        db.add(SecurityEventORM(
            event_id=entry_id,
            organization_id=_auth_org(current_user),
            device_id=payload.device_id,
            event_type="script_risk",
            severity=severity,
            module="script_analysis",
            decision="warn" if payload.risk_score >= 40 else "allow",
            risk_score=payload.risk_score,
            details=json.dumps({
                "website_scan_id": payload.website_scan_id,
                "script_count": payload.script_count,
                "obfuscated": payload.obfuscated,
                "eval_found": payload.eval_found,
                "redirect_script": payload.redirect_script,
                "clipboard_access": payload.clipboard_access,
            }),
        ))
        await db.commit()

    return {"ok": True, "event_id": entry_id, "risk_score": payload.risk_score}


# ─── Module 8: Cookie Analysis Telemetry ───────────────────────────────────

class CookieTelemetryRequest(BaseModel):
    website_scan_id: str | None = None
    cookie_count: int = 0
    third_party: int = 0
    secure_flag: bool = True
    httponly: bool = True
    risk_score: int = 0
    device_id: str | None = None
    org_id: str | None = None


@router.post("/telemetry/cookies")
async def ingest_cookie_telemetry(payload: CookieTelemetryRequest, current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    """
    Module 8 — Cookie Metadata Analysis.
    Privacy rule: only metadata (counts, flags) is transmitted — no cookie values.
    """
    require_signed_in_writer(current_user)   # anonymous callers may scan, never write records (api/services/anon_guard.py)
    from api.database.models import SecurityEvent as SecurityEventORM
    entry_id = str(uuid.uuid4())

    if payload.risk_score >= 30 or not payload.secure_flag or not payload.httponly:
        severity = "high" if payload.risk_score >= 70 else "medium" if payload.risk_score >= 40 else "low"
        db.add(SecurityEventORM(
            event_id=entry_id,
            organization_id=_auth_org(current_user),
            device_id=payload.device_id,
            event_type="cookie_risk",
            severity=severity,
            module="cookie_analysis",
            decision="warn" if payload.risk_score >= 40 else "allow",
            risk_score=payload.risk_score,
            details=json.dumps({
                "website_scan_id": payload.website_scan_id,
                "cookie_count": payload.cookie_count,
                "third_party": payload.third_party,
                "secure_flag": payload.secure_flag,
                "httponly": payload.httponly,
            }),
        ))
        await db.commit()

    return {"ok": True, "event_id": entry_id, "risk_score": payload.risk_score}


# ─── Module 11: Hover Scan Persistence ─────────────────────────────────────

class HoverScanRequest(BaseModel):
    website_scan_id: str | None = None
    destination: str
    risk_score: int = 0
    cached: bool = False


@router.post("/telemetry/hover")
async def ingest_hover_scan(payload: HoverScanRequest, current_user: User = Depends(get_scan_user), db: AsyncSession = Depends(get_db)):
    """
    Module 11 — Link Hover Analysis.
    Persists hover scan records so the dashboard can show what links
    users inspect before clicking.
    """
    require_signed_in_writer(current_user)   # anonymous callers may scan, never write records (api/services/anon_guard.py)
    hover_id = f"hover-{uuid.uuid4().hex[:12]}"
    db.add(HoverScan(
        hover_scan_id=hover_id,
        website_scan_id=payload.website_scan_id,
        destination=payload.destination,
        risk_score=payload.risk_score,
        cached=payload.cached,
    ))
    await db.commit()
    return {"ok": True, "hover_scan_id": hover_id}


# =============================================================================
# PHASE 5 & 6: Alerts, Timeline, Stats, Recommendations
# =============================================================================

@router.get("/user/alerts")
async def get_user_alerts(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 13: Alerts Center (High severity items only)"""
    q = await db.execute(
        select(WebsiteScan)
        .where(WebsiteScan.decision == "block", WebsiteScan.user_id == current_user.id)
        .order_by(WebsiteScan.created_at.desc())
        .limit(20)
    )
    alerts = q.scalars().all()
    results = []
    for a in alerts:
        results.append({
            "id": a.scan_id,
            "title": f"High Risk: {a.threat_type or 'Malicious Activity'}",
            "description": f"Blocked access to {a.url}",
            "time": str(a.created_at),
            "severity": "critical"
        })
    return {"alerts": results}

@router.get("/user/timeline")
async def get_user_timeline(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 14: Security Timeline (Story mode)"""
    q = await db.execute(
        select(WebsiteScan)
        .where(WebsiteScan.user_id == current_user.id)
        .order_by(WebsiteScan.created_at.desc())
        .limit(30)
    )
    scans = q.scalars().all()
    results = []
    for s in scans:
        results.append({
            "id": s.scan_id,
            "event": "Scanned Website" if s.decision == "allow" else "Blocked Threat",
            "target": s.domain or s.url,
            "decision": s.decision,
            "risk": s.risk_score,
            "time": str(s.created_at)
        })
    return {"timeline": results}

@router.get("/user/personal-stats")
async def get_personal_stats(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 15: Personal Statistics — real data from DB"""
    from datetime import datetime, timedelta
    
    target_user_id = None
    if email:
        u_res = await db.execute(select(User).where(func.lower(User.email) == email.lower().strip()))
        found_u = u_res.scalar_one_or_none()
        if found_u:
            target_user_id = found_u.id
    
    periods = {"24h": 1, "7d": 7, "30d": 30}
    stats = {}
    now = datetime.utcnow()
    
    for period_key, days in periods.items():
        start_time = now - timedelta(days=days)
        q = select(WebsiteScan).where(WebsiteScan.created_at >= start_time)
        if target_user_id:
            q = q.where(WebsiteScan.user_id == target_user_id)
        scans = (await db.execute(q)).scalars().all()
        
        total = len(scans)
        prevented = sum(1 for s in scans if s.decision in ["warn", "block"])
        safe_count = total - prevented
        
        risk_scores = [s.risk_score for s in scans if s.risk_score is not None]
        avg_risk = round(sum(risk_scores) / len(risk_scores), 1) if risk_scores else 0
        
        stats[period_key] = {
            "visited": total,
            "scanned": total,
            "prevented": prevented,
            "safe": safe_count,
            "avgRisk": avg_risk,
        }
    
    return {"stats": stats}


@router.get("/user/recommendations")
async def get_user_recommendations(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Module 18: advice generated from THIS user's own last 30 days of activity (no canned claims)."""
    from datetime import datetime, timedelta
    since = datetime.utcnow() - timedelta(days=30)
    uid = current_user.id
    scans = (await db.execute(select(WebsiteScan).where(WebsiteScan.user_id == uid, WebsiteScan.created_at >= since))).scalars().all()
    cred_events = (await db.execute(select(CredentialEvent).where(
        cast(CredentialEvent.user_id, String) == str(uid), CredentialEvent.created_at >= since))).scalars().all()
    dl_events = (await db.execute(select(DownloadEvent).where(
        cast(DownloadEvent.user_id, String) == str(uid), DownloadEvent.created_at >= since))).scalars().all()

    recs = []
    def add(title, desc, kind):
        recs.append({"id": len(recs) + 1, "title": title, "desc": desc, "type": kind})

    flagged = [x for x in scans if x.decision in ("warn", "block")]
    emails = [x for x in flagged if (x.scan_type or "") in ("email", "mail")]
    plain_http = [x for x in scans if (x.url or "").lower().startswith("http://") and x.decision != "allow"]
    blocked_creds = [c for c in cred_events if c.blocked]
    risky_dl = [d for d in dl_events if d.decision in ("warn", "block")]

    if blocked_creds:
        add("Don't type passwords on unfamiliar sites",
            f"AegisOne stopped {len(blocked_creds)} password/credential submission(s) to untrusted sites in the last 30 days. "
            "Open important sites from your bookmarks instead of links.", "critical")
    if risky_dl:
        add("Be careful with downloads",
            f"{len(risky_dl)} download(s) were warned or blocked. Only install software from your IT team or the official vendor.", "warning")
    if emails:
        add("Verify emails before acting",
            f"{len(emails)} suspicious email(s) were flagged. Check the sender's real address and call the sender if a message asks for money or passwords.", "warning")
    if plain_http:
        add("Avoid sites without HTTPS",
            f"{len(plain_http)} risky page(s) you visited did not use HTTPS. Never enter personal details on them.", "warning")
    if len(flagged) >= 5:
        add("Slow down on links",
            f"{len(flagged)} of your {len(scans)} scans in the last 30 days were flagged. Hover over a link to check where it goes before you click.", "action")
    if not recs:
        add("No risky behaviour detected",
            f"AegisOne scanned {len(scans)} item(s) for you in the last 30 days and found nothing that needs action. Keep it up.", "info")
    add("Report anything suspicious",
        "If something looks wrong, use Report in the Threat Center so your security team can review it.", "tip")
    return {"recommendations": recs}


# =============================================================================
# PHASE 4: AI & Explainability
# =============================================================================

@router.get("/user/xai")
async def get_user_xai(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 6: Explainable AI Center — strictly scoped to the requesting user.
    Previously ignored `email` entirely and returned every user's flagged scans
    (same bug class as the old /user/threats), and fabricated a "confidence" value
    as risk_score + 5 rather than using the model's real evidence."""
    user_id = None
    if email:
        user_row = (await db.execute(select(User).where(func.lower(User.email) == email.strip().lower()))).scalar_one_or_none()
        if user_row:
            user_id = user_row.id

    scans_query = select(WebsiteScan).where(WebsiteScan.decision.in_(["warn", "block"]))
    if user_id is not None:
        scans_query = scans_query.where(WebsiteScan.user_id == user_id)
    else:
        scans_query = scans_query.where(WebsiteScan.id == -1)

    q = await db.execute(scans_query.order_by(WebsiteScan.created_at.desc()).limit(20))
    scans = q.scalars().all()

    results = []
    for s in scans:
        rich_evidence = None
        if s.xai_explanation:
            try:
                rich_evidence = json.loads(s.xai_explanation)
            except Exception:
                rich_evidence = None

        grounded = build_grounded_findings({"risk_score": s.risk_score, "domain": s.domain, "url": s.url}, rich_evidence)
        confidence = round((rich_evidence or {}).get("confidence", 0) * 100) if rich_evidence else None

        results.append({
            "id": s.scan_id,
            "target": s.url,
            "verdict": "Phishing" if s.decision == "block" else "Suspicious",
            "risk": s.risk_score,
            "confidence": confidence,
            "reasons": [f[0].upper() + f[1:] for f in grounded["findings"]],
            "recommendation": "Avoid entering credentials and close the tab immediately." if s.decision == "block" else "Proceed with extreme caution.",
            "timestamp": str(s.created_at)
        })
    return {"explanations": results}

@router.get("/user/models")
async def get_ai_models_status(current_user: User = Depends(get_current_user)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 12: AI Models Status"""
    import random
    return {
        "models": [
            {"name": "URL Model", "status": "Healthy", "latency": f"{random.randint(40, 80)} ms", "uptime": "99.99%", "version": "v4.2.1"},
            {"name": "Image Model", "status": "Healthy", "latency": f"{random.randint(180, 250)} ms", "uptime": "99.95%", "version": "v2.8.0"},
            {"name": "Text Model", "status": "Healthy", "latency": f"{random.randint(60, 110)} ms", "uptime": "99.98%", "version": "v5.0.3"},
            {"name": "Attachment Model", "status": "Healthy", "latency": f"{random.randint(300, 450)} ms", "uptime": "99.90%", "version": "v1.9.4"}
        ],
        "globalLatency": "182 ms",
        "lastUpdated": "Just now"
    }

@router.get("/user/browser")
async def get_browser_status(current_user: User = Depends(get_current_user)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 11: Browser Protection Status"""
    return {
        "status": {
            "extension": "Online",
            "protection": "Enabled",
            "lastSync": "2 mins ago",
            "aiConnected": "Yes",
            "database": "Connected",
            "mode": "Aggressive"
        }
    }


# =============================================================================
# PHASE 3: Downloads, Credentials, Image/QR
# =============================================================================

@router.get("/user/downloads")
async def get_user_downloads(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 8: Download Protection"""
    q = await db.execute(select(DownloadEvent).where(cast(DownloadEvent.user_id, String) == str(current_user.id)).order_by(DownloadEvent.created_at.desc()).limit(50))
    downloads = q.scalars().all()
    
    results = []
    for d in downloads:
        results.append({
            "id": d.download_id,
            "filename": d.filename,
            "size": f"{d.file_size_kb / 1024:.1f} MB",
            "type": d.extension.upper() if d.extension else "Unknown",
            "risk": f"{'High' if d.risk_score > 70 else 'Medium' if d.risk_score > 30 else 'Low'} ({d.risk_score}%)",
            "decision": "Blocked" if d.decision == "block" else "Warned" if d.decision == "warn" else "Allowed",
            "timestamp": str(d.created_at)
        })
    return {"downloads": results}

@router.get("/user/credentials")
async def get_user_credentials(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 9: Credential Protection"""
    q = await db.execute(select(CredentialEvent).where(cast(CredentialEvent.user_id, String) == str(current_user.id)).order_by(CredentialEvent.created_at.desc()).limit(50))
    creds = q.scalars().all()
    
    protected = 0
    attempted = 0
    blocked = 0
    allowed = 0
    timeline = []
    
    if creds:
        attempted = len(creds)
        for c in creds:
            if c.blocked:
                blocked += 1
                protected += 1
            else:
                allowed += 1
            
            timeline.append({
                "id": c.credential_event_id,
                "domain": c.domain,
                "type": c.credential_type.capitalize(),
                "action": "Blocked" if c.blocked else "Allowed",
                "timestamp": str(c.created_at)
            })
            
    return {
        "stats": {
            "protected": protected,
            "attempted": attempted,
            "blocked": blocked,
            "allowed": allowed
        },
        "timeline": timeline
    }

@router.get("/user/media")
async def get_user_media(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """Module 10: Image & QR Detection"""
    # Fetch all website scans where scan_type is image or threat_type contains QR
    q = await db.execute(
        select(WebsiteScan)
        .where(
            WebsiteScan.user_id == current_user.id,
            (WebsiteScan.scan_type == "image") |
            (WebsiteScan.threat_type.ilike("%qr%"))
        )
        .order_by(WebsiteScan.created_at.desc())
        .limit(50)
    )
    media = q.scalars().all()
    
        
    results = []
    for m in media:
        m_type = "QR Code" if "qr" in (m.threat_type or "").lower() else "Image Scan"
        results.append({
            "id": m.scan_id,
            "type": m_type,
            "target": m.url or "Unknown Source",
            "risk": m.risk_score,
            "decision": "Blocked" if m.decision == "block" else "Warned" if m.decision == "warn" else "Allowed",
            "timestamp": str(m.created_at)
        })
    return {"media": results}


# =============================================================================
# PHASE 2: Threat Center (Module 3) & URL Intelligence (Module 7)
# =============================================================================

_SCAN_SOURCE_LABELS = {
    "page": "Web page or link",
    "image": "Image (the picture and the text inside it)",
    "text": "Selected or on-page text",
    "email": "Email message",
    "download": "Downloaded file",
}


@router.get("/user/threats")
async def get_user_threats(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """
    Returns data for Module 3: Threat Center.
    Categorizes all warnings and blocks into specific threat vectors.
    Strictly scoped to the requesting user — this previously returned every
    user's flagged scans regardless of the email param, leaking other
    employees' browsing/report history across the whole org.
    """
    from sqlalchemy import func

    user_id = None
    if email:
        user_row = (await db.execute(select(User).where(func.lower(User.email) == email.strip().lower()))).scalar_one_or_none()
        if user_row:
            user_id = user_row.id

    threats_query = select(WebsiteScan).where(WebsiteScan.decision.in_(["warn", "block"]))
    if user_id is not None:
        threats_query = threats_query.where(WebsiteScan.user_id == user_id)
    else:
        # No resolvable user — return nothing rather than every user's data.
        threats_query = threats_query.where(WebsiteScan.id == -1)

    q = await db.execute(threats_query.order_by(WebsiteScan.created_at.desc()).limit(100))
    threats = q.scalars().all()
    
    # Dynamic Categorization buckets based on actual scan types
    categories = {
        "Phishing Websites": 0,
        "Malware Domains": 0,
        "Malicious Text/Emails": 0,
        "Dangerous Downloads": 0,
        "Dangerous QR/Images": 0,
        "Fake Login Pages": 0,
        "Suspicious Scripts": 0
    }
    
    recent_threats = []
    
    for t in threats:
        tt = (t.threat_type or "").lower()
        st = (t.scan_type or "").lower()
        url_lower = (t.url or "").lower()
        
        assigned_cat = "Suspicious Content"
        
        # Determine strict category based on scan_type and threat_type
        if st == "text":
            categories["Malicious Text/Emails"] += 1
            assigned_cat = "Malicious Text/Emails"
        elif st == "image" or "qr" in tt:
            categories["Dangerous QR/Images"] += 1
            assigned_cat = "Dangerous QR/Images"
        elif st == "attachment":
            categories["Dangerous Downloads"] += 1
            assigned_cat = "Dangerous Downloads"
        elif st == "url":
            if "login" in url_lower or "signin" in url_lower or "credential" in tt:
                categories["Fake Login Pages"] += 1
                assigned_cat = "Fake Login Pages"
            elif "malware" in tt:
                categories["Malware Domains"] += 1
                assigned_cat = "Malware Domains"
            elif "script" in tt or "xss" in tt:
                categories["Suspicious Scripts"] += 1
                assigned_cat = "Suspicious Scripts"
            else:
                categories["Phishing Websites"] += 1
                assigned_cat = "Phishing Websites"
        else:
            categories["Phishing Websites"] += 1
            assigned_cat = "Phishing Websites"
            
        rich = None
        if t.xai_explanation:
            try:
                rich = json.loads(t.xai_explanation)
            except Exception:
                rich = None
        grounded = build_grounded_findings(
            {"risk_score": t.risk_score, "domain": t.domain, "url": t.url, "scan_type": t.scan_type}, rich)
        recent_threats.append({
            "id": t.scan_id,
            "target": t.url,
            "category": assigned_cat,
            "riskScore": t.risk_score,
            "decision": "Blocked" if t.decision == "block" else "Warned",
            "timestamp": str(t.created_at),
            # Where the risk came from and why — shown in the detail view and attached to reports.
            "kind": grounded["kind"],
            "source": _SCAN_SOURCE_LABELS.get(grounded["kind"], "Web page or link"),
            "model": (rich or {}).get("source_model") or "URL model (heuristics + ML)",
            "findings": grounded["findings"][:5],
        })
        
    # Remove categories with 0 count to keep UI clean, but ensure at least 4 for grid layout
    cards = [{"title": k, "count": v} for k, v in categories.items()]
    cards.sort(key=lambda x: x["count"], reverse=True)

    # Critical/recent alerts for the sidebar — the frontend has always read this field,
    # it just never existed in the response, so the widget showed "All Clear" no matter what.
    active_alerts = []
    for t in threats[:5]:
        if t.decision == "block" or (t.risk_score or 0) >= 75:
            active_alerts.append({
                "icon": "shield" if t.decision == "block" else "warning",
                "title": f"{t.decision.capitalize()}: {(t.threat_type or 'threat').replace('_', ' ').title()}",
                "desc": (t.url or "")[:80],
                "time": str(t.created_at),
            })

    return {
        "cards": cards,
        "recent": recent_threats[:25],
        "activeAlerts": active_alerts,
    }

@router.get("/user/url-intelligence")
async def get_user_url_intelligence(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """
    Returns data for Module 7: URL Intelligence.
    Focuses exclusively on URL scans and infers SSL/Redirects for UI realism.
    """
    q = await db.execute(
        select(WebsiteScan)
        .where(WebsiteScan.scan_type == "url", WebsiteScan.user_id == current_user.id)
        .order_by(WebsiteScan.created_at.desc())
        .limit(100)
    )
    scans = q.scalars().all()
    
    from api.services.domain_intel import lookup_many, registrable_domain
    ages = await lookup_many([s.url for s in scans])

    results = []
    for s in scans:
        url_str = s.url.lower()
        has_ssl = url_str.startswith("https")
        factors = str(s.top_factors or "").lower()
        redirects = "redirect" in factors
        
        # Real registration age from RDAP ("Unknown" when the registry can't be reached).
        age = ages.get(registrable_domain(s.url) or "", {})
        domain_age = age.get("age_label", "Unknown")
        
        # Reputation
        rep = "Excellent"
        if s.risk_score > 80: rep = "Malicious"
        elif s.risk_score > 50: rep = "Suspicious"
        elif s.risk_score > 20: rep = "Unknown"
        
        results.append({
            "id": s.scan_id,
            "url": s.url,
            "reputation": rep,
            "domainAge": domain_age,
            "domainAgeDays": age.get("age_days"),
            "registeredOn": age.get("registered_on"),
            "ssl": "HTTPS" if has_ssl else "No HTTPS",
            "redirects": "Detected" if redirects else "None",
            "result": "Blocked" if s.decision == "block" else "Warned" if s.decision == "warn" else "Allowed",
            "riskScore": s.risk_score,
            "timestamp": str(s.created_at)
        })
        
    return {"urls": results}




@router.get("/extension/analytics/restore")
async def restore_extension_analytics(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Restores cumulative scan counts for user when extension is reinstalled or reloaded."""
    user_id = current_user.id
    res = await db.execute(
        select(WebsiteScan.scan_type, func.count(WebsiteScan.id))
        .where(WebsiteScan.user_id == user_id)
        .group_by(WebsiteScan.scan_type)
    )
    counts = dict(res.all())
    
    total_urls = counts.get("url", 0) + counts.get("website", 0) + counts.get("navigation", 0)
    total_emails = counts.get("email", 0) + counts.get("mail", 0)
    total_images = counts.get("image", 0) + counts.get("qr", 0)
    total_documents = counts.get("document", 0) + counts.get("download", 0)
    
    return {
        "status": "success",
        "counts": {
            "urls": total_urls,
            "emails": total_emails,
            "images": total_images,
            "documents": total_documents,
            "total": sum(counts.values())
        }
    }


@router.post("/extension/analytics/sync")
async def sync_extension_analytics(
    body: Dict[str, Any] = Body(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Sync endpoint called periodically by extension background service worker."""
    return {"status": "success", "synced_at": time.time()}


@router.get("/user/analytics")
async def get_user_analytics(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """
    Returns data specifically formatted for the Recharts graphs in Module 4.
    """
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import func
    
    # 1. Daily Risk Trend (Last 7 Days)
    now = datetime.utcnow()
    daily_trend = []
    
    for i in range(6, -1, -1):
        target_date = (now - timedelta(days=i)).date()
        # Count total vs threats for that day
        total = await db.scalar(
            select(func.count(WebsiteScan.id))
            .where(WebsiteScan.user_id == current_user.id, cast(WebsiteScan.created_at, Date) == target_date)
        ) or 0
        
        threats = await db.scalar(
            select(func.count(WebsiteScan.id))
            .where(WebsiteScan.user_id == current_user.id, cast(WebsiteScan.created_at, Date) == target_date, WebsiteScan.decision.in_(["warn", "block"]))
        ) or 0
        
        daily_trend.append({
            "name": target_date.strftime("%a"),
            "safe": total - threats,
            "threats": threats
        })
        
    # 2. Threat Types Pie Chart
    threat_types_q = await db.execute(
        select(WebsiteScan.scan_type, func.count(WebsiteScan.id))
        .where(WebsiteScan.user_id == current_user.id, WebsiteScan.decision.in_(["warn", "block"]))
        .group_by(WebsiteScan.scan_type)
    )
    threat_types_raw = threat_types_q.all()
    threat_types = [{"name": row[0].upper(), "value": row[1]} for row in threat_types_raw]
    
    if not threat_types:
        threat_types = [{"name": "No Threats", "value": 1}]
        
    # 3. Risk Distribution
    low_q = await db.execute(select(func.count(WebsiteScan.id)).where(WebsiteScan.user_id == current_user.id, WebsiteScan.risk_score <= 30))
    med_q = await db.execute(select(func.count(WebsiteScan.id)).where(WebsiteScan.user_id == current_user.id, WebsiteScan.risk_score > 30, WebsiteScan.risk_score <= 70))
    high_q = await db.execute(select(func.count(WebsiteScan.id)).where(WebsiteScan.user_id == current_user.id, WebsiteScan.risk_score > 70))
    
    risk_distribution = [
        {"name": "Low Risk", "count": low_q.scalar() or 0, "fill": "#22c55e"},
        {"name": "Medium Risk", "count": med_q.scalar() or 0, "fill": "#f59e0b"},
        {"name": "High Risk", "count": high_q.scalar() or 0, "fill": "#ef4444"}
    ]
    
    return {
        "dailyTrend": daily_trend,
        "threatTypes": threat_types,
        "riskDistribution": risk_distribution
    }


@router.get("/user/stats")
async def get_user_dashboard_stats(current_user: User = Depends(get_current_user), device_id: str = Query(None), db: AsyncSession = Depends(get_db)):
    email = current_user.email  # identity comes from the token, never the query string
    """
    Returns advanced dashboard stats including Today's Activity,
    Security Health Score, and detailed history.
    """
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import func
    
    # Get today's start and end for date filtering (using 30-day window so FYP demo has data)
    now_utc = datetime.utcnow()
    today_start = now_utc - timedelta(days=30)
    
    # 1. Fetch user by email to isolate stats (case-insensitive)
    user_id = None
    if email:
        user_q = await db.execute(select(User).where(func.lower(User.email) == email.strip().lower()))
        user = user_q.scalar()
        if user:
            user_id = user.id

    def apply_user_filter(q_obj, model_cls=WebsiteScan):
        if user_id is not None:
            # Only return scans belonging to this specific user (strict ownership)
            return q_obj.where(cast(model_cls.user_id, String) == str(user_id))
        elif device_id:
            # Fallback to device_id for unauthenticated extensions
            return q_obj.where(model_cls.device_id == device_id)
        else:
            # If both are missing, return nothing to prevent leaking org stats
            return q_obj.where(model_cls.id == -1)

    # 1. Total Scans (All Time)
    total_scans_q = await db.execute(apply_user_filter(select(func.count(WebsiteScan.id))))
    total_scans = total_scans_q.scalar() or 0
    
    # 2. Total Scans (Today)
    today_scans_q = await db.execute(apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.created_at >= today_start)))
    today_scans = today_scans_q.scalar() or 0
    
    # 3. Safe Scans (Today)
    today_safe_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.created_at >= today_start, WebsiteScan.decision == "allow"))
    today_safe = ((await db.execute(today_safe_q)).scalar() or 0)
    
    # 4. Warnings (Today)
    today_warnings_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.created_at >= today_start, WebsiteScan.decision == "warn"))
    today_warns = ((await db.execute(today_warnings_q)).scalar() or 0)
    
    # 5. Blocks (Today)
    today_blocks_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.created_at >= today_start, WebsiteScan.decision == "block"))
    today_blocks = ((await db.execute(today_blocks_q)).scalar() or 0)
    
    # 6. Detailed Scan Types Breakdown
    scan_types_raw = (await db.execute(apply_user_filter(select(WebsiteScan.scan_type, func.count(WebsiteScan.id)).group_by(WebsiteScan.scan_type)))).all()
    types_breakdown = {"website": 0, "url": 0, "text": 0, "image": 0, "attachment": 0, "email": 0}
    for row in scan_types_raw:
        stype = (row[0] or "url").lower()
        if stype in types_breakdown:
            types_breakdown[stype] += row[1]
        elif stype in ["mail", "email_scan"]:
            types_breakdown["email"] += row[1]

    # Explicit email count — now sourced from EmailSecurityEvent table
    from api.database.models import EmailSecurityEvent as _ESE
    explicit_email_count_q = (
        select(func.count(_ESE.id))
        .where(cast(_ESE.user_id, String) == str(user_id))
    ) if user_id is not None else select(func.count(_ESE.id)).where(_ESE.id == -1)
    explicit_email_count = (await db.execute(explicit_email_count_q)).scalar() or 0
    types_breakdown["email"] = max(types_breakdown["email"], explicit_email_count)

    # 7. Critical vs Non-Critical (All Time)
    critical_count = ((await db.execute(apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.risk_score >= 75)))).scalar() or 0)
    non_critical_count = max(0, total_scans - critical_count)

    # 8. Credential Events (Today)
    today_creds = ((await db.execute(apply_user_filter(select(func.count(SecurityEvent.id)).where(SecurityEvent.timestamp >= today_start, SecurityEvent.event_type == "credential_intercept"), SecurityEvent))).scalar() or 0)
    
    # 9. Download Events (Files)
    files_total_q = apply_user_filter(select(func.count(DownloadEvent.id)), DownloadEvent)
    files_ws_total_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.scan_type == "document"))
    files_blocked_q = apply_user_filter(select(func.count(DownloadEvent.id)).where(DownloadEvent.decision == "block"), DownloadEvent)
    files_ws_blocked_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.scan_type == "document", WebsiteScan.decision == "block"))
    files_warned_q = apply_user_filter(select(func.count(DownloadEvent.id)).where(DownloadEvent.decision == "warn"), DownloadEvent)
    files_ws_warned_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.scan_type == "document", WebsiteScan.decision == "warn"))

    files_total = ((await db.execute(files_total_q)).scalar() or 0) + ((await db.execute(files_ws_total_q)).scalar() or 0)
    files_blocked = ((await db.execute(files_blocked_q)).scalar() or 0) + ((await db.execute(files_ws_blocked_q)).scalar() or 0)
    files_proceeded_at_risk = ((await db.execute(files_warned_q)).scalar() or 0) + ((await db.execute(files_ws_warned_q)).scalar() or 0)

    # All-time threats blocked
    threats_blocked_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.decision.in_(["warn", "block"])))
    web_blocked_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.scan_type == "website", WebsiteScan.decision.in_(["warn", "block"])))
    url_blocked_q = apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.scan_type == "url", WebsiteScan.decision.in_(["warn", "block"])))

    threats_blocked = ((await db.execute(threats_blocked_q)).scalar() or 0)
    web_blocked = ((await db.execute(web_blocked_q)).scalar() or 0)
    url_blocked = ((await db.execute(url_blocked_q)).scalar() or 0)
    
    # Multi-Vector Weighted Risk Model Calculation
    # Overall Risk = (0.45 * WebRisk) + (0.35 * EmailRisk) + (0.20 * CredRisk)
    web_scans_cnt = (types_breakdown.get("url", 0) + types_breakdown.get("website", 0)) or 1
    email_scans_cnt = (types_breakdown.get("email", 0) + types_breakdown.get("text", 0)) or 1
    
    web_risk = min(100.0, ((web_blocked / web_scans_cnt) * 100.0)) if web_blocked > 0 else 0.0
    # Email blocked count — sourced from EmailSecurityEvent
    _email_blocked_q = (
        select(func.count(_ESE.id))
        .where(
            cast(_ESE.user_id, String) == str(user_id),
            _ESE.decision.in_(["warn", "block"])
        )
    ) if user_id is not None else select(func.count(_ESE.id)).where(_ESE.id == -1)
    email_blocked = (await db.execute(_email_blocked_q)).scalar() or 0
    email_risk = min(100.0, ((email_blocked / email_scans_cnt) * 100.0)) if email_blocked > 0 else 0.0
    cred_risk = min(100.0, (today_creds * 25.0))
    
    weighted_risk = (0.45 * web_risk) + (0.35 * email_risk) + (0.20 * cred_risk)
    safe_rate = max(0, min(100, round(100 - weighted_risk)))
        
    # Recent scans (website/url/text/image only — email rows are no longer in WebsiteScan)
    recent_scans = (await db.execute(apply_user_filter(select(WebsiteScan).order_by(WebsiteScan.created_at.desc()).limit(300)))).scalars().all()
    recent_downloads = (await db.execute(apply_user_filter(select(DownloadEvent).order_by(DownloadEvent.created_at.desc()).limit(200), DownloadEvent))).scalars().all()

    # Recent email security events — for employee activity feed
    recent_email_events_q = (
        select(_ESE)
        .where(cast(_ESE.user_id, String) == str(user_id))
        .order_by(_ESE.scanned_at.desc())
        .limit(200)
    ) if user_id is not None else select(_ESE).where(_ESE.id == -1)
    recent_email_events = (await db.execute(recent_email_events_q)).scalars().all()
    
    # Combine and sort all activity lists
    combined_activity = []
    for s in recent_scans:
        # Skip legacy email rows from WebsiteScan (they are now in EmailSecurityEvent)
        if (s.scan_type or "").lower() in ("email", "mail") or (s.domain or "") == "email_scan":
            continue
        # Flagged items carry the plain-language reason so History can answer "why?".
        reason = None
        if s.decision in ("warn", "block") and s.xai_explanation:
            try:
                rich = json.loads(s.xai_explanation)
                reason = build_grounded_findings(
                    {"risk_score": s.risk_score, "domain": s.domain, "url": s.url, "scan_type": s.scan_type}, rich
                )["findings"][0]
            except Exception:
                reason = None
        combined_activity.append({
            "id": s.scan_id,
            "scanType": s.scan_type,
            "inputPreview": s.url,
            "domain": s.domain,
            "riskScore": s.risk_score,
            "threatType": s.threat_type,
            "topFactors": s.top_factors,
            "reason": reason,
            "decision": s.decision,
            "riskLevel": "danger" if s.decision == "block" else "suspicious" if s.decision == "warn" else "safe",
            "timestamp": s.created_at,
            "iso_timestamp": str(s.created_at).replace(" ", "T") + "Z"
        })

    # Add email security events to activity feed (employee-only subject/sender preview)
    for e in recent_email_events:
        score = e.risk_score or 0
        verdict = e.verdict or "safe"
        decision = e.decision or "allow"
        ts = e.scanned_at
        combined_activity.append({
            "id": e.scan_id,
            "scanType": "email",
            "inputPreview": e.subject_preview or "Email scan",
            "domain": "email_scan",
            "riskScore": score,
            "threatType": e.threat_type or "safe_email",
            "topFactors": None,
            "decision": decision,
            "riskLevel": "danger" if decision == "block" else "suspicious" if decision == "warn" else "safe",
            "severity": e.severity or "",
            "factor_codes": e.factor_codes or [],
            # Employee-only previews
            "subject": e.subject_preview or "",
            "sender": e.sender_preview or "",
            "timestamp": ts,
            "iso_timestamp": str(ts).replace(" ", "T") + "Z" if ts else "",
        })

    for d in recent_downloads:
        action_text = "blocked" if d.decision == "block" else ("proceeded at risk" if d.decision == "warn" else "downloaded")
        combined_activity.append({
            "id": d.download_id,
            "scanType": "attachment",
            "inputPreview": f"File Download ({action_text}): {d.filename}",
            "domain": "Local Device",
            "riskScore": d.risk_score,
            "threatType": d.threat_type or "Malicious File",
            "topFactors": "[]",
            "decision": d.decision,
            "riskLevel": "danger" if d.decision == "block" else "suspicious" if d.decision == "warn" else "safe",
            "timestamp": d.created_at,
            "iso_timestamp": str(d.created_at).replace(" ", "T") + "Z"
        })
        
    # Sort descending by timestamp
    combined_activity.sort(key=lambda x: x["timestamp"], reverse=True)
    # Take top 500
    combined_activity = combined_activity[:500]
    
    # Clean up the output dicts to match what the frontend expects
    final_scans = []
    for item in combined_activity:
        out = item.copy()
        out["timestamp"] = out["iso_timestamp"]
        del out["iso_timestamp"]
        final_scans.append(out)
    
    # Security Health Score (0-100). Starts at a neutral 50 — "nothing proven yet", not
    # "perfect" — and earns its way up as verified-clean activity accumulates over time,
    # dropping again with real threats, warnings and credential events.
    safe_total = ((await db.execute(apply_user_filter(select(func.count(WebsiteScan.id)).where(WebsiteScan.decision == "allow")))).scalar() or 0)
    health_score = compute_security_score(total_scans, safe_total, critical_count, today_warns, today_creds)
    
    # Calculate Component Scores based on real telemetry
    network_score = max(0, 100 - min(100, critical_count * 3 + today_warns * 1))
    endpoint_score = max(0, 100 - min(100, files_blocked * 5 + files_proceeded_at_risk * 10))
    identity_score = max(0, 100 - min(100, today_creds * 20))
    
    # Dynamic AI Summary
    ai_summary = "Your digital footprint is currently secure."
    if critical_count > 0:
        ai_summary = f"AegisOne has blocked {critical_count} critical threats recently. "
    if today_creds > 0:
        ai_summary += f"We successfully protected your credentials {today_creds} times today."

    last_scan = str(recent_scans[0].created_at) if recent_scans else None
    
    return {
        "status": "success",
        "totalScans": total_scans,
        "threatsBlocked": threats_blocked,
        "warnings": today_warns,
        "safeScans": today_safe,
        "criticalThreats": critical_count,
        "nonCriticalThreats": non_critical_count,
        "safeRate": safe_rate,
        "lastScan": last_scan,
        "healthScore": health_score,
        "networkScore": network_score,
        "endpointScore": endpoint_score,
        "identityScore": identity_score,
        "scanBreakdown": types_breakdown,
        "webStats": {
            "scanned": types_breakdown.get("website", 0),
            "blocked": web_blocked
        },
        "urlStats": {
            "scanned": types_breakdown.get("url", 0),
            "blocked": url_blocked
        },
        "fileStats": {
            "downloaded": files_total,
            "phishing": files_blocked + files_proceeded_at_risk,
            "blocked": files_blocked,
            "proceededAtRisk": files_proceeded_at_risk
        },
        "todayStats": {
            "scans": today_scans,
            "safe": today_safe,
            "warnings": today_warns,
            "blocked": today_blocks,
            "credentials": today_creds
        },
        "aiSummary": ai_summary,
        "scans": final_scans
    }


# (duplicate /user/threats handler removed — FastAPI was dispatching only to the
# version above; this one never ran. Deleted rather than left as dead code.)


# ═══════════════════════════════════════════════════════════════
# SPECIALIZED WHATSAPP THREAT ANALYTICS ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@router.get("/analytics/whatsapp")
async def get_whatsapp_analytics(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns detailed WhatsApp Security Intelligence & Analytics:
    - Scans total, safe, blocked counts
    - Threat category breakdown
    - Recent WhatsApp threats feed with 100% preserved model XAI evidence
    """
    # Scope comes from who is signed in, not from `email` / `role` values the caller supplies:
    # employees see only their own messages, managers their department, admins their org.
    q_base = select(WebsiteScan).where(
        WebsiteScan.scan_type == "whatsapp",
        WebsiteScan.organization_id == (current_user.organization_id or "org_default"),
    )
    if current_user.role == "employee":
        q_base = q_base.where(WebsiteScan.user_id == current_user.id)
    elif current_user.role == "manager":
        dept_user_ids = select(User.id).where(User.department_id == current_user.department_id)
        q_base = q_base.where(WebsiteScan.user_id.in_(dept_user_ids))

    res = await db.execute(q_base.order_by(WebsiteScan.created_at.desc()).limit(300))
    scans = res.scalars().all()

    total_messages = len(scans)
    blocked_count = sum(1 for s in scans if s.decision == "block" or (s.risk_score or 0) >= 76)
    warn_count = sum(1 for s in scans if s.decision == "warn" or (50 <= (s.risk_score or 0) < 76))
    safe_count = max(0, total_messages - blocked_count - warn_count)

    threat_rate = round(((blocked_count + warn_count) / total_messages * 100), 1) if total_messages > 0 else 0.0
    safe_rate = round((safe_count / total_messages * 100), 1) if total_messages > 0 else 100.0

    cat_counts = {
        "OTP_SCAM": 0,
        "FINANCIAL_SCAM": 0,
        "JOB_SCAM": 0,
        "PRIZE_SCAM": 0,
        "IMPERSONATION": 0,
        "MALICIOUS_LINK": 0,
        "PHISHING_TEXT": 0,
        "SOCIAL_ENGINEERING": 0
    }

    url_threats_count = 0
    threats_feed = []

    for s in scans:
        factors = s.top_factors or ""
        is_blocked = s.decision == "block" or (s.risk_score or 0) >= 76
        is_warned = s.decision == "warn" or (50 <= (s.risk_score or 0) < 76)

        cat = s.threat_type or "PHISHING_TEXT"
        if "link" in str(factors).lower() or "url" in str(factors).lower():
            cat = "MALICIOUS_LINK"
            url_threats_count += 1

        if is_blocked or is_warned:
            cat_counts[cat] = cat_counts.get(cat, 0) + 1

        # Parse stored JSON metadata for full model XAI evidence
        parsed_payload = {}
        if factors and factors.startswith("{"):
            try:
                parsed_payload = json.loads(factors)
            except Exception:
                pass

        threats_feed.append({
            "id": s.scan_id,
            "preview": s.url or "WhatsApp Message",
            "decision": s.decision,
            "riskScore": s.risk_score,
            "verdict": "phishing" if is_blocked else "suspicious" if is_warned else "safe",
            "category": cat,
            "factors": parsed_payload.get("top_factors", factors) if isinstance(parsed_payload, dict) else factors,
            "modalities": parsed_payload.get("modalities", []) if isinstance(parsed_payload, dict) else [],
            "xai_evidence": parsed_payload.get("xai_evidence", {}) if isinstance(parsed_payload, dict) else {},
            "chatTitle": s.domain or "WhatsApp Chat",
            "timestamp": str(s.created_at).replace(" ", "T") + "Z"
        })

    return {
        "ok": True,
        "totalMessages": total_messages,
        "safeMessages": safe_count,
        "threatMessages": blocked_count + warn_count,
        "blockedCount": blocked_count,
        "warnCount": warn_count,
        "threatRate": threat_rate,
        "safeRate": safe_rate,
        "maliciousLinksBlocked": url_threats_count,
        "categories": cat_counts,
        "recentThreats": threats_feed[:50]
    }


class WhatsAppFeedbackRequest(BaseModel):
    user_feedback: str  # 'false_positive', 'false_negative', 'accurate'
    comments: Optional[str] = None


@router.post("/analytics/whatsapp/{scan_id}/feedback")
async def record_whatsapp_feedback(
    scan_id: str,
    payload: WhatsAppFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    User false-positive / false-negative detection feedback reporting endpoint.
    """
    _log.info(f"Feedback recorded for scan {scan_id}: {payload.user_feedback} - {payload.comments}")
    return {
        "ok": True,
        "scan_id": scan_id,
        "feedback": payload.user_feedback,
        "message": "Thank you. Your detection feedback has been logged to improve AegisOne models."
    }
