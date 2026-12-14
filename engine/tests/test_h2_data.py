"""H2 · ingestion, point-in-time universe, snapshot."""
import os
import time

import numpy as np
import pandas as pd
import pytest

from engine import ingest, registry, snapshot
from engine.config import DATA_DIR, FIXTURES_DIR
from engine.tests import synthetic
from engine.universe import Panel, in_universe

pytestmark = pytest.mark.h2
HOUR, DAY = 3600, 86400


class FakeCG:
    """Stands in for the API: 3 DEXes, 4 pools each, 300 hourly candles per pool."""

    def __init__(self, now):
        self.calls, self.ohlcv_calls, self.now = 0, 0, now

    def megafilter(self, page=1, dexes=None, **_):
        self.calls += 1
        if page > 1:
            return []
        return [{"attributes": {"address": f"{dexes}-{i}", "name": f"T{i} / SOL", "pool_created_at": "2026-08-01T00:00:00Z"},
                 "relationships": {"dex": {"data": {"id": dexes}}}} for i in range(4)]

    def ohlcv(self, address, timeframe="hour", before_timestamp=None, **_):
        self.calls += 1
        self.ohlcv_calls += 1
        if before_timestamp is not None:
            return []
        return [[self.now - (i + 1) * HOUR, 1.0, 1.1, 0.9, 1.0 + i / 1000, 100.0 + i] for i in range(300)]


# --- H2.1 a documented command downloads data and builds a snapshot with an id ----------------

def test_h2_1_ingest_then_snapshot_has_stable_id(tmp_path):
    now = synthetic.T0 + 400 * HOUR
    cg = FakeCG(now)
    info = ingest.run(cg, tmp_path, pools=12, days=14, dexes=["raydium", "orca", "meteora"], now=now)
    assert info["downloaded"] == 12
    sid = snapshot.build(tmp_path, tmp_path / "snap")
    assert snapshot.verify(tmp_path / "snap")
    assert snapshot.snapshot_id(tmp_path / "snap") == sid == snapshot.build(tmp_path, tmp_path / "snap2")
    s = snapshot.load(tmp_path / "snap")
    assert set(s.pools.dex) == {"raydium", "orca", "meteora"} and len(s.candles) == 12 * 300


def test_h2_1_resume_does_not_download_twice(tmp_path):
    now = synthetic.T0 + 400 * HOUR
    cg = FakeCG(now)
    ingest.run(cg, tmp_path, pools=12, days=14, dexes=["raydium", "orca", "meteora"], now=now)
    first = cg.ohlcv_calls
    (tmp_path / "raw" / "ohlcv_1h" / "orca-0.parquet").unlink()          # as if the run was interrupted
    info = ingest.run(cg, tmp_path, pools=12, days=14, dexes=["raydium", "orca", "meteora"], now=now)
    assert info["downloaded"] == 1 and cg.ohlcv_calls == first + 1


def test_h2_1_tampered_snapshot_fails_verification(tmp_path):
    pools, candles, t0, t1 = synthetic.market(n_pools=5, n_bars=200)
    snapshot.write(tmp_path, pools, candles, t1, "synthetic")
    assert snapshot.verify(tmp_path)
    candles.loc[0, "close"] *= 1.01
    candles.sort_values(["address", "ts"]).to_parquet(tmp_path / "ohlcv_1h.parquet", index=False)
    assert not snapshot.verify(tmp_path)
    with pytest.raises(ValueError):
        snapshot.load(tmp_path)


@pytest.mark.live
def test_h2_1_live_ingest_downloads_three_dexes(tmp_path):
    from engine.cg import Coingecko

    info = ingest.run(Coingecko(), tmp_path, pools=6, days=14, dexes=["raydium", "orca", "meteora"])
    assert info["downloaded"] == 6
    snapshot.build(tmp_path, tmp_path / "snap")
    s = snapshot.load(tmp_path / "snap")
    assert s.pools.dex.nunique() >= 2 and len(s.candles) > 0


@pytest.mark.live
def test_h2_1_live_snapshot_candle_matches_api():
    """Three candles of the real snapshot, asked again to the API, are identical."""
    from engine.cg import Coingecko

    path = DATA_DIR / "snapshots" / "main"
    if not (path / "manifest.json").exists():
        pytest.skip("no main snapshot downloaded yet")
    s, cg = snapshot.load(path), Coingecko()
    old = s.candles[s.candles.ts < s.end_ts - 2 * DAY]
    for address in old.address.drop_duplicates().sample(3, random_state=1):
        row = old[old.address == address].iloc[-1]
        api = {int(c[0]): c for c in cg.ohlcv(address, "hour", before_timestamp=int(row.ts) + HOUR, limit=5)}
        got = api[int(row.ts)]
        assert np.allclose([row.open, row.close, row.volume], [got[1], got[4], got[5]], rtol=1e-9)


