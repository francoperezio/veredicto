"""H3 · simulation engine."""
import dataclasses

import numpy as np
import pandas as pd
import pytest

from engine import simulate
from engine.simulate import Costs
from engine.tests import synthetic
from engine.universe import Panel

pytestmark = pytest.mark.h3
HOUR = 3600


def _panel(pools, candles, t0, t1):
    return Panel.from_candles(pools, candles, t0, t1)


def _strip(trades, drop=("dead_pool",)):
    return [{k: v for k, v in dataclasses.asdict(t).items() if k not in drop} for t in trades]


# --- H3.1 nothing after bar t changes a decision taken at t -----------------------------------

def test_h3_1_future_data_does_not_change_the_past():
    pools, candles, t0, t1 = synthetic.market(seed=5, n_pools=25, n_bars=24 * 60, planted=True)
    cut = 24 * 35
    cut_ts = t0 + cut * HOUR
    changed = candles.copy()
    rng = np.random.default_rng(1)
    fut = changed.ts > cut_ts
    changed.loc[fut, ["open", "high", "low", "close"]] *= rng.uniform(0.2, 5, (fut.sum(), 1))
    changed.loc[fut, "volume"] *= rng.uniform(0, 5, fut.sum())
    rule = synthetic.rule()
    a = simulate.prepare(_panel(pools, candles, t0, t1), rule)
    b = simulate.prepare(_panel(pools, changed, t0, t1), rule)
    # run only up to the cut: identical
    ra, rb = simulate.run(a, 0, cut + 1), simulate.run(b, 0, cut + 1)
    assert len(ra.trades) > 20
    assert _strip(ra.trades) == _strip(rb.trades)
    assert np.array_equal(ra.equity, rb.equity)
    # run the whole sample: every trade closed by the cut is identical
    fa = [t for t in _strip(simulate.run(a).trades) if t["exit_ts"] <= cut_ts]
    fb = [t for t in _strip(simulate.run(b).trades) if t["exit_ts"] <= cut_ts]
    assert fa == fb and len(fa) > 20


def test_h3_1_orders_execute_at_the_next_open():
    pools, candles, t0, t1 = synthetic.market(seed=5, n_pools=10, n_bars=24 * 30)
    r = simulate.run(simulate.prepare(_panel(pools, candles, t0, t1), synthetic.rule()))
    assert r.trades and all(t.entry_ts == t.signal_ts + HOUR for t in r.trades)
    r2 = simulate.run(simulate.prepare(_panel(pools, candles, t0, t1), synthetic.rule()), costs=Costs().delayed())
    assert all(t.entry_ts == t.signal_ts + 2 * HOUR for t in r2.trades)


# --- H3.2 a pool that dies with an open position is liquidated at zero ------------------------

def test_h3_2_forced_liquidation_when_pool_dies():
    n = 1000                                 # silent for more than 30 days by the end: dead
    vol = np.full(60, 1000.0)
    vol[48] = 20_000.0                       # the spike: signal at bar 48, entry at 49
    vol[51:] = 0.0                           # last trade at bar 50, then silence forever
    dying = synthetic.pool_candles("dying", np.ones(60), vol)
    alive = synthetic.pool_candles("alive", np.ones(n), np.full(n, 1000.0))
    pools = synthetic.pools_frame(["dying", "alive"])
    rule = synthetic.rule(exit={"max_bars": 300},
                          entry={"conditions": [{"indicator": "volume_ratio", "window": 5, "operator": ">", "value": 3}]})
    r = simulate.run(simulate.prepare(_panel(pools, pd.concat([dying, alive]), synthetic.T0, synthetic.T0 + n * HOUR), rule))
    assert len(r.trades) == 1
    t = r.trades[0]
    assert t.reason == "forced_liquidation" and t.dead_pool
    assert t.exit_ts == synthetic.T0 + (50 + 7 * 24) * HOUR
    assert t.forced_loss == -100 and t.price_pnl == 0
    assert np.isclose(t.net_pnl, -100 - 0.10)
    assert np.isclose(r.equity[-1], t.net_pnl)


