"""The landing page's live hero: a sentence becomes an exploratory result with one traded pool to draw."""
from fastapi.testclient import TestClient

from api.main import create_app
from engine import store
from engine.config import FIXTURES_DIR
from engine.translator import Draft, DraftCondition, Question

SENTENCE = "Buy when the hourly volume is 3 times the average and the price rose more than 5%. Sell at +15% or -8%."
DRAFT = Draft(conditions=[DraftCondition(indicator="volume_ratio", operator=">", value=3),
                          DraftCondition(indicator="return", operator=">", value=0.05)],
              take_profit_pct=15, stop_loss_pct=8)


def app_with(llm, db_path, chain):
    return TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=llm))


def test_landing_sentence_gives_money_and_a_pool_to_draw(fake_llm, db_path, chain, example):
    llm = fake_llm(DRAFT)
    c = app_with(llm, db_path, chain)
    out = c.post("/api/landing/try", json={"text": SENTENCE}).json()
    card = out["card"]
    assert out["status"] == "rule" and out["plain_text"] and card["kind"] == "exploratory"
    assert card["trades"] > 0 and abs(card["net_pnl_usd"] / card["capital_usd"] - card["period_return"]) < 1e-4
    pool = card["pool"]
    assert 0 < len(pool["candles"]) <= 96 and pool["marks"]
    for m in pool["marks"]:                      # every mark sits on a candle that is shown, at a price inside it
        assert 0 <= m["entry"] <= m["exit"] < len(pool["candles"])
        _, high, low, _, volume = pool["candles"][m["entry"]]      # open, high, low, close, volume in USD
        assert volume >= 0
        assert low * 0.999 <= m["entry_price"] <= high * 1.001
    # the same stretch of history the app explores: never the final 30%
    study = c.post("/api/studies", json={}).json()["id"]
    c.post(f"/api/studies/{study}/messages", json={"kind": "rule", "rule": example})
    assert card["period"] == c.post("/api/rules/explore", json={"study_id": study}).json()["period"]


def test_landing_same_sentence_is_paid_once_and_tries_are_limited(fake_llm, db_path, chain):
    llm = fake_llm(*[DRAFT] * store.LANDING_PER_HOUR)
    c = app_with(llm, db_path, chain)
    first = c.post("/api/landing/try", json={"text": SENTENCE}).json()
    assert c.post("/api/landing/try", json={"text": "  " + SENTENCE.upper() + " "}).json()["card"] == first["card"]
    assert len(llm.calls) == 1
    for i in range(store.LANDING_PER_HOUR - 1):
        assert c.post("/api/landing/try", json={"text": f"{SENTENCE} Variant {i}."}).status_code == 200
    r = c.post("/api/landing/try", json={"text": SENTENCE + " One more."})
    assert r.status_code == 429 and "open the app" in r.json()["detail"]
    assert c.post("/api/landing/try", json={"text": SENTENCE}).status_code == 200, "a cached answer costs nothing, so it is never refused"


def test_landing_vague_sentence_asks_and_no_model_says_so(fake_llm, db_path, chain):
    q = Question(question="What counts as a spike?", options=["Volume 3x the average", "Price up 10% in 4 hours"])
    out = app_with(fake_llm(Draft(questions=[q])), db_path, chain).post("/api/landing/try", json={"text": "buy when it spikes"}).json()
    assert out["status"] == "questions" and out["questions"][0]["options"]
    assert app_with(None, db_path.with_name("b.sqlite"), chain).post("/api/landing/try", json={"text": SENTENCE}).status_code == 503
