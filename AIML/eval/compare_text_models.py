"""
Side-by-side comparison of two text-model evaluation runs (same code, different AEGIS_MESSAGE_MODEL_DIR), and the release
decision for a retrained M1. Reads the result files the evaluation scripts write in AIML/eval/results:
  text_<tag>.json, email_<tag>.json (regression sets), scamguard_<tag>.json, llm_rewrite_text_<tag>.json

Gate (fixed before the candidate was trained):
  * AI-rewritten scams caught by the text model: at least 90%
  * ScamGuardBench, English: scams caught drop at most 1 point; genuine look-alikes flagged do not rise
  * every regression set: recall drops at most 2 points; false alarms rise at most 1 point

Run:  python -m AIML.eval.compare_text_models --old m1_r3_fix --new m1_r4
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "AIML/eval/results"


def load(name):
    p = RES / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    a = ap.parse_args()
    ok, rows = True, []

    def row(name, o, n, fmt="{:.1%}", worse=None):
        rows.append((name, fmt.format(o) if o is not None else "-", fmt.format(n) if n is not None else "-"))
        if worse is not None and o is not None and n is not None and worse(o, n):
            rows[-1] = rows[-1] + ("FAIL",)
            return False
        return True

    ro, rn = load(f"llm_rewrite_text_{a.old}.json"), load(f"llm_rewrite_text_{a.new}.json")
    if rn:
        ok &= row("AI-rewritten scams caught (text model)", ro and ro["rewrites_caught_text"], rn["rewrites_caught_text"],
                  worse=lambda o, n: n < 0.90)
        for fam in sorted(rn["by_family"]):
            row(f"   {fam}", ro and ro["by_family"].get(fam, {}).get("text"), rn["by_family"][fam]["text"])
    so, sn = load(f"scamguard_{a.old}.json"), load(f"scamguard_{a.new}.json")
    if so and sn:
        eo, en = so["by_language"]["en"], sn["by_language"]["en"]
        ok &= row("ScamGuardBench EN: scams caught", eo["scam_recall"], en["scam_recall"], worse=lambda o, n: n < o - 0.01)
        ok &= row("ScamGuardBench EN: genuine flagged", eo["false_alarm"], en["false_alarm"], worse=lambda o, n: n > o + 1e-9)
        row("ScamGuardBench EN+RO: AUC", so["auc"], sn["auc"], fmt="{:.4f}")
        for c in sorted(sn["legit_by_class"]):
            row(f"   genuine {c} flagged", so["legit_by_class"].get(c, {}).get("false_alarm"), sn["legit_by_class"][c]["false_alarm"])
    for kind in ("text", "email"):
        o, n = load(f"{kind}_{a.old}.json"), load(f"{kind}_{a.new}.json")
        if not (o and n):
            continue
        for s, m in n["sets"].items():
            mo = o["sets"].get(s, {})
            if "recall_at_0.5" in m:
                ok &= row(f"{kind}/{s}: scams caught", mo.get("recall_at_0.5"), m["recall_at_0.5"], worse=lambda x, y: y < x - 0.02)
            if "false_alarm_at_0.5" in m:
                ok &= row(f"{kind}/{s}: genuine flagged", mo.get("false_alarm_at_0.5"), m["false_alarm_at_0.5"], worse=lambda x, y: y > x + 0.01)
    w = max(len(r[0]) for r in rows)
    print(f"{'':{w}}  {a.old:>10}  {a.new:>10}")
    for r in rows:
        print(f"{r[0]:{w}}  {r[1]:>10}  {r[2]:>10}  {r[3] if len(r) > 3 else ''}")
    print("\nGATE:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
