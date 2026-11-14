"""
AegisOne — model attributions: which words (or which parts of a link) moved THIS model's score.

Method: occlusion / leave-one-out, the perturbation idea behind LIME and Kernel SHAP (Ribeiro et al. 2016; Lundberg &
Lee 2017): the input is re-scored with one unit removed at a time, and a unit's weight is how much the network's
phishing probability drops without it. It is model-agnostic, so the same code explains the English text model (M1),
the Roman Urdu model and the URL network v10 - and it explains the NETWORK itself, not a rule on top of it.

  explain_message(text)  units = words (at most MAX_UNITS; longer texts are grouped into short spans)
  explain_url(url)       units = sub-domain labels, the registered-domain name, its ending, path segments, query keys

All perturbations are scored in ONE batch (a forward pass of N+1 inputs), so a typical SMS takes ~0.2-0.6 s on a CPU.
Used on demand (dashboard Manual Scan, the XAI view), never on the hot scanning path.
"""
import re
from typing import Any, Dict, List

import torch

MAX_UNITS = 48
_WORD = re.compile(r"\S+")


def _message_logits(model: dict, texts: List[str]) -> List[float]:
    """Calibrated logits (log-odds of phishing). Occlusion is measured in log-odds, not probability: a confident
    network sits at p = 0.997, where removing a word barely moves the probability but clearly moves the log-odds."""
    from AIML.message import net as mnet
    from api.services.model_orchestrator import DEVICE
    rows = [("sms", "", "", t, None) for t in texts]
    with torch.inference_mode():
        lg, _ = model["net"](**mnet.encode(model["tok"], rows, DEVICE, prefix=model["cal"].get("prefix", "query: ")))
    T = float(model["cal"].get("temperature", 1.0))
    return ((lg[:, 1] - lg[:, 0]).float() / T).tolist()


def _finish(units: List[Dict[str, Any]], base_logit: float, top: int) -> Dict[str, Any]:
    """weight = drop in log-odds without the unit; share = its part of all positive (toward-phishing) weight."""
    pos = sum(max(u["weight"], 0.0) for u in units) or 1.0
    for u in units:
        u["share"] = round(max(u["weight"], 0.0) / pos, 3)
    return {"network_probability": round(float(torch.sigmoid(torch.tensor(base_logit))), 4), "log_odds": round(base_logit, 3),
            "units": units,
            "toward_phishing": [u for u in sorted(units, key=lambda u: -u["weight"]) if u["weight"] > 0.05][:top],
            "toward_safe": [u for u in sorted(units, key=lambda u: u["weight"]) if u["weight"] < -0.05][:top]}


def _spans(text: str) -> List[tuple]:
    """Word spans; when there are more than MAX_UNITS words, neighbouring words are grouped so N stays bounded."""
    spans = [(m.start(), m.end()) for m in _WORD.finditer(text)]
    if len(spans) <= MAX_UNITS:
        return spans
    k = -(-len(spans) // MAX_UNITS)
    return [(spans[i][0], spans[min(i + k, len(spans)) - 1][1]) for i in range(0, len(spans), k)]


def explain_message(text: str, top: int = 8) -> Dict[str, Any]:
    from api.services import model_orchestrator as mo
    text = (text or "")[:3000]
    if not text.strip():
        return {"available": False, "reason": "empty text"}
    model, lang = mo._pick_message_model(text)
    if not model:
        return {"available": False, "reason": "text model not loaded"}
    spans = _spans(text)
    variants = [text] + [(text[:a] + " " + text[b:]).strip() for a, b in spans]
    z = _message_logits(model, variants)
    units = [{"text": text[a:b], "start": a, "end": b, "weight": round(z[0] - zi, 3)} for (a, b), zi in zip(spans, z[1:])]
    return {"available": True, "method": "occlusion in log-odds (leave-one-word-out; the perturbation principle of LIME / SHAP)",
            "model": "roman_urdu" if model is mo.M1_RU else "m1", "language": lang, **_finish(units, z[0], top)}


def _url_units(url: str) -> List[Dict[str, Any]]:
    from urllib.parse import urlsplit
    from AIML.url.reputation import registered_domain
    p = urlsplit(url if "://" in url else "http://" + url)
    host = (p.hostname or "").lower()
    reg = registered_domain(host)
    units = []
    sub = host[: -len(reg)].rstrip(".") if reg and host.endswith(reg) else ""
    for label in [x for x in sub.split(".") if x]:
        units.append(("subdomain", label))
    if reg:
        name, _, ending = reg.partition(".")
        units.append(("domain name", name))
        if ending:
            units.append(("domain ending", "." + ending))
    for seg in [s for s in p.path.split("/") if s]:
        units.append(("path", seg))
    for kv in [q for q in p.query.split("&") if q]:
        units.append(("query", kv.split("=")[0]))
    return [{"part": k, "text": v} for k, v in units][:MAX_UNITS]


def _url_variant(url: str, part: str, text: str) -> str:
    """Remove one unit while keeping the URL well-formed (a removed domain name becomes a neutral 'example')."""
    if part == "domain name":
        return url.replace(text + ".", "example.", 1)
    if part == "domain ending":
        return url.replace(text, ".com", 1) if text != ".com" else url.replace(text, ".org", 1)
    if part == "subdomain":
        return url.replace(text + ".", "", 1)
    if part == "path":
        return url.replace("/" + text, "", 1)
    return re.sub(r"([?&])" + re.escape(text) + r"=[^&]*&?", r"\1", url, count=1).rstrip("?&")


def explain_url(url: str, top: int = 6) -> Dict[str, Any]:
    from api.services import model_orchestrator as mo
    v8 = mo.MODELS.get("url_v8")
    if not v8 or v8["cal"].get("arch") != "urlnet_v10":
        return {"available": False, "reason": "URL network v10 not loaded"}
    from AIML.url import urlnet_v10
    units = _url_units(url)
    variants = [url] + [_url_variant(url, u["part"], u["text"]) for u in units]
    with torch.inference_mode():
        lg = v8["model"](**urlnet_v10.encode(v8["tokenizer"], variants, mo.DEVICE)).float()
    T = float(v8["cal"].get("temperature", 1.0))
    z = ((lg[:, 1] - lg[:, 0]) / T).tolist()
    for u, zi in zip(units, z[1:]):
        u["weight"] = round(z[0] - zi, 3)
    return {"available": True, "method": "occlusion in log-odds (remove one part of the link at a time; LIME / SHAP principle)",
            "model": "url_v10", **_finish(units, z[0], top),
            "note": "Weights explain the neural network only; brand rules, reputation and the page check are listed separately."}
