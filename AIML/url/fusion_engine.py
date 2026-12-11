"""
AegisOne URL Intelligence Engine — Evidence Fusion & Decision Logic
===================================================================
Fuses neural network outputs, brand impersonation checks, and lexical features.
"""

import logging
import os
import pickle
from typing import Dict, List, Any
import torch
import numpy as np

from AIML.url.brand_engine import check_brand_impersonation, _is_official_host
from AIML.url.lexical_engine import extract_expanded_features
from AIML.url.calibration import calibrate_probability
from AIML.url.reputation import reputation

# Load the trained meta-classifier if available
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
META_CLASSIFIER_PATH = os.path.join(BASE_DIR, "meta_classifier.pkl")

# Ceiling on the neural score for a URL with no brand/lexical red flags on a domain we have no
# reputation for. 0.15 hid most neural detections (recall ~23% on recent PhishTank URLs); 0.6 keeps
# them as a "suspicious" warning (recall ~91%, ~6% false positives on unfamiliar benign URLs).
# Measured, see docs/URL_MODEL_EVALUATION.md.
_CLEAN_CAP = float(os.environ.get("AEGIS_URL_CLEAN_CAP", "0.6"))
# The model was trained mostly on long deep-link URLs, so it over-scores short pages of famous sites
# (office.com, accounts.google.com/signin). A domain that really belongs to a known service is capped
# low unless it carries a structural red flag (raw IP, @ trick, odd port...).
_OFFICIAL_CAP = float(os.environ.get("AEGIS_URL_OFFICIAL_CAP", "0.2"))
# Exact registered domain in the Tranco top 100k, no structural red flag (AIML/url/reputation.py).
_USE_REPUTATION = os.environ.get("AEGIS_URL_REPUTATION", "1") != "0"
_LISTED_CAP = float(os.environ.get("AEGIS_URL_LISTED_CAP", "0.25"))
# Reputable user-content platforms (docs.google.com ...): kept in the "Low Risk" band, below WARN.
_PLATFORM_CAP = float(os.environ.get("AEGIS_URL_PLATFORM_CAP", "0.34"))
# network score above which a popular (listed) domain no longer caps the verdict; 1.0 = always cap (old behaviour)
_LISTED_OVERRIDE = float(os.environ.get("AEGIS_URL_LISTED_OVERRIDE", "0.925"))
# On a popular domain with a clean URL the network ALONE may warn but not block (just under BLOCK = 0.60). Measured on
# 2,498 genuine + 599 fresh phishing URLs (docs/TEST_REPORT.md s15): every popular-site false block (12 of 498:
# bit.ly with a tracking id, dns.google, bunkr.pk ...) came from here, against 1 phishing URL - on a hosting
# platform, now listed in HOSTING_HOSTS. Page evidence (a confident login-page model) still blocks; see below.
# AEGIS_URL_POPULAR_POLICY=legacy restores the old behaviour.
_POPULAR_NN_CAP = float(os.environ.get("AEGIS_URL_POPULAR_NN_CAP", "0.59"))
# The network was trained on long phishing deep links, so a bare homepage of an ordinary domain
# (https://someone.dev/) with nothing else against it - no brand, no lure words, no IP / port / '@' trick,
# no login form on the page - is scored on its shape alone, and personal / small-business sites came out at
# 85-99%. Such a URL is held in the "Low Risk" band; the page check (login form, brand logo) still decides once
# it loads, and the cap is never applied when the page was seen asking for a password.
_HOMEPAGE_CAP = float(os.environ.get("AEGIS_URL_HOMEPAGE_CAP", "0.30"))
_BARE_HOMEPAGE_URL_CAP = float(os.environ.get("AEGIS_URL_BARE_HOMEPAGE_URL_CAP", "0.59"))
# A raw-IP address with nothing else against it (no lure word, no brand) is unusual but is also every dev server
# and router page: it warns, it does not block on its own.
_BARE_IP_CAP = float(os.environ.get("AEGIS_URL_BARE_IP_CAP", "0.59"))
# One weak hint on its own - a single common lure word ("service", "support", "access" ...) or a cheap-but-common
# domain ending (.tech, .online, .site ...) - is not enough to lift the clean-URL ceiling.
_WEAK_ANOMALIES = ("suspicious_top_level_domain", "contains_1_phishing_keywords")


