"""H13 · paper runs: a rule followed on prices that keep arriving, with the engine of the backtest.
The feed replays the end of the fixture snapshot and the clock is in the test's hands."""
import math
import sqlite3

import pandas as pd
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
    assert c.get(f"/api/studies/{sid}/runs").json()["runs"] == []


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
    assert [(t["fees"], t["impact"], t["network"], t["size_capped"]) for t in detail["trades"]] == \
        [(t.fees, t.impact, t.network, t.size_capped) for t in expected.trades]          # the costs travel with every trade
    assert all(t["fees"] > 0 and t["network"] > 0 for t in detail["trades"])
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


# --- the live feed: a fixed window of history, and pools picked from the API on the day the run starts ---

NEW = "NewPoolBornAfterTheSnapshot1111111111111111"


class FakeCg:
    """Answers like the CoinGecko client: hourly candles newest first, 1000 at most, up to the bar still forming
    (`before_timestamp` is inclusive, as measured on the real API), and a megafilter listing."""

    def __init__(self, clock, listing=(), fail=False):
        self.clock, self.listing, self.fail, self.filters = clock, list(listing), fail, None

    def ohlcv(self, address, limit=1000, before_timestamp=None):
        top = min(before_timestamp or self.clock["t"], self.clock["t"]) // HOUR
        bar = lambda h: 1 + 0.3 * math.sin(h / 6)                      # noqa: E731
        return [[h * HOUR, bar(h - 1), max(bar(h - 1), bar(h)), min(bar(h - 1), bar(h)), bar(h), 500_000 if h % 13 == 0 else 50_000]
                for h in range(top, top - limit, -1)]

    def megafilter(self, page=1, **filters):
        if self.fail:
            raise RuntimeError("api down")
        self.filters = filters
        return self.listing if page == 1 else []


def listed_pool(address, dex, name):
    return {"attributes": {"address": address, "name": name, "pool_fee_percentage": None, "volume_usd": {"h24": "1000000"}},
            "relationships": {"dex": {"data": {"id": dex}}}}


def test_h13_9_the_history_of_a_run_does_not_slide(example):
    """The same window read days later, when newer candles exist and older ones no longer fit in a call, is the same
    window: what a tick showed cannot be rewritten by a later one."""
    rule, pools, clock = parse(example), pd.DataFrame([{"address": NEW, "dex": "orca", "name": "NEW / SOL", "fee": 0.003}]), {"t": T0 + 50 * HOUR}
    since, now = T0 - live.WARMUP, T0 + 50 * HOUR
    then = live.CoingeckoFeed(FakeCg(clock)).candles([NEW], since, now)
    clock["t"] = T0 + 400 * HOUR                                        # the newest 1000 candles now start after `since`
    feed = live.CoingeckoFeed(FakeCg(clock))
    later, at_the_end = feed.candles([NEW], since, now), feed.candles([NEW], since, T0 + live.MAX_RUN_HOURS * HOUR)
    assert then.ts.min() == since and then.ts.max() == now - HOUR and then.reset_index(drop=True).equals(later.reset_index(drop=True))
    assert at_the_end.ts.min() == since and at_the_end[at_the_end.ts < now].reset_index(drop=True).equals(then.reset_index(drop=True))
    out = live.evaluate(rule, pools, then, T0, now, COSTS)
    assert out["trades"] and out == live.evaluate(rule, pools, later, T0, now, COSTS)


def test_h13_9_a_rule_that_needs_more_history_than_the_warm_up_is_refused(client, example):
    def with_window(w, timeframe="1h", **universe):
        cond = {**example["entry"]["conditions"][0], "window": w}
        return {**example, "timeframe": timeframe, "universe": {**example["universe"], **universe},
                "entry": {**example["entry"], "conditions": [cond]}}

    assert live.warmup_problem(parse(example)) is None and live.warmup_problem(parse(with_window(150, "4h"))) is None
    for rule in (with_window(900), with_window(250, "4h"), with_window(24, min_pool_age_hours=1000), with_window(24, max_pool_age_hours=1000)):
        sid = client.post("/api/studies", json={}).json()["id"]
        assert client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": rule}).status_code == 200
        refused = client.post(f"/api/studies/{sid}/runs", json={"duration_hours": 24})
        assert refused.status_code == 422 and "paper run" in refused.json()["detail"]["message"]
        assert listed(client, sid) == []


def test_h13_10_a_live_run_watches_the_pools_trading_today(db_path, chain, example, clock):
    cg = FakeCg(clock, [listed_pool(NEW, "orca", "NEW / SOL"), listed_pool("SomeOtherDex1", "not-in-the-rule", "X / Y")])
    c = TestClient(create_app(FIXTURES_DIR, db_path, chain, llm=None, feed=live.CoingeckoFeed(cg), now=lambda: clock["t"]))
    sid = c.post("/api/studies", json={}).json()["id"]
    c.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example})
    assert NEW not in set(SNAP.pools.address)
    run = start(c, sid, hours=72)
    assert run["feed"] == "coingecko" and run["pools"] == 1
    assert cg.filters == {"dexes": ",".join(example["universe"]["dexes"]), "sort": "h24_volume_usd_desc", "h24_volume_usd_min": 5000,
                          "pool_created_hour_min": None, "pool_created_hour_max": None}     # 24 h old by the end of a 72 h run: no lower bound
    clock["t"] = T0 + 60 * HOUR
    trades = c.get(f"/api/runs/{listed(c, sid)[0]['id']}").json()["trades"]
    assert trades and all((t["pool"], t["name"], t["dex"]) == (NEW, "NEW / SOL", "orca") for t in trades)   # metadata stored with the run
    assert all(t["fees"] == pytest.approx(2 * 0.003 * t["notional_usd"], rel=0.2) for t in trades if not t["open"])


def test_h13_10_the_pick_falls_back_to_the_snapshot(example, clock):
    rule = parse(example)
    for feed in (live.CoingeckoFeed(FakeCg(clock, fail=True)), live.ReplayFeed(SNAP, T0)):
        pools = live.pick(feed, SNAP, rule, 24)
        assert [p["address"] for p in pools] == live.pick_pools(SNAP, rule) and all(p["dex"] and p["fee"] > 0 for p in pools)


def test_h13_10_a_run_stored_before_the_pool_metadata_still_ticks(client, study, example, clock, db_path):
    start(client, study)
    with sqlite3.connect(db_path) as db:                                # a row as production has them today
        assert db.execute("UPDATE runs SET pools_meta_json = NULL").rowcount == 1
    clock["t"] = T0 + 48 * HOUR
    assert listed(client, study)[0]["balance_usd"] == pytest.approx(1000 + direct(example, 48).net_pnl)
