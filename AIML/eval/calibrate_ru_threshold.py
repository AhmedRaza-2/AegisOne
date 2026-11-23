"""
Roman Urdu model: where should WARN sit? Its thresholds come from a calibration split of mostly machine-written messages,
whose genuine half is harder than real Pakistani traffic - so the shipped WARN point is conservative (round 2: AUC 0.999 on
the Siddiq 2026 set, but only 76% of scams above WARN at 0% false alarms).

This script fits the Roman Urdu model's suspicious / WARN / BLOCK points on GENUINE Pakistani SMS (5% / 1% / 0.1% of them
flagged) and measures the result honestly with category-disjoint cross-fitting: the Siddiq set is split by its Source_Type
category (GroupKFold, 5 folds), thresholds are fitted on the genuine messages of four folds and the fifth fold is scored, so
no threshold has seen the kind of message it is tested on. The model weights never saw Siddiq at all (holdout training).

The full served path is reproduced: English messages go to the English model (unchanged), the rest to the Roman Urdu model;
the keyword floor and the independent-channel cap are applied as in api/services/model_orchestrator.py.

Run:  AEGIS_MESSAGE_RU_MODEL_DIR=<model dir> python -X utf8 -m AIML.eval.calibrate_ru_threshold [--write]
      --write stores the thresholds fitted on ALL genuine Siddiq messages in that model's calibration.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np
import pandas as pd

F = ROOT / "AIML/eval/cache/extra/roman_urdu_smish.xlsx"
WARN = 0.51


def fit_thresholds(p_genuine: np.ndarray) -> dict:
    q = lambda fpr: float(np.quantile(p_genuine, 1 - fpr)) if len(p_genuine) else 0.5
    return {"suspicious": q(0.05), "warn": q(0.01), "block": max(q(0.001), q(0.01) + 1e-6)}


def risk_of(p, th):
    return float(np.interp(p, [0.0, th["suspicious"], th["warn"], max(th["block"], th["warn"] + 1e-6), 1.0], [0.0, 0.35, 0.51, 0.76, 1.0]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--folds", type=int, default=5)
    a = ap.parse_args()

    import torch
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import GroupKFold
    from api.services import model_orchestrator as mo
    from AIML.message import net as mnet, context as mctx
    from AIML.message.safe_patterns import independent_channel_notice
    mo.load_v2_heads(); mo.load_m1(); mo.load_m1_ru()
    assert mo.M1_RU, "Roman Urdu model not loaded"
    ru = mo.M1_RU

    d = pd.read_excel(F)
    rows = []
    for t, y, typ in zip(d.Raw_text.astype(str), d.Labels.astype(int), d.Source_Type.astype(str)):
        if mo._message_language(t) == "ur":
            with torch.inference_mode():
                lg, ig = ru["net"](**mnet.encode(ru["tok"], [("sms", "", "", t, None)], "cpu", prefix=ru["cal"].get("prefix", "query: ")))
            p = float(torch.sigmoid((lg[0, 1] - lg[0, 0]).float() / float(ru["cal"].get("temperature", 1.0))))
            intents = {k: float(v) for k, v in zip(mctx.INTENTS, torch.sigmoid(ig[0].float()).tolist())}
            fast = mo._heuristic_text_result(t) if mo.FAST_SCAN_MODE else None
            rows.append({"route": "ur", "p": p, "floor": bool(fast and fast.get("prediction") == "phishing"),
                         "cap": independent_channel_notice(t, intents)[0], "y": y, "type": typ})
        else:
            rows.append({"route": "en", "served": float(mo._predict_text_sync(t)["phishing_probability"]), "y": y, "type": typ})
    r = pd.DataFrame(rows)
    print(f"{len(r)} messages: {int((r.route == 'ur').sum())} to the Roman Urdu model, {int((r.route == 'en').sum())} to the English model")

    def served(df, th):
        out = []
        for _, x in df.iterrows():
            if x.route == "en":
                out.append(x.served)
                continue
            s = risk_of(x.p, th)
            if x.floor and mo.TEXT_RULE_FLOOR > 0:
                s = max(s, mo.TEXT_RULE_FLOOR)
            if x.cap and s > 0.34:
                s = 0.34
            out.append(s)
        return np.array(out)

    shipped = ru["cal"]["thresholds"].get("sms") or next(iter(ru["cal"]["thresholds"].values()))
    s0 = served(r, shipped)
    y = r.y.values
    report = {"n": int(len(r)), "routed_ur": int((r.route == "ur").sum()),
              "shipped_thresholds": {"auc": float(roc_auc_score(y, s0)), "caught": float(np.mean(s0[y == 1] >= WARN)),
                                     "flagged": float(np.mean(s0[y == 0] >= WARN))}}

    oof = np.zeros(len(r))
    for tr, te in GroupKFold(n_splits=a.folds).split(r, y, groups=r.type):
        g = r.iloc[tr]
        th = fit_thresholds(g[(g.route == "ur") & (g.y == 0)].p.values)
        oof[te] = served(r.iloc[te], th)
    report["cross_fitted_by_category"] = {"auc": float(roc_auc_score(y, oof)), "caught": float(np.mean(oof[y == 1] >= WARN)),
                                          "flagged": float(np.mean(oof[y == 0] >= WARN)),
                                          "by_type": {t: {"n": int((r.type == t).sum()), "flagged": float(np.mean(oof[(r.type == t).values] >= WARN))}
                                                      for t in sorted(r.type.unique())}}
    full = fit_thresholds(r[(r.route == "ur") & (r.y == 0)].p.values)
    report["thresholds_fitted_on_all_genuine"] = full
    print(json.dumps({k: v for k, v in report.items() if k != "cross_fitted_by_category"}, indent=1))
    cf = report["cross_fitted_by_category"]
    print(f"cross-fitted (category-disjoint): AUC {cf['auc']:.4f}  scams caught {cf['caught']:.1%}  genuine flagged {cf['flagged']:.1%}")
    for t, v in cf["by_type"].items():
        print(f"   {t:45s} n={v['n']:3d} flagged {v['flagged']:.1%}")
    (ROOT / "AIML/eval/results/romanurdu_threshold_crossfit.json").write_text(json.dumps(report, indent=2))

    if a.write:
        cal_path = Path(os.environ["AEGIS_MESSAGE_RU_MODEL_DIR"]) / "calibration.json"
        cal = json.loads(cal_path.read_text())
        cal.setdefault("thresholds_generated_data", cal["thresholds"])
        cal["thresholds"] = {"sms": full}
        cal["thresholds_source"] = ("5% / 1% / 0.1% points of the genuine Siddiq 2026 Pakistani SMS routed to this model "
                                    "(AIML/eval/calibrate_ru_threshold.py; measured with category-disjoint cross-fitting)")
        cal_path.write_text(json.dumps(cal, indent=2))
        print("wrote", cal_path)


if __name__ == "__main__":
    main()
