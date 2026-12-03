"""H4 · split, counters, tests T1 to T6 and the verdict."""
import dataclasses

import numpy as np
import pandas as pd
import pytest

from engine import simulate, store, verdict
from engine.tests import synthetic
from engine.universe import Panel
from engine.vendor.gs_quant import statistics as stat

pytestmark = pytest.mark.h4
HOUR = 3600
DAYS = 100
FAST = 100          # placebos in tests; the product default is 500


def _setup(rule=None, **market):
    pools, candles, t0, t1 = synthetic.market(n_bars=24 * DAYS, **market)
    panel = Panel.from_candles(pools, candles, t0, t1)
    prep = simulate.prepare(panel, rule or synthetic.rule())
    return prep, verdict.split(0, panel.n_bars, 24)


def _evaluate(rule=None, n_rules=1, n_placebos=FAST, **market):
    prep, (lo, cut, hi) = _setup(rule, **market)
    out = verdict.evaluate(prep, cut, hi, seed=1, n_rules=n_rules, n_placebos=n_placebos)
    return out, {t["id"]: t for t in out["tests"]}


@pytest.fixture(scope="module")
def planted():
    return _evaluate(planted=True, seed=7)


# --- H4.1 split ---------------------------------------------------------------------------------

def test_h4_1_split_is_70_30_without_overlap():
    lo, cut, hi = verdict.split(0, 24 * 100, 24)
    assert (lo, cut, hi) == (0, 24 * 70, 24 * 100)
    assert verdict.split(10, 10 + 24 * 180, 24)[1] == 10 + 24 * 126


def test_h4_1_exploration_never_touches_the_final_period():
    pools, candles, t0, t1 = synthetic.market(seed=7, n_bars=24 * DAYS, planted=True)
    cut_ts = t0 + 24 * 70 * HOUR
    scrambled = candles.copy()
    final = scrambled.ts >= cut_ts
    scrambled.loc[final, ["open", "high", "low", "close", "volume"]] *= 3.7
    outs = []
    for c in (candles, scrambled):
        prep = simulate.prepare(Panel.from_candles(pools, c, t0, t1), synthetic.rule())
        e = verdict.explore(prep, 0, 24 * 70)
        e["metrics"].pop("trades_in_dead_pools"), e["metrics"].pop("dead_pools_in_scope")   # labels, not decisions
        outs.append(verdict.dumps(e))
    assert outs[0] == outs[1]
    assert verdict.EXPLORATORY_LABEL in outs[0]


# --- H4.1 each test: one case built to pass, one built to fail ---------------------------------

def test_h4_1_t1_passes_with_planted_edge_and_fails_on_noise(planted):
    assert planted[1]["T1"]["passed"] and planted[1]["T1"]["interval_90"][0] > 0
    _, bad = _evaluate(planted=False, seed=7)
    assert not bad["T1"]["passed"] and bad["T1"]["interval_90"][0] <= 0


def test_h4_1_t2_fails_when_the_edge_is_smaller_than_twice_the_costs(planted):
    assert planted[1]["T2"]["passed"]
    out, bad = _evaluate(planted=True, seed=7, edge=0.0105, vol=0.0005, dead_share=0.0)
    assert out["metrics"]["period_return"] > 0, "profitable at normal costs"
    assert not bad["T2"]["passed"] and bad["T2"]["period_return"] < 0


def test_h4_1_t3_fails_when_the_edge_lasts_one_bar(planted):
    assert planted[1]["T3"]["passed"]
    out, bad = _evaluate(planted=True, seed=7, edge=0.03, edge_bars=1, vol=0.0005, dead_share=0.0)
    assert out["metrics"]["period_return"] > 0
    assert not bad["T3"]["passed"]


def test_h4_1_t4_fails_when_any_timing_would_have_worked(planted):
    assert planted[1]["T4"]["passed"] and planted[1]["T4"]["share_of_placebos_beaten"] == 1.0
    out, bad = _evaluate(planted=False, seed=7, drift=0.002, vol=0.005, dead_share=0.0)
    assert out["metrics"]["period_return"] > 0, "the rule makes money in a market that only goes up"
    assert not bad["T4"]["passed"] and bad["T4"]["conclusive"]


