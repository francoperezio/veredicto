"""H5 · rule validation, X2 indicators, routes, studies as a thread."""
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.main import create_app, rule_errors
from engine import indicators
from engine.config import FIXTURES_DIR
from engine.rule import INDICATORS, parse
from engine.tests import synthetic
from engine.universe import Panel

pytestmark = pytest.mark.h5

X2_CONDITIONS = {
    "rsi": {"indicator": "rsi", "window": 14, "operator": "<", "value": 30},
    "ma_cross": {"indicator": "ma_cross", "window": 1, "params": {"fast": 7, "slow": 25}, "operator": ">", "value": 0},
    "macd": {"indicator": "macd", "window": 1, "params": {"fast": 12, "slow": 26, "signal": 9}, "operator": ">", "value": 0},
    "bollinger": {"indicator": "bollinger", "window": 20, "params": {"deviations": 2}, "operator": "<", "value": 0},
}


# --- H5.1 validator and canonical hash -------------------------------------------------------

def _broken(example, how):
    r = example
    if how == "timeframe":
        r["timeframe"] = "5m"
    elif how == "extra_field":
        r["leverage"] = 3
    elif how == "assumption_without_reason":
        r["assumptions"] = [{"field": "exit.max_bars", "value": 24, "reason": ""}]
    elif how == "negative_stop":
        r["exit"]["stop_loss_pct"] = -200
    elif how == "unknown_indicator":
        r["entry"]["conditions"][0]["indicator"] = "astrology"
    elif how == "unknown_dex":
        r["universe"]["dexes"] = ["raydium", "uniswap"]
    return r


@pytest.mark.parametrize("how,named", [("timeframe", "timeframe"), ("extra_field", "leverage"),
                                       ("assumption_without_reason", "reason"), ("negative_stop", "stop_loss_pct"),
                                       ("unknown_indicator", "indicator"), ("unknown_dex", "dexes")])
def test_h5_1_validator_rejects_and_names_the_field(example, how, named):
    assert parse(example)                                  # the untouched example is valid
    with pytest.raises(ValidationError) as e:
        parse(_broken(example, how))
    errors = rule_errors(e.value)
    assert any(named in err["field"] + " " + err["message"] for err in errors), errors


def test_h5_1_hash_is_canonical(example):
    reordered = json.loads(json.dumps(example, sort_keys=True))
    reordered = dict(reversed(list(reordered.items())))
    assert list(reordered) != list(example)
    assert parse(example).sha256() == parse(reordered).sha256()
    explicit = {**example, "assumptions": [], "version": "rule.v1"}       # defaults written out: same rule
    assert parse(explicit).sha256() == parse(example).sha256()
    example["exit"]["stop_loss_pct"] = 9
    assert parse(example).sha256() != parse(reordered).sha256()


# --- H5.2 X2 indicators reach exploration and do not look ahead -------------------------------

@pytest.mark.parametrize("name", list(X2_CONDITIONS))
def test_h5_2_x2_rule_reaches_exploration(client, example, name):
    example["entry"]["conditions"] = [X2_CONDITIONS[name]]
    sid = client.post("/api/studies", json={"title": name}).json()["id"]
    assert client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example}).status_code == 200
    out = client.post("/api/rules/explore", json={"study_id": sid})
    assert out.status_code == 200
    assert out.json()["metrics"]["trades"] > 0, "the indicator produced signals on real data"


@pytest.mark.parametrize("name", INDICATORS)
def test_h5_2_x2_indicators_do_not_look_ahead(name):
    pools, candles, t0, t1 = synthetic.market(seed=9, n_pools=3, n_bars=400, dead_share=0)
    changed = candles.copy()
    cut_ts = t0 + 250 * 3600
    fut = changed.ts > cut_ts
    changed.loc[fut, ["open", "high", "low", "close", "volume"]] *= 4.2
    a = Panel.from_candles(pools, candles, t0, t1).pools[0]
    b = Panel.from_candles(pools, changed, t0, t1).pools[0]
    params = X2_CONDITIONS.get(name, {}).get("params")
    xa, xb = indicators.compute(a, name, 14, params), indicators.compute(b, name, 14, params)
    n = 251 - a.start
    assert np.allclose(xa[:n], xb[:n], equal_nan=True)
    assert np.isfinite(xa[:n]).sum() > 100


# --- H5.4 exploration: label and counters ------------------------------------------------------

