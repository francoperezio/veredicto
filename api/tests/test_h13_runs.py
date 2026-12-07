"""H13 · paper runs: a rule followed on prices that keep arriving, with the engine of the backtest.
The feed replays the end of the fixture snapshot and the clock is in the test's hands."""
import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from engine import costs_validation, live, simulate, snapshot
from engine.config import FIXTURES_DIR
from engine.rule import parse
from engine.universe import Panel

pytestmark = pytest.mark.h13

T0 = 1_800_000_000          # on the 1h and 4h grids, and outside the example rule's own period: that period must not clip a run
HOUR = 3600
SNAP = snapshot.load(FIXTURES_DIR)
COSTS = simulate.Costs(impact_y=costs_validation.load(FIXTURES_DIR)["y_used"])


class CountingFeed(live.ReplayFeed):
    calls = 0

    def candles(self, *a):
        self.calls += 1
        return super().candles(*a)


@pytest.fixture
def clock():
    return {"t": T0}


@pytest.fixture
def feed():
    return CountingFeed(SNAP, T0)


@pytest.fixture
def client(db_path, chain, feed, clock):
    return TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=None, feed=feed, now=lambda: clock["t"]))


def start(client, sid, hours=72, **kw):
    r = client.post(f"/api/studies/{sid}/runs", json={"duration_hours": hours}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def listed(client, sid):
    return client.get(f"/api/studies/{sid}/runs").json()["runs"]


def direct(rule: dict, hours: int):
    """The same bars through the simulator by hand: what a run must equal after `hours`."""
    rule = parse(rule)
    pools = live.pick_pools(SNAP, rule)
    candles = live.ReplayFeed(SNAP, T0).candles(pools, T0 - live.WARMUP, T0 + hours * HOUR)
    panel = Panel.from_candles(SNAP.pools[SNAP.pools.address.isin(pools)], candles, int(candles.ts.min()), T0 + hours * HOUR, rule.bar_seconds)
    return simulate.run(simulate.prepare(panel, rule), (T0 - panel.t0) // rule.bar_seconds, panel.n_bars, COSTS)


def test_h13_1_a_new_run_is_running_with_no_bars(client, study, feed):
    assert client.get("/api/data/status").json()["runs"] == {"feed": "replay", "max_pools": 40}
    run = start(client, study)
    assert run["status"] == "running" and run["feed"] == "replay" and run["study_id"] == study
    assert run["capital_usd"] == run["balance_usd"] == 1000 and run["pnl_usd"] == run["pnl_pct"] == 0
    assert run["trades"] == run["open_positions"] == 0 and 0 < run["pools"] <= 40
    assert run["started_at"] == T0 and run["ends_at"] == T0 + 72 * HOUR and run["finished_at"] is None
    assert run["last_bar_ts"] is None and run["next_bar_ts"] == T0 + HOUR and run["updated_at"] == T0
    assert listed(client, study) == [run] and feed.calls == 0          # no bar has closed: the feed is not even asked
    detail = client.get(f"/api/runs/{run['id']}").json()
    assert detail["trades"] == [] and detail["equity"] == [] and detail["plain_text"].startswith("On 1h bars, buy when")
    assert client.post(f"/api/studies/{study}/runs", json={"duration_hours": 5}).status_code == 422
    assert client.get("/api/runs/nope").status_code == 404 and client.get("/api/studies/nope/runs").status_code == 404


def test_h13_1_without_a_feed_there_are_no_runs(db_path, chain, example):
    c = TestClient(create_app(FIXTURES_DIR, db_path, chain, llm=None, feed=None))
    assert c.get("/api/data/status").json()["runs"]["feed"] is None
    sid = c.post("/api/studies", json={}).json()["id"]
    c.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example})
    assert c.post(f"/api/studies/{sid}/runs", json={"duration_hours": 24}).status_code == 503
    assert c.get(f"/api/studies/{sid}/runs").json() == {"runs": []}


