"""
Behavioural anomaly detection (api/services/behavior_anomaly.py) - simulated validation.

There are no labelled "compromised days" from real customers yet, so the detector is checked on a simulated organisation
whose normal behaviour is varied and noisy (every person has their own Poisson rates for every feature, weekly rhythm,
occasional busy days), with injected attack days of four kinds:

  account_takeover   browsing at night + many never-seen sites + more pages than usual
  phishing_campaign  a burst of warnings and blocks in one day (the person is being targeted)
  credential_entry   a password typed on a page AegisOne had flagged (one event is enough)
  email_wave         several suspicious e-mails in one day

Reported: detection rate per attack kind (level medium or high) and the false-alert rate on ordinary person-days
(how many normal people an admin would see flagged per day). Run:  python -m AIML.eval.eval_behavior_anomaly
"""
import json
from pathlib import Path

import numpy as np

from api.services.behavior_anomaly import FEATURES, score_users

OUT = Path(__file__).resolve().parent / "results"


def simulate(n_people=200, n_days=45, seed=0):
    rng = np.random.default_rng(seed)
    base = {
        "scans": rng.gamma(4, 15, n_people), "warned": rng.gamma(1.2, 0.35, n_people), "blocked": rng.gamma(1.0, 0.12, n_people),
        "new_domains": rng.gamma(2, 2.5, n_people), "cred_on_flagged": np.zeros(n_people), "cred_total": rng.gamma(1.5, 1.2, n_people),
        "off_hours": rng.gamma(1.0, 1.5, n_people), "email_flagged": rng.gamma(1.0, 0.3, n_people),
    }
    days = {u: {} for u in range(n_people)}
    for d in range(n_days):
        weekend = d % 7 in (5, 6)
        busy = rng.random(n_people) < 0.05            # some ordinary days are simply busier
        for u in range(n_people):
            mult = (0.35 if weekend else 1.0) * (1.8 if busy[u] else 1.0)
            days[u][f"d{d:03d}"] = {k: float(rng.poisson(base[k][u] * mult)) for k in FEATURES}
    return days, base, rng


ATTACKS = {
    "account_takeover": lambda f, b, r: f.update(off_hours=f["off_hours"] + r.integers(25, 60), new_domains=f["new_domains"] + r.integers(20, 45),
                                                 scans=f["scans"] + r.integers(60, 150)),
    "phishing_campaign": lambda f, b, r: f.update(warned=f["warned"] + r.integers(4, 10), blocked=f["blocked"] + r.integers(2, 6)),
    "credential_entry": lambda f, b, r: f.update(cred_on_flagged=1.0, cred_total=f["cred_total"] + 1),
    "email_wave": lambda f, b, r: f.update(email_flagged=f["email_flagged"] + r.integers(4, 9)),
}


def main():
    days, base, rng = simulate()
    today = "today"
    n = len(days)
    victims = rng.permutation(n)
    plan = {}
    k = 0
    for kind in ATTACKS:
        for u in victims[k:k + 15]:
            plan[int(u)] = kind
        k += 15
    for u in range(n):
        f = {kk: float(rng.poisson(base[kk][u])) for kk in FEATURES}
        if u in plan:
            ATTACKS[plan[u]](f, base, rng)
        days[u][today] = f
    rows = score_users(days, today=today)
    by = {r["user_id"]: r for r in rows}
    flagged = lambda r: r["level"] in ("medium", "high")
    res = {"people": n, "history_days": 45, "attack_days": len(plan), "by_attack": {}}
    for kind in ATTACKS:
        us = [u for u, kd in plan.items() if kd == kind]
        res["by_attack"][kind] = {"n": len(us), "detected": float(np.mean([flagged(by[u]) for u in us])),
                                  "high": float(np.mean([by[u]["level"] == "high" for u in us]))}
    normal = [u for u in range(n) if u not in plan]
    res["false_alerts_per_normal_person_day"] = float(np.mean([flagged(by[u]) for u in normal]))
    res["false_alerts_per_day_for_200_people"] = round(res["false_alerts_per_normal_person_day"] * 200, 2)
    res["top_reasons_example"] = [by[u]["reasons"] for u in list(plan)[:4]]
    OUT.mkdir(exist_ok=True)
    (OUT / "behavior_anomaly_sim.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
