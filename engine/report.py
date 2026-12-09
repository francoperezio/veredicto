"""The full report: sections 1 to 11 and the data behind charts G1 to G7.

Everything here is derived from the one final run and its tests; nothing re-runs the simulation.
The web app and the PNG renderer draw from this same JSON, so a chart cannot disagree with the report.
"""
from dataclasses import asdict

import numpy as np
import pandas as pd

from engine.simulate import Prepared, Result
from engine.universe import in_universe
from engine.vendor.gs_quant import econometrics as eco
from engine.vendor.gs_quant import event_study as x4

EVENT_WINDOW = 24     # bars before and after each signal in chart A11

# Section id -> the report keys it is made of ("a.b" reaches inside a dict). Order is the order on the page.
SECTIONS = [
    ("header", ["rule", "plain_text", "rule_sha256", "commitment", "snapshot", "engine", "seed", "final_period"]),
    ("verdict", ["verdict", "tests", "charts.G1"]),
    ("net_result", ["metrics"]),
    ("where_it_comes_from", ["charts.G4"]),
    ("survivorship", ["survivorship", "charts.G5"]),
    ("pool_map", ["charts.G2"]),
    ("worst_cases", ["worst", "charts.G6"]),
    ("cost_quality", ["cost_quality"]),
    ("attempts", ["exploratory_runs", "rules_tried", "attempts"]),
    ("data_and_limits", ["data_limits"]),
    ("data_attribution", ["data_attribution"]),
]
TABS = {"pools": ["G2", "G7"], "trades": ["G6"], "costs_and_survivorship": ["G4", "G5"], "verification": ["G3"]}
ATTRIBUTION = {"text": "Data provided by CoinGecko", "url": "https://www.coingecko.com/en/api",
               "detail": "Pool list, hourly candles and trades come from the CoinGecko API (onchain endpoints); the SOL price from its coins endpoint."}
LIMITATIONS = [
    "Pool liquidity is approximated by traded volume: there is no historical depth of the order book or of the pool reserves.",
    "Price impact comes from a square-root model, not from replaying each pool's curve.",
    "Candles are hourly. A stop and a target touched inside the same bar are resolved as the stop.",
    "The universe is the set of pools the data source lists today for the 10 DEX ids, including dead ones; a pool the source never listed is missing.",
    "A pool that goes silent for 7 days with an open position is liquidated at zero.",
    "Failed transactions, priority fees above the fixed network cost and MEV are not modelled.",
    "Test T4 raises its bar for up to 20 rules tried; past that the bar stays where it is.",
    "One period and one data source: holding here does not guarantee future results.",
]


def get(report: dict, key: str):
    for part in key.split("."):
        report = report.get(part) if isinstance(report, dict) else None
    return report


def missing_sections(report: dict) -> list[str]:
    """Sections with a key that is absent or empty."""
    empty = lambda v: v is None or (hasattr(v, "__len__") and len(v) == 0)
    return [name for name, keys in SECTIONS if any(empty(get(report, k)) for k in keys)]


def day_ends(r: Result) -> np.ndarray:
    """Offsets inside [lo, hi) of the last bar of each UTC day (the points of every daily series)."""
    day = (r.t0 + np.arange(r.lo, r.hi) * r.bar_seconds) // 86400
    return np.flatnonzero(np.diff(day, append=day[-1] + 1))


def buy_and_hold_curve(prep: Prepared, lo: int, hi: int, at: np.ndarray) -> np.ndarray:
    """Return of the equal-weight buy and hold of test T6 at each offset in `at`. Its last value at
    hi - 1 is the figure T6 compares against."""
    u, per_day = prep.rule.universe, prep.panel.bars_per_day
    total, n = np.zeros(len(at)), 0
    for p in prep.pools:
        a, b = max(lo - p.start, 0), min(hi - p.start, len(p))
        if b - a < 2:
            continue
        ok = np.flatnonzero(in_universe(p, per_day, u.min_volume_24h_usd, u.min_pool_age_hours, u.max_pool_age_hours)[a:b - 1])
        if not len(ok):
            continue
        e = a + ok[0] + 1
        i = lo + at - p.start
        total += np.where(i >= e, p.close[np.clip(i, 0, b - 1)] / p.open[e] - 1, 0.0)
        n += 1
    return total / n if n else total


def drawdown(r: Result) -> tuple[np.ndarray, int, int]:
    """Drawdown of the account at every bar, and the offsets of the worst point and of the peak before it."""
    curve = r.capital + r.equity
    peak = np.maximum.accumulate(curve)
    dd = curve / peak - 1
    worst = int(np.argmin(dd))
    return dd, worst, int(np.flatnonzero(curve[:worst + 1] == peak[worst])[-1])


