# Copyright 2018 Goldman Sachs.
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#   http://www.apache.org/licenses/LICENSE-2.0
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
#
# MODIFIED. Extracted from gs-quant (https://github.com/goldmansachs/gs-quant, commit 0e3cc8e,
# 2026-11-27), file gs_quant/timeseries/technicals.py, for the Veredicto project.
# Changes: only the integer-window code path is kept (windows are counted in closed bars);
# the Window/ramp helper, the Marquee API, DataContext and calendars are removed; functions return
# a series aligned to the input index. Every value at index t uses observations up to t only.
"""X2 · technical indicators."""
import pandas as pd


def moving_average(x: pd.Series, w: int) -> pd.Series:
    if x.empty:
        return pd.Series(dtype=float)
    return x.rolling(w, 0).mean()


def smoothed_moving_average(x: pd.Series, w: int) -> pd.Series:
    """Wilder smoothing, seeded with the simple average of the first w values (index w onwards)."""
    means = x.rolling(w, 0).mean().iloc[w:]
    if means.size < 1:
        return pd.Series(dtype=float)
    x = x.iloc[w:]
    values = x.to_numpy(dtype=float).copy()
    out = values * 0
    out[0] = means.iloc[0]
    for i in range(1, len(values)):
        out[i] = ((w - 1) * out[i - 1] + values[i]) / w
    return pd.Series(out, index=x.index)


def relative_strength_index(x: pd.Series, w: int = 14) -> pd.Series:
    """RSI from 0 to 100. NaN until there are w + 1 changes, aligned to the input index."""
    change = x.diff(1).iloc[1:]
    gains, losses = change.clip(lower=0), (-change).clip(lower=0)
    avg_gains, avg_losses = smoothed_moving_average(gains, w), smoothed_moving_average(losses, w)
    if avg_gains.empty:
        return pd.Series(float("nan"), index=x.index)
    rs = avg_gains / avg_losses
    rsi = 100 - (100 / (1 + rs))
    rsi[avg_losses == 0] = 100
    return rsi.reindex(x.index)


def exponential_moving_average(x: pd.Series, beta: float = 0.75) -> pd.Series:
    return x.ewm(alpha=1 - beta, adjust=False).mean()


def exponential_moving_average_n(x: pd.Series, span: int) -> pd.Series:
    """EMA by span, the form the original uses inside macd."""
    return x.ewm(adjust=False, span=span).mean()


def macd(x: pd.Series, m: int = 12, n: int = 26, s: int = 1) -> pd.Series:
    """EMA(m) - EMA(n), smoothed with EMA(s). With s = 1 it is the MACD line; with s = 9, the signal."""
    a = x.ewm(adjust=False, span=m).mean()
    b = x.ewm(adjust=False, span=n).mean()
    return (a - b).ewm(adjust=False, span=s).mean()


def bollinger_bands(x: pd.Series, w: int, k: float = 2) -> pd.DataFrame:
    """Lower and upper band: moving average -/+ k rolling standard deviations."""
    avg = moving_average(x, w)
    sigma = x.rolling(w, 0).std()
    return pd.concat([avg - k * sigma, avg + k * sigma], axis=1)
