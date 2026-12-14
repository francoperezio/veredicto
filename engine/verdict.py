"""Time split, exploration, tests T1 to T6 and the verdict. All computed by code, no language model.

    python -m engine.verdict --rule examples/volume_spike.json --path fixtures --seed 1
"""
import argparse
import dataclasses
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from engine import report as full_report
from engine import simulate
from engine.config import ROOT
from engine.rule import Rule, parse
from engine.simulate import Costs, Prepared, Result
from engine.universe import Panel, in_universe
from engine.vendor.gs_quant import econometrics as eco
from engine.vendor.gs_quant import statistics as stat

DEV_SHARE = 0.70
MIN_TRADES = 30
ALPHA = 0.05
MAX_N = 20
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_BLOCK_DAYS = 7
PLACEBOS = 500
PLACEBO_MIN_BARS = 8
PLACEBO_MIN_SHARE = 0.25
PLACEBO_MIN_CAP_DAYS = 14
USD_RATE = 0.04
EXPLORATORY_LABEL = "exploratory, not valid as a verdict"

RUNS = {"final": 0}     # how many times the final period was actually computed in this process


def engine_version() -> str:
    """Fingerprint of the engine's own source: it changes when the code that computes results changes,
    and it is the same on a deployment without git (the hosted build used to report "unknown")."""
    h = hashlib.sha256()
    for f in sorted((ROOT / "engine").rglob("*.py")):
        if "tests" not in f.parts:
            h.update(f.relative_to(ROOT).as_posix().encode() + b"\0" + f.read_bytes())
    return "e" + h.hexdigest()[:7]


def split(lo: int, hi: int, bars_per_day: int) -> tuple[int, int, int]:
    """Development is the first 70% of the period's whole days, final the rest. Returns (lo, cut, hi)."""
    days = (hi - lo) // bars_per_day
    cut = lo + int(round(days * DEV_SHARE)) * bars_per_day
    return lo, cut, hi


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def metrics(r: Result) -> dict:
    daily = pd.Series(r.daily_pnl() / r.capital)
    days = max(len(daily), 1)
    period_return = r.net_pnl / r.capital
    curve = pd.Series(r.capital + r.equity)
    wins = [t for t in r.trades if t.net_pnl > 0]
    return {
        "trades": len(r.trades),
        "days": days,
        "net_pnl_usd": r.net_pnl,
        "period_return": period_return,
        "annual_return": annualize_return(period_return, days),
        "sharpe": eco.sharpe_ratio(daily),
        "max_drawdown": float(eco.max_drawdown(curve).iloc[-1]) if len(curve) else 0.0,
        "win_rate": len(wins) / len(r.trades) if r.trades else 0.0,
        "median_trade_usd": float(stat.median(pd.Series([t.net_pnl for t in r.trades])).iloc[-1]) if r.trades else 0.0,
        "costs_usd": {"fees": sum(t.fees for t in r.trades), "impact": sum(t.impact for t in r.trades),
                      "network": sum(t.network for t in r.trades)},
        "gross_pnl_usd": sum(t.price_pnl for t in r.trades),
        "forced_liquidation_usd": sum(t.forced_loss for t in r.trades),
        "forced_liquidations": sum(t.reason == "forced_liquidation" for t in r.trades),
        "trades_in_dead_pools": sum(t.dead_pool for t in r.trades),
        "size_capped_trades": sum(t.size_capped for t in r.trades),
        "exits": {k: sum(t.reason == k for t in r.trades) for k in sorted({t.reason for t in r.trades})},
        "skipped_signals": dict(sorted(r.skipped.items())),
        "pools_in_scope": r.pools_in_scope,
        "dead_pools_in_scope": r.dead_pools_in_scope,
    }


def annualize_return(period_return: float, days: int) -> float:
    if period_return <= -1:
        return -1.0
    return float((1 + period_return) ** (365 / max(days, 1)) - 1)