# --- H2.2 the universe at t keeps pools that died later, and uses nothing after t -------------

def _dying_pool():
    """Trades for 10 days, then silence until day 60."""
    n = 60 * 24
    closes = np.linspace(1.0, 2.0, n)
    volumes = np.where(np.arange(n) < 10 * 24, 1000.0, 0.0)
    pools = synthetic.pools_frame(["dying"])
    return pools, synthetic.pool_candles("dying", closes, volumes), synthetic.T0, synthetic.T0 + n * HOUR


def test_h2_2_pool_that_died_later_is_in_the_universe_before():
    pools, candles, t0, t1 = _dying_pool()
    panel = Panel.from_candles(pools, candles, t0, t1)
    mask = in_universe(panel.pools[0], panel.bars_per_day)
    assert mask[5 * 24], "alive on day 5: must be in the universe"
    assert not mask[20 * 24], "silent for 10 days by day 20: not tradable"
    assert panel.dead_at_end()[0]


def test_h2_2_universe_at_t_ignores_the_future():
    pools, candles, t0, t1 = synthetic.market(seed=3, n_pools=12, n_bars=24 * 60)
    t = 24 * 30
    cut = synthetic.T0 + t * HOUR
    changed = candles.copy()
    rng = np.random.default_rng(0)
    future = changed.ts > cut
    changed.loc[future, ["open", "high", "low", "close"]] *= rng.uniform(0.2, 5, (future.sum(), 1))
    changed.loc[future, "volume"] *= rng.uniform(0, 3, future.sum())
    a = Panel.from_candles(pools, candles, t0, t1)
    b = Panel.from_candles(pools, changed, t0, t1)
    for pa, pb in zip(a.pools, b.pools):
        upto = t + 1 - pa.start
        if upto <= 0:
            continue
        ma = in_universe(pa, 24, min_volume_24h_usd=10_000, min_age_hours=24)
        mb = in_universe(pb, 24, min_volume_24h_usd=10_000, min_age_hours=24)
        assert np.array_equal(ma[:upto], mb[:upto])
        assert np.array_equal(pa.close[:upto], pb.close[:upto])


def test_h2_2_four_hour_bars_aggregate_hourly_candles():
    pools, candles, t0, t1 = synthetic.market(seed=1, n_pools=3, n_bars=24 * 20, dead_share=0)
    h1 = Panel.from_candles(pools, candles, t0, t1)
    h4 = Panel.from_candles(pools, candles, t0, t1, bar_seconds=4 * HOUR)
    assert h4.n_bars == h1.n_bars // 4
    assert np.isclose(sum(p.volume.sum() for p in h1.pools), sum(p.volume.sum() for p in h4.pools))
    assert np.isclose(h1.pools[0].close[-1], h4.pools[0].close[-1])


# --- H2.3 the registry keeps the date each pool was first seen --------------------------------

def test_h2_3_registry_keeps_first_seen_date(tmp_path):
    db = registry.connect(tmp_path / "r.sqlite")
    pool = [{"attributes": {"address": "A", "name": "A / SOL", "pool_created_at": "2026-08-01T00:00:00Z"},
             "relationships": {"dex": {"data": {"id": "orca"}}}}]
    assert registry.register(db, pool, now=1000) == 1
    assert registry.register(db, pool, now=2000) == 0
    rows = registry.all_pools(db)
    assert len(rows) == 1 and rows[0][4] == 1000


# --- H2.4 a small fixtures snapshot with dead pools -------------------------------------------

def test_h2_4_fixtures_verify_and_contain_dead_pools():
    assert snapshot.verify(FIXTURES_DIR)
    s = snapshot.load(FIXTURES_DIR)
    panel = Panel.from_snapshot(s)
    size = sum((FIXTURES_DIR / f).stat().st_size for f in os.listdir(FIXTURES_DIR))
    assert size < 20 * 1024 * 1024
    assert panel.dead_at_end().sum() >= 5
    assert s.pools.dex.nunique() >= 3


# --- majors snapshot: selection by today's volume (declared), fee measured per pool -------------

def _major(address, dex, name, volume, liquidity, base="solana_AAA"):
    return {"attributes": {"address": address, "name": name, "pool_created_at": "2026-05-01T00:00:00Z",
                           "volume_usd": {"h24": str(volume)}, "reserve_in_usd": str(liquidity)},
            "relationships": {"dex": {"data": {"id": dex}}, "base_token": {"data": {"id": base}},
                              "quote_token": {"data": {"id": "solana_USDC"}}}}