def test_h5_4_exploration_label_and_counters(client, study, example):
    first = client.post("/api/rules/explore", json={"study_id": study}).json()
    second = client.post("/api/rules/explore", json={"study_id": study}).json()
    assert first["label"] == "exploratory, not valid as a verdict"
    assert (second["counters"]["runs"], second["counters"]["rules_tried"]) == (2, 1)
    assert first["equity_curve"] and first["period"]["to"] <= client.post("/api/rules/validate", json={"rule": example}).json()["scope"]["final"]["from"]
    example["exit"]["stop_loss_pct"] = 5
    client.post(f"/api/studies/{study}/messages", json={"kind": "rule", "rule": example})
    third = client.post("/api/rules/explore", json={"study_id": study}).json()
    assert (third["counters"]["runs"], third["counters"]["rules_tried"]) == (3, 2)


def test_h5_4_exploration_31_is_rejected(client, study):
    for _ in range(30):
        assert client.post("/api/rules/explore", json={"study_id": study}).status_code == 200
    r = client.post("/api/rules/explore", json={"study_id": study})
    assert r.status_code == 429 and r.json()["detail"]["counters"]["runs"] == 30


# --- H5.5 studies and threads survive a restart ------------------------------------------------

def test_h5_5_studies_survive_a_restart(client, study, db_path, chain):
    client.post(f"/api/studies/{study}/messages", json={"kind": "text", "text": "buy the volume spikes"})
    client.post("/api/rules/explore", json={"study_id": study})
    before = client.get(f"/api/studies/{study}").json()
    restarted = TestClient(create_app(FIXTURES_DIR, db_path, chain))
    assert [s["id"] for s in restarted.get("/api/studies").json()["studies"]] == [study]
    after = restarted.get(f"/api/studies/{study}").json()
    assert after == before
    assert [m["kind"] for m in after["messages"]] == ["rule", "text", "exploration"]


# --- H5.6 routes answer with the documented shape ----------------------------------------------

def test_h5_6_routes(client, example):
    status = client.get("/api/data/status").json()
    assert {"snapshot", "from", "to", "pools", "dead_pools", "dexes", "indicators", "timeframes"} <= set(status)
    assert status["dead_pools"] >= 5 and len(status["dexes"]) == 10

    v = client.post("/api/rules/validate", json={"rule": example})
    assert v.status_code == 200
    card = v.json()
    assert {"valid", "rule", "rule_sha256", "plain_text", "scope"} <= set(card)
    assert {"pools", "dead_pools", "bars", "from", "to", "development", "final"} <= set(card["scope"])
    assert card["scope"]["dead_pools"] > 0 and "Buy when" in card["plain_text"] or "buy when" in card["plain_text"]

    example["timeframe"] = "5m"
    bad = client.post("/api/rules/validate", json={"rule": example})
    assert bad.status_code == 422 and bad.json()["detail"]["errors"][0]["field"]

    s = client.post("/api/studies", json={"title": "A"})
    assert s.status_code == 200 and {"id", "title", "status", "rule", "counters", "messages"} <= set(s.json())
    sid = s.json()["id"]
    assert client.get("/api/studies").json()["studies"][0]["id"] == sid
    assert client.get(f"/api/studies/{sid}").json()["status"] == "draft"
    assert client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example}).status_code == 422
    assert client.post(f"/api/studies/{sid}/messages", json={"kind": "text", "text": "hello"}).json()["messages"][0]["content"] == {"text": "hello"}
    assert client.post("/api/rules/explore", json={"study_id": sid}).status_code == 422      # no rule yet
    assert client.get("/api/studies/nope").status_code == 404
    assert client.get(f"/api/reports/{sid}").status_code == 404


def test_h5_6_study_list_preview(client, example):
    sid = client.post("/api/studies", json={}).json()["id"]
    row = lambda: next(r for r in client.get("/api/studies").json()["studies"] if r["id"] == sid)
    assert row()["preview"] == "No rule yet"
    client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example})
    assert row()["preview"].startswith(client.get(f"/api/studies/{sid}").json()["messages"][-1]["content"]["plain_text"][:20])
    client.post("/api/rules/explore", json={"study_id": sid})
    assert row()["preview"].startswith("Tested on development: ")


def test_h5_study_rename_keeps_the_new_title_and_is_owner_only(client):
    mine, other = {"X-Veredicto-Key": "mine"}, {"X-Veredicto-Key": "other"}
    sid = client.post("/api/studies", json={"title": "New study"}, headers=mine).json()["id"]
    assert client.post(f"/api/studies/{sid}/title", json={"title": "  Dip buyer  "}, headers=mine).json()["title"] == "Dip buyer"
    assert client.get("/api/studies", headers=mine).json()["studies"][0]["title"] == "Dip buyer"
    assert client.post(f"/api/studies/{sid}/title", json={"title": "   "}, headers=mine).status_code == 422
    assert client.post(f"/api/studies/{sid}/title", json={"title": "Stolen"}, headers=other).status_code >= 400
    assert client.get(f"/api/studies/{sid}", headers=mine).json()["title"] == "Dip buyer"
