"""H1 · the Coingecko API gives us what the product promises. These hit the live API."""
import time

import pytest

from engine.cg import Coingecko

pytestmark = [pytest.mark.h1, pytest.mark.live]

ACTIVE_POOL = "AfrddTGYwCVEQB1gxCAhR8i48o6qtxYqksdVkeLudEhg"  # orca, high volume on 2026-12-03
DAY = 86400


@pytest.fixture(scope="module")
def cg():
    return Coingecko()


@pytest.fixture(scope="module")
def old_pools(cg):
    """Pools created 4 to 5 months ago, newest first: mostly dead ones."""
    return cg.megafilter(pool_created_hour_min=2880, pool_created_hour_max=3600, sort="pool_created_at_desc")


def test_h1_1_key_and_limits(cg):
    info = cg.key_info()
    assert info["rate_limit_request_per_minute"] >= 100
    assert info["current_remaining_monthly_calls"] > 50_000


def test_h1_1_megafilter_returns_dead_pools(old_pools):
    dead = [p for p in old_pools if float(p["attributes"]["volume_usd"]["h24"] or 0) == 0]
    assert len(dead) >= 5, "megafilter should list pools with zero 24h volume"


def test_h1_1_dead_pool_keeps_its_candle_history(cg, old_pools):
    now = int(time.time())
    for p in old_pools:
        if float(p["attributes"]["volume_usd"]["h24"] or 0) != 0:
            continue
        candles = cg.ohlcv(p["attributes"]["address"], "hour", before_timestamp=now - 60 * DAY)
        if len([c for c in candles if c[5] > 0]) >= 10:
            return
    pytest.fail("no dead pool returned at least 10 hourly candles older than 60 days")


def test_h1_1_second_and_minute_candles_go_back(cg):
    now = int(time.time())
    assert len(cg.ohlcv(ACTIVE_POOL, "second", before_timestamp=now - 20 * DAY)) >= 500
    assert len(cg.ohlcv(ACTIVE_POOL, "minute", before_timestamp=now - 90 * DAY)) >= 500


def test_h1_1_pool_fee_falls_back_to_dex_table(cg):
    """The API field exists but came back null for every Solana pool sampled, so fees come from a table."""
    from engine.config import DEXES
    from engine.fees import fee_for

    attrs = cg.pool(ACTIVE_POOL)["attributes"]
    assert "pool_fee_percentage" in attrs
    api_fee = attrs["pool_fee_percentage"]
    assert 0 < fee_for("orca", float(api_fee) if api_fee is not None else None) < 0.05
    assert all(0 < fee_for(d) < 0.05 for d in DEXES)


def test_h1_1_trades_paginate_backwards_with_cursor(cg):
    first, cursor = cg.trades(ACTIVE_POOL)
    assert first and cursor
    second, _ = cg.trades(ACTIVE_POOL, cursor)
    assert second[-1]["attributes"]["block_timestamp"] < first[-1]["attributes"]["block_timestamp"]


def test_h1_1_megafilter_filters_by_dex_and_pages_deep(cg):
    pools = cg.megafilter(dexes="pump-fun,pumpswap", pool_created_hour_min=2880, pool_created_hour_max=3600,
                          sort="pool_created_at_desc", page=50)
    assert pools and {p["relationships"]["dex"]["data"]["id"] for p in pools} <= {"pump-fun", "pumpswap"}
