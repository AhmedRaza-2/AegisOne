"""
PhreshPhish official benchmark, scored the way the paper scores it (Dalton et al., arXiv 2507.10854 v2, Table 4).

  * Every benchmark at every base rate: 586 x 0.05%, 296 x 0.1%, 59 x 0.5%, 29 x 1%, 5 x 5%, plus the full benchmark (24%).
    A benchmark = benchmark/benign.txt + one file of phishing sha256s (dataset card, v1.0.1).
  * Metrics per benchmark: average precision (sklearn) and precision at recall = 0.90 (the highest precision among
    operating points with recall >= 0.90). Reported as the mean over the benchmarks of a base rate +- the maximum
    absolute deviation of the 95% bootstrap CI of that mean (2,000 resamples of the benchmarks) - the paper's convention.
  * Only the url / sha256 / label columns are read (column projection over HTTP), so the 9 GB of HTML is never downloaded.

The paper's baselines all see URL + HTML; AegisOne v10 sees the URL only. Nothing here was used for training, calibration
or thresholds (v10 trained on the v1.0.1 train split + c4; the benchmarks are subsets of the later test split).

Usage:  python -I AIML/eval/phreshphish_benchmark.py [--model AIML/url/v10] [--limit-sets N]
Output: AIML/eval/results/phreshphish_benchmark_<tag>.json / .md
"""
import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
REPO = "phreshphish/phreshphish"
CACHE = os.path.join(ROOT, "AIML", "eval", "data", "phreshphish")
OUT = os.path.join(ROOT, "AIML", "eval", "results")
RATES = [("005", "0.05%"), ("010", "0.1%"), ("050", "0.5%"), ("100", "1%"), ("500", "5%")]

# Table 4 of the paper (v2, 11 Feb 2026): mean AP and mean precision at recall 0.90; URL + HTML for every model.
PAPER = {
    "GTE (fine-tuned gte-large, URL+HTML)": {
        "ap": [0.6050, 0.6879, 0.8354, 0.8762, 0.9382, 0.9779],
        "p_at_r90": [0.0891, 0.1563, 0.3736, 0.5426, 0.8576, 0.9746]},
    "LLM (Gemini-2.5-Pro zero-shot, URL+HTML)": {
        "ap": [0.1003, 0.1780, 0.4839, 0.6252, 0.8383, 0.9216],
        "p_at_r90": [0.0390, 0.0722, 0.2606, 0.4147, 0.7861, 0.9352]},
    "FFN (char n-grams + features, URL+HTML)": {
        "ap": [0.2511, 0.3368, 0.5798, 0.6813, 0.8640, 0.9607],
        "p_at_r90": [0.0163, 0.0316, 0.1319, 0.2339, 0.6137, 0.9045]},
    "Linear (char n-grams + features, URL+HTML)": {
        "ap": [0.2230, 0.3191, 0.5825, 0.6841, 0.8610, 0.9551],
        "p_at_r90": [0.0149, 0.0298, 0.1223, 0.2191, 0.5950, 0.8957]},
}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def fetch_lists():
    """benign.txt, phish.txt and every benchmark-<rate>/<i>.txt (small text files)."""
    from huggingface_hub import snapshot_download
    path = snapshot_download(REPO, repo_type="dataset", allow_patterns=["benchmark/*", "benchmark/**/*"],
                             local_dir=CACHE, token=False)
    bdir = os.path.join(path, "benchmark")
    read = lambda p: open(p, encoding="utf-8").read().split()
    benign = read(os.path.join(bdir, "benign.txt"))
    full_phish = read(os.path.join(bdir, "phish.txt"))
    sets = {}
    for rate, _ in RATES:
        d = os.path.join(bdir, f"benchmark-{rate}")
        files = sorted((f for f in os.listdir(d) if f.endswith(".txt")), key=lambda f: int(f.split(".")[0]))
        sets[rate] = [read(os.path.join(d, f)) for f in files]
    return benign, full_phish, sets


