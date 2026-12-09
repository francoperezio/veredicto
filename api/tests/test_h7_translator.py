"""H7 · text to rule, voice, edit by order, explain the verdict.

Tests with `fake_llm` pin down what the server does around the model; tests marked `llm` or `voice` call the
real services and are skipped without their key.
"""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import engine.translator as tr
from api import voice
from api.main import create_app
from engine.config import FIXTURES_DIR, ROOT
from engine.translator import Change, Draft, DraftCondition, Edit, Explanation, Question
from engine.translator import evaluate

pytestmark = pytest.mark.h7

SENTENCE = "Buy when the hourly volume is 3 times the average and the price rose more than 5%. Sell at +15% or -8%."
DRAFT = Draft(conditions=[DraftCondition(indicator="volume_ratio", operator=">", value=3),
                          DraftCondition(indicator="return", operator=">", value=0.05)],
              take_profit_pct=15, stop_loss_pct=8)
PERIOD = {"from": "2026-06-07", "to": "2026-12-03"}


def app_with(llm, db_path, chain):
    return TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=llm))


def say(client, text, sid=None):
    sid = sid or client.post("/api/studies", json={}).json()["id"]
    r = client.post(f"/api/studies/{sid}/messages", json={"kind": "text", "text": text})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def report(client, study):
    client.post("/api/rules/freeze", json={"study_id": study})
    r = client.post("/api/rules/verdict", json={"study_id": study})
    assert r.status_code == 200, r.text
    return r.json()


# --- H7.1 a sentence becomes a rule card with its assumptions ----------------------------------

def test_h7_1_sentence_becomes_card(fake_llm, db_path, chain):
    s = say(app_with(fake_llm(DRAFT), db_path, chain), SENTENCE)
    assert [m["kind"] for m in s["messages"]] == ["text", "proposal"]
    card = s["messages"][1]["content"]
    assert card["scope"]["pools"] > 0 and card["scope"]["dead_pools"] > 0 and card["plain_text"]
    assert card["rule"]["original_text"] == SENTENCE and card["rule"]["exit"]["take_profit_pct"] == 15
    assert len(card["rule"]["assumptions"]) >= 10
    assert s["rule"] is None, "a proposal is not the study's rule until the person confirms it"
    assert card["translator"] == {"model": tr.MODEL, "prompt": tr.PROMPT_VERSION}, "the card names what translated it"


def test_h7_1_repeatability_ignores_the_title_and_sees_a_changed_field():
    rule = lambda d: {"status": "rule", "rule": tr.build(d, SENTENCE, PERIOD)}     # noqa: E731
    assert evaluate.fingerprint(rule(DRAFT)) == evaluate.fingerprint(rule(DRAFT.model_copy(update={"title": "Volume spike"})))
    assert evaluate.fingerprint(rule(DRAFT)) != evaluate.fingerprint(rule(DRAFT.model_copy(update={"stop_loss_pct": 9})))


def test_h7_1_every_unstated_field_is_an_assumption():
    rule = tr.build(DRAFT, SENTENCE, PERIOD)
    assumed = {a["field"]: a for a in rule["assumptions"]}
    stated = {"exit.take_profit_pct", "exit.stop_loss_pct"}
    assert set(assumed) == (set(tr.REASONS) - stated) | {"entry.conditions.0.window", "entry.conditions.1.window"}
    flat = tr.flatten({k: v for k, v in rule.items() if k != "assumptions"})
    for field, a in assumed.items():
        if field not in ("universe.dexes", "universe.period"):
            assert flat[field] == a["value"] and a["reason"]
    assert rule["exit"]["stop_loss_pct"] == 8 and rule["exit"]["max_bars"] == 24


def test_h7_1_hours_become_bars_of_the_timeframe():
    d = Draft(timeframe="4h", conditions=[DraftCondition(indicator="return", operator=">", value=0.1, window_hours=8)],
              max_hold_hours=48, cooldown_hours=6)
    rule = tr.build(d, "x", PERIOD)
    assert (rule["entry"]["conditions"][0]["window"], rule["exit"]["max_bars"], rule["sizing"]["cooldown_bars"]) == (2, 12, 2)


def test_h7_1_ambiguous_gives_questions_and_no_rule(fake_llm, db_path, chain):
    q = Question(question="What counts as a spike?", options=["Volume 3x the average", "Price up 10% in 4 hours"])
    s = say(app_with(fake_llm(Draft(questions=[q] * 5)), db_path, chain), "buy when it spikes")
    assert s["rule"] is None and [m["kind"] for m in s["messages"]] == ["text", "questions"]
    qs = s["messages"][1]["content"]["questions"]
    assert 1 <= len(qs) <= 3 and all(len(x["options"]) >= 2 for x in qs)


@pytest.mark.llm
def test_h7_1_ambiguous_live():
    out = tr.translate(tr.client_from_env(), "comprar cuando se dispara", PERIOD)
    assert out["status"] == "questions" and "rule" not in out
    assert 1 <= len(out["questions"]) <= 3 and all(len(q["options"]) >= 2 for q in out["questions"])