def _is_bare_homepage(url: str) -> bool:
    """https://host/ or https://host (no path, no query) on a named host, not an IP address."""
    try:
        from urllib.parse import urlparse
        import ipaddress
        p = urlparse(url if "://" in str(url) else "http://" + str(url))
        host = (p.hostname or "").strip(".")
        if not host or "." not in host:
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            pass
        return p.path in ("", "/") and not p.query and not p.params
    except Exception:
        return False


def _popular_policy() -> str:
    return os.environ.get("AEGIS_URL_POPULAR_POLICY", "page_aware").lower()

META_CLASSIFIER = None
if os.path.exists(META_CLASSIFIER_PATH):
    try:
        with open(META_CLASSIFIER_PATH, "rb") as f:
            META_CLASSIFIER = pickle.load(f)
        # logging, not print(): a Windows console/redirect without UTF-8 made the emoji raise
        # UnicodeEncodeError, which broke importing this module on the first URL scan.
        logging.getLogger("aegisone.url").info("URL meta-classifier loaded from pkl checkpoint.")
    except Exception as e:
        logging.getLogger("aegisone.url").warning("Failed to load meta-classifier pkl: %s", e)

def fuse_url_intelligence(
    url: str,
    model_prediction_probs: List[float],
    brand_result: dict,
    lexical_tensor: torch.Tensor,
    page_confident: bool = False,
    page_evidence: bool = False,
    page_clear: bool = False,
) -> dict:
    """page_evidence: the login-page model (P1) ran on this page (it asks for a password / e-mail / code) and is part of
    the score. page_confident: P1 scored it at or above its own BLOCK threshold (0.1% false alarms on held-out genuine
    pages) - what a compromised or abused page on a well-known site looks like."""
    """
    Fuses predictions, brand metrics, and lexical features into a final report.
    Implements a 3-level decision cascade:
      Level 1: Fast static whitelist / blacklist checks.
      Level 2: Structural / Brand reputation checks.
      Level 3: Calibrated Meta-Classifier (Random Forest + Sigmoid Platt).
    """
    global META_CLASSIFIER
    
    # Extract brand results
    brand_matched = brand_result.get("matched", False)
    brand_score = brand_result.get("score", 0.0)
    brand_brand = brand_result.get("matched_brand")
    brand_reason = brand_result.get("reason", "")

    # Extract lexical anomalies
    lexical_arr = lexical_tensor.numpy()
    lexical_risk = 0.0
    anomalies = []
    
    if lexical_arr[17] > 0.5:
        lexical_risk += 0.20
        anomalies.append("auth_spoofing_at_symbol")
    if lexical_arr[24] > 0.5:
        lexical_risk += 0.15
        anomalies.append("double_slash_path_obfuscation")
    if lexical_arr[28] > 0.5:
        lexical_risk += 0.25
        anomalies.append("suspicious_top_level_domain")
    if lexical_arr[30] > 0.5:
        lexical_risk += 0.35
        anomalies.append("raw_ip_address_domain")
    if lexical_arr[31] > 0.5:
        lexical_risk += 0.15
        anomalies.append("non_standard_port")
        
    kw_count = sum(lexical_arr[35:64])
    if kw_count > 0:
        lexical_risk += min(0.30, kw_count * 0.15)
        anomalies.append(f"contains_{int(kw_count)}_phishing_keywords")

    lexical_risk = min(1.0, lexical_risk)

    # ══════════════════════════════════════════════════════════════════
    # CASCADE LEVEL 1 & 2: Static Whitelist / Blacklist & Reputation
    # ══════════════════════════════════════════════════════════════════
    
    # Check if URL matches a definitive threat indicator
    is_blacklist_threat = (
        (brand_matched and brand_score >= 0.92) or  # High certainty typosquatting
        (lexical_arr[30] > 0.5 and kw_count > 0)    # Raw IP hosting a phishing page
    )
    
    if is_blacklist_threat:
        # Instant block bypass
        calibration = calibrate_probability(0.96)
        return {
            "prediction": "malicious",
            "risk_score": calibration["risk_score"],
            "category": calibration["category"],
            "confidence": calibration["confidence"],
            "explanation": f"✗ Instant Block: Verified phishing signature targeting '{brand_brand if brand_matched else 'IP domain'}'.",
            "evidence": {
                "model_malicious_probability": 0.0,
                "brand_impersonation": brand_result,
                "lexical_anomalies": anomalies,
                "structural_risk_score": round(lexical_risk, 4),
                "fusion_method": "Cascade Level 1: Static Threat Signature Override"
            }
        }

    # Check if URL is exceptionally clean (no threat signs whatsoever)
    is_structurally_clean = (
        kw_count == 0 and
        lexical_arr[28] < 0.5 and
        lexical_arr[30] < 0.5 and
        lexical_arr[17] < 0.5 and
        lexical_arr[24] < 0.5 and
        lexical_arr[31] < 0.5 and
        not brand_matched
    )

    # Bypass removed per architectural requirements

    # ══════════════════════════════════════════════════════════════════
    # CASCADE LEVEL 3: Deep Learning Model Integration
    # ══════════════════════════════════════════════════════════════════
    # We disable the legacy Random Forest meta-classifier because it was 
    # overly biased towards domain length and relied on the deprecated whitelist.
    # We now strictly trust the DistilBERT neural predictions + heuristics.
    
    if model_prediction_probs is None:
        model_prediction_probs = [1.0, 0.0, 0.0, 0.0]
        
    p_benign = model_prediction_probs[0]
    p_malicious_model = 1.0 - p_benign
    
    fused_prob = p_malicious_model
    method = "Deep Learning BERT + Lexical Fusion"

    # Impersonation & High-Confidence Corroboration Engine
    # Require specific high-confidence lures (keywords, auth spoofing, suspicious TLD) to corroborate brand-domain mismatch
    high_confidence_lure_prefixes = ("contains_", "auth_spoofing", "suspicious_top_level", "raw_ip_address")
    has_high_conf_corroboration = any(any(a.startswith(prefix) for prefix in high_confidence_lure_prefixes) for a in anomalies)

    if brand_matched:
        base_brand_risk = max(brand_score, 0.75)
        if has_high_conf_corroboration:
            fused_prob = max(fused_prob, 0.85)
        else:
            fused_prob = max(fused_prob, base_brand_risk)
    elif len(anomalies) >= 2:
        # Multiple independent lexical anomalies (e.g. suspicious TLD + keywords)
        fused_prob = max(fused_prob, 0.75)
    elif lexical_risk > 0:
        fused_prob = min(1.0, fused_prob + (lexical_risk * 0.20))
        
    try:
        from urllib.parse import urlparse as _up
        _host = (_up(url if "://" in str(url) else "http://" + str(url)).hostname or "")
    except Exception:
        _host = ""
    _structural = [a for a in anomalies if not a.startswith("contains_")]
    _rep = reputation(_host) if _USE_REPUTATION else {"listed": False, "user_content": False}
    if _is_official_host(_host) and not _structural:
        # genuine domain of a known service: login/signin wording in the path is normal there
        fused_prob = min(fused_prob, _OFFICIAL_CAP)
        method += " | official domain"
    elif (_rep["listed"] and not [a for a in _structural if a != "suspicious_top_level_domain"]
          and _popular_policy() != "legacy"):
        # exact registered domain in the Tranco top 100k (a popular .ru / .cn / .info site is still popular; raw IPs,
        # '@' tricks, odd ports and '//' path tricks cancel the reputation and are handled elsewhere).
        if page_confident:
            # compromised or abused page on a popular site: the login-page model is sure, so popularity does not cap it
            method += " | popular domain, but its sign-in page matches phishing (compromised or abused page)"
        elif p_malicious_model < _LISTED_OVERRIDE:
            # popularity is evidence of legitimacy and the network over-scores deep links of popular sites
            fused_prob = min(fused_prob, _LISTED_CAP)
            method += " | reputable domain (Tranco top 100k)"
        elif page_evidence:
            # very sure AND the sign-in page itself was scored: as before (measured: 56% of phishing sign-in pages on
            # popular domains blocked, 0 of 1,556 genuine ones)
            if is_structurally_clean:
                fused_prob = min(fused_prob, _CLEAN_CAP)
            method += " | popular domain, URL and sign-in page both match phishing"
        else:
            # the network alone (no page seen yet) is very sure, but on a popular domain that is a warning, not a
            # block; the page check decides once the page loads
            fused_prob = min(fused_prob, _POPULAR_NN_CAP)
            method += " | popular domain: network alone can warn, not block"
    elif (_rep["listed"] and not [a for a in _structural if a != "suspicious_top_level_domain"]
          and p_malicious_model < _LISTED_OVERRIDE):
        # legacy policy (AEGIS_URL_POPULAR_POLICY=legacy): a confident network score is not capped at all
        fused_prob = min(fused_prob, _LISTED_CAP)
        method += " | reputable domain (Tranco top 100k)"
    elif _rep["user_content"] and not _structural:
        # a reputable platform where anyone can publish (docs.google.com, sharepoint.com ...): trust the host, not the page.
        # Held below the warning band; page evidence (forms, credential fields) still decides through the contextual engine.
        fused_prob = min(fused_prob, _PLATFORM_CAP)
        method += " | user-content platform"
    # On a hosting platform (github.io, vercel.app ...) only a SEEN page that asks for no password counts: student and
    # developer portfolios live there, and phishing there shows itself by its login form or an imitated brand.
    elif (not brand_matched and (page_clear or not _rep.get("hosting")) and _is_bare_homepage(url)
          and all(a in _WEAK_ANOMALIES for a in anomalies) and len(anomalies) <= 1):
        # The bare homepage of an ordinary domain with at most one weak hint. The URL cannot tell a phishing homepage
        # from a portfolio (about a quarter of 2026 PhishTank URLs are bare homepages, measured), so:
        if page_clear:
            # the page was seen and asks for no password: the network's guess about the address alone does not flag it
            fused_prob = min(fused_prob, _HOMEPAGE_CAP)
            method += " | bare homepage, page asks for no password"
        else:
            # address only (a link in a chat or e-mail): it may warn, it does not block
            fused_prob = min(fused_prob, _BARE_HOMEPAGE_URL_CAP)
            method += " | bare homepage: address alone can warn, not block"
    elif (not brand_matched and "raw_ip_address_domain" in anomalies
          and all(a in ("raw_ip_address_domain", "non_standard_port") for a in anomalies)):
        fused_prob = min(fused_prob, _BARE_IP_CAP)
        method += " | raw IP address, no lure or brand"
    elif is_structurally_clean or (not brand_matched and len(anomalies) == 1 and anomalies[0] in _WEAK_ANOMALIES):
        # A URL with ZERO brand impersonation and at most one weak hint cannot assert high phishing risk purely on raw neural output.
        fused_prob = min(fused_prob, _CLEAN_CAP)

    calibration = calibrate_probability(fused_prob)
    risk_category = calibration["category"]
    risk_score = calibration["risk_score"]
    confidence = calibration["confidence"]
    
    is_malicious = (risk_score >= 50.0)

    evidence = {
        "model_malicious_probability": round(p_malicious_model, 4),
        "brand_impersonation": {
            "matched": brand_matched,
            "target_brand": brand_brand,
            "similarity_score": round(brand_score, 4),
            "evidence_reason": brand_reason
        },
        "lexical_anomalies": anomalies,
        "structural_risk_score": round(lexical_risk, 4),
        "fusion_method": method
    }

    if is_malicious:
        if brand_matched:
            explanation = f"✗ Impersonation attempt targeting '{brand_brand}' brand (confidence: {round(confidence*100)}%)."
        elif len(anomalies) > 0:
            explanation = f"✗ Structural/lexical anomalies detected: {', '.join(anomalies[:2])}."
        else:
            explanation = "✗ Deep learning model identified semantic patterns matching threat vectors."
    else:
        explanation = "✓ Safe URL matching verified safe corporate structures."

    return {
        "prediction": "malicious" if is_malicious else "legitimate",
        "risk_score": risk_score,
        "category": risk_category,
        "confidence": confidence,
        "explanation": explanation,
        "evidence": evidence
    }