# --- H3.3 same inputs, same bytes ------------------------------------------------------------

def test_h3_3_two_runs_are_byte_identical():
    outs = []
    for _ in range(2):
        pools, candles, t0, t1 = synthetic.market(seed=11, n_pools=20, n_bars=24 * 50)
        r = simulate.simulate(_panel(pools, candles, t0, t1), synthetic.rule())
        outs.append(simulate.dumps(r.to_dict()) + r.equity.tobytes().hex())
    assert outs[0] == outs[1] and len(outs[0]) > 1000


# --- H3.5 hand-computed case, cost decomposition, size cap, naive mode ------------------------

def _hand_case(volume=1_000_000.0, **sizing):
    closes = np.array([1, 1, 1, 1.1, 1.1, 1.2, 1.3] + [1.3] * 20)
    pools = synthetic.pools_frame(["p"], fee=0.0025)
    candles = synthetic.pool_candles("p", closes, np.full(len(closes), volume))
    size = {"notional_usd": 100, "max_open_positions": 1, "max_pct_bar_volume": 100, "cooldown_bars": 0, **sizing}
    rule = synthetic.rule(sizing=size, exit={"max_bars": 3},
                          entry={"conditions": [{"indicator": "return", "window": 1, "operator": ">", "value": 0.05}]})
    return simulate.prepare(_panel(pools, candles, synthetic.T0, synthetic.T0 + len(closes) * HOUR), rule)


def test_h3_5_hand_computed_trade():
    """Signal at bar 3 (+10%), buy at the open of bar 4 (1.1), time exit at the open of bar 7 (1.3)."""
    r = simulate.run(_hand_case(), costs=Costs(impact_y=0.0))
    assert len(r.trades) == 1 and r.skipped["pool_busy"] == 2
    t = r.trades[0]
    assert (t.entry_price, t.exit_price, t.reason, t.bars_held) == (1.1, 1.3, "time", 3)
    f = 0.0025
    tokens = 100 * (1 - f) / 1.1                       # fee paid on the way in
    expected = tokens * 1.3 * (1 - f) - 100 - 0.20     # fee on the way out, two network fees
    assert np.isclose(t.net_pnl, expected, atol=1e-12)
    assert np.isclose(t.price_pnl, 100 * (1.3 / 1.1 - 1))


def test_h3_5_costs_add_up_to_net_pnl():
    pools, candles, t0, t1 = synthetic.market(seed=2, n_pools=30, n_bars=24 * 60)
    rule = synthetic.rule(exit={"max_bars": 12, "stop_loss_pct": 5, "take_profit_pct": 8, "trailing_stop_pct": 6})
    r = simulate.run(simulate.prepare(_panel(pools, candles, t0, t1), rule))
    assert len(r.trades) > 50 and len({t.reason for t in r.trades}) >= 3
    for t in r.trades:
        assert np.isclose(t.price_pnl + t.forced_loss - t.fees - t.impact - t.network, t.net_pnl, atol=1e-9)
        assert t.impact > 0 and t.fees > 0
    assert np.isclose(r.equity[-1], r.net_pnl, atol=1e-6)
    assert np.isclose(r.daily_pnl().sum(), r.net_pnl, atol=1e-6)
    doubled = simulate.run(simulate.prepare(_panel(pools, candles, t0, t1), rule), costs=Costs().scaled(2))
    assert doubled.net_pnl < r.net_pnl


