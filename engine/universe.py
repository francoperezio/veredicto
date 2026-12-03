"""Point-in-time universe.

A Panel puts every pool on a regular bar grid. Bars without trades carry the last close and zero
volume. Everything here answers "what was knowable at bar t" using data up to and including t:
a pool that died after t is still in the universe at t.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

HOUR = 3600
DEAD_SILENCE_DAYS = 30     # last traded bar older than this at the end of the sample
DEAD_FADE = 0.01           # or its last 7 active days fell below 1% of its peak 7-day volume
LIQUIDATION_DAYS = 7       # an open position in a pool silent this long is written to zero


@dataclass
class PoolSeries:
    """One pool on the grid. Index i of the arrays is bar start + i."""
    address: str
    dex: str
    fee: float
    start: int            # grid index of the pool's first candle
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray    # USD

    def __len__(self) -> int:
        return len(self.close)


@dataclass
class Panel:
    bar_seconds: int
    t0: int                   # timestamp of grid index 0
    n_bars: int               # the grid covers [t0, t0 + n_bars * bar_seconds)
    pools: list[PoolSeries]

    def ts(self, i):
        return self.t0 + np.asarray(i) * self.bar_seconds

    @property
    def bars_per_day(self) -> int:
        return 86400 // self.bar_seconds

    @classmethod
    def from_candles(cls, pools: pd.DataFrame, candles: pd.DataFrame, start_ts: int, end_ts: int,
                     bar_seconds: int = HOUR) -> "Panel":
        """Build the grid over [start_ts, end_ts). Candles are hourly; 4h bars are aggregated here."""
        t0 = start_ts // bar_seconds * bar_seconds
        n_bars = -(-(end_ts - t0) // bar_seconds)
        c = candles[(candles.ts >= t0) & (candles.ts < end_ts)]
        meta = pools.set_index("address")
        out = []
        for address, g in c.groupby("address", sort=True):
            if address not in meta.index:
                continue
            idx = ((g.ts.to_numpy() - t0) // bar_seconds).astype(np.int64)
            if bar_seconds != HOUR:
                agg = (pd.DataFrame({"i": idx, "open": g.open.to_numpy(), "high": g.high.to_numpy(),
                                     "low": g.low.to_numpy(), "close": g.close.to_numpy(),
                                     "volume": g.volume.to_numpy()})
                       .groupby("i").agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                                         close=("close", "last"), volume=("volume", "sum")))
                idx, o, h, lo, cl, v = (agg.index.to_numpy(), agg.open.to_numpy(), agg.high.to_numpy(),
                                        agg.low.to_numpy(), agg.close.to_numpy(), agg.volume.to_numpy())
            else:
                o, h, lo, cl, v = (g.open.to_numpy(), g.high.to_numpy(), g.low.to_numpy(),
                                   g.close.to_numpy(), g.volume.to_numpy())
            start, n = int(idx[0]), int(n_bars - idx[0])
            rel = idx - start
            close = np.full(n, np.nan)
            close[rel] = cl
            close = pd.Series(close).ffill().to_numpy(copy=True)   # silent bars carry the last close
            volume = np.zeros(n)
            volume[rel] = v
            op, hi, low = close.copy(), close.copy(), close.copy()
            prev = np.concatenate([[cl[0]], close[:-1]])
            silent = np.ones(n, bool)
            silent[rel] = False
            op[rel], hi[rel], low[rel] = o, h, lo
            op[silent] = hi[silent] = low[silent] = close[silent] = prev[silent]
            out.append(PoolSeries(address, str(meta.at[address, "dex"]), float(meta.at[address, "fee"]),
                                  start, op, hi, low, close, volume))
        return cls(bar_seconds, int(t0), int(n_bars), out)

    @classmethod
    def from_snapshot(cls, snap, start_ts: int | None = None, end_ts: int | None = None,
                      bar_seconds: int = HOUR) -> "Panel":
        return cls.from_candles(snap.pools, snap.candles, start_ts or snap.start_ts, end_ts or snap.end_ts, bar_seconds)

    def dead_at_end(self) -> np.ndarray:
        """True for pools that are dead at the end of the sample. Uses the whole history on purpose:
        it labels pools for the report and for test T5, it is never an input to a trading decision."""
        return np.array([is_dead_at_end(p, self.n_bars, self.bars_per_day) for p in self.pools])


def rolling_sum(x: np.ndarray, w: int) -> np.ndarray:
    """Sum of the last w values up to and including each index."""
    c = np.cumsum(np.concatenate([[0.0], x]))
    i = np.arange(1, len(x) + 1)
    return c[i] - c[np.maximum(i - w, 0)]


def volume_24h(p: PoolSeries, bars_per_day: int) -> np.ndarray:
    """USD volume of the 24 hours ending at each bar (inclusive). Point-in-time proxy for liquidity."""
    return rolling_sum(p.volume, bars_per_day)


def in_universe(p: PoolSeries, bars_per_day: int, min_volume_24h_usd: float = 0.0,
                min_age_hours: float = 0.0, max_age_hours: float | None = None) -> np.ndarray:
    """Mask over the pool's bars: was it in the universe at bar t, knowing only data up to t?"""
    v24 = volume_24h(p, bars_per_day)
    age_hours = np.arange(len(p)) * (24 / bars_per_day)
    mask = (v24 > 0) & (v24 >= min_volume_24h_usd) & (age_hours >= min_age_hours)
    if max_age_hours is not None:
        mask &= age_hours <= max_age_hours
    return mask


def is_dead_at_end(p: PoolSeries, n_bars: int, bars_per_day: int) -> bool:
    traded = np.flatnonzero(p.volume > 0)
    if len(traded) == 0:
        return True
    last = traded[-1]
    if (len(p) - 1 - last) > DEAD_SILENCE_DAYS * bars_per_day:
        return True
    week = rolling_sum(p.volume, 7 * bars_per_day)
    return bool(week[last] < DEAD_FADE * week.max())
