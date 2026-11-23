"""The independent-channel cap must still apply when the keyword floor fires (regression found 2026-11-22).

Genuine transaction alerts ("Alert: transaction ... if this wasn't you, call the number on the back of your card ...
immediately") trip the keyword floor; before the fix the floor skipped the cap and the shipped default flagged 31% of
ScamGuardBench's genuine transaction alerts at 0.9. A message WITH a channel to act on keeps the floor.
"""
from api.services import model_orchestrator as mo
from AIML.message import context as C

ALERT = ("Alert: A withdrawal of EUR 450.00 was made from your account ending in 7823 on 15 Nov at 14:32. If you did not "
         "authorise this, call the number on the back of your card immediately to verify and secure your account.")
SCAM = ("Alert: A withdrawal of EUR 450.00 was made from your account ending in 7823. If you did not authorise this, "
        "call +44 7700 900123 immediately to verify and secure your account.")


def _fake_models(monkeypatch):
    calm = {k: 0.05 for k in C.INTENTS}
    monkeypatch.setattr(mo, "M1", {"net": object(), "cal": {}})
    monkeypatch.setattr(mo, "_pick_message_model", lambda text: (mo.M1, "en"))
    monkeypatch.setattr(mo, "_m1_risk", lambda *a, **k: (0.62, calm))
    monkeypatch.setattr(mo, "_m1_reasons", lambda intents: [])
    monkeypatch.setattr(mo, "FAST_SCAN_MODE", True)
    monkeypatch.setattr(mo, "_heuristic_text_result", lambda text: {"prediction": "phishing", "xai_words": ["verify"]})


def test_cap_applies_after_the_keyword_floor(monkeypatch):
    _fake_models(monkeypatch)
    r = mo._predict_text_v2(ALERT)
    assert r["phishing_probability"] <= 0.34 and r["prediction"] == "legitimate"


def test_floor_stays_when_the_message_gives_a_channel(monkeypatch):
    _fake_models(monkeypatch)
    r = mo._predict_text_v2(SCAM)
    assert r["phishing_probability"] >= mo.TEXT_RULE_FLOOR and r["prediction"] == "phishing"