def test_h13_2_a_run_equals_the_simulation_of_the_same_bars(client, study, example, clock):
    run = start(client, study)
    clock["t"] = T0 + 48 * HOUR + 1234                                  # 48 closed bars and one still forming
    now = listed(client, study)[0]
    expected = direct(example, 48)
    assert expected.trades, "the fixture should trade in this stretch"
    assert now["balance_usd"] == pytest.approx(1000 + expected.net_pnl) and now["trades"] == len(expected.trades)
    assert now["pnl_pct"] == pytest.approx(expected.net_pnl / 10)
    assert now["last_bar_ts"] == T0 + 47 * HOUR and now["next_bar_ts"] == T0 + 49 * HOUR and now["updated_at"] == clock["t"]
    detail = client.get(f"/api/runs/{run['id']}").json()
    assert [(t["pool"], t["entry_ts"], t["net_pnl"]) for t in detail["trades"]] == [(t.pool, t.entry_ts, t.net_pnl) for t in expected.trades]
    assert all(t["name"] and t["dex"] for t in detail["trades"])
    assert [ts for ts, _ in detail["equity"]] == [T0 + i * HOUR for i in range(48)]
    assert detail["equity"][-1][1] == pytest.approx(now["balance_usd"]) and detail["skipped"] == expected.skipped


def test_h13_2_no_look_ahead_and_the_rules_period_does_not_clip(example):
    """Candles past `now` change nothing, a 4h rule only sees whole 4h bars, and the bar still forming is never fed."""
    rule = parse({**example, "timeframe": "4h"})
    pools = SNAP.pools[SNAP.pools.address.isin(live.pick_pools(SNAP, rule))]
    feed, now = live.ReplayFeed(SNAP, T0), T0 + 50 * HOUR
    upto_now, with_future = (feed.candles(list(pools.address), T0 - live.WARMUP, until) for until in (now, now + 500 * HOUR))
    assert upto_now.ts.max() == now - HOUR and len(with_future) > len(upto_now)
    out = live.evaluate(rule, pools, upto_now, T0, now, COSTS)
    assert out == live.evaluate(rule, pools, with_future, T0, now, COSTS)
    assert out["last_bar_ts"] == T0 + 44 * HOUR and len(out["equity"]) == 12 and out["trades"]


def test_h13_3_a_second_tick_changes_nothing(client, study, clock, feed):
    run = start(client, study)
    clock["t"] = T0 + 30 * HOUR
    first = listed(client, study), client.get(f"/api/runs/{run['id']}").json()
    assert feed.calls == 1
    clock["t"] += 600                                                   # same bar: nothing to fetch, nothing to write
    assert (listed(client, study), client.get(f"/api/runs/{run['id']}").json()) == first and feed.calls == 1
    clock["t"] = T0 + 31 * HOUR
    assert listed(client, study)[0]["last_bar_ts"] == T0 + 30 * HOUR and feed.calls == 2


def test_h13_4_open_positions_are_flagged_and_marked_to_market(client, study, example, clock):
    run = start(client, study)
    clock["t"] = T0 + 2 * HOUR                                          # signal on the first bar, entry at the open of the second
    now, detail = listed(client, study)[0], client.get(f"/api/runs/{run['id']}").json()
    assert now["open_positions"] == 1 and now["trades"] == 1
    t = detail["trades"][0]
    assert t["open"] is True and t["exit_ts"] is None and t["reason"] == "end_of_period" and t["entry_ts"] == T0 + HOUR
    assert now["balance_usd"] == pytest.approx(1000 + t["net_pnl"]) and t["exit_price"] > 0
    clock["t"] = T0 + 72 * HOUR                                         # the same position, later: closed by its own exit
    later = client.get(f"/api/runs/{listed(client, study)[0]['id']}").json()["trades"][0]
    assert later["entry_ts"] == t["entry_ts"] and later["open"] is False and later["exit_ts"] and later["reason"] != "end_of_period"


