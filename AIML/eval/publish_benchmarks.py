"""
Collect AegisOne's results on public benchmarks, next to the numbers the papers publish, into
`AIML/published_benchmarks.json` (shipped in the backend image, shown on the admin AI Models page).

Inputs (AIML/eval/results):
  phreshphish_benchmark_v10.json   AIML/eval/phreshphish_benchmark.py   URL model on the PhreshPhish benchmark (paper Table 4)
  llm_rewrite_text*.json           AIML/eval/llm_rewrite_text.py        text model on LLM-rewritten scams (Ahmed & Pourmoafi)
  romanurdu_*.json                 AIML/eval/eval_roman_urdu.py         real Pakistani SMS (Siddiq 2026), held out of training

Run:  python -m AIML.eval.publish_benchmarks [--rewrite-before TAG --rewrite-after TAG --ru-before TAG --ru-after TAG]
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
RES = ROOT / "AIML/eval/results"
OUT = ROOT / "AIML/published_benchmarks.json"


def _load(name):
    p = RES / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rewrite-before", default="")
    ap.add_argument("--rewrite-after", default="")
    ap.add_argument("--ru-before", default="")
    ap.add_argument("--ru-after", default="")
    a = ap.parse_args()
    out = {"available": True, "updated": time.strftime("%Y-%m-%d")}

    pp = _load("phreshphish_benchmark_v10.json")
    if pp:
        from AIML.eval.phreshphish_benchmark import PAPER
        cols = list(pp["rates"].keys())
        models = [{"name": "AegisOne URL model (URL only)", "ours": True,
                   "ap": [pp["rates"][c]["ap"][0] for c in cols], "ap_err": [pp["rates"][c]["ap"][1] for c in cols],
                   "p_at_r90": [pp["rates"][c]["p_at_r90"][0] for c in cols]}]
        for name, v in PAPER.items():
            models.append({"name": name, "ours": False, "ap": v["ap"], "p_at_r90": v["p_at_r90"]})
        out["phreshphish"] = {
            "title": "Phishing websites: the PhreshPhish benchmark",
            "source": "Dalton et al., PhreshPhish, arXiv 2507.10854 v2 (Feb 2026), Table 4",
            "note": ("Mean average precision over every benchmark set at each phishing base rate (586 / 296 / 59 / 29 / 5 sets and the "
                     "full set). AegisOne reads the link only; every model in the paper also reads the page HTML. Nothing in these "
                     "sets was used for training or thresholds."),
            "base_rates": cols, "n_benchmarks": [pp["rates"][c]["n_benchmarks"] for c in cols], "models": models}

    if a.rewrite_before or a.rewrite_after:
        rb = _load(f"llm_rewrite_text_{a.rewrite_before}.json") if a.rewrite_before else None
        ra = _load(f"llm_rewrite_text_{a.rewrite_after}.json") if a.rewrite_after else None
        rows = []
        if rb:
            rows.append({"name": "AegisOne text model, before adversarial training", "clean": rb["originals_caught"],
                         "rewritten": rb["rewrites_caught_text"]})
        if ra:
            rows.append({"name": "AegisOne text model, after adversarial training", "ours": True, "clean": ra["originals_caught"],
                         "rewritten": ra["rewrites_caught_text"]})
        rows.append({"name": "Fine-tuned DistilBERT / TF-IDF + LR (paper, its own data)", "clean": 0.98, "rewritten": 0.64,
                     "approximate": True})
        out["rewrite"] = {
            "title": "Scams rewritten by an AI to sound calm and official",
            "source": "Ahmed & Pourmoafi 2026, arXiv 2607.18429 (adversarial rewriting of phishing)",
            "note": ("100 scams rewritten without urgency or alarm words, keeping the malicious request; written by a different AI "
                     "than the one that made the training data. The paper's figures are on its own e-mail data, so compare the size "
                     "of the drop, not the exact numbers."),
            "rows": rows}

    if a.ru_before or a.ru_after:
        rows = []
        for tag, label, ours in ((a.ru_before, "Roman Urdu model, round 1", False), (a.ru_after, "Roman Urdu model, round 2", True)):
            r = _load(f"romanurdu_threshold_crossfit_{tag}.json") if tag else None
            if r:
                c = r["cross_fitted_by_category"]
                rows.append({"name": label, "ours": ours, "auc": c["auc"], "caught": c["caught"], "flagged": c["flagged"]})
        out["roman_urdu"] = {
            "title": "Pakistani SMS in Roman Urdu",
            "source": "Siddiq 2026, Zenodo 10.5281/zenodo.21810885 (1,000 Pakistani SMS, CC BY 4.0); no published model results",
            "note": ("Never used to train either model. WARN sits at 1% false alarms on genuine Pakistani SMS, measured with "
                     "category-disjoint cross-fitting: the threshold is fitted on other kinds of message than the ones scored. "
                     "Caught = scams flagged; flagged = genuine messages wrongly flagged."),
            "rows": rows}

    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("wrote", OUT)
    print(json.dumps(out, indent=1)[:3000])


if __name__ == "__main__":
    main()