def test_h4_1_t5_fails_when_dead_pools_sink_the_result(planted):
    assert planted[1]["T5"]["passed"]
    assert "period_return_without_dead_pools" in planted[1]["T5"]
    long_hold = synthetic.rule(exit={"max_bars": 400})
    prep, (lo, cut, hi) = _setup(long_hold, planted=False, seed=4, dead_share=0.6)
    out = verdict.evaluate(prep, 24 * 20, hi, seed=1, n_placebos=20)      # a window where pools do die
    bad = {t["id"]: t for t in out["tests"]}
    assert out["metrics"]["forced_liquidations"] > 0
    assert not bad["T5"]["passed"] and bad["T5"]["period_return"] <= 0
    assert bad["T5"]["difference"] > 0, "without dead pools the same rule looks better"


def test_h4_1_t6_fails_when_buy_and_hold_wins(planted):
    assert planted[1]["T6"]["passed"]
    out, bad = _evaluate(planted=False, seed=7, drift=0.002, vol=0.005, dead_share=0.0)
    assert not bad["T6"]["passed"] and bad["T6"]["buy_and_hold_return"] > out["metrics"]["period_return"] > bad["T6"]["usd_return"]


def test_h4_1_insufficient_data_with_few_trades():
    out, _ = _evaluate(planted=True, seed=7, n_pools=3, spike_prob=0.004)
    assert 0 < out["metrics"]["trades"] < 30
    assert out["verdict"] == "insufficient_data" and "minimum is 30" in out["reasons"][0]


def test_h4_1_insufficient_data_when_t4_is_not_conclusive():
    out, t = _evaluate(planted=True, seed=7, n_rules=20, n_placebos=100)
    assert not t["T4"]["conclusive"] and out["verdict"] == "insufficient_data"


def test_h4_1_more_rules_tried_raise_the_bar():
    _, one = _evaluate(planted=False, seed=7, n_rules=1, n_placebos=400)
    _, ten = _evaluate(planted=False, seed=7, n_rules=10, n_placebos=400)
    assert ten["T4"]["percentile"] > one["T4"]["percentile"]
    assert ten["T4"]["placebo_threshold"] >= one["T4"]["placebo_threshold"]


# --- H4.2 same report, byte for byte -----------------------------------------------------------

def test_h4_2_report_is_byte_identical():
    outs = []
    for _ in range(2):
        pools, candles, t0, t1 = synthetic.market(seed=7, n_bars=24 * DAYS, planted=True)
        panel = Panel.from_candles(pools, candles, t0, t1)
        outs.append(verdict.dumps(verdict.judge(panel, synthetic.rule(), "snap", seed=3, n_placebos=50)))
    assert outs[0] == outs[1]
    other_seed = verdict.dumps(verdict.judge(panel, synthetic.rule(), "snap", seed=4, n_placebos=50))
    assert other_seed != outs[0]


# --- H4.3 counters ---------------------------------------------------------------------------

def test_h4_3_counters_and_hourly_limit():
    db = store.connect(":memory:")
    sid = store.create_study(db, "s")
    a, b = "a" * 64, "b" * 64
    store.record_exploration(db, sid, a, now=1000)
    assert store.record_exploration(db, sid, a, now=1001)["rules_tried"] == 1
    c = store.record_exploration(db, sid, b, now=1002)
    assert (c["runs"], c["rules_tried"]) == (3, 2)
    assert store.counters(db, sid, frozen_rule_sha256="c" * 64)["rules_tried"] == 3
    for i in range(27):
        store.record_exploration(db, sid, a, now=1003 + i)
    with pytest.raises(store.LimitReached):
        store.record_exploration(db, sid, a, now=1100)
    assert store.counters(db, sid)["runs"] == 30, "the rejected call is not counted"
    assert store.record_exploration(db, sid, a, now=1000 + 3601 + 30)["runs"] == 31, "an hour later it runs again"


# --- H4.4 the final period runs once per fingerprint -------------------------------------------

def test_h4_4_final_period_runs_once():
    prep, (lo, cut, hi) = _setup(planted=True, seed=7)
    db = store.connect(":memory:")
    sid = store.create_study(db, "s")
    before = verdict.RUNS["final"]
    compute = lambda: verdict.dumps(verdict.evaluate(prep, cut, hi, seed=1, n_placebos=20))  # noqa: E731
    first = store.final_report(db, sid, "f" * 64, compute)
    second = store.final_report(db, sid, "f" * 64, compute)
    assert first == second and verdict.RUNS["final"] == before + 1
    assert store.get_study(db, sid)["status"] == "done"


