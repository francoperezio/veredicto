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
# 2026-11-27), file gs_quant/timeseries/econometrics.py, for the Veredicto project.
# Changes: only the integer-window code path is kept (windows are counted in closed bars);
# the Window/ramp helper, the Marquee API, DataContext and calendars are removed; functions return
# a series aligned to the input index. Every value at index t uses observations up to t only.
"""X1 · risk metrics."""
import math

import numpy as np
import pandas as pd

DAYS_PER_YEAR = 365          # crypto trades every day (the original uses 252 business days)
HOURS_PER_YEAR = 8760


def returns(series: pd.Series, obs: int = 1) -> pd.Series:
    """Simple returns over `obs` observations: X_t / X_{t-obs} - 1."""
    if series.size < 1:
        return series
    return series / series.shift(obs) - 1


def annualize(x: pd.Series, factor: int = DAYS_PER_YEAR) -> pd.Series:
    """Y_t = X_t * sqrt(F). The original infers F from the index; here F is explicit."""
    return x * math.sqrt(factor)


def volatility(x: pd.Series, w: int | None = None, annualization_factor: int = DAYS_PER_YEAR,
               from_prices: bool = True) -> pd.Series:
    """Rolling annualized volatility in percent, as the original: std of simple returns * sqrt(F) * 100."""
    if x.size < 1:
        return x
    ret = returns(x) if from_prices else x
    vol = ret.rolling(w or len(x), 0).std()
    return vol * math.sqrt(annualization_factor) * 100


def max_drawdown(x: pd.Series, w: int | None = None) -> pd.Series:
    """Rolling maximum peak-to-trough drawdown, as a negative fraction."""
    w = w or len(x)
    rolling_max = x.rolling(w, 0).max()
    return (x / rolling_max - 1).rolling(w, 0).min()


def beta(x: pd.Series, b: pd.Series, w: int | None = None, prices: bool = True) -> pd.Series:
    """Rolling beta of x against benchmark b: cov(x, b) / var(b) of their returns."""
    w = w or len(x)
    ret_series = returns(x) if prices else x
    ret_benchmark = returns(b) if prices else b
    cov = ret_series.rolling(w, 0).cov(ret_benchmark)
    result = cov / ret_benchmark.rolling(w, 0).var()
    result.iloc[0:3] = np.nan   # initial values may be extreme when the sample is small
    return result


def sharpe_ratio(daily_returns: pd.Series, factor: int = DAYS_PER_YEAR) -> float:
    """REWRITTEN for Veredicto (see README): mean / std of the returns, times sqrt(factor)."""
    sd = daily_returns.std()
    if not sd or np.isnan(sd):
        return 0.0
    return float(daily_returns.mean() / sd * math.sqrt(factor))
