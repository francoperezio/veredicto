"""Paper runs: a rule followed bar by bar on prices that keep arriving. Real prices, simulated money.

A run's state is a pure function of (rule, start time, candles up to now): every tick rebuilds the panel
and runs the same simulation as the backtest over [start, last closed bar). Nothing incremental is kept,
so a missed tick loses nothing and a repeated one changes nothing. Only closed bars are ever fed.
"""
import logging
from typing import Protocol

from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd

from engine import simulate
from engine.fees import fee_for
from engine.rule import Rule
from engine.universe import HOUR, Panel

MAX_POOLS = 40              # one CoinGecko call per pool per tick
MAX_RUN_HOURS = 168
WARMUP = 800 * HOUR         # history before the start, for the indicators. Fixed: with the longest run it fits in one OHLCV call (1000 candles)
REPLAY_DAYS = 30            # stretch at the end of the snapshot that the replay feed plays as if live
COLUMNS = ["address", "ts", "open", "high", "low", "close", "volume"]
assert WARMUP // HOUR + MAX_RUN_HOURS < 1000
log = logging.getLogger("veredicto.live")


class Feed(Protocol):
    name: str

    def candles(self, addresses: list[str], since_ts: int, until_ts: int) -> pd.DataFrame:
        """Hourly candles that opened at or after since_ts and closed by until_ts. Columns as in a snapshot."""


class CoingeckoFeed:
    name = "coingecko"

    def __init__(self, cg):
        self.cg, self._seen = cg, {}

    def candles(self, addresses, since_ts, until_ts):
        rows = []

        def fetch(a):
            try:
                # anchored at the end of the window, never at "now": the 1000 candles up to until_ts always reach
                # past since_ts (WARMUP + MAX_RUN_HOURS < 1000), so the same window gives the same candles on any day
                return a, self.cg.ohlcv(a, limit=1000, before_timestamp=until_ts)
            except httpx.HTTPStatusError:                   # a pool the API no longer serves: it goes silent, the rest go on
                return a, []

        stale = [a for a in addresses if self._seen.get(a, (None,))[0] != until_ts]   # runs that watch the same pool share the call for a bar
        with ThreadPoolExecutor(8) as pool:                 # one call per pool takes about a second: in a row, 40 pools make a reader wait
            for a, candles in pool.map(fetch, stale):
                self._seen[a] = (until_ts, candles)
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
    # Offline and fallback only: on the live feed `pick` asks the API which pools trade today.
    recent = snap.candles[snap.candles.ts >= snap.end_ts - 7 * 86400].groupby("address").volume.sum()
    dexes = snap.pools.set_index("address").dex
    recent = recent[(recent > 0) & dexes.reindex(recent.index).isin(rule.universe.dexes)]
    return [a for _, a in sorted(zip(-recent.to_numpy(), recent.index))[:limit]]


def pick_live(cg, rule: Rule, hours: int, limit: int = MAX_POOLS) -> list[dict]:
    """The rule's DEXes today, top by 24h volume, from the API. The universe filters are point in time in the
    simulation; here they only leave out pools that cannot qualify at any bar of the run."""
    u, out = rule.universe, {}
    filters = dict(dexes=",".join(u.dexes), sort="h24_volume_usd_desc", h24_volume_usd_min=u.min_volume_24h_usd or None,
                   pool_created_hour_min=int(max(u.min_pool_age_hours - hours, 0)) or None,      # old enough before the run ends
                   pool_created_hour_max=u.max_pool_age_hours and int(u.max_pool_age_hours))
    for page in range(1, -(-limit // 20) + 1):          # 20 pools per page
        data = cg.megafilter(page=page, **filters)
        for p in data:
            a, dex = p["attributes"], p["relationships"]["dex"]["data"]["id"]
            if dex in u.dexes:
                out.setdefault(a["address"], {"address": a["address"], "dex": dex, "name": a.get("name") or "",
                                              "fee": fee_for(dex, a.get("pool_fee_percentage"))})
        if len(data) < 20:
            break
    return list(out.values())[:limit]


def pick(feed, snap, rule: Rule, hours: int) -> list[dict]:
    """What a run stores about the pools it watches: address, dex, name, fee. Chosen once, at the start.
    Live feed: today's pools from the API. Replay, or the API failing: the snapshot's."""
    if hasattr(feed, "cg"):
        try:
            return pick_live(feed.cg, rule, hours)
        except Exception as e:
            log.warning("live pool pick failed, using the snapshot's pools: %s", type(e).__name__)
    meta = snap.pools.set_index("address")
    return [{"address": a, "dex": str(meta.at[a, "dex"]), "name": str(meta.at[a, "name"]), "fee": float(meta.at[a, "fee"])}
            for a in pick_pools(snap, rule)]


def warmup_problem(rule: Rule) -> str | None:
    """Why WARMUP of history is not enough to follow this rule, or None. A run refuses to start rather than
    compute an indicator, or a pool's age, on history cut short."""
    bars, hours = WARMUP // rule.bar_seconds, WARMUP // HOUR
    for c in rule.entry.conditions:
        p = c.params or {}
        need = max(c.window, int(p.get("slow", 26)) + int(p.get("signal", 9))) + 1
        if c.indicator == "age_bars":
            need = int(c.value) + 1
        if need > bars:
            return (f"a paper run has {bars} bars of {rule.timeframe} history before its start, and '{c.indicator}' "
                    f"needs {need}: shorten its window or use the backtest")
    u = rule.universe
    if max(u.min_pool_age_hours, u.max_pool_age_hours or 0) > hours:
        return f"a paper run knows a pool's age only up to {hours} hours: lower the pool age limits or use the backtest"
    return None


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
    # ponytail: pool age (min/max_pool_age_hours) counts from the pool's first candle inside the warm-up, so an
    # older pool reads WARMUP old at the start (warmup_problem refuses rules that ask for more), and one that was
    # silent at the start of the warm-up reads younger than it is; use the pool's creation time if exact ages matter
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
    trades = [{**{k: getattr(t, k) for k in keep}, **{k: float(getattr(t, k)) for k in ("fees", "impact", "network")},   # the costs inside net_pnl
               "size_capped": bool(t.size_capped), "name": names.get(t.pool, ""), "open": t.reason == "end_of_period"} for t in r.trades]
    return {**out, "balance_usd": capital + r.net_pnl, "trades": trades, "skipped": r.skipped,
            "equity": [[int(panel.ts(lo + i)), capital + float(e)] for i, e in enumerate(r.equity)],
            "open_positions": sum(t["open"] for t in trades), "last_bar_ts": hi_ts - rule.bar_seconds}
