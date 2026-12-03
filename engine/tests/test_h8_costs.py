"""H8.1 · the impact model against real trades."""
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from engine import costs_validation as cv
from engine.config import FIXTURES_DIR

pytestmark = pytest.mark.h8


def _samples(true_y: float, pools=5, per_pool=80, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(pools):
        usd = rng.uniform(60, 4000, per_pool)
        unit = 0.4 * np.sqrt(usd / 2e5)
        out.append(pd.DataFrame({"ts": np.arange(per_pool), "usd": usd, "real": true_y * unit + rng.normal(0, 1e-4, per_pool), "unit": unit}))
    return out


def test_h8_1_underestimate_raises_y():
    out = cv.measure(_samples(2.0))
    assert out["status"] == "validated" and out["trades"] == 400
    assert out["y_fit"] == pytest.approx(2.0, rel=0.05) and out["y_used"] == out["y_fit"]
    assert out["error"] == pytest.approx(1.0, rel=0.1) and "underestimated" in out["summary"]
    lo, hi = out["error_range"]
    assert lo <= out["error"] <= hi or abs(hi - lo) < 0.2


def test_h8_1_overestimate_keeps_y():
    out = cv.measure(_samples(0.3))
    assert out["y_fit"] == pytest.approx(0.3, rel=0.1) and out["y_used"] == 1.0 and "overestimated" in out["summary"]


def test_h8_1_fewer_than_200_trades_is_not_validated():
    out = cv.measure(_samples(2.0, pools=2, per_pool=50))
    assert out["status"] == "not_validated" and out["y_used"] == 1.0 and "not validated" in out["summary"]
    assert cv.measure([])["status"] == "not_validated"


def test_h8_1_real_impact_is_the_move_from_the_previous_trade():
    raw = [{"attributes": {"kind": k, "block_timestamp": f"2026-12-03T10:0{i}:00Z", "block_number": i, "volume_in_usd": "500",
                           "price_to_in_usd": str(p), "price_from_in_usd": str(p)}} for i, (k, p) in enumerate([("buy", 1.0), ("buy", 1.01), ("sell", 1.0)])]
    trades = cv.parse_trades(list(reversed(raw)))          # the API gives newest first
    assert list(trades.side) == [1, 1, -1] and list(trades.price) == [1.0, 1.01, 1.0]
    hour = 1796292000
    state = pd.DataFrame({"volume_24h": [1e5], "sigma_daily": [0.5]}, index=[hour])
    s = cv.pool_sample(trades.assign(ts=hour + 60), state)
    assert list(s.real.round(6)) == [0.01, round(-(1.0 / 1.01 - 1), 6)]
    assert s.unit.iloc[0] == pytest.approx(0.5 * np.sqrt(500 / 1e5))


def test_h8_1_model_matches_the_engine():
    """sigma and volume come from candles that closed before the trade, as in the simulator."""
    candles = [[1796000400 + 3600 * i, 1, 1, 1, 1 + 0.01 * (i % 3), 1000.0] for i in range(40)]
    st = cv.hourly_state(candles)
    assert st["volume_24h"].iloc[30] == 24000.0 and np.isnan(st["volume_24h"].iloc[10])
    r = pd.Series([c[4] for c in candles]).pct_change()
    assert st["sigma_daily"].iloc[30] == pytest.approx(r.iloc[6:30].std(ddof=0) * np.sqrt(24))


@pytest.mark.live
def test_h8_1_validator_runs_on_real_trades(tmp_path):
    from engine.cg import Coingecko

    path = tmp_path / "snap"
    shutil.copytree(FIXTURES_DIR, path)
    out = cv.run(Coingecko(), path, n_pools=12)
    assert out == json.loads((path / cv.FILE).read_text())
    assert out["pools_sampled"] == 12 and out["status"] in ("validated", "not_validated") and out["summary"]
    if out["status"] == "validated":
        assert out["trades"] >= 200 and out["y_used"] >= 1.0
