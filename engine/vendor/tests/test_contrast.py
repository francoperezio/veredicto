"""Contrast: every extracted function against the original gs-quant, tolerance 1e-9.

Needs gs-quant installed, which the product never imports: run with `make contrast`.
"""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("gs_quant")

from gs_quant.timeseries import econometrics as g_eco  # noqa: E402
from gs_quant.timeseries import statistics as g_stat  # noqa: E402
from gs_quant.timeseries import technicals as g_tech  # noqa: E402
from gs_quant.timeseries.helper import Window  # noqa: E402

from engine.vendor.gs_quant import econometrics as eco  # noqa: E402
from engine.vendor.gs_quant import statistics as stat  # noqa: E402
from engine.vendor.gs_quant import technicals as tech  # noqa: E402

pytestmark = pytest.mark.contrast
TOL = 1e-9
W = 20


def _series(seed, n=260):
    idx = pd.date_range("2026-01-01", periods=n, freq="D")
    return pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.03, n))), index=idx)


X, B = _series(1), _series(2)


def same(ours, theirs):
    """Equal on the index the original returns (it trims a ramp at the start in some functions)."""
    theirs = theirs.dropna()
    mine = ours.reindex(theirs.index)
    assert len(theirs) > 50
    assert np.allclose(mine.to_numpy(float), theirs.to_numpy(float), rtol=0, atol=TOL), (mine - theirs).abs().max()


# --- X1 (H3.4) ------------------------------------------------------------------------------

@pytest.mark.h3
def test_h3_4_x1_returns():
    same(eco.returns(X), g_eco.returns(X))
    same(eco.returns(X, 5), g_eco.returns(X, 5))


@pytest.mark.h3
def test_h3_4_x1_volatility():
    same(eco.volatility(X, W, 365), g_eco.volatility(X, Window(W, 0), annualization_factor=365))
    same(eco.volatility(X, W, 252), g_eco.volatility(X, Window(W, 0)))   # the original infers 252 on daily data


@pytest.mark.h3
def test_h3_4_x1_annualize():
    r = eco.returns(X).dropna()
    same(eco.annualize(r, 252), g_eco.annualize(r))


@pytest.mark.h3
def test_h3_4_x1_max_drawdown():
    same(eco.max_drawdown(X, W), g_eco.max_drawdown(X, Window(W, 0)))
    same(eco.max_drawdown(X), g_eco.max_drawdown(X))


@pytest.mark.h3
def test_h3_4_x1_beta():
    same(eco.beta(X, B, W), g_eco.beta(X, B, Window(W, 0)))


# --- X3 (H4.5) ------------------------------------------------------------------------------

@pytest.mark.h4
@pytest.mark.parametrize("name", ["mean", "median", "std", "var"])
def test_h4_5_x3_rolling(name):
    same(getattr(stat, name)(X, W), getattr(g_stat, name)(X, Window(W, 0)))


@pytest.mark.h4
def test_h4_5_x3_cov():
    same(stat.cov(X, B, W), g_stat.cov(X, B, Window(W, 0)))


@pytest.mark.h4
def test_h4_5_x3_percentile():
    assert abs(stat.percentile(X, 90) - g_stat.percentile(X, 90)) < TOL
    same(stat.percentile(X, 25, W), g_stat.percentile(X, 25, Window(W, 0)))


@pytest.mark.h4
def test_h4_5_x3_percentiles():
    same(stat.percentiles(X, W), g_stat.percentiles(X, w=Window(W, 0)))


@pytest.mark.h4
def test_h4_5_x3_zscores():
    same(stat.zscores(X), g_stat.zscores(X))
    same(stat.zscores(X, W), g_stat.zscores(X, Window(W, 0)))


@pytest.mark.h4
def test_h4_5_x3_winsorize():
    same(stat.winsorize(X, 1.5), g_stat.winsorize(X, 1.5))


# --- X2 (H5.2) ------------------------------------------------------------------------------

@pytest.mark.h5
def test_h5_2_x2_moving_average():
    same(tech.moving_average(X, W), g_tech.moving_average(X, Window(W, 0)))


@pytest.mark.h5
def test_h5_2_x2_rsi():
    same(tech.relative_strength_index(X, 14), g_tech.relative_strength_index(X, 14))


@pytest.mark.h5
def test_h5_2_x2_exponential_moving_average():
    same(tech.exponential_moving_average(X, 0.9), g_tech.exponential_moving_average(X, 0.9))


@pytest.mark.h5
def test_h5_2_x2_macd():
    same(tech.macd(X, 12, 26, 1), g_tech.macd(X, 12, 26, 1))
    same(tech.macd(X, 12, 26, 9), g_tech.macd(X, 12, 26, 9))


@pytest.mark.h5
def test_h5_2_x2_bollinger():
    ours, theirs = tech.bollinger_bands(X, W, 2), g_tech.bollinger_bands(X, Window(W, 0), 2)
    same(ours.iloc[:, 0], theirs.iloc[:, 0])
    same(ours.iloc[:, 1], theirs.iloc[:, 1])


# --- X4 (H9.2) ------------------------------------------------------------------------------

@pytest.mark.h9
@pytest.mark.parametrize("window", [0, 5, 24])
def test_h9_2_x4_event_windows(window):
    from gs_quant.timeseries._event_study.event_study_frame import build_event_study_frame

    from engine.vendor.gs_quant import event_study as x4

    locs = [3, 40, 41, 120, 258]                      # near both edges and two overlapping events
    theirs = build_event_study_frame(X, [X.index[i] for i in locs], window=window)
    ours = x4.event_study_frame(X, locs, window).sort_values("date", kind="stable").reset_index(drop=True)
    assert len(ours) == len(theirs) > 0
    assert list(ours.date) == list(theirs.date)
    assert np.allclose(ours.value.to_numpy(float), theirs.value.to_numpy(float), rtol=0, atol=TOL)
    assert sorted(ours.date[ours.offset == 0]) == sorted(theirs.date[theirs.type_of_events.notna()])