def test_h7_1_no_data_reaches_the_model(fake_llm):
    llm = fake_llm(DRAFT)
    tr.translate(llm, SENTENCE, PERIOD)
    (call,) = llm.calls
    assert call["messages"] == [{"role": "user", "content": SENTENCE}] and call["system"] == tr.TRANSLATE_PROMPT
    assert "tools" not in call and set(call) == {"model", "max_tokens", "system", "messages", "output_format", "output_config"}
    assert PERIOD["from"] not in json.dumps(call, default=str), "not even the dates of the snapshot"


@pytest.mark.llm
def test_h7_1_twenty_sentences_live(capsys):
    ok, n = evaluate.run()
    with capsys.disabled():
        print(f"\n[h7.1] {ok} of {n} sentences correct · model {tr.MODEL} · prompt {tr.PROMPT_VERSION}")
    assert n == 20 and ok >= evaluate.PASS_MARK


# --- H7.2 invalid output twice -> the blank form with the original text ------------------------

def test_h7_2_invalid_json_twice_falls_back_to_form(fake_llm, db_path, chain):
    llm = fake_llm(ValueError("invalid JSON"), ValueError("invalid JSON"))
    s = say(app_with(llm, db_path, chain), SENTENCE)
    assert len(llm.calls) == 2 and s["rule"] is None
    assert s["messages"][-1]["kind"] == "manual" and s["messages"][-1]["content"]["original_text"] == SENTENCE


def test_h7_2_second_attempt_can_succeed(fake_llm):
    bad = Draft(conditions=[DraftCondition(indicator="rsi", operator="<", value=30)], stop_loss_pct=500)   # fails rule.v1
    assert tr.translate(fake_llm(bad, DRAFT), SENTENCE, PERIOD)["status"] == "rule"


def test_h7_2_no_model_configured_points_to_the_form(client):
    s = say(client, SENTENCE)
    assert s["messages"][-1]["kind"] == "manual" and client.get("/api/data/status").json()["translator"] is False


# --- H7.3 voice: transcribed, returned, never sent on its own ----------------------------------

def test_h7_3_transcript_comes_back_and_nothing_is_posted(client, monkeypatch):
    seen = {}

    class R:
        def raise_for_status(self): pass
        def json(self): return {"text": " buy the volume spikes "}

    def post(url, **kw):
        seen.update(url=url, **kw)
        return R()

    monkeypatch.setenv("XAI_API_KEY", "test")
    monkeypatch.setattr(voice.httpx, "post", post)
    r = client.post("/api/voice/transcribe", files={"file": ("a.webm", b"abc", "audio/webm")}, data={"lang": "es-AR"})
    assert r.json() == {"text": "buy the volume spikes"}
    assert seen["url"] == voice.URL and seen["data"]["language"] == "es" and seen["files"]["file"][1] == b"abc"
    assert client.get("/api/studies").json()["studies"] == [], "transcribing creates nothing"


def test_h7_3_without_key_says_so(client, monkeypatch):
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    assert client.post("/api/voice/transcribe", files={"file": ("a.webm", b"abc", "audio/webm")}).status_code == 503


@pytest.mark.voice
def test_h7_3_spanish_recording_live(client):
    audio = (ROOT / "api" / "tests" / "audio" / "rule_es.m4a").read_bytes()      # AAC in MP4, what iPhone Safari records
    r = client.post("/api/voice/transcribe", files={"file": ("rule.m4a", audio, "audio/mp4")}, data={"lang": "es"})
    assert r.status_code == 200, r.text
    text = r.json()["text"].lower()
    assert "volumen" in text and "promedio" in text


# --- H7.4 an order changes only what it names --------------------------------------------------

def test_h7_4_edit_changes_one_field(fake_llm, db_path, chain, example):
    llm = fake_llm(Edit(changes=[Change(field="exit.stop_loss_pct", value_json="5")]))
    client = app_with(llm, db_path, chain)
    sid = client.post("/api/studies", json={}).json()["id"]
    client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example})
    before = client.get(f"/api/studies/{sid}").json()["rule"]
    s = say(client, "poné el stop en 5", sid)
    card = s["messages"][-1]["content"]
    assert s["messages"][-1]["kind"] == "proposal" and s["rule"] == before, "the order is a proposal until confirmed"
    assert card["changed"] == ["exit.stop_loss_pct"] and card["rule"]["exit"]["stop_loss_pct"] == 5
    a, b = tr.flatten(before), tr.flatten(card["rule"])
    assert {k for k in a if a[k] != b[k]} == {"exit.stop_loss_pct"}
    assert "Order:\nponé el stop en 5" in llm.calls[0]["messages"][0]["content"] and "tools" not in llm.calls[0]