def test_h13_5_past_its_end_a_run_is_finished_and_frozen(client, study, example, clock, feed, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    run = start(client, study, hours=24)
    clock["t"] = T0 + 100 * HOUR                                        # nobody looked for four days: the tick clips at ends_at
    assert client.get("/api/runs/tick", headers={"Authorization": "Bearer s3cret"}).json() == {"ticked": 1, "finished": 1, "failed": 0}
    done = client.get(f"/api/runs/{run['id']}").json()
    expected = direct(example, 24)
    assert done["status"] == "finished" and done["finished_at"] == done["ends_at"] == T0 + 24 * HOUR
    assert done["last_bar_ts"] == T0 + 23 * HOUR and done["balance_usd"] == pytest.approx(1000 + expected.net_pnl)
    assert done["open_positions"] == 0 and len(done["trades"]) == len(expected.trades)
    assert all(t["open"] is False and t["exit_ts"] for t in done["trades"])        # what was open is closed at the last bar
    calls, clock["t"] = feed.calls, T0 + 200 * HOUR
    assert client.post("/api/runs/tick", headers={"Authorization": "Bearer s3cret"}).json() == {"ticked": 0, "finished": 0, "failed": 0}
    assert listed(client, study)[0]["balance_usd"] == done["balance_usd"]
    assert client.get(f"/api/runs/{run['id']}").json() == done and feed.calls == calls


def test_h13_6_stop_ends_the_run_and_only_its_owner_can(client, study, clock):
    mine, other = {"X-Veredicto-Key": "mine"}, {"X-Veredicto-Key": "someone-else"}
    sid = client.post("/api/studies/{}/duplicate".format(study), headers=mine).json()["id"]
    assert client.post(f"/api/studies/{sid}/runs", json={"duration_hours": 24}, headers=other).status_code == 403
    run = start(client, sid, headers=mine)
    clock["t"] = T0 + 2 * HOUR + 60
    assert client.post(f"/api/runs/{run['id']}/stop", headers=other).status_code == 403
    assert client.post(f"/api/runs/{run['id']}/stop").status_code == 403
    assert listed(client, sid)[0]["status"] == "running"                # anyone can read it, like a study
    stopped = client.post(f"/api/runs/{run['id']}/stop", headers=mine).json()
    assert stopped["status"] == "stopped" and stopped["finished_at"] == clock["t"] and stopped["open_positions"] == 0
    assert len(stopped["trades"]) == 1 and stopped["trades"][0]["open"] is False and stopped["trades"][0]["exit_ts"] == T0 + HOUR
    clock["t"] = T0 + 50 * HOUR
    again = client.post(f"/api/runs/{run['id']}/stop", headers=mine).json()
    assert again == stopped and listed(client, sid)[0]["balance_usd"] == stopped["balance_usd"]


def test_h13_6_at_most_three_running_per_owner(client, study, clock):
    ids = [start(client, study, hours=24)["id"] for _ in range(3)]
    refused = client.post(f"/api/studies/{study}/runs", json={"duration_hours": 24})
    assert refused.status_code == 429 and "3 running" in refused.json()["detail"]
    theirs = {"X-Veredicto-Key": "another"}
    sid = client.post(f"/api/studies/{study}/duplicate", headers=theirs).json()["id"]
    start(client, sid, headers=theirs)                                  # the limit is per owner
    client.post(f"/api/runs/{ids[0]}/stop")
    assert [r["status"] for r in listed(client, study)].count("running") == 2
    start(client, study)


def test_h13_7_the_tick_needs_the_bearer(client, study, clock, monkeypatch):
    start(client, study)
    clock["t"] = T0 + 5 * HOUR
    monkeypatch.delenv("CRON_SECRET", raising=False)
    assert client.get("/api/runs/tick").status_code == 503              # no secret configured: nobody can tick
    assert client.get("/api/runs/tick", headers={"Authorization": "Bearer "}).status_code == 503
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "s3cret"}, {"X-Veredicto-Key": "s3cret"}):
        r = client.get("/api/runs/tick", headers=headers)
        assert r.status_code == 401 and "s3cret" not in r.text
    assert client.get("/api/runs/tick", headers={"Authorization": "Bearer s3cret"}).json() == {"ticked": 1, "finished": 0, "failed": 0}


def test_h13_8_the_run_keeps_its_own_copy_of_the_rule(client, study, example, clock):
    run = start(client, study)
    edited = {**example, "exit": {"max_bars": 2}, "sizing": {**example["sizing"], "notional_usd": 50}}
    assert client.post(f"/api/studies/{study}/messages", json={"kind": "rule", "rule": edited}).status_code == 200
    clock["t"] = T0 + 48 * HOUR
    now = client.get(f"/api/runs/{listed(client, study)[0]['id']}").json()
    assert now["rule_sha256"] == run["rule_sha256"] == parse(example).sha256() != parse(edited).sha256()
    assert now["capital_usd"] == 1000 and now["balance_usd"] == pytest.approx(1000 + direct(example, 48).net_pnl)
    assert "after 24 bars" in now["plain_text"]
    assert start(client, study)["rule_sha256"] == parse(edited).sha256()            # a new run takes the rule as it is now
