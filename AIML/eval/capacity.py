"""
Capacity of ONE AegisOne server (scope 8.8, SME deployment on a single machine - no Kubernetes needed).

Measures the scoring path itself (models + rules, no network, no database) on this machine:
  1. latency per request, one at a time (p50 / p95) for links, messages and e-mails
  2. throughput with several requests in parallel (the API serves requests concurrently; PyTorch releases the GIL)
and turns it into "employees per server" with a stated, conservative usage model:
  per employee per working day: 400 link/page checks before the extension's cache, 60 messages/e-mails;
  all of it inside 8 hours, with a peak hour at 3x the average.
Run:  HF_HUB_OFFLINE=1 python -m AIML.eval.capacity
"""
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

URLS = ["https://mail.google.com/mail/u/0/#inbox", "http://secure-update-billing.xyz/wp/includes/auth.php",
        "https://docs.google.com/spreadsheets/d/1AbC/edit", "https://paypal.com.account-verify.top/signin?session=1",
        "https://www.dawn.com/news/business", "https://github.com/pulls", "https://hbl-account-unlock.online/verify.php",
        "https://www.linkedin.com/feed/", "https://en.wikipedia.org/wiki/Phishing", "https://jazzcash-reward.site/claim?ref=88231"]
TEXTS = ["URGENT: Your HBL account is blocked. Verify your PIN at http://hbl-verify.top or it will be closed today.",
         "Team lunch moved to 1:30pm in the 3rd floor meeting room.",
         "Alert: Transaction of 245.67 GBP was debited from your account ending in 3847. If this wasn't you, call the number on the back of your card.",
         "Mubarak ho! Jeeto Pakistan mein aap ka inam nikla hai. PIN is number par bhejein: 03001234567"]
USAGE = {"link_checks_per_day": 400, "messages_per_day": 60, "hours": 8, "peak_factor": 3}


def _lat(fn, items, n):
    out = []
    for i in range(n):
        t0 = time.perf_counter()
        fn(items[i % len(items)])
        out.append((time.perf_counter() - t0) * 1000)
    return out


def _throughput(fn, items, n, workers):
    t0 = time.perf_counter()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(fn, [items[i % len(items)] for i in range(n)]))
    return n / (time.perf_counter() - t0)


def main():
    from api.services import model_orchestrator as mo
    mo.load_all_models()
    url = lambda u: mo._predict_url_sync(u)
    text = lambda t: mo._predict_text_sync(t)
    for f, items in ((url, URLS), (text, TEXTS)):            # warm-up
        _lat(f, items, 6)
    res = {"cpu_count": os.cpu_count(), "torch_threads": __import__("torch").get_num_threads(), "usage_model": USAGE}
    for name, f, items in (("link", url, URLS), ("message", text, TEXTS)):
        lat = sorted(_lat(f, items, 60))
        res[name] = {"p50_ms": round(statistics.median(lat), 1), "p95_ms": round(lat[int(0.95 * len(lat)) - 1], 1),
                     "per_sec_1_worker": round(1000 / statistics.mean(lat), 1),
                     "per_sec_4_workers": round(_throughput(f, items, 120, 4), 1)}
    # one request mix per employee-day; capacity in employees at the peak hour
    link_s, msg_s = 1 / res["link"]["per_sec_4_workers"], 1 / res["message"]["per_sec_4_workers"]
    busy_s_per_employee_day = USAGE["link_checks_per_day"] * link_s + USAGE["messages_per_day"] * msg_s
    peak_busy_per_hour = busy_s_per_employee_day / USAGE["hours"] * USAGE["peak_factor"]
    res["employees_per_server_at_peak"] = int(3600 * 0.7 / peak_busy_per_hour)      # keep 30% headroom
    out = Path(__file__).resolve().parent / "results" / "capacity.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