def explore(prep: Prepared, lo: int, cut: int, costs: Costs = Costs(), names: dict | None = None) -> dict:
    """Exploratory run on the development period only. Never touches a bar at or after `cut`.
    With `names`, the answer also carries the most traded pools with their candles and the rule's trades on them."""
    r = simulate.run(prep, lo, cut, costs)
    step = prep.panel.bars_per_day
    pools = {}
    if names is not None:
        import dataclasses
        from engine import preview                     # here, not at the top: preview is a view over this module's results
        pools = {"pools": preview.pool_views(prep.panel, [dataclasses.asdict(t) for t in r.trades], names)}
    from engine import diagnose
    return {
        **pools,
        "diagnosis": diagnose.findings(r.trades, prep.rule, names),
        "label": EXPLORATORY_LABEL,
        "period": {"from": _iso(prep.panel.ts(lo)), "to": _iso(prep.panel.ts(cut))},
        "metrics": metrics(r),
        "equity_curve": [{"ts": int(prep.panel.ts(lo + i)), "net_pnl_usd": float(r.equity[i])}
                         for i in range(step - 1, len(r.equity), step)],      # G1, one point per day
    }


# --- the tests -------------------------------------------------------------------------------

def t1_bootstrap(r: Result, seed: int, with_band: bool = False):
    """Annual net return with a 90% interval: circular block bootstrap (7-day blocks) of the daily PnL.
    with_band also returns the 5th and 95th percentile of the resampled cumulative paths, day by day (chart G1)."""
    d = r.daily_pnl()
    n = len(d)
    rng = np.random.default_rng(seed)
    blocks = -(-n // BOOTSTRAP_BLOCK_DAYS)
    starts = rng.integers(0, n, (BOOTSTRAP_RESAMPLES, blocks))
    idx = (starts[:, :, None] + np.arange(BOOTSTRAP_BLOCK_DAYS)) % n
    paths = d[idx.reshape(BOOTSTRAP_RESAMPLES, -1)[:, :n]]
    sums = paths.sum(axis=1) / r.capital
    annual = np.where(sums > -1, (1 + np.maximum(sums, -0.999999)) ** (365 / n) - 1, -1.0)
    low, high = float(stat.percentile(pd.Series(annual), 5)), float(stat.percentile(pd.Series(annual), 95))
    point = annualize_return(r.net_pnl / r.capital, n)
    out = {"id": "T1", "name": "net result with uncertainty", "passed": bool(low > 0),
           "annual_return": point, "interval_90": [low, high], "resamples": BOOTSTRAP_RESAMPLES,
           "block_days": BOOTSTRAP_BLOCK_DAYS}
    return (out, np.percentile(np.cumsum(paths, axis=1) / r.capital, [5, 95], axis=0)) if with_band else out


def placebo_signals(prep: Prepared, lo: int, hi: int, rng: np.random.Generator) -> tuple[list[np.ndarray], int]:
    """Shift each pool's signals circularly inside its own bars of [lo, hi), by a random offset of at
    least 25% of its life there (that minimum never above 14 days). Signals per pool are conserved.
    Pools with fewer than 8 bars are left out. Returns (signals, pools left out)."""
    per_day = prep.panel.bars_per_day
    out, excluded = [], 0
    for p, sig in zip(prep.pools, prep.signals):
        a, b = max(lo - p.start, 0), min(hi - p.start, len(p))
        shifted = np.zeros(len(sig), bool)
        n = b - a
        if n > 0:
            if n < PLACEBO_MIN_BARS:
                excluded += 1
            else:
                k = placebo_min_shift(n, per_day)
                shifted[a:b] = np.roll(sig[a:b], int(rng.integers(k, n - k + 1)))
        out.append(shifted)
    return out, excluded


def placebo_min_shift(n_bars: int, bars_per_day: int) -> int:
    return min(math.ceil(PLACEBO_MIN_SHARE * n_bars), PLACEBO_MIN_CAP_DAYS * bars_per_day)


def t4_placebo(prep: Prepared, lo: int, hi: int, real: Result, seed: int, n_rules: int, costs: Costs,
               n_placebos: int, with_sharpes: bool = False):
    # ponytail: placebos run one after another in Python; parallelize if a verdict takes too long
    rng = np.random.default_rng(seed + 4)
    n = max(1, min(n_rules, MAX_N))
    level = 1 - ALPHA / n
    sharpes, excluded = [], 0
    for _ in range(n_placebos):
        sigs, excluded = placebo_signals(prep, lo, hi, rng)
        pr = simulate.run(prep, lo, hi, costs, signals=sigs)
        sharpes.append(eco.sharpe_ratio(pd.Series(pr.daily_pnl() / pr.capital)))
    real_sharpe = eco.sharpe_ratio(pd.Series(real.daily_pnl() / real.capital))
    conclusive = ALPHA / n >= 1 / n_placebos
    threshold = float(stat.percentile(pd.Series(sharpes), level * 100))
    out = {"id": "T4", "name": "placebo", "passed": bool(conclusive and real_sharpe > threshold),
           "conclusive": bool(conclusive), "sharpe": real_sharpe, "placebo_threshold": threshold,
           "percentile": level, "n_rules": n, "placebos": n_placebos,
           "placebo_sharpe_median": float(np.median(sharpes)), "pools_excluded_short_life": excluded,
           "share_of_placebos_beaten": float(np.mean(np.array(sharpes) < real_sharpe))}
    return (out, sharpes) if with_sharpes else out


def buy_and_hold(prep: Prepared, lo: int, hi: int) -> tuple[float, int]:
    """Equal-weight buy and hold of every pool that enters the rule's universe during [lo, hi): bought at
    the open of the bar after it first qualifies, held to the end. No costs (generous to the benchmark)."""
    u, per_day, rets = prep.rule.universe, prep.panel.bars_per_day, []
    for p in prep.pools:
        a, b = max(lo - p.start, 0), min(hi - p.start, len(p))
        if b - a < 2:
            continue
        ok = np.flatnonzero(in_universe(p, per_day, u.min_volume_24h_usd, u.min_pool_age_hours, u.max_pool_age_hours)[a:b - 1])
        if len(ok):
            rets.append(p.close[b - 1] / p.open[a + ok[0] + 1] - 1)
    return (float(np.mean(rets)) if rets else 0.0), len(rets)


def evaluate(prep: Prepared, lo: int, hi: int, *, seed: int, n_rules: int = 1, costs: Costs = Costs(),
             n_placebos: int = PLACEBOS, min_trades: int = MIN_TRADES, usd_rate: float = USD_RATE,
             names: dict | None = None, sol=None, cost_quality: dict | None = None) -> dict:
    """Run the final period [lo, hi) once and compute T1 to T6, the verdict and the full report data."""
    RUNS["final"] += 1
    real = simulate.run(prep, lo, hi, costs)
    m = metrics(real)
    days, ret = m["days"], m["period_return"]

    t1, band = t1_bootstrap(real, seed, with_band=True)
    r2 = simulate.run(prep, lo, hi, costs.scaled(2))
    t2 = {"id": "T2", "name": "costs x2", "passed": bool(r2.net_pnl > 0), "period_return": r2.net_pnl / r2.capital}
    r3 = simulate.run(prep, lo, hi, costs.delayed(1))
    t3 = {"id": "T3", "name": "one bar of delay", "passed": bool(r3.net_pnl > 0),
          "period_return": r3.net_pnl / r3.capital, "trades": len(r3.trades)}
    t4, sharpes = t4_placebo(prep, lo, hi, real, seed, n_rules, costs, n_placebos, with_sharpes=True)
    r5 = simulate.run(prep, lo, hi, costs, exclude_dead=True)
    t5 = {"id": "T5", "name": "survivorship", "passed": bool(ret > 0), "period_return": ret,
          "period_return_without_dead_pools": r5.net_pnl / r5.capital,
          "difference": r5.net_pnl / r5.capital - ret, "dead_pools": real.dead_pools_in_scope}
    bh, bh_pools = buy_and_hold(prep, lo, hi)
    usd = usd_rate * days / 365
    t6 = {"id": "T6", "name": "against benchmarks", "passed": bool(ret > bh and ret > usd), "period_return": ret,
          "buy_and_hold_return": bh, "buy_and_hold_pools": bh_pools, "usd_return": usd, "usd_annual_rate": usd_rate}
    tests = [t1, t2, t3, t4, t5, t6]

    reasons = []
    if m["trades"] < min_trades:
        verdict = "insufficient_data"
        reasons.append(f"{m['trades']} trades in the final period, minimum is {min_trades}")
    elif not t4["conclusive"]:
        verdict = "insufficient_data"
        reasons.append(f"T4 is not conclusive: {n_placebos} placebos cannot resolve the level required for N={t4['n_rules']}")
    elif all(t["passed"] for t in tests):
        verdict = "holds"
    else:
        verdict = "does_not_hold"
        reasons = [f"{t['id']} failed ({t['name']})" for t in tests if not t["passed"]]
    p = prep.panel
    more = full_report.detail(prep, lo, hi, real, tests, band, sharpes, usd_rate, names, sol, cost_quality)
    m.update(more.pop("metrics_extra"))
    return {"verdict": verdict, "reasons": reasons, "tests": tests, "metrics": m, "min_trades": min_trades,
            "final_period": {"from": _iso(p.ts(lo)), "to": _iso(p.ts(hi))}, "costs": dataclasses.asdict(costs),
            "note": "Holding on past data does not guarantee future results.", **more}


def judge(panel: Panel, rule: Rule, snapshot_id: str, seed: int, n_rules: int = 1, runs: int = 0, **kw) -> dict:
    """The whole report for a rule: split its period, run the final 30% once, attach the metadata."""
    lo, cut, hi = split(*simulate.period_bars(panel, rule), panel.bars_per_day)
    prep = simulate.prepare(panel, rule)
    out = evaluate(prep, cut, hi, seed=seed, n_rules=n_rules, **kw)
    return {"version": "report.v2", "rule": rule.model_dump(by_alias=True), "rule_sha256": rule.sha256(),
            "snapshot": snapshot_id, "engine": engine_version(), "seed": seed,
            "development_period": {"from": _iso(panel.ts(lo)), "to": _iso(panel.ts(cut))},
            "exploratory_runs": runs, "rules_tried": n_rules, **out}


def dumps(report: dict) -> str:
    return json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_plain)


def _plain(o):
    if isinstance(o, (np.floating, np.integer, np.bool_)):
        return o.item()
    if dataclasses.is_dataclass(o):
        return dataclasses.asdict(o)
    raise TypeError(type(o))


if __name__ == "__main__":
    from engine import snapshot

    ap = argparse.ArgumentParser()
    ap.add_argument("--rule", required=True)
    ap.add_argument("--path", default="fixtures")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--placebos", type=int, default=PLACEBOS)
    a = ap.parse_args()
    rule = parse(json.loads(Path(a.rule).read_text()))
    from engine import costs_validation

    snap = snapshot.load(Path(a.path))
    panel = Panel.from_snapshot(snap, bar_seconds=rule.bar_seconds)
    quality = costs_validation.load(Path(a.path))
    print(dumps(judge(panel, rule, snap.id, a.seed, n_placebos=a.placebos, costs=Costs(impact_y=quality["y_used"]),
                      names=dict(zip(snap.pools.address, snap.pools.name)), sol=snap.sol, cost_quality=quality)))
