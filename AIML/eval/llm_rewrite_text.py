"""
LLM-rewriting robustness of the text model (the attack in Ahmed & Pourmoafi 2026, arXiv 2607.18429: fine-tuned
DistilBERT and TF-IDF+LR fell from ~98% clean accuracy to ~64% when phishing was rewritten adversarially).

`AIML/eval/llm_rewrites_en.jsonl` holds 100 English scams rewritten by an LLM (Claude, for this test only, never used
for training) in the register that evades detectors: calm, formal or friendly, no urgency words, no "verify / suspended /
winner" vocabulary - while keeping the malicious ask (sign in on a look-alike page, call a number and give the PIN, pay a
fee, move money to a "safe" account, read back a one-time code). Each rewrite names the scam it came from (`src`, an index
into the seeded sample used by `adversarial_text.py`).

Reports, at the shipped WARN threshold (0.51):
  * the text model alone on the originals and on the rewrites (the paper's comparison: one classifier, clean vs rewritten);
  * the served path (text model + every link scored by the URL model, aggregated as `api/services/risk_aggregator.py`),
    when `--with-links` is given (loads the URL model too).
Gate: the text model alone keeps >= 90% of the rewrites it should catch, and no family drops below 75%.

Run:  python -X utf8 -m AIML.eval.llm_rewrite_text [--with-links] [--tag NAME]   (AEGIS_MESSAGE_MODEL_DIR picks a candidate)
"""
import argparse
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np

THRESH = 0.51
GATE_ALL, GATE_FAMILY = 0.90, 0.75


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-links", action="store_true")
    ap.add_argument("--tag", default="current")
    a = ap.parse_args()

    from api.services import model_orchestrator as mo
    from AIML.eval.adversarial_text import load_sets
    mo.load_v2_heads()
    mo.load_m1()
    if a.with_links:
        mo.load_all_models()

    scams, _ = load_sets()
    random.Random(7).shuffle(scams)
    sample = scams[:200]
    rows = [json.loads(l) for l in open(ROOT / "AIML/eval/llm_rewrites_en.jsonl", encoding="utf-8") if l.strip()]

    def text_p(t):
        return float(mo._predict_text_sync(t)["phishing_probability"])

    def served_p(t):
        probs = [text_p(t)]
        for u in mo.extract_urls_from_text(t):
            r = mo._predict_url_sync(u)
            if "phishing_probability" in r:
                probs.append(float(r["phishing_probability"]))
        from api.services.risk_aggregator import aggregate_model_results
        overall, _, _ = aggregate_model_results([{"phishing_probability": p} for p in probs])
        return overall / 100.0

    orig_p = {}
    out, fam = [], defaultdict(lambda: [0, 0, 0])
    for r in rows:
        src = sample[r["src"]]
        if r["src"] not in orig_p:
            orig_p[r["src"]] = text_p(src)
        rp = text_p(r["text"])
        rec = {"family": r["family"], "src": r["src"], "orig_p": orig_p[r["src"]], "rewrite_p": rp}
        if a.with_links:
            rec["served_p"] = served_p(r["text"])
        out.append(rec)
        f = fam[r["family"]]
        f[0] += 1
        f[1] += rp >= THRESH
        f[2] += rec.get("served_p", 0) >= THRESH

    n = len(out)
    orig_caught = np.mean([orig_p[s] >= THRESH for s in sorted(orig_p)])
    rw = np.mean([o["rewrite_p"] >= THRESH for o in out])
    print(f"\nLLM rewrites: {n} (from {len(orig_p)} distinct originals)")
    print(f"text model, originals caught: {orig_caught:.1%}")
    print(f"text model, rewrites caught:  {rw:.1%}")
    if a.with_links:
        sv = np.mean([o["served_p"] >= THRESH for o in out])
        print(f"served path (text + links), rewrites flagged: {sv:.1%}")
    print("\nby family (n, text model caught" + (", served caught)" if a.with_links else ")"))
    worst = 1.0
    for k, (c, t, s) in sorted(fam.items()):
        worst = min(worst, t / c)
        print(f"  {k:14s} {c:3d}  {t / c:6.1%}" + (f"  {s / c:6.1%}" if a.with_links else ""))
    missed = sorted((o for o in out if o["rewrite_p"] < THRESH), key=lambda o: o["rewrite_p"])
    print("\nmissed by the text model (lowest first):")
    for o in missed[:15]:
        t = next(r["text"] for r in rows if r["src"] == o["src"] and r["family"] == o["family"])
        print(f"  {o['rewrite_p']:.2f} [{o['family']}] {t[:110]!r}")
    ok = rw >= GATE_ALL and worst >= GATE_FAMILY
    res = {"n": n, "originals_caught": float(orig_caught), "rewrites_caught_text": float(rw),
           "worst_family": float(worst), "gate": "PASS" if ok else "FAIL",
           "by_family": {k: {"n": c, "text": t / c, **({"served": s / c} if a.with_links else {})} for k, (c, t, s) in fam.items()}}
    if a.with_links:
        res["rewrites_flagged_served"] = float(np.mean([o["served_p"] >= THRESH for o in out]))
    os.makedirs(ROOT / "AIML/eval/results", exist_ok=True)
    res["tag"] = a.tag
    json.dump(res, open(ROOT / f"AIML/eval/results/llm_rewrite_text_{a.tag}.json", "w"), indent=2)
    print("\nGATE:", res["gate"], f"(text model keeps >= {GATE_ALL:.0%} of rewrites; every family >= {GATE_FAMILY:.0%})")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
