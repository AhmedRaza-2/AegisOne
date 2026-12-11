"""
Plain-language reasons for a URL verdict
========================================
Turns the URL pipeline's evidence (brand match, lexical anomalies, platform type, network score) into short sentences
an employee can act on. Used by the WhatsApp scan and by /analyze/url (page, link and right-click reports), so every
channel explains a flagged link the same way instead of quoting model internals.
"""
from typing import Any, Dict, List
from urllib.parse import urlparse


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def url_reasons(url: str, result: Dict[str, Any]) -> List[str]:
    """Reasons for a URL result from predict_url (its `evidence`). Empty when nothing specific is known."""
    from api.services.xai_engine import _lexical_anomaly_phrase
    ev = (result or {}).get("evidence") or {}
    host = host_of(url)
    brand = ev.get("brand_impersonation") or {}
    method = str(ev.get("fusion_method") or "")
    out: List[str] = []
    if brand.get("matched") and brand.get("target_brand"):
        out.append(f"The address imitates {brand['target_brand']} but is not {brand['target_brand']}'s real website.")
    try:
        from AIML.url.reputation import reputation
        if host and reputation(host).get("hosting"):
            out.append(f"{host} is a service where anyone can create a page or form, so AegisOne cannot vouch for who "
                       f"made this one. Never type a password, code or card number into it.")
    except Exception:
        pass
    for a in ev.get("lexical_anomalies") or []:
        p = _lexical_anomaly_phrase(a)
        if p:
            out.append(p[0].upper() + p[1:] + ".")
    if "bare homepage" in method:
        out.append("It is a site's front page; the address alone cannot show whether the site is genuine.")
    p_model = ev.get("model_malicious_probability")
    if isinstance(p_model, (int, float)) and p_model >= 0.5 and not brand.get("matched"):
        out.append(f"AegisOne's link model finds the address {round(p_model * 100)}% similar to known phishing links.")
    return out
