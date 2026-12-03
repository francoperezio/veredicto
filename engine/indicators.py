"""Indicators. Every value at bar t uses candles up to and including t. NaN means not enough history."""
import numpy as np
import pandas as pd

from engine.universe import PoolSeries
from engine.vendor.gs_quant import technicals as tx


def _lag(x: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if w < len(x):
        out[w:] = x[:-w]
    return out


def bar_returns(close: np.ndarray) -> np.ndarray:
    return close / _lag(close, 1) - 1


def compute(p: PoolSeries, indicator: str, window: int, params: dict | None = None) -> np.ndarray:
    params = params or {}
    c, v = p.close, p.volume
    s = pd.Series
    if indicator == "return":
        return c / _lag(c, window) - 1
    if indicator == "volume_ratio":           # this bar against the average of the previous `window` bars
        prev_mean = s(v).shift(1).rolling(window).mean().to_numpy()
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(prev_mean > 0, v / prev_mean, np.nan)
    if indicator == "range_pct":
        hi = s(p.high).rolling(window).max().to_numpy()
        lo = s(p.low).rolling(window).min().to_numpy()
        return (hi - lo) / _lag(c, window)
    if indicator == "drawdown_from_high":
        return c / s(p.high).rolling(window).max().to_numpy() - 1
    if indicator == "volatility":
        return s(bar_returns(c)).rolling(window).std().to_numpy()
    if indicator == "volume_usd_window":
        return s(v).rolling(window).sum().to_numpy()
    if indicator == "age_bars":
        return np.arange(len(c), dtype=float)
    if indicator == "rsi":
        return tx.relative_strength_index(s(c), window).to_numpy()
    if indicator == "ma_cross":               # fast / slow - 1: above 0 means the fast average is on top
        fast, slow = int(params.get("fast", 7)), int(params.get("slow", 25))
        if params.get("type", "simple") == "exponential":
            f, sl = tx.exponential_moving_average_n(s(c), fast), tx.exponential_moving_average_n(s(c), slow)
        else:
            f, sl = tx.moving_average(s(c), fast), tx.moving_average(s(c), slow)
        out = (f / sl - 1).to_numpy(copy=True)
        out[:slow - 1] = np.nan
        return out
    if indicator == "macd":                   # histogram (MACD line - signal line) over the close
        fast, slow, signal = int(params.get("fast", 12)), int(params.get("slow", 26)), int(params.get("signal", 9))
        out = ((tx.macd(s(c), fast, slow, 1) - tx.macd(s(c), fast, slow, signal)) / s(c)).to_numpy(copy=True)
        out[:slow + signal - 2] = np.nan
        return out
    if indicator == "bollinger":              # position inside the bands: 0 = lower band, 1 = upper band
        bands = tx.bollinger_bands(s(c), window, float(params.get("deviations", 2)))
        lower, upper = bands.iloc[:, 0].to_numpy(), bands.iloc[:, 1].to_numpy()
        with np.errstate(divide="ignore", invalid="ignore"):
            out = np.where(upper > lower, (c - lower) / (upper - lower), np.nan)
        out[:window - 1] = np.nan
        return out
    raise ValueError(f"unknown indicator {indicator}")


_OPS = {">": np.greater, "<": np.less, ">=": np.greater_equal, "<=": np.less_equal}


def entry_signal(p: PoolSeries, entry) -> np.ndarray:
    """Boolean mask over the pool's bars: do the entry conditions hold at the close of bar t?"""
    masks = []
    for cond in entry.conditions:
        x = compute(p, cond.indicator, cond.window, cond.params)
        with np.errstate(invalid="ignore"):
            masks.append(_OPS[cond.operator](x, cond.value) & ~np.isnan(x))
    return np.logical_and.reduce(masks) if entry.logic == "all" else np.logical_or.reduce(masks)
