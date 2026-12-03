"""H8 · the full report: 11 sections, charts G1 to G7 drawn from the report's own data, exports."""
import csv
import io
import json

import pytest

from engine import charts, costs_validation
from engine import report as full
from engine.config import FIXTURES_DIR

pytestmark = pytest.mark.h8


@pytest.fixture
def report(client, study):
    client.post("/api/rules/freeze", json={"study_id": study})
    r = client.post("/api/rules/verdict", json={"study_id": study})
    assert r.status_code == 200, r.text
    return r.json()


def spec(client, study, chart_id, **params):
    r = client.get(f"/api/reports/{study}/charts/{chart_id}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_h8_1_error_in_report_is_the_validators(report):
    saved = costs_validation.load(FIXTURES_DIR)
    assert report["cost_quality"] == saved and saved["status"] == "validated"
    assert f"{abs(saved['error']) * 100:.0f}%" in report["cost_quality"]["summary"]
    assert report["costs"]["impact_y"] == saved["y_used"] and report["engine"].endswith(f"/y={saved['y_used']:g}")


def test_h8_1_without_validation_the_report_says_so(tmp_path):
    assert "not validated" in costs_validation.load(tmp_path)["summary"]


def test_h8_2_eleven_sections_none_empty(report):
    assert len(full.SECTIONS) == 11 and full.missing_sections(report) == []
    assert full.missing_sections({**report, "worst": {}}) == ["worst_cases"]
    assert set(report["tabs"]) == {"pools", "trades", "costs_and_survivorship", "verification"}
    m = report["metrics"]
    for k in ("period_return", "annual_return", "sharpe", "max_drawdown", "volatility", "beta_sol", "trades", "win_rate", "average_exposure"):
        assert m[k] is not None, k
    assert len(report["worst"]["largest_losses"]) == 5 and report["data_attribution"]["text"] == "Data provided by CoinGecko"


def test_h8_3_charts_match_the_report(client, study, report):
    m, tests = report["metrics"], {t["id"]: t for t in report["tests"]}
    g1 = spec(client, study, "G1")
    assert g1["series"][0]["values"][-1] == pytest.approx(m["period_return"]) and len(g1["x"]) == m["days"]
    assert g1["series"][1]["values"][-1] == pytest.approx(tests["T6"]["buy_and_hold_return"])
    assert g1["series"][2]["values"][-1] == pytest.approx(tests["T6"]["usd_return"])
    assert all(lo <= hi for lo, hi in zip(g1["band"]["low"], g1["band"]["high"]))

    g2 = spec(client, study, "G2")
    scope = client.post("/api/rules/validate", json={"rule": report["rule"]}).json()["scope"]
    assert len(g2["items"]) == m["pools_in_scope"] and m["pools_in_scope"] <= scope["pools"]
    assert sum(i["value"] for i in g2["items"]) == pytest.approx(m["net_pnl_usd"])
    assert sum(i["dashed"] for i in g2["items"]) == m["dead_pools_in_scope"] > 0
    assert sum(i["rect"][2] * i["rect"][3] for i in g2["items"]) == pytest.approx(1.0)

    g3 = spec(client, study, "G3")
    assert len(g3["values"]) == tests["T4"]["placebos"] == sum(g3["counts"])
    assert g3["lines"][0]["value"] == tests["T4"]["sharpe"] and g3["lines"][1]["value"] == tests["T4"]["placebo_threshold"]

    g4 = spec(client, study, "G4")
    assert sum(g4["series"][1]["values"]) == pytest.approx(m["net_pnl_usd"])
    assert sum(g4["series"][0]["values"]) == pytest.approx(m["net_pnl_usd"] / m["capital_usd"] * 365 / m["days"] * 100)

    g5 = spec(client, study, "G5")
    assert g5["series"][0]["values"] == [tests["T5"]["period_return"], tests["T5"]["period_return_without_dead_pools"]]

    g6 = spec(client, study, "G6")
    assert min(g6["series"][0]["values"]) == pytest.approx(m["max_drawdown"]) == report["worst"]["max_drawdown"]["value"]

    pool = report["worst"]["worst_trade"]["pool"]
    g7 = spec(client, study, "G7", pool=pool)
    mine = [t for t in report["trades"] if t["pool"] == pool]
    assert len(g7["marks"]) == 2 * len(mine) and g7["net_pnl_usd"] == pytest.approx(sum(t["net_pnl"] for t in mine))
    assert len(g7["x"]) == len(g7["series"][0]["values"]) > 0
    for mark in g7["marks"]:
        assert g7["x"][0] <= mark["ts"] <= g7["x"][-1] + 3600


def test_h8_3_every_chart_says_what_to_look_at():
    for cid in charts.REPORT_CHARTS:
        meta = charts.CATALOG[cid]
        assert meta["title"] and meta["unit"] and len(meta["look_for"]) > 30


def test_h8_3_charts_do_not_rerun_the_simulation(client, study, report):
    from engine import verdict
    before = verdict.RUNS["final"]
    for cid in ("G1", "G2", "G3", "G4", "G5", "G6"):
        spec(client, study, cid)
    assert verdict.RUNS["final"] == before


def test_h8_4_exports(client, study, report):
    import matplotlib.image as mpimg

    for cid in ("G1", "G2", "G3", "G4", "G5", "G6"):
        png = client.get(f"/api/reports/{study}/charts/{cid}", params={"format": "png"})
        assert png.headers["content-type"] == "image/png" and png.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert mpimg.imread(io.BytesIO(png.content)).shape[0] > 100
        rows = list(csv.reader(io.StringIO(client.get(f"/api/reports/{study}/charts/{cid}", params={"format": "csv"}).text)))
        assert len(rows) > 1 and len(rows[0]) >= 1
    trades = list(csv.reader(io.StringIO(client.get(f"/api/reports/{study}/export", params={"what": "trades"}).text)))
    assert len(trades) - 1 == len(report["trades"]) == report["metrics"]["trades"]
    exported = client.get(f"/api/reports/{study}/export")
    assert "attachment" in exported.headers["content-disposition"] and json.loads(exported.text) == report


def test_h8_4_unknown_chart_lists_the_catalog(client, study, report):
    r = client.get(f"/api/reports/{study}/charts/Z9")
    assert r.status_code == 404 and "G1" in r.json()["detail"]["catalog"]
