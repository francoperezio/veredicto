"""H6 · freeze on Solana, the final run gated by the memo, public verification."""
import json

import pytest

from api.tests.conftest import SERVER_WALLET, USER_WALLET
from engine import commit, verdict

pytestmark = pytest.mark.h6


def _freeze(client, study, wallet=USER_WALLET):
    r = client.post("/api/rules/freeze", json={"study_id": study, "wallet": wallet} if wallet else {"study_id": study})
    assert r.status_code == 200, r.text
    return r.json()


# --- H6.1 the fingerprint ----------------------------------------------------------------------

def test_h6_1_commit_is_canonical():
    args = dict(rule_sha256="a" * 64, snapshot="s", engine="e", final_from="2026-10-01T00:00:00Z",
                final_to="2026-12-01T00:00:00Z", seed=7, attempt_n=2, explored=["b" * 64, "a" * 64])
    c1, c2 = commit.build(**args), commit.build(**{**args, "explored": ["a" * 64, "b" * 64, "a" * 64]})
    assert commit.sha256(c1) == commit.sha256(c2) == commit.sha256(json.loads(json.dumps(c1)))
    assert commit.memo(c1) == "veredicto:v1:" + commit.sha256(c1)
    for change in ({"attempt_n": 3}, {"seed": 8}, {"rule_sha256": "c" * 64}, {"snapshot": "t"}, {"engine": "f"},
                   {"final_to": "2026-12-02T00:00:00Z"}, {"explored": ["a" * 64]}):
        assert commit.sha256(commit.build(**{**args, **change})) != commit.sha256(c1), change


def test_h6_1_freeze_card_commits_rule_snapshot_and_attempts(client, study, example):
    client.post("/api/rules/explore", json={"study_id": study})
    example["exit"]["stop_loss_pct"] = 5
    client.post(f"/api/studies/{study}/messages", json={"kind": "rule", "rule": example})
    card = _freeze(client, study)
    status = client.get("/api/data/status").json()
    c = card["commit"]
    assert c["attempt_n"] == 2, "one explored rule plus the frozen one"
    assert c["snapshot"] == status["snapshot"] and c["rule_sha256"] == client.get(f"/api/studies/{study}").json()["messages"][-2]["content"]["rule_sha256"]
    assert card["memo"] == "veredicto:v1:" + commit.sha256(c) and card["signer"] == USER_WALLET and not card["signed_by_server"]
    assert _freeze(client, study)["commit_sha256"] == card["commit_sha256"], "freezing again returns the same card"


def test_h6_1_rules_the_owner_froze_before_count_in_n(client, chain, example):
    """A new study does not reset N: what the same key already froze on this final period is counted, another key's is not."""
    def frozen(key, stop):
        h = {"X-Veredicto-Key": key}
        sid = client.post("/api/studies", json={"title": "s"}, headers=h).json()["id"]
        example["exit"]["stop_loss_pct"] = stop
        client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example}, headers=h)
        card = client.post("/api/rules/freeze", json={"study_id": sid, "wallet": USER_WALLET}, headers=h).json()
        return sid, card, h

    assert frozen("mine", 5)[1]["commit"]["attempt_n"] == 1
    assert frozen("mine", 5)[1]["commit"]["attempt_n"] == 1, "the same rule again is still one rule"
    sid, card, h = frozen("mine", 6)
    assert card["commit"]["attempt_n"] == 2
    assert frozen("theirs", 7)[1]["commit"]["attempt_n"] == 1
    chain.put("sig", card["memo"])
    r = client.post("/api/rules/verdict", json={"study_id": sid, "signature": "sig"}, headers=h).json()
    assert r["rules_judged_before"] == 1 and r["rules_tried"] == 2 and "already frozen 1 other rule" in r["final_period_reuse"]["note"]


def test_h6_1_server_fallback_is_labelled(client, study):
    card = _freeze(client, study, wallet=None)
    assert card["signed_by_server"] and card["signer"] == SERVER_WALLET
    report = client.post("/api/rules/verdict", json={"study_id": study}).json()
    assert report["commitment"]["signed_by"] == "signed by the server, not by the user"
    v = client.get(f"/api/verify/{report['commitment']['signature']}").json()
    assert v["match"] and v["signed_by"] == "signed by the server, not by the user"


# --- H6.2 without the right memo the final period does not run ----------------------------------

