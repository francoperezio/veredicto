"""The landing's result card: a rule's result in money, and one real pool's candles with the rule's trades on them.

Built from trades as plain dicts, so the same card serves a stored report (the example, final period) and a
fresh exploratory run (what a visitor types, development period).
"""
from collections import defaultdict

from engine.universe import Panel

WINDOW_BARS = 96      # candles shown: four days of hourly bars
PAD_BARS = 4          # air before the first entry


def _sig(x: float) -> float:
    return float(f"{float(x):.6g}")


def pool_view(panel: Panel, trades: list[dict], names: dict) -> dict | None:
    """The pool the rule traded most, and the stretch of it that holds the most trades."""
    by_pool = defaultdict(list)
    for t in trades:
        by_pool[t["pool"]].append(t)
    if not by_pool:
        return None
    address = max(by_pool, key=lambda a: (len(by_pool[a]), a))
    p = next(x for x in panel.pools if x.address == address)
    mine = sorted(by_pool[address], key=lambda t: t["entry_ts"])
    bar = lambda ts: int((ts - panel.t0) // panel.bar_seconds) - p.start   # noqa: E731
    best, start = -1, 0
    for t in mine:                       # each window opens just before one entry
        a = max(bar(t["entry_ts"]) - PAD_BARS, 0)
        n = sum(a <= bar(x["entry_ts"]) and bar(x["exit_ts"]) < a + WINDOW_BARS for x in mine)
        if n > best:
            best, start = n, a
    end = min(start + WINDOW_BARS, len(p))
    start = max(end - WINDOW_BARS, 0)
    shown = [t for t in mine if start <= bar(t["entry_ts"]) and bar(t["exit_ts"]) < end]
    return {
        "address": address, "name": names.get(address, address[:8]), "dex": p.dex,
        "dead": bool(mine[0]["dead_pool"]), "trades": len(mine), "net_pnl_usd": sum(t["net_pnl"] for t in mine),
        "bar_seconds": panel.bar_seconds, "t0": int(panel.ts(p.start + start)),
        "candles": [[_sig(p.open[i]), _sig(p.high[i]), _sig(p.low[i]), _sig(p.close[i])] for i in range(start, end)],
        "marks": [{"entry": bar(t["entry_ts"]) - start, "exit": bar(t["exit_ts"]) - start,
                   "entry_price": _sig(t["entry_price"]), "exit_price": _sig(t["exit_price"]),
                   "net_pnl_usd": round(t["net_pnl"], 2), "reason": t["reason"]} for t in shown],
    }


def card(panel: Panel, trades: list[dict], metrics: dict, capital_usd: float, period: dict, names: dict, kind: str) -> dict:
    """kind: "verdict" (final period of a frozen rule) or "exploratory" (development period)."""
    losses = sum(t["net_pnl"] for t in trades if t["net_pnl"] < 0)
    dead_losses = sum(t["net_pnl"] for t in trades if t["net_pnl"] < 0 and t["dead_pool"])
    return {
        "kind": kind, "period": period, "capital_usd": capital_usd,
        "net_pnl_usd": round(metrics["net_pnl_usd"], 2), "period_return": metrics["period_return"],
        "trades": metrics["trades"], "win_rate": metrics["win_rate"], "days": metrics["days"],
        "pools_traded": len({t["pool"] for t in trades}),
        "share_of_losses_from_dead_pools": dead_losses / losses if losses else 0.0,
        "pool": pool_view(panel, trades, names),
    }
