"""
"Independent channel" notices: genuine alerts that send the reader to a channel the attacker cannot control.

A real bank transaction alert says "if this wasn't you, call the number on the back of your card" or "use the official
app". It carries NO link, NO phone number, NO account to pay into, NO e-mail address and asks for nothing. Such a message
cannot be used to phish: even an exact copy sent by a scammer leads the reader to the real bank. The text model (M1)
over-scored these (41% of genuine bank transaction alerts flagged on ScamGuardBench v0.2) because their wording
("Alert: transaction ... immediately") resembles fraud alerts.

independent_channel_notice(text, intents) is deliberately strict - every disqualifier below is something a scam needs:
  - a URL, a bare domain, an e-mail address, a phone number, an IBAN / account number to pay into
  - "reply" with an answer (a reply channel is the attacker's), unless it says "do not reply"
  - any "ask" intent from the model above 0.5: credentials, payment, a code, secrecy, a reward, a shared file, a link
    that is not the sender's
Measured in docs/TEST_REPORT.md s15.
"""
import re
from typing import Dict, Optional, Tuple

INDEPENDENT = re.compile(
    r"(number\s+(?:printed\s+)?(?:on|at)\s+the\s+back\s+of\s+your\s+(?:\w+\s+)?card"
    r"|helpline\s+(?:number\s+)?on\s+the\s+back\s+of\s+your\s+card"
    r"|number\s+(?:printed\s+)?on\s+your\s+(?:card|statement|passbook)"
    r"|(?:use|open|through|via|log\s*(?:in|into)|sign\s*in(?:to)?)\s+(?:your|the)\s+official\s+(?:\w+\s+)?(?:app|application|website|site|banking)"
    r"|official\s+(?:\w+\s+)?(?:app|website)\s+(?:only|directly)"
    r"|(?:visit|contact|go\s+to)\s+(?:your|the)\s+(?:nearest\s+|home\s+)?branch"
    r"|call\s+your\s+bank\s+directly)", re.I)
URL = re.compile(r"(https?://|www\.|\b[a-z0-9-]{2,}\.(?:com|net|org|info|xyz|top|site|online|link|io|co|pk|uk|us|in|me|app|biz|club|shop|live|support|help|click)\b)", re.I)
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
# a phone-like token: + or leading 0 followed by 9+ digits/x with separators, or a call verb close to a long number
PHONE = re.compile(r"(\+\s?\d[\d\sxX().-]{7,}\d|\b0\d{2,4}[\s-]?\d{3,4}[\s-]?\d{3,4}\b|"
                   r"\b(?:call|dial|text|sms|whatsapp|contact|ring)\b[^.\n]{0,25}\d[\d\sxX-]{6,})", re.I)
IBAN = re.compile(r"\b[A-Z]{2}\d{2}[\sA-Z0-9X]{10,}\b")
PAY_TO = re.compile(r"\b(?:transfer|send|pay|deposit|move)\b[^.\n]{0,40}\b(?:to|into)\b[^.\n]{0,25}\b(?:account|iban|wallet|number)\b", re.I)
REPLY = re.compile(r"\breply\b", re.I)
NO_REPLY = re.compile(r"\b(?:do\s+not|don'?t|please\s+do\s+not)\s+reply\b", re.I)
ASK_INTENTS = ("credential_request", "payment_request", "code_request", "secrecy", "reward_lure", "share_lure", "link_mismatch")


def independent_channel_notice(text: str, intents: Optional[Dict[str, float]] = None) -> Tuple[bool, str]:
    t = str(text or "")
    if not INDEPENDENT.search(t):
        return False, ""
    for rx, why in ((URL, "contains a link"), (EMAIL, "contains an e-mail address"), (PHONE, "contains a phone number"),
                    (IBAN, "contains an account number"), (PAY_TO, "asks for a transfer")):
        if rx.search(t):
            return False, why
    if REPLY.search(t) and not NO_REPLY.search(t):
        return False, "asks for a reply"
    for k in ASK_INTENTS:
        if (intents or {}).get(k, 0.0) >= 0.5:
            return False, f"asks for something ({k})"
    return True, "points only to a channel you already trust (the number on your card or the official app) and asks for nothing"
