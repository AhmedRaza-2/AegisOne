"""
Brand / link-domain mismatch for messages (reference-based detection, the idea behind Phishpedia / PhishIntention and
the brand checks of commercial e-mail filters, applied to text).

A message that NAMES a bank, wallet, government body or large service and asks the reader to act on a LINK that is not on
any of that organisation's own domains is phishing whatever its tone. This is the case the text model misses most once a
scam is rewritten calmly ("Bank Alfalah: a new device was added to your profile. If you would like to review it, sign in
here: http://..."), docs/TEST_REPORT.md s16.4: the wording carries no alarm, the mismatch carries the attack.

Kept deliberately narrow:
  * a brand counts only when its name appears as a whole word (or the alias list below);
  * the link must be off every official domain we know (a genuine HBL message that links to JazzCash's real site is fine);
  * shortened links are not judged (the target is unknown; the URL model follows them);
  * the message must ask for something (sign in, details, payment, a code, a download) - a news-like mention is not enough.
"""
import re
from typing import Dict, Optional, Tuple

from AIML.message import context as C
from AIML.url.brand_engine import _is_official_host

# display name -> (whole-word patterns, own registrable domains)
BRANDS = {
    "Bank Alfalah": (r"bank\s?alfalah|alfalah", ("bankalfalah.com",)),
    "HBL": (r"hbl|habib\s+bank(?!\s+ag)", ("hbl.com", "habibbank.com")),
    "UBL": (r"ubl|united\s+bank", ("ubl.com.pk", "ubldigital.com")),
    "MCB": (r"mcb", ("mcb.com.pk",)),
    "Meezan Bank": (r"meezan", ("meezanbank.com",)),
    "Allied Bank": (r"allied\s+bank|abl", ("abl.com", "allied.com.pk")),
    "NBP": (r"nbp|national\s+bank\s+of\s+pakistan", ("nbp.com.pk",)),
    "JazzCash": (r"jazz\s?cash", ("jazzcash.com.pk", "jazz.com.pk")),
    "Easypaisa": (r"easy\s?paisa", ("easypaisa.com.pk", "telenor.com.pk")),
    "FBR": (r"fbr|federal\s+board\s+of\s+revenue", ("fbr.gov.pk",)),
    "NADRA": (r"nadra", ("nadra.gov.pk",)),
    "PTA": (r"pta|pakistan\s+telecommunication\s+authority", ("pta.gov.pk",)),
    "BISP": (r"bisp|ehsaas|benazir\s+income\s+support", ("bisp.gov.pk",)),
    "Daraz": (r"daraz", ("daraz.pk",)),
    "PayPal": (r"paypal", ("paypal.com", "paypal.me")),
    "Apple": (r"apple\s?id|icloud|apple\s+support|apple", ("apple.com", "icloud.com")),
    "Microsoft": (r"microsoft|office\s?365|outlook|onedrive", ("microsoft.com", "microsoftonline.com", "office.com", "live.com",
                                                             "outlook.com", "microsoft365.com")),
    "Google": (r"google|gmail", ("google.com", "gmail.com")),
    "Amazon": (r"amazon", ("amazon.com", "amazon.co.uk", "amazon.in", "amazon.de")),
    "Netflix": (r"netflix", ("netflix.com",)),
    "WhatsApp": (r"whatsapp", ("whatsapp.com",)),
    "Facebook": (r"facebook|meta\s+support", ("facebook.com", "meta.com")),
    "Instagram": (r"instagram", ("instagram.com",)),
    "DHL": (r"dhl", ("dhl.com",)),
    "FedEx": (r"fedex", ("fedex.com",)),
    "UPS": (r"ups", ("ups.com",)),
    "USPS": (r"usps", ("usps.com",)),
    "TCS": (r"tcs\s+(?:courier|express|parcel)", ("tcsexpress.com",)),
    "Leopards": (r"leopards\s+courier", ("leopardscourier.com",)),
}
_BRAND_RE = {name: re.compile(r"(?<![a-z0-9])(?:" + pat + r")(?![a-z0-9])", re.I) for name, (pat, _) in BRANDS.items()}

SHORTENERS = {"bit.ly", "t.co", "tinyurl.com", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly", "shorturl.at",
              "tiny.cc", "rb.gy", "lnkd.in", "t.ly", "s.id"}
ASK = re.compile(r"\b(sign\s?in|log\s?(?:in|on)|login|verify|confirm|update|re-?enter|enter|provide|submit|fill|review|"
                 r"reactivate|restore|unlock|claim|pay|payment|fee|download|install|reset|set\s+up|tap|click|visit|open)\b", re.I)
ASK_INTENTS = ("credential_request", "payment_request", "code_request", "link_mismatch")


def brand_link_mismatch(text: str, intents: Optional[Dict[str, float]] = None) -> Tuple[bool, str]:
    """(True, reason) when the message names an organisation and asks the reader to act on a link that is not its own."""
    text = text or ""
    named = [n for n, r in _BRAND_RE.items() if r.search(text)]
    if not named:
        return False, ""
    hosts = [h for h in C._links(text) if h]
    if not hosts:
        return False, ""
    asks = bool(ASK.search(text)) or bool(intents and any(intents.get(k, 0) >= 0.5 for k in ASK_INTENTS))
    if not asks:
        return False, ""
    own = {d for n in named for d in BRANDS[n][1]}
    for h in hosts:
        reg = C._reg(h)
        if reg in SHORTENERS or h in SHORTENERS:
            continue
        if any(h == d or h.endswith("." + d) for d in own):
            continue
        if _is_official_host(h):        # another organisation's real site (a bank linking to a wallet's site)
            continue
        return True, f"names {named[0]} but the link goes to {reg}, which is not {named[0]}'s website"
    return False, ""