# --- H4.5 X3 does not look ahead ---------------------------------------------------------------

@pytest.mark.parametrize("fn", [lambda x: stat.mean(x, 20), lambda x: stat.median(x, 20), lambda x: stat.std(x, 20),
                                lambda x: stat.var(x, 20), lambda x: stat.percentiles(x, 20),
                                lambda x: stat.zscores(x, 20), lambda x: stat.percentile(x, 25, 20)])
def test_h4_5_x3_does_not_look_ahead(fn):
    rng = np.random.default_rng(0)
    x = pd.Series(rng.normal(size=200))
    y = x.copy()
    y.iloc[120:] = rng.normal(size=80) * 50
    assert np.allclose(fn(x).iloc[:120], fn(y).iloc[:120], equal_nan=True)


# --- H4.6 the verdict discriminates ------------------------------------------------------------

def test_h4_6_planted_signal_holds(planted):
    out, tests = planted
    assert out["verdict"] == "holds", out["reasons"]
    assert all(t["passed"] for t in tests.values()) and len(tests) == 6
    assert out["metrics"]["trades"] >= 30


def test_h4_6_random_rule_does_not_hold():
    prep, (lo, cut, hi) = _setup(planted=True, seed=7)
    not_holding = 0
    for seed in range(20):
        rng = np.random.default_rng(1000 + seed)
        random_signals = [rng.random(len(p)) < 0.01 for p in prep.pools]
        out = verdict.evaluate(dataclasses.replace(prep, signals=random_signals), cut, hi, seed=seed, n_placebos=FAST)
        not_holding += out["verdict"] in ("does_not_hold", "insufficient_data")
    assert not_holding >= 19, not_holding


def test_h4_6_placebo_handles_short_lived_pools():
    n = 24 * 30
    three_days = synthetic.pool_candles("three_days", np.ones(72), np.full(72, 1000.0), start_bar=100)
    five_bars = synthetic.pool_candles("five_bars", np.ones(5), np.full(5, 1000.0), start_bar=n - 5)
    long_one = synthetic.pool_candles("long", np.ones(n), np.full(n, 1000.0))
    pools = synthetic.pools_frame(["three_days", "five_bars", "long"])
    panel = Panel.from_candles(pools, pd.concat([three_days, five_bars, long_one]), synthetic.T0, synthetic.T0 + 172 * HOUR)
    prep = simulate.prepare(panel, synthetic.rule())
    by = {p.address: i for i, p in enumerate(prep.pools)}
    sig = [np.zeros(len(p), bool) for p in prep.pools]
    sig[by["three_days"]][[3, 10, 11]] = True
    prep = dataclasses.replace(prep, signals=sig)
    assert verdict.placebo_min_shift(72, 24) == 18 and verdict.placebo_min_shift(24 * 100, 24) == 14 * 24
    rng = np.random.default_rng(0)
    for _ in range(200):
        shifted, excluded = verdict.placebo_signals(prep, 0, panel.n_bars, rng)
        s = shifted[by["three_days"]]
        assert s.sum() == 3, "signals per pool are conserved"
        first = int(np.flatnonzero(s)[0])
        shift = min((int(i) - 3) % 72 for i in np.flatnonzero(s))
        assert 18 <= shift <= 72 - 18 or first != 3
        assert not np.array_equal(s, sig[by["three_days"]])
    # the 5-bar pool: in a window where it has 5 bars it is left out and counted
    panel2 = Panel.from_candles(pools, pd.concat([three_days, five_bars, long_one]), synthetic.T0, synthetic.T0 + n * HOUR)
    prep2 = simulate.prepare(panel2, synthetic.rule())
    _, excluded = verdict.placebo_signals(prep2, 0, n, np.random.default_rng(0))
    assert excluded == 1


def test_h4_2_cli_output_is_byte_identical():
    """The documented command, run twice on the fixtures snapshot, prints the same bytes."""
    import subprocess
    import sys

    from engine.config import ROOT

    cmd = [sys.executable, "-m", "engine.verdict", "--rule", "examples/volume_spike.json", "--path", "fixtures", "--seed", "1", "--placebos", "100"]
    a = subprocess.run(cmd, cwd=ROOT, capture_output=True, check=True).stdout
    b = subprocess.run(cmd, cwd=ROOT, capture_output=True, check=True).stdout
    assert a == b and len(a) > 500