def test_h3_5_stop_wins_when_stop_and_take_profit_hit_the_same_bar():
    closes = np.array([1, 1, 1, 1.1, 1.1, 1.1, 1.1, 1.1])
    c = synthetic.pool_candles("p", closes, np.full(8, 1e6))
    c.loc[5, ["high", "low"]] = [1.3, 0.9]            # bar 5 touches both
    rule = synthetic.rule(exit={"max_bars": 20, "stop_loss_pct": 10, "take_profit_pct": 10},
                          entry={"conditions": [{"indicator": "return", "window": 1, "operator": ">", "value": 0.05}]})
    r = simulate.run(simulate.prepare(_panel(synthetic.pools_frame(["p"]), c, synthetic.T0, synthetic.T0 + 8 * HOUR), rule))
    assert r.trades[0].reason == "stop_loss" and np.isclose(r.trades[0].exit_price, 1.1 * 0.9)


def test_h3_5_size_is_capped_by_bar_volume():
    r = simulate.run(_hand_case(volume=1000.0, max_pct_bar_volume=1))
    t = r.trades[0]
    assert t.size_capped and np.isclose(t.notional_usd, 10.0)


def test_h3_5_position_limit_and_ranking():
    pools, candles, t0, t1 = synthetic.market(seed=2, n_pools=30, n_bars=24 * 30, spike_prob=0.05)
    size = {"notional_usd": 100, "max_open_positions": 2, "max_pct_bar_volume": 100, "cooldown_bars": 0}
    r = simulate.run(simulate.prepare(_panel(pools, candles, t0, t1), synthetic.rule(sizing=size)))
    assert r.skipped["position_limit"] > 0
    events = sorted([(t.entry_ts, 1) for t in r.trades] + [(t.exit_ts + (0 if t.reason == "time" else HOUR), -1) for t in r.trades])
    open_now = peak = 0
    for _, d in events:
        open_now += d
        peak = max(peak, open_now)
    assert peak <= 2


def test_h3_5_naive_mode_drops_dead_pools_and_costs():
    pools, candles, t0, t1 = synthetic.market(seed=4, n_pools=40, n_bars=24 * 90, dead_share=0.5)
    size = {"notional_usd": 100, "max_open_positions": 100, "max_pct_bar_volume": 100, "cooldown_bars": 0}
    panel, rule = _panel(pools, candles, t0, t1), synthetic.rule(exit={"max_bars": 400}, sizing=size)
    full, naive = simulate.simulate(panel, rule), simulate.simulate(panel, rule, mode="naive")
    assert any(t.reason == "forced_liquidation" for t in full.trades)
    assert naive.trades and not any(t.dead_pool for t in naive.trades)
    assert all(t.fees == 0 and t.impact == 0 and t.network == 0 for t in naive.trades)
    assert naive.dead_pools_in_scope == 0 and full.dead_pools_in_scope > 5
    # with no competition for slots the naive run is the full run minus dead pools and minus costs
    alive = [t for t in full.trades if not t.dead_pool]
    assert [(t.pool, t.entry_ts) for t in alive] == [(t.pool, t.entry_ts) for t in naive.trades]
    assert sum(t.net_pnl for t in full.trades if t.dead_pool) < 0
    assert naive.net_pnl > full.net_pnl


def test_h3_5_account_cannot_lose_more_than_its_capital():
    pools, candles, t0, t1 = synthetic.market(seed=3, n_pools=30, n_bars=24 * 60, spike_prob=0.05, drift=-0.02)
    r = simulate.run(simulate.prepare(_panel(pools, candles, t0, t1), synthetic.rule()))
    assert r.skipped["no_capital"] > 0
    assert -1.01 * r.capital <= r.net_pnl < -0.9 * r.capital      # the 1% is network fees of the last orders
    assert r.equity.min() >= -1.01 * r.capital


def test_h3_3_cli_output_is_byte_identical():
    """The documented command, run twice on the fixtures snapshot, prints the same bytes."""
    import subprocess
    import sys

    from engine.config import ROOT

    cmd = [sys.executable, "-m", "engine.simulate", "--rule", "examples/volume_spike.json", "--path", "fixtures"]
    a = subprocess.run(cmd, cwd=ROOT, capture_output=True, check=True).stdout
    b = subprocess.run(cmd, cwd=ROOT, capture_output=True, check=True).stdout
    assert a == b and len(a) > 500
