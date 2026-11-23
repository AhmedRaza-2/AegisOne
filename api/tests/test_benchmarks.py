"""Published benchmarks: the admin endpoint serves the shipped summary, and the summary matches the paper it cites."""
import asyncio
import json

from api.routers import benchmarks as bm


def test_missing_file_reports_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(bm, "PATH", tmp_path / "absent.json")
    assert asyncio.run(bm.get_benchmarks(user=None)) == {"available": False}


def test_serves_the_shipped_summary(tmp_path, monkeypatch):
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"available": True, "phreshphish": {"base_rates": ["0.05%"]}}), encoding="utf-8")
    monkeypatch.setattr(bm, "PATH", p)
    assert asyncio.run(bm.get_benchmarks(user=None))["phreshphish"]["base_rates"] == ["0.05%"]


def test_shipped_summary_is_consistent():
    """If the shipped file exists, every PhreshPhish row has one value per base rate and the paper rows are Table 4's."""
    if not bm.PATH.exists():
        return
    b = json.loads(bm.PATH.read_text(encoding="utf-8"))
    pp = b.get("phreshphish")
    if not pp:
        return
    n = len(pp["base_rates"])
    assert n == len(pp["n_benchmarks"]) == 6
    for m in pp["models"]:
        assert len(m["ap"]) == n and len(m["p_at_r90"]) == n
        assert all(0.0 <= v <= 1.0 for v in m["ap"] + m["p_at_r90"])
    gte = next(m for m in pp["models"] if m["name"].startswith("GTE"))
    assert gte["ap"][0] == 0.6050 and gte["ap"][-1] == 0.9779           # arXiv 2507.10854 v2, Table 4