def test_h6_2_without_memo_it_does_not_run(client, study, chain):
    assert client.post("/api/rules/verdict", json={"study_id": study, "signature": "x"}).status_code == 409   # not frozen
    card = _freeze(client, study)
    chain.put("other-fingerprint", "veredicto:v1:" + "0" * 64)
    chain.put("other-signer", card["memo"], signer="Stranger1111111111111111111111111111111111111")
    before = verdict.RUNS["final"]
    for signature in ("does-not-exist", "other-fingerprint", "other-signer"):
        r = client.post("/api/rules/verdict", json={"study_id": study, "signature": signature})
        assert r.status_code == 400, signature
    assert client.post("/api/rules/verdict", json={"study_id": study}).status_code == 422       # no signature at all
    assert verdict.RUNS["final"] == before, "the engine did not run"
    assert client.get(f"/api/reports/{study}").status_code == 404
    chain.put("good", card["memo"])
    ok = client.post("/api/rules/verdict", json={"study_id": study, "signature": "good"})
    assert ok.status_code == 200 and verdict.RUNS["final"] == before + 1
    assert ok.json()["verdict"] in ("holds", "does_not_hold", "insufficient_data") and len(ok.json()["tests"]) == 6


# --- H6.3 public verification -------------------------------------------------------------------

def test_h6_3_verify_matches_and_detects_a_changed_field(client, study, chain):
    card = _freeze(client, study)
    chain.put("sig1", card["memo"], block_time=1_796_000_123)
    client.post("/api/rules/verdict", json={"study_id": study, "signature": "sig1"})
    v = client.get("/api/verify/sig1").json()
    assert v["result"] == "match" and v["block_time"] == 1_796_000_123 and v["signer"] == USER_WALLET
    # change one field of the published rule
    db = client.app.state.db
    report = json.loads(db.execute("SELECT report_json FROM reports").fetchone()[0])
    report["rule"]["exit"]["stop_loss_pct"] = 7.5
    db.execute("UPDATE reports SET report_json = ?", (json.dumps(report),))
    db.commit()
    assert client.get("/api/verify/sig1").json()["result"] == "no match"
    assert client.get("/api/verify/unknown").status_code == 404


# --- H6.4 a frozen study cannot be edited -------------------------------------------------------

def test_h6_4_frozen_rule_cannot_be_edited(client, study, example):
    _freeze(client, study)
    before = client.get(f"/api/studies/{study}").json()["rule"]
    example["exit"]["stop_loss_pct"] = 1
    r = client.post(f"/api/studies/{study}/messages", json={"kind": "rule", "rule": example})
    assert r.status_code == 409
    assert client.get(f"/api/studies/{study}").json()["rule"] == before
    assert client.post("/api/rules/explore", json={"study_id": study}).status_code == 409


# --- H6.5 opening a study with a verdict does not recompute -------------------------------------

def test_h6_5_report_is_not_recomputed(client, study, chain):
    card = _freeze(client, study)
    chain.put("sig1", card["memo"])
    first = client.post("/api/rules/verdict", json={"study_id": study, "signature": "sig1"}).json()
    runs = verdict.RUNS["final"]
    assert client.get(f"/api/reports/{study}").json() == first
    assert client.get(f"/api/reports/{study}").json() == first
    assert client.post("/api/rules/verdict", json={"study_id": study, "signature": "sig1"}).json() == first
    assert client.get(f"/api/studies/{study}").json()["status"] == "done"
    assert verdict.RUNS["final"] == runs


# --- the same flow against the real devnet cluster ----------------------------------------------

@pytest.mark.devnet
def test_h6_1_real_memo_on_devnet(study, db_path, tmp_path):
    """Freeze with the server wallet on devnet: a real Memo transaction, read back from the chain."""
    import os

    from fastapi.testclient import TestClient

    from api.main import create_app
    from api.solana import Chain
    from engine.config import FIXTURES_DIR, ROOT

    chain = Chain("devnet", keypair_path=ROOT / ".keys" / "server-signer.json")
    if os.environ.get("VEREDICTO_OFFLINE") or not chain.keypair_path.exists():
        pytest.skip("no devnet wallet")
    try:
        balance = chain._rpc("getBalance", [chain.server_address()])["value"]
    except Exception:
        pytest.skip("devnet RPC unreachable")
    if balance < 10_000:
        pytest.skip("the devnet wallet has no SOL")
    real = TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40))
    card = real.post("/api/rules/freeze", json={"study_id": study}).json()
    assert real.post("/api/rules/verdict", json={"study_id": study, "signature": "1" * 88}).status_code == 400
    report = real.post("/api/rules/verdict", json={"study_id": study}).json()
    c = report["commitment"]
    on_chain = chain.get_memo(c["signature"])
    assert on_chain["memo"] == card["memo"] == "veredicto:v1:" + card["commit_sha256"]
    assert on_chain["signers"] == [chain.server_address()] and on_chain["block_time"] == c["block_time"]
    assert real.get(f"/api/verify/{c['signature']}").json()["result"] == "match"
    fee = balance - chain._rpc("getBalance", [chain.server_address(), {"commitment": "confirmed"}])["value"]
    assert fee == 5000, "base fee per signature, in lamports"
    (ROOT / "docs" / "verification" / "h6-devnet.txt").write_text(
        f"signature {c['signature']}\nmemo {on_chain['memo']}\nsigner {chain.server_address()} (server fallback wallet)\n"
        f"slot {c['slot']} block_time {c['block_time']}\nfee_lamports {fee}\n{c['explorer_url']}\n")