class FakeMajorsCG(FakeCG):
    def megafilter(self, page=1, **_):
        self.calls += 1
        return [] if page > 1 else [
            _major("sol-usdc", "orca", "SOL / USDC", 75e6, 13e6),
            _major("jup-sol", "meteora", "JUP / SOL", 9e5, 4e5),
            _major("pump", "pumpswap", "PUMP / USDC", 2e6, 17e6),
            _major("fake-reserve", "orca", "BTC / SOL", 1e6, 4e13),        # reserves of trillions
            _major("wash", "pumpswap", "NBR / SOL", 17e6, 3e5),            # 57 turns a day
            _major("other-dex", "byreal", "USDT / USDC", 7e6, 1e6),        # not a DEX of the universe
            _major("small", "raydium", "X / SOL", 1e5, 2e5),
            _major("meme-vs-stock", "raydium", "SI / NVDAx", 1.4e5, 4e5, base="solana_XsNVDA"),
        ]

    def search_pools(self, query):
        self.calls += 1
        return [_major("tslax", "raydium-clmm", "TSLAx / USDC", 8e4, 3e5, base="solana_XsTSLA"),
                _major("copycat", "raydium-clmm", "TSLAx / USDC", 8e4, 3e5)] if query == "TSLAx" else []

    def sol_daily(self, from_ts, to_ts):
        return [(t, 150.0) for t in range(from_ts // DAY * DAY, to_ts, DAY)]


def test_h2_majors_fee_is_measured_per_pool_and_default_is_marked():
    from engine.fees import DEX_FEE, measured_fee, parse_fee

    assert parse_fee("orca", {"data": {"feeRate": 400}}) == pytest.approx(0.0004)
    assert parse_fee("raydium-clmm", {"data": [{"feeRate": 0.0004}]}) == pytest.approx(0.0004)
    dlmm = {"pool_config": {"base_fee_pct": 0.04}, "volume": {"24h": 1e6}, "fees": {"24h": 1000.0}}
    assert parse_fee("meteora", dlmm) == pytest.approx(0.001), "what the pool charged over 24 h, above its base"
    assert parse_fee("orca", {"data": {}}) is None and parse_fee("orca", {"data": {"feeRate": 900000}}) is None
    assert measured_fee("orca", "a", lambda url: {"data": {"feeRate": 400}}) == (pytest.approx(0.0004), "orca-api")
    assert measured_fee("pumpswap", "a", lambda url: 1 / 0) == (DEX_FEE["pumpswap"], "default")

    def down(url):
        raise OSError("api down")
    assert measured_fee("orca", "a", down) == (DEX_FEE["orca"], "default")


def test_h2_majors_snapshot_declares_selection_and_leaves_plain_snapshots_alone(tmp_path):
    import json

    from engine import majors

    now = synthetic.T0 + 400 * HOUR
    info = majors.run(FakeMajorsCG(now), tmp_path, target=10, days=14, now=now,
                      fetch=lambda url: ({"data": [{"feeRate": 0.001}]} if "raydium" in url else
                                         {"data": {"feeRate": 400}, "pool_config": {"base_fee_pct": 0.2}}))
    s = snapshot.load(tmp_path / "snapshots" / "majors")
    assert info["snapshot"] == s.id and snapshot.verify(tmp_path / "snapshots" / "majors")
    p = s.pools.set_index("address")
    assert set(p.index) == {"sol-usdc", "jup-sol", "pump", "tslax"}, "fake reserves, wash volume, other DEXes, small and copycats are out"
    assert p.at["tslax", "kind"] == "stock" and p.at["sol-usdc", "kind"] == "crypto"
    assert (p.at["sol-usdc", "fee"], p.at["sol-usdc", "fee_source"]) == (pytest.approx(0.0004), "orca-api")
    assert (p.at["jup-sol", "fee"], p.at["jup-sol", "fee_source"]) == (pytest.approx(0.002), "meteora-api")
    assert (p.at["tslax", "fee"], p.at["tslax", "fee_source"]) == (pytest.approx(0.001), "raydium-api")
    assert p.at["pump", "fee_source"] == "default"
    assert "survivors" in s.selection["bias"] and s.selection["fees"] == {**s.selection["fees"], "measured": 3, "default": 1}
    assert s.sol is not None and len(Panel.from_snapshot(s).pools) == 4       # the engine reads it unchanged
    # a snapshot built the old way has the same manifest keys as before (the main snapshot keeps its id)
    snapshot.build(tmp_path, tmp_path / "plain")
    plain = json.loads((tmp_path / "plain" / "manifest.json").read_text())
    assert set(plain) == snapshot.STANDARD_KEYS and "fee_source" not in snapshot.load(tmp_path / "plain").pools
