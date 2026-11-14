"""
Popular-domain policy check: legacy vs page_aware (AIML/url/fusion_engine.py, AEGIS_URL_POPULAR_POLICY).

  1. URL only, the same 2,498 genuine + 599 fresh OpenPhish URLs as eval_url.py / open_baselines.py
  2. Real pages from the PhreshPhish TEST split (URL + rebuilt dom_signals, cached by eval_page.py), mean page fusion,
     reported separately for pages on popular (Tranco top-100k) registered domains - where compromised sites live.

Second opinion off, so only the fusion policy differs. Output: AIML/eval/results/popular_policy_<tag>.json
Run:  HF_HUB_OFFLINE=1 python -m AIML.eval.eval_popular_policy --tag 2026-11-14
"""
import argparse
import json
import os
import random
import time
from urllib.parse import urlparse

import numpy as np

from AIML.eval import open_baselines as ob

os.environ["AEGIS_SECOND_OPINION"] = "off"
os.environ.setdefault("AEGIS_PAGE_FUSION", "mean")


def _host(u):
    try:
        return (urlparse(u).hostname or "").lower()
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="run")
    ap.add_argument("--pages", type=int, default=5000)
    ap.add_argument("--policies", default="legacy,page_aware")
    a = ap.parse_args()
    from api.services import model_orchestrator as mo
    from AIML.url.reputation import reputation
    mo.load_all_models()

    legit, phish, _ = ob.all_urls()
    sets = {**legit, "phish": phish}
    pages_path = ob.ROOT / "AIML/eval/cache/phreshphish_test/signals_4.jsonl"
    pages = [json.loads(l) for l in pages_path.open(encoding="utf-8")] if pages_path.exists() else []
    if len(pages) > a.pages:
        pages = random.Random(5).sample(pages, a.pages)
    listed = np.array([reputation(_host(p["url"]))["listed"] for p in pages], dtype=bool)
    y = np.array([p["y"] for p in pages])

    res = {"tag": a.tag, "url_sets": {}, "pages": {}}
    for policy in a.policies.split(","):
        os.environ["AEGIS_URL_POPULAR_POLICY"] = policy
        t0 = time.time()
        for name, urls in sets.items():
            s = np.array([float(mo._predict_url_sync(u).get("phishing_probability") or 0) for u in urls])
            res["url_sets"].setdefault(name, {})[policy] = {"n": len(urls), "warn": float(np.mean(s >= 0.35)), "block": float(np.mean(s >= 0.60))}
        if pages:
            s = np.array([float(mo._predict_url_sync(p["url"], page_signals=p["sig"]).get("phishing_probability") or 0) for p in pages])
            for part, m in (("all", np.ones_like(listed)), ("popular_domain", listed), ("other_domain", ~listed)):
                yy, ss = y[m], s[m]
                res["pages"].setdefault(part, {})[policy] = {
                    "n_phish": int((yy == 1).sum()), "n_legit": int((yy == 0).sum()),
                    "phish_warn": float(np.mean(ss[yy == 1] >= 0.35)) if (yy == 1).any() else None,
                    "phish_block": float(np.mean(ss[yy == 1] >= 0.60)) if (yy == 1).any() else None,
                    "legit_warn": float(np.mean(ss[yy == 0] >= 0.35)) if (yy == 0).any() else None,
                    "legit_block": float(np.mean(ss[yy == 0] >= 0.60)) if (yy == 0).any() else None}
        print(policy, f"{time.time() - t0:.0f}s", flush=True)
    (ob.OUT / f"popular_policy_{a.tag}.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