def losing_streak(trades: list) -> dict:
    best = cur = {"trades": 0, "net_pnl_usd": 0.0, "from_ts": None, "to_ts": None}
    for t in sorted(trades, key=lambda t: (t.exit_ts, t.entry_ts, t.pool)):
        if t.net_pnl < 0:
            cur = {"trades": cur["trades"] + 1, "net_pnl_usd": cur["net_pnl_usd"] + t.net_pnl,
                   "from_ts": cur["from_ts"] or t.entry_ts, "to_ts": t.exit_ts}
            if cur["trades"] > best["trades"]:
                best = cur
        else:
            cur = {"trades": 0, "net_pnl_usd": 0.0, "from_ts": None, "to_ts": None}
    return best


def pool_rows(prep: Prepared, lo: int, hi: int, trades: list, names: dict | None = None) -> list[dict]:
    """Every pool with bars in [lo, hi): its volume there and the rule's result in it."""
    pnl, count = {}, {}
    for tr in trades:
        pnl[tr.pool] = pnl.get(tr.pool, 0.0) + tr.net_pnl
        count[tr.pool] = count.get(tr.pool, 0) + 1
    pools = []
    for k, p in enumerate(prep.pools):
        a, b = max(lo - p.start, 0), min(hi - p.start, len(p))
        if b > a:
            pools.append({"address": p.address, "name": (names or {}).get(p.address, ""), "dex": p.dex,
                          "volume_usd": float(p.volume[a:b].sum()), "net_pnl_usd": float(pnl.get(p.address, 0.0)),
                          "trades": count.get(p.address, 0), "dead": bool(prep.dead[k])})
    return pools


