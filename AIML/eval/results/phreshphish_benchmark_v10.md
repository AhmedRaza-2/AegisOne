# PhreshPhish benchmark: AegisOne v10 vs the paper (arXiv 2507.10854 v2, Table 4)

90,262 benign + every benchmark's phishing set; AegisOne sees the URL only, every paper model sees URL + HTML.

## Mean average precision

| Model | 0.05% | 0.1% | 0.5% | 1% | 5% | 24% (full) |
|---|---|---|---|---|---|---|
| **AegisOne v10 (URL only)** | **0.6036** ± 0.0047 | **0.6998** ± 0.0046 | **0.8486** ± 0.0034 | **0.8875** ± 0.0024 | **0.9466** ± 0.0010 | **0.9820** ± 0.0009 |
| GTE (fine-tuned gte-large, URL+HTML) | 0.6050 | 0.6879 | 0.8354 | 0.8762 | 0.9382 | 0.9779 |
| LLM (Gemini-2.5-Pro zero-shot, URL+HTML) | 0.1003 | 0.1780 | 0.4839 | 0.6252 | 0.8383 | 0.9216 |
| FFN (char n-grams + features, URL+HTML) | 0.2511 | 0.3368 | 0.5798 | 0.6813 | 0.8640 | 0.9607 |
| Linear (char n-grams + features, URL+HTML) | 0.2230 | 0.3191 | 0.5825 | 0.6841 | 0.8610 | 0.9551 |

## Mean precision at recall 0.90

| Model | 0.05% | 0.1% | 0.5% | 1% | 5% | 24% (full) |
|---|---|---|---|---|---|---|
| **AegisOne v10 (URL only)** | **0.1009** ± 0.0079 | **0.1768** ± 0.0121 | **0.4394** ± 0.0257 | **0.6055** ± 0.0197 | **0.8851** ± 0.0092 | **0.9794** ± 0.0029 |
| GTE (fine-tuned gte-large, URL+HTML) | 0.0891 | 0.1563 | 0.3736 | 0.5426 | 0.8576 | 0.9746 |
| LLM (Gemini-2.5-Pro zero-shot, URL+HTML) | 0.0390 | 0.0722 | 0.2606 | 0.4147 | 0.7861 | 0.9352 |
| FFN (char n-grams + features, URL+HTML) | 0.0163 | 0.0316 | 0.1319 | 0.2339 | 0.6137 | 0.9045 |
| Linear (char n-grams + features, URL+HTML) | 0.0149 | 0.0298 | 0.1223 | 0.2191 | 0.5950 | 0.8957 |

Benchmarks per base rate: 0.05% 586, 0.1% 296, 0.5% 59, 1% 29, 5% 5, 24% (full) 1.
