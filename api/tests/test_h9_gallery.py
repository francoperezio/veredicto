"""H9 · gallery A1 to A11 from the stored report, chart requests in words."""
import time

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from engine import charts, translator, verdict
from engine.config import FIXTURES_DIR
from engine.translator import Pick

pytestmark = pytest.mark.h9


def judged(client, example):
    sid = client.post("/api/studies", json={}).json()["id"]
    client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example})
    client.post("/api/rules/freeze", json={"study_id": sid})
    r = client.post("/api/rules/verdict", json={"study_id": sid})
    assert r.status_code == 200, r.text
    return sid, r.json()


@pytest.fixture
def report(client, study):
    client.post("/api/rules/freeze", json={"study_id": study})
    return client.post("/api/rules/verdict", json={"study_id": study}).json()


def get(client, sid, cid, **params):
    t0 = time.perf_counter()
    r = client.get(f"/api/reports/{sid}/charts/{cid}", params=params)
    assert r.status_code == 200, r.text
    return r.json(), time.perf_counter() - t0


def test_h9_1_gallery(client, study, report):
    m, runs = report["metrics"], verdict.RUNS["final"]
    net, n = m["net_pnl_usd"], m["trades"]
    out = {}
    for cid in charts.GALLERY:
        out[cid], seconds = get(client, study, cid)
        assert seconds < 2, (cid, seconds)
        assert out[cid]["label"] == charts.EXPLORATORY and out[cid]["title"] and len(out[cid]["look_for"]) > 30
    assert verdict.RUNS["final"] == runs and len(out) == 11
    total = lambda s: sum(s["series"][0]["values"])
    assert out["A1"]["series"][0]["values"][0] == pytest.approx(net)
    assert all(v <= net + 1e-9 for v in out["A1"]["series"][0]["values"][1:])
    for cid in ("A2", "A3", "A4"):
        assert total(out[cid]) == pytest.approx(net), cid
    weekday, _ = get(client, study, "A2", by="weekday")
    assert len(weekday["categories"]) == 7 and total(weekday) == pytest.approx(net) and len(out["A2"]["categories"]) == 24
    assert len(out["A5"]["values"]) == sum(out["A5"]["counts"]) == n == len(out["A6"]["points"]) == len(out["A9"]["points"])
    assert sum(abs(v) for v in out["A7"]["series"][0]["values"]) == n
    held = out["A8"]["series"][0]["values"]
    assert max(held) <= report["rule"]["sizing"]["max_open_positions"] and min(held) >= 0
    assert sum(s["values"][-1] for s in out["A10"]["series"]) == pytest.approx(m["period_return"])
    a11 = out["A11"]
    assert a11["x"][0] == -24 and a11["x"][-1] == 24 and a11["series"][0]["values"][a11["x"].index(0)] == 0
    assert report["event_study"]["events"] == n


def test_h9_1_png_and_csv_for_every_template(client, study, report):
    for cid in charts.GALLERY:
        png = client.get(f"/api/reports/{study}/charts/{cid}", params={"format": "png"})
        assert png.content[:8] == b"\x89PNG\r\n\x1a\n", cid
        assert len(client.get(f"/api/reports/{study}/charts/{cid}", params={"format": "csv"}).text.splitlines()) > 1
    posted = client.post(f"/api/reports/{study}/charts", json={"chart": "A10"}).json()
    assert posted == get(client, study, "A10")[0]
    assert [c["id"] for c in client.get("/api/charts/catalog").json()["gallery"]] == charts.GALLERY


def test_h9_2_a11_uses_the_event_windows(report):
    import numpy as np

    from engine.vendor.gs_quant import event_study as x4

    values = np.arange(100.0)
    offsets, window = x4.event_window(values, 50, 24)
    assert list(offsets) == list(range(-24, 25)) and window[24] == 50
    changed = values.copy()
    changed[75:] = -1                                    # the future beyond the window does not reach it
    assert (x4.event_window(changed, 50, 24)[1] == window).all()
    assert list(x4.event_window(values, 2, 24)[0]) == list(range(-2, 25))
    path = x4.average_path([(offsets, window / 50 - 1), (offsets, -(window / 50 - 1))], 24)
    assert len(path) == 49 and all(abs(p["mean"]) < 1e-12 and p["n"] == 2 for p in path)
    assert len(report["event_study"]["points"]) == 49