def fetch_urls():
    """sha256 -> (url, label) for the whole test split, reading three columns only."""
    cache = os.path.join(CACHE, "test_urls.parquet")
    import pyarrow as pa
    import pyarrow.parquet as pq
    if os.path.exists(cache):
        t = pq.read_table(cache)
    else:
        from huggingface_hub import HfFileSystem
        fs = HfFileSystem(token=False)
        files = sorted(f for f in fs.ls(f"datasets/{REPO}/data", detail=False) if "/test-" in f)
        parts = []
        for i, f in enumerate(files):
            with fs.open(f, "rb", block_size=1 << 20) as h:
                parts.append(pq.ParquetFile(h).read(columns=["sha256", "url", "label"]))
            log(f"test file {i + 1}/{len(files)}: {parts[-1].num_rows} rows")
        t = pa.concat_tables(parts)
        os.makedirs(CACHE, exist_ok=True)
        pq.write_table(t, cache)
    d = t.to_pydict()
    return {s: (u, l) for s, u, l in zip(d["sha256"], d["url"], d["label"])}


def score_v10(urls, model_dir, batch=96, threads=8):
    import torch
    from AIML.url import urlnet_v10 as un
    torch.set_num_threads(threads)
    net, tok, cal = un.load(model_dir)
    T = float(cal.get("temperature", 1.0))
    order = np.argsort([len(u) for u in urls])          # similar lengths together: less padding, faster on CPU
    out = np.zeros(len(urls), dtype=np.float64)
    t0 = time.time()
    with torch.inference_mode():
        for k in range(0, len(urls), batch):
            idx = order[k:k + batch]
            enc = un.encode(tok, [urls[i] for i in idx])
            z = net(**enc).float()
            logit = (z[:, 1] - z[:, 0]) / T
            out[idx] = torch.sigmoid(logit).numpy()
            if (k // batch) % 100 == 0:
                done = k + len(idx)
                log(f"scored {done}/{len(urls)} ({done / max(1e-6, time.time() - t0):.0f} URLs/s)")
    return out


def p_at_recall(y, s, r=0.90):
    from sklearn.metrics import precision_recall_curve
    p, rec, _ = precision_recall_curve(y, s)
    ok = rec >= r
    return float(p[ok].max()) if ok.any() else 0.0


def evaluate(scores_benign, phish_lists, score_of):
    from sklearn.metrics import average_precision_score
    aps, prs = [], []
    nb = len(scores_benign)
    for ph in phish_lists:
        sp = np.array([score_of[s] for s in ph if s in score_of])
        y = np.concatenate([np.zeros(nb), np.ones(len(sp))])
        s = np.concatenate([scores_benign, sp])
        aps.append(average_precision_score(y, s))
        prs.append(p_at_recall(y, s))
    return np.array(aps), np.array(prs)


def mean_pm(x, n_boot=2000, seed=0):
    """Mean +- max absolute deviation of the 95% bootstrap CI of the mean (the paper's error convention)."""
    m = float(np.mean(x))
    if len(x) < 2:
        return m, 0.0
    rng = np.random.default_rng(seed)
    bs = np.array([np.mean(rng.choice(x, size=len(x), replace=True)) for _ in range(n_boot)])
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return m, float(max(abs(m - lo), abs(hi - m)))


def bootstrap_full(y, s, n_boot=500, seed=0):
    """For the single full benchmark: resample samples, not benchmarks."""
    from sklearn.metrics import average_precision_score
    rng = np.random.default_rng(seed)
    m_ap, m_pr = average_precision_score(y, s), p_at_recall(y, s)
    aps, prs = [], []
    for _ in range(n_boot):
        i = rng.integers(0, len(y), len(y))
        aps.append(average_precision_score(y[i], s[i]))
        prs.append(p_at_recall(y[i], s[i]))
    dev = lambda m, b: float(max(abs(m - np.percentile(b, 2.5)), abs(np.percentile(b, 97.5) - m)))
    return (float(m_ap), dev(m_ap, aps)), (float(m_pr), dev(m_pr, prs))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.path.join(ROOT, "AIML", "url", "v10"))
    ap.add_argument("--tag", default="v10")
    ap.add_argument("--limit-sets", type=int, default=0, help="smoke test: only the first N benchmarks per rate")
    ap.add_argument("--threads", type=int, default=8)
    a = ap.parse_args()

    log("fetching benchmark lists")
    benign, full_phish, sets = fetch_lists()
    if a.limit_sets:
        sets = {k: v[:a.limit_sets] for k, v in sets.items()}
    log(f"benign {len(benign)}, full phish {len(full_phish)}, sets " + ", ".join(f"{k}:{len(v)}" for k, v in sets.items()))

    log("fetching test-split URLs (3 columns only)")
    test = fetch_urls()
    need = set(benign) | set(full_phish)
    for v in sets.values():
        for ph in v:
            need.update(ph)
    missing = [s for s in need if s not in test]
    log(f"test rows {len(test)}; benchmark rows needed {len(need)}; missing {len(missing)}")
    shas = [s for s in need if s in test]
    labels_ok = sum(1 for s in benign if s in test and test[s][1] == "benign") + \
        sum(1 for s in full_phish if s in test and test[s][1] == "phish")
    log(f"label check: {labels_ok}/{len(benign) + len(full_phish)} benchmark rows carry the expected label")

    cache_scores = os.path.join(CACHE, f"scores_{a.tag}.npz")
    if os.path.exists(cache_scores):
        z = np.load(cache_scores, allow_pickle=True)
        score_of = dict(zip(z["sha"].tolist(), z["score"].tolist()))
        log(f"loaded cached scores ({len(score_of)})")
    else:
        sc = score_v10([test[s][0] for s in shas], a.model, threads=a.threads)
        score_of = dict(zip(shas, sc.tolist()))
        np.savez(cache_scores, sha=np.array(shas, dtype=object), score=sc)

    sb = np.array([score_of[s] for s in benign if s in score_of])
    res = {"model": a.tag, "model_dir": os.path.relpath(a.model, ROOT), "n_benign": int(len(sb)),
           "n_missing": len(missing), "rates": {}}
    for rate, label in RATES:
        aps, prs = evaluate(sb, sets[rate], score_of)
        res["rates"][label] = {"n_benchmarks": len(aps), "ap": mean_pm(aps), "p_at_r90": mean_pm(prs)}
        log(f"base rate {label}: {len(aps)} benchmarks, AP {res['rates'][label]['ap'][0]:.4f} +- {res['rates'][label]['ap'][1]:.4f}, "
            f"P@R0.90 {res['rates'][label]['p_at_r90'][0]:.4f}")
    sp = np.array([score_of[s] for s in full_phish if s in score_of])
    y = np.concatenate([np.zeros(len(sb)), np.ones(len(sp))])
    s = np.concatenate([sb, sp])
    fa, fp = bootstrap_full(y, s)
    res["rates"]["24% (full)"] = {"n_benchmarks": 1, "ap": fa, "p_at_r90": fp}
    log(f"full benchmark: AP {fa[0]:.4f} +- {fa[1]:.4f}, P@R0.90 {fp[0]:.4f}")

    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, f"phreshphish_benchmark_{a.tag}.json"), "w"), indent=2)
    cols = [l for _, l in RATES] + ["24% (full)"]
    md = [f"# PhreshPhish benchmark: AegisOne {a.tag} vs the paper (arXiv 2507.10854 v2, Table 4)", "",
          f"{len(sb):,} benign + every benchmark's phishing set; AegisOne sees the URL only, every paper model sees URL + HTML.", "",
          "## Mean average precision", "", "| Model | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    ours = lambda key: " | ".join(f"**{res['rates'][c][key][0]:.4f}** ± {res['rates'][c][key][1]:.4f}" for c in cols)
    md.append(f"| **AegisOne {a.tag} (URL only)** | {ours('ap')} |")
    for name, p in PAPER.items():
        md.append(f"| {name} | " + " | ".join(f"{v:.4f}" for v in p["ap"]) + " |")
    md += ["", "## Mean precision at recall 0.90", "", "| Model | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    md.append(f"| **AegisOne {a.tag} (URL only)** | {ours('p_at_r90')} |")
    for name, p in PAPER.items():
        md.append(f"| {name} | " + " | ".join(f"{v:.4f}" for v in p["p_at_r90"]) + " |")
    md += ["", "Benchmarks per base rate: " + ", ".join(f"{c} {res['rates'][c]['n_benchmarks']}" for c in cols) + "."]
    open(os.path.join(OUT, f"phreshphish_benchmark_{a.tag}.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    log("written", os.path.join(OUT, f"phreshphish_benchmark_{a.tag}.md"))


if __name__ == "__main__":
    main()