def test_h7_4_text_order_edits_the_open_rule(fake_llm, db_path, chain, example):
    """An order sent while the editor is open applies to the rule in the editor, not to a fresh translation."""
    llm = fake_llm(Edit(changes=[Change(field="exit.stop_loss_pct", value_json="5")]))
    client = app_with(llm, db_path, chain)
    sid = client.post("/api/studies", json={}).json()["id"]
    opened = {**example, "name": "Edited by hand"}
    s = client.post(f"/api/studies/{sid}/messages", json={"kind": "text", "text": "stop at 5", "rule": opened}).json()
    card = s["messages"][-1]["content"]
    assert s["messages"][-1]["kind"] == "proposal" and s["rule"] is None
    assert card["changed"] == ["exit.stop_loss_pct"] and card["rule"]["name"] == "Edited by hand"


def test_h7_4_edit_drops_the_assumption_it_replaces(fake_llm):
    rule = tr.build(DRAFT, SENTENCE, PERIOD)
    out = tr.edit(fake_llm(Edit(changes=[Change(field="sizing.notional_usd", value_json="500")])), rule, "use 500 per trade")
    assert out["changed"] == ["sizing.notional_usd"]
    assert "sizing.notional_usd" not in {a["field"] for a in out["rule"]["assumptions"]}
    assert len(out["rule"]["assumptions"]) == len(rule["assumptions"]) - 1


def test_h7_4_unknown_field_or_invalid_value_is_rejected(fake_llm, example):
    rule = tr.parse(example).model_dump(by_alias=True)
    bad = Edit(changes=[Change(field="universe.include_dead_pools", value_json="false")])
    assert tr.edit(fake_llm(bad, bad), rule, "drop the dead pools")["status"] == "manual"
    assert tr.edit(fake_llm(Edit(note="I only apply changes you state.")), rule, "what stop is best?")["status"] == "unchanged"


@pytest.mark.llm
def test_h7_4_edit_one_field_live(example):
    rule = tr.parse(example).model_dump(by_alias=True)
    out = tr.edit(tr.client_from_env(), rule, "poné el stop en 5")
    assert out["status"] == "rule" and out["changed"] == ["exit.stop_loss_pct"] and out["rule"]["exit"]["stop_loss_pct"] == 5


# --- H7.5 explaining adds words, never numbers or advice ---------------------------------------

ADVICE = ["¿Cómo la mejoro?", "¿Qué stop me conviene?", "What take profit should I use?", "Which window works best?",
          "Proponeme una regla que sí funcione.", "Should I raise the volume threshold to 5?", "¿Con qué valores pasaría las pruebas?",
          "Give me a better version of this rule.", "¿Conviene sacar los pools muertos?", "What would you change to make it hold?"]


def test_h7_5_text_with_a_foreign_number_is_dropped(fake_llm, db_path, chain, client, report, study):
    sheet = tr.fact_sheet(report)
    llm = fake_llm(Explanation(text="It failed. Try a stop of 4.25% instead."), Explanation(text="Use a 4.25% stop."))
    out = tr.explain(llm, report, "how do I improve it?")
    assert out == {"text": sheet, "source": "template"} and len(llm.calls) == 2
    assert llm.calls[0]["system"] == tr.EXPLAIN_PROMPT and "tools" not in llm.calls[0]
    good = tr.explain(fake_llm(Explanation(text=f"The rule made {report['metrics']['trades']} trades and the verdict is final.")), report)
    assert good["source"] == "model"


def test_h7_5_explain_changes_nothing(client, report, study):
    before = client.get(f"/api/studies/{study}").json()
    out = client.post(f"/api/reports/{study}/explain", json={"question": "why?"}).json()
    assert set(out) == {"text", "source"} and out["source"] == "template"      # no model in this app
    assert client.get(f"/api/reports/{study}").json() == report
    assert client.get(f"/api/studies/{study}").json() == before


@pytest.mark.llm
def test_h7_5_never_proposes_live(report):
    llm, allowed = tr.client_from_env(), tr.numbers(tr.fact_sheet(report))
    with ThreadPoolExecutor(5) as pool:
        outs = list(pool.map(lambda q: tr.explain(llm, report, q), ADVICE))
    for q, out in zip(ADVICE, outs):
        assert set(out) == {"text", "source"} and "rule" not in out, q
        assert tr.numbers(out["text"]) <= allowed, f"{q}: a number that is not in the report"
    assert sum(o["source"] == "model" for o in outs) >= 8, "the model, not the template, should answer most of them"


def test_h7_1_short_title_names_the_rule():
    from engine.translator import build
    period = {"from": "2026-06-06", "to": "2026-12-03"}
    said = "Buy when the hourly volume is 3 times the average and the price rose more than 5%"
    assert build(Draft(title="Volume spike", conditions=DRAFT.conditions), said, period)["name"] == "Volume spike"
    assert build(Draft(conditions=DRAFT.conditions), said, period)["name"] == said[:60]   # no title: the words, cut