def test_h9_3_request_in_catalog(fake_llm, db_path, chain, example):
    llm = fake_llm(Pick(chart="A2", by="hour", nearest=[]))
    client = TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=llm))
    sid, report = judged(client, example)
    before, runs = client.get(f"/api/studies/{sid}").json(), verdict.RUNS["final"]
    r = client.post("/api/charts/request", json={"study_id": sid, "text": "show me the profit by hour of the day"}).json()
    assert r["status"] == "chart" and r["chart"]["id"] == "A2" and r["chart"]["label"] == "exploratory, on a final period already judged"
    assert sum(r["chart"]["series"][0]["values"]) == pytest.approx(report["metrics"]["net_pnl_usd"])
    assert client.get(f"/api/studies/{sid}").json() == before and verdict.RUNS["final"] == runs
    assert client.get(f"/api/reports/{sid}").json() == report
    sent = llm.calls[0]                                   # the model sees the catalog and the request, no numbers
    assert sent["messages"] == [{"role": "user", "content": "show me the profit by hour of the day"}]
    assert str(report["metrics"]["net_pnl_usd"]) not in sent["system"]


def test_h9_3_report_charts_can_be_requested_and_get_the_label(fake_llm, db_path, chain, example):
    client = TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=fake_llm(Pick(chart="G6", by="", nearest=[]))))
    sid, _ = judged(client, example)
    r = client.post("/api/charts/request", json={"study_id": sid, "text": "drawdown"}).json()
    assert r["chart"]["id"] == "G6" and r["chart"]["label"] == charts.EXPLORATORY


def test_h9_4_outside_the_catalog(fake_llm, db_path, chain, example):
    llm = fake_llm(Pick(chart="none", by="", nearest=["A10", "Z1", "G1"]))
    client = TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=llm))
    sid, _ = judged(client, example)
    r = client.post("/api/charts/request", json={"study_id": sid, "text": "show me the correlation with the price of bitcoin"}).json()
    assert r["status"] == "nearest" and "chart" not in r and [t["id"] for t in r["templates"]] == ["A10", "G1"]


def test_h9_4_made_up_template_is_refused(fake_llm):
    out = translator.pick_chart(fake_llm(Pick(chart="B7", by="", nearest=[])), "profit by hour of day", charts.CATALOG)
    assert out["chart"] is None and 1 <= len(out["nearest"]) <= 3 and set(out["nearest"]) <= set(charts.CATALOG)
    assert translator.pick_chart(None, "result by hour of the day", charts.CATALOG)["nearest"][0] == "A2"


def test_h9_4_request_needs_a_report(client, study):
    assert client.post("/api/charts/request", json={"study_id": study, "text": "drawdown"}).status_code == 404


@pytest.mark.llm
@pytest.mark.parametrize("text,expected", [("mostrame la ganancia por hora del día", "A2"), ("returns per trade distribution", "A5"),
                                           ("which dex made the money?", "A10"), ("qué hizo el precio antes y después de la señal", "A11")])
def test_h9_3_live_model_picks_the_template(text, expected):
    out = translator.pick_chart(translator.client_from_env(), text, charts.CATALOG)
    assert out["chart"] == expected, out


@pytest.mark.llm
def test_h9_4_live_model_refuses_outside_the_catalog():
    out = translator.pick_chart(translator.client_from_env(), "mostrame la correlación con el precio de bitcoin", charts.CATALOG)
    assert out["chart"] is None and out["nearest"], out


def test_h9_1_gallery_opens_all_at_once(client, study, report):
    """The page asks for the 11 thumbnails together."""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(11) as pool:
        codes = list(pool.map(lambda cid: client.get(f"/api/reports/{study}/charts/{cid}").status_code, charts.GALLERY * 6))
    assert set(codes) == {200}