def trade_rows(prep: Prepared, trades: list) -> list[tuple]:
    """Each trade as (row, pool series, bar of the signal in it). The row adds what only the panel knows:
    the pool's age and its 24h volume at the signal."""
    panel = prep.panel
    where = {p.address: (k, p) for k, p in enumerate(prep.pools)}
    out = []
    for x in trades:
        k, p = where[x.pool]
        i = int((x.signal_ts - panel.t0) // panel.bar_seconds) - p.start
        out.append(({**asdict(x), "pool_age_hours": i * panel.bar_seconds / 3600, "pool_volume_24h_usd": float(prep.volume_24h[k][i])}, p, i))
    return out


def detail(prep: Prepared, lo: int, hi: int, real: Result, tests: list[dict], band: np.ndarray, placebo_sharpes: list[float],
           usd_rate: float, names: dict | None = None, sol: pd.DataFrame | None = None, cost_quality: dict | None = None) -> dict:
    """Sections 3 to 11 and the chart data, from the final run `real` and its tests."""
    panel, cap, trades = prep.panel, real.capital, real.trades
    t = {x["id"]: x for x in tests}
    ends = day_ends(real)
    ts = [int(panel.ts(lo + i)) for i in ends]
    days = len(ends)
    daily = pd.Series(real.daily_pnl() / cap)

    # G1: equity with the bootstrap band, against the two benchmarks of T6
    bh = buy_and_hold_curve(prep, lo, hi, ends)
    g1 = {"unit": "return on capital", "final_return": real.net_pnl / cap,
          "points": [{"ts": ts[i], "strategy": float(real.equity[e] / cap), "low": max(float(band[0][i]), -1.0), "high": max(float(band[1][i]), -1.0),   # the account cannot lose more than its capital
          
                      "buy_and_hold": float(bh[i]), "usd": usd_rate * (i + 1) / 365} for i, e in enumerate(ends)]}

    # G2: every pool in scope, sized by its volume in the period and coloured by the rule's result in it
    pools = pool_rows(prep, lo, hi, trades, names)
    g2 = {"pools": pools, "pools_in_scope": len(pools), "net_pnl_usd": real.net_pnl}

    g3 = {"placebo_sharpes": [float(s) for s in placebo_sharpes], "real_sharpe": t["T4"]["sharpe"],
          "threshold": t["T4"]["placebo_threshold"], "percentile": t["T4"]["percentile"], "n_rules": t["T4"]["n_rules"]}

    parts = [("price result before costs", sum(x.price_pnl for x in trades)), ("pool fees", -sum(x.fees for x in trades)),
             ("price impact", -sum(x.impact for x in trades)), ("network cost", -sum(x.network for x in trades)),
             ("forced liquidations", sum(x.forced_loss for x in trades))]
    g4 = {"unit": "% of capital per year", "net_pnl_usd": real.net_pnl,
          "bars": [{"name": n, "usd": float(v), "annual_pct_of_capital": float(v / cap * 365 / days * 100)} for n, v in parts]}

    dead_trades = [x for x in trades if x.dead_pool]
    losses = -sum(x.net_pnl for x in trades if x.net_pnl < 0)
    survivorship = {"return_with_dead_pools": t["T5"]["period_return"],
                    "return_without_dead_pools": t["T5"]["period_return_without_dead_pools"],
                    "difference_points": t["T5"]["difference"] * 100, "dead_pools_in_scope": real.dead_pools_in_scope,
                    "dead_pools_traded": len({x.pool for x in dead_trades}), "trades_in_dead_pools": len(dead_trades),
                    "share_of_losses_from_dead_pools": float(-sum(x.net_pnl for x in dead_trades if x.net_pnl < 0) / losses) if losses else 0.0}
    g5 = {"unit": "return on capital", "bars": [{"name": "with dead pools", "value": survivorship["return_with_dead_pools"]},
                                                 {"name": "without dead pools", "value": survivorship["return_without_dead_pools"]}],
          "difference_points": survivorship["difference_points"]}

    dd, worst, peak = drawdown(real)
    starts = np.concatenate([[0], ends[:-1] + 1])
    g6 = {"unit": "fall from the previous peak", "points": [{"ts": ts[i], "drawdown": float(dd[s:e + 1].min())} for i, (s, e) in enumerate(zip(starts, ends))],
          "worst": {"value": float(dd[worst]), "peak_ts": int(panel.ts(lo + peak)), "trough_ts": int(panel.ts(lo + worst))}}

    by_loss = sorted(trades, key=lambda x: (x.net_pnl, x.entry_ts, x.pool))
    short = lambda x: {"pool": x.pool, "name": (names or {}).get(x.pool, ""), "dex": x.dex, "entry_ts": x.entry_ts, "exit_ts": x.exit_ts,
                       "net_pnl_usd": x.net_pnl, "reason": x.reason, "dead_pool": x.dead_pool}
    worst_cases = {"worst_trade": short(by_loss[0]) if trades else None, "losing_streak": losing_streak(trades),
                   "max_drawdown": g6["worst"], "largest_losses": [short(x) for x in by_loss[:5] if x.net_pnl < 0]}

    extra = {"volatility": float(daily.std() * np.sqrt(365)) if days > 1 else 0.0,
             "average_exposure": float(sum(x.notional_usd * x.bars_held for x in trades) / (cap * (hi - lo))),
             "capital_usd": cap, "beta_sol": None}
    if sol is not None and days > 3:
        account = pd.Series(cap + real.equity[ends], index=[x // 86400 * 86400 for x in ts])
        both = pd.concat([account, sol.set_index("ts")["close"]], axis=1, join="inner")
        if len(both) > 5:
            extra["beta_sol"] = float(eco.beta(both.iloc[:, 0], both.iloc[:, 1]).iloc[-1])

    # what the gallery needs and only the panel knows: the pool's state at each signal and the price around it (X4)
    rows, windows = [], []
    for row, p, i in trade_rows(prep, trades):
        rows.append(row)
        offsets, values = x4.event_window(p.close, i, EVENT_WINDOW)
        windows.append((offsets, values / p.close[i] - 1))
    event_study = {"window_bars": EVENT_WINDOW, "events": len(windows), "points": x4.average_path(windows, EVENT_WINDOW)}

    iso = lambda x: pd.Timestamp(x, unit="s", tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "metrics_extra": extra,
        "survivorship": survivorship,
        "worst": worst_cases,
        "cost_quality": cost_quality or {"status": "not_validated", "summary": "Cost model not validated."},
        "attempts": {"rules_tried": t["T4"]["n_rules"], "t4_percentile": t["T4"]["percentile"], "placebos": t["T4"]["placebos"],
                     "note": f"T4 compares the rule against the {t['T4']['percentile'] * 100:.2f} percentile of the placebos: "
                             f"the 95th, tightened for the {t['T4']['n_rules']} rule(s) tried in this study."},
        "data_limits": {"period": {"from": iso(panel.ts(lo)), "to": iso(panel.ts(hi))}, "pools": len(pools),
                        "dead_pools": real.dead_pools_in_scope, "bar": prep.rule.timeframe,
                        "approximations": ["liquidity by traded volume", "price impact by a square-root model", "pool fee by a per-DEX table"],
                        "limitations": LIMITATIONS},
        "data_attribution": ATTRIBUTION,
        "charts": {"G1": g1, "G2": g2, "G3": g3, "G4": g4, "G5": g5, "G6": g6,
                   "G7": {"note": "price of one pool with the rule's entries and exits; drawn from `trades` and the pool's candles"}},
        "trades": rows,
        "event_study": event_study,
        "tabs": TABS,
    }
