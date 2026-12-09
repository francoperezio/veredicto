"""H9 · a question about a result is answered with one chart and its captions (engine/ask.py)."""
import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from engine import ask
from engine.ask import Form
from engine.config import FIXTURES_DIR
from engine.translator import Beat, Story

pytestmark = pytest.mark.h9


def _app(llm, db_path, chain):
    return TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=llm))


def _study(client, example, verdict=True):
    sid = client.post("/api/studies", json={"title": "s"}).json()["id"]
    client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example})
    if verdict:
        client.post("/api/rules/freeze", json={"study_id": sid})
        assert client.post("/api/rules/verdict", json={"study_id": sid}).status_code == 200
    return sid


def _ask(client, sid, text):
    r = client.post(f"/api/studies/{sid}/messages", json={"kind": "text", "text": text})
    assert r.status_code == 200, r.text
    return r.json()["messages"][-1]


def test_h9_3_a_question_gets_a_chart_built_from_fields(fake_llm, db_path, chain, example):
    llm = fake_llm(Form(dataset="trades", mark="bars", x="dex", y="net_pnl_usd", agg="sum", title="Resultado por venue"),
                   Story(headline="Las pérdidas vienen de un venue", beats=[Beat(text="Este venue hunde el resultado.", focus="bar:0"),
                                                                           Beat(text="El resto apenas mueve la aguja.", focus="nope")]))
    client = _app(llm, db_path, chain)
    sid = _study(client, example)
    msg = _ask(client, sid, "¿De dónde vienen las pérdidas?")
    c = msg["content"]
    assert msg["kind"] == "chart" and c["source"] == "model" and c["chart"]["kind"] == "bars" and c["chart"]["basis"] == ask.FINAL
    report = client.get(f"/api/reports/{sid}").json()
    by_dex = {}
    for t in report["trades"]:
        by_dex[t["dex"]] = by_dex.get(t["dex"], 0.0) + t["net_pnl"]
    assert dict(zip(c["chart"]["categories"], c["chart"]["series"][0]["values"])) == pytest.approx(by_dex), "the bars are the engine's numbers"
    assert c["beats"][0]["focus"] == "bar:0" and c["beats"][0]["tag"].startswith(c["chart"]["categories"][0])
    assert c["beats"][1] == {"text": "El resto apenas mueve la aguja.", "focus": "all", "tag": ""}, "a focus the chart does not have points at all of it"
    assert not any(report["trades"][0]["pool"] in str(call) for call in llm.calls), "the model sees the fact sheet and the chart's facts, never the rows"


def test_h9_3_a_caption_with_its_own_number_is_dropped(fake_llm, db_path, chain, example):
    made_up = Story(headline="It lost 73% in a week", beats=[Beat(text="A 73% fall.", focus="all")])
    client = _app(fake_llm(Form(catalog="G6"), made_up, made_up), db_path, chain)
    c = _ask(client, _study(client, example), "How deep did it fall?")["content"]
    assert c["source"] == "template" and c["chart"]["id"] == "G6" and "73" not in str(c["beats"]) + c["headline"]
    assert all(b["tag"] for b in c["beats"]), "the fallback story is the chart's own facts"


def test_h9_3_a_form_that_does_not_hold_falls_back_to_the_equity_curve(fake_llm, db_path, chain, example):
    client = _app(fake_llm(Form(dataset="pools", mark="scatter", x="dex", y="trades"), None, None), db_path, chain)
    assert _ask(client, _study(client, example), "anything?")["content"]["chart"]["id"] == "G1"
    for bad in (Form(dataset="days", mark="bars", x="day", y="drawdown"), Form(mark="hist", x="dex"), Form(mark="line", x="dex", y="net_return"), Form(catalog="G7"), Form(catalog="Z9")):
        with pytest.raises(ask.Invalid):
            ask.build(bad, {"basis": "b", "trades": [{"dex": "orca", "net_return": 0.1}], "days": [{"day": 0, "drawdown": 0.0}], "pools": []}, None)


def test_h9_3_before_the_verdict_a_question_never_is_a_free_look(fake_llm, db_path, chain, example):
    llm = fake_llm(Form(dataset="days", mark="line", x="day", y="drawdown"), None, None)
    client = _app(llm, db_path, chain)
    sid = _study(client, example, verdict=False)
    assert "development period first" in _ask(client, sid, "How deep does it fall?")["content"]["text"] and not llm.calls
    client.post("/api/rules/explore", json={"study_id": sid})
    counters = client.get(f"/api/studies/{sid}").json()["counters"]
    c = _ask(client, sid, "How deep does it fall?")["content"]
    assert c["chart"]["basis"] == ask.DEVELOPMENT and c["chart"]["kind"] == "lines" and len(c["chart"]["x"]) > 10
    assert client.get(f"/api/studies/{sid}").json()["counters"] == counters, "asking counts nothing and explores nothing new"
