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
# 2026-11-27), file gs_quant/timeseries/statistics.py, for the Veredicto project.
# Changes: only the integer-window code path is kept (windows are counted in closed bars);
# the Window/ramp helper, the Marquee API, DataContext and calendars are removed; functions return
# a series aligned to the input index. Every value at index t uses observations up to t only.
"""X3 · supporting statistics."""
import numpy as np
import pandas as pd


def _w(x: pd.Series, w: int | None) -> int:
    return w or len(x)


def mean(x: pd.Series, w: int | None = None) -> pd.Series:
    return x.rolling(_w(x, w), 0).mean()


def median(x: pd.Series, w: int | None = None) -> pd.Series:
    return x.rolling(_w(x, w), 0).median()


def std(x: pd.Series, w: int | None = None) -> pd.Series:
    """Rolling unbiased standard deviation."""
    if x.empty:
        return x
    return x.rolling(_w(x, w), 0).std()


def var(x: pd.Series, w: int | None = None) -> pd.Series:
    return x.rolling(_w(x, w), 0).var()


def cov(x: pd.Series, y: pd.Series, w: int | None = None) -> pd.Series:
    return x.rolling(_w(x, w), 0).cov(y)


def percentile(x: pd.Series, n: float, w: int | None = None):
    """n-th percentile (0 to 100): a number over the whole series, or a rolling series with a window."""
    if not 0 <= n <= 100:
        raise ValueError("percentile must be in range [0, 100]")
    x = x.dropna()
    if x.size < 1:
        return x
    if w is None:
        return np.percentile(x.values, n)
    return x.rolling(w, 0).quantile(n / 100)


def percentiles(x: pd.Series, w: int | None = None) -> pd.Series:
    """Rolling percentile rank (0 to 100) of each value inside its own window, 'mean' kind for ties."""
    if x.empty:
        return x

    def rank(a: np.ndarray) -> float:
        v = a[-1]
        return ((a < v).sum() + (a <= v).sum()) * 50.0 / len(a)

    return x.rolling(_w(x, w), 0).apply(rank, raw=True)


def zscores(x: pd.Series, w: int | None = None) -> pd.Series:
    """Rolling z-score of each value against its own window (sample standard deviation)."""
    if x.size < 1:
        return x
    if not w:
        if x.size == 1:
            return pd.Series([0.0], index=x.index, dtype=float)
        clean = x.dropna()
        return ((clean - clean.mean()) / clean.std(ddof=1)).reindex(x.index)

    def z(a: np.ndarray) -> float:
        if a.size == 1:
            return 0.0
        return (a[-1] - a.mean()) / a.std(ddof=1)

    return x.rolling(w, 0).apply(z, raw=True)


def winsorize(x: pd.Series, limit: float = 2.5) -> pd.Series:
    """Cap values at mean +/- limit * std so the extremes do not dominate."""
    if x.size < 1:
        return x
    mu, sigma = x.mean(), x.std()
    return x.clip(lower=mu - sigma * limit, upper=mu + sigma * limit)
