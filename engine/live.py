"""Paper runs: a rule followed bar by bar on prices that keep arriving. Real prices, simulated money.

A run's state is a pure function of (rule, start time, candles up to now): every tick rebuilds the panel
and runs the same simulation as the backtest over [start, last closed bar). Nothing incremental is kept,
so a missed tick loses nothing and a repeated one changes nothing. Only closed bars are ever fed.
"""
from typing import Protocol

from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd

from engine import simulate
from engine.rule import Rule
from engine.universe import HOUR, Panel

MAX_POOLS = 40              # one CoinGecko call per pool per tick
WARMUP = 1000 * HOUR        # history before the start, for the indicators: what one OHLCV call returns
REPLAY_DAYS = 30            # stretch at the end of the snapshot that the replay feed plays as if live
COLUMNS = ["address", "ts", "open", "high", "low", "close", "volume"]


class Feed(Protocol):
    name: str

    def candles(self, addresses: list[str], since_ts: int, until_ts: int) -> pd.DataFrame:
        """Hourly candles that opened at or after since_ts and closed by until_ts. Columns as in a snapshot."""


class CoingeckoFeed:
    name = "coingecko"

    def __init__(self, cg):
        self.cg, self._seen = cg, {}

    def candles(self, addresses, since_ts, until_ts):
        hour, rows = until_ts // HOUR, []

        def fetch(a):
            try:
                return a, self.cg.ohlcv(a, limit=1000)
            except httpx.HTTPStatusError:                   # a pool the API no longer serves: it goes silent, the rest go on
                return a, []

        stale = [a for a in addresses if self._seen.get(a, (None,))[0] != hour]   # runs that watch the same pool share the call within an hour
        with ThreadPoolExecutor(8) as pool:                 # one call per pool takes about a second: in a row, 40 pools make a reader wait
            for a, candles in pool.map(fetch, stale):
                self._seen[a] = (hour, candles)
        for a in addresses:
            rows += [[a, int(c[0]), *map(float, c[1:6])] for c in self._seen[a][1]
                     if since_ts <= c[0] and c[0] + HOUR <= until_ts]         # drops the bar still forming
        return pd.DataFrame(rows, columns=COLUMNS).sort_values(["address", "ts"])       # the API answers newest first


class ReplayFeed:
    """The last REPLAY_DAYS of a snapshot played as if they were happening now. For tests and the offline demo.

    Snapshot time is shifted by whole days so that its end lands REPLAY_DAYS after `anchor_now`. `speed`
    only drives `clock`, which the service uses as its time source: at 3600 an hour passes every second.
    """
    # ponytail: past the snapshot's end the replay goes silent, and a restart re-anchors it (running offline
    # runs are then recomputed over another stretch). Persist the anchor if the offline demo has to survive restarts.
    name = "replay"

    def __init__(self, snap, anchor_now: int, speed: float = 1):
        self.snap, self.anchor, self.speed = snap, int(anchor_now), speed
        self.offset = (self.anchor - (snap.end_ts - REPLAY_DAYS * 86400)) // 86400 * 86400

    def clock(self, wall: float) -> int:
        return int(self.anchor + (wall - self.anchor) * self.speed)

    def candles(self, addresses, since_ts, until_ts):
        c = self.snap.candles
        ts = c.ts + self.offset
        return c[c.address.isin(addresses) & (ts >= since_ts) & (ts + HOUR <= until_ts)].assign(ts=ts)[COLUMNS]


def pick_pools(snap, rule: Rule, limit: int = MAX_POOLS) -> list[str]:
    """The pools a run watches: the rule's DEXes, traded in the snapshot's last 7 days, top by that volume."""
    # ponytail: pools born after the snapshot are not watched; the upgrade is a discovery call (megafilter) per tick
    recent = snap.candles[snap.candles.ts >= snap.end_ts - 7 * 86400].groupby("address").volume.sum()
    dexes = snap.pools.set_index("address").dex
    recent = recent[(recent > 0) & dexes.reindex(recent.index).isin(rule.universe.dexes)]
    return [a for _, a in sorted(zip(-recent.to_numpy(), recent.index))[:limit]]


def window(rule: Rule, started_at: int, now: int) -> tuple[int, int]:
    """[first bar open, end of the last closed bar) of a run, on the rule's bar grid."""
    bs = rule.bar_seconds
    return -(-started_at // bs) * bs, now // bs * bs


def evaluate(rule: Rule, pools: pd.DataFrame, candles: pd.DataFrame, started_at: int, now: int,
             costs: simulate.Costs = simulate.Costs()) -> dict:
    """Where the run stands at `now`. The rule's own period belongs to the backtest and is ignored here:
    the period of a run is [started_at, now). Candles before started_at only warm the indicators up.

    The simulation closes what is still open at the last bar (`end_of_period`); those trades are flagged
    `open`: marked to market, net of the cost of selling now."""
    # ponytail: pool age (min/max_pool_age_hours) counts from the pool's first candle inside the warm-up,
    # so a pool reads at most ~41 days old; fetch the pool's creation time if a rule needs older or exact ages
    lo_ts, hi_ts = window(rule, started_at, now)
    capital = rule.sizing.notional_usd * rule.sizing.max_open_positions
    out = {"capital_usd": capital, "balance_usd": capital, "trades": [], "equity": [], "skipped": {},
           "open_positions": 0, "last_bar_ts": None}
    if hi_ts <= lo_ts:
        return out
    candles = candles[candles.ts < hi_ts]
    panel = Panel.from_candles(pools, candles, min(int(candles.ts.min()) if len(candles) else lo_ts, lo_ts), hi_ts, rule.bar_seconds)
    lo = (lo_ts - panel.t0) // rule.bar_seconds
    r = simulate.run(simulate.prepare(panel, rule), lo, panel.n_bars, costs)
    names = dict(zip(pools.address, pools.name))
    keep = ("pool", "dex", "entry_ts", "exit_ts", "entry_price", "exit_price", "notional_usd", "net_pnl", "reason")
    trades = [{**{k: getattr(t, k) for k in keep}, "name": names.get(t.pool, ""), "open": t.reason == "end_of_period"} for t in r.trades]
    return {**out, "balance_usd": capital + r.net_pnl, "trades": trades, "skipped": r.skipped,
            "equity": [[int(panel.ts(lo + i)), capital + float(e)] for i, e in enumerate(r.equity)],
            "open_positions": sum(t["open"] for t in trades), "last_bar_ts": hi_ts - rule.bar_seconds}
