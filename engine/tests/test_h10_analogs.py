"""H10 · historical analogies on synthetic data with planted look-alike stretches."""
import numpy as np
import pytest

from engine import analogs
from engine.universe import Panel, PoolSeries

pytestmark = pytest.mark.h10
W, T0 = 48, 1_790_000_000
SHAPE = 0.25 * np.sin(np.linspace(0, 2 * np.pi, W))            # log-price path of the planted stretch


def pool(i, rng, n=700, plant_at=None, after=0.0):
    steps = rng.normal(0, 0.01, n)
    if plant_at is not None:
        steps[plant_at + 1:plant_at + W] = np.diff(SHAPE) + rng.normal(0, 0.002, W - 1)
        steps[plant_at + W:plant_at + W + 24] += after / 24      # what follows the stretch
    close = np.exp(np.cumsum(steps))
    return PoolSeries(f"pool{i:03d}", "raydium", 0.0025, 0, close, close, close, close, rng.uniform(800, 1200, n))


def market(after=0.0, noise_pools=60, planted=40, seed=3):
    rng = np.random.default_rng(seed)
    pools = [pool(i, rng, plant_at=240, after=after) for i in range(planted)]
    pools += [pool(100 + i, rng) for i in range(noise_pools)]
    pools.append(pool(999, rng, plant_at=700 - W))               # the query: the same shape at the very end
    return Panel(3600, T0, 700, pools)


def ask(panel, **kw):
    return analogs.query(panel, analogs.build(panel, W), "pool999", **kw)


def test_h10_1_finds_the_planted_stretches():
    out = ask(market())
    found = {n["pool"] for n in out["all_neighbors"] if n["pool"] < "pool040" and n["from_ts"] == T0 + 240 * 3600}
    assert len(out["all_neighbors"]) == 50 and len(found) >= 35, len(found)
    assert out["counts"]["candidates"] > 1000 and out["counts"]["neighbors"] == 50 and out["counts"]["median_distance"] < 0.5


def test_h10_1_against_chance():
    up = ask(market(after=0.4))
    assert up["status"] == "ok" and up["against_chance"]["differs"] and "different from chance" in up["conclusion"]
    assert up["neighbors"]["horizons"]["24"]["median"] > 0.2 > abs(up["random"]["horizons"]["24"]["median"])
    assert up["against_chance"]["horizons"]["24"]["interval_90"][0] > 0
    flat = ask(market(after=0.0))
    assert flat["status"] == "ok" and not flat["against_chance"]["differs"] and "cannot be told apart" in flat["conclusion"]
    assert flat["random"]["n"] == 1000 and set(flat["neighbors"]["horizons"]["72"]) >= {"median", "p10", "p25", "p75", "p90", "fell_more_than_half"}
    assert flat["neighbors"]["died_within_30d"] == 0


def test_h10_1_no_basis_with_few_candidates():
    rng = np.random.default_rng(1)
    panel = Panel(3600, T0, 420, [pool(i, rng, n=420) for i in range(2)] + [pool(999, rng, n=420, plant_at=420 - W)])
    out = ask(panel)
    assert out["status"] == "no_basis" and "No basis for an opinion" in out["conclusion"] and "cases" not in out
    assert out["counts"]["neighbors"] < 30


def test_h10_2_cases_are_systematic():
    out = ask(market(after=0.4))
    ranks = [c["rank"] for c in out["cases"]]
    assert ranks == [int(i * 50 / 12) + 1 for i in range(12)] and len(set(ranks)) == 12
    assert [n["distance"] for n in out["all_neighbors"]] == sorted(n["distance"] for n in out["all_neighbors"])
    q = out["query"]
    for n in out["all_neighbors"]:
        assert n["to_ts"] + 72 * 3600 <= q["to_ts"]                              # the whole horizon was observed by the query bar
        assert n["pool"] != q["pool"] or n["to_ts"] < q["from_ts"]               # no overlap with the query
    for c in out["cases"]:
        assert len(c["prices"]) == W + 72 and c["prices"][W - 1] == 1.0
        assert c["prices"][W - 1 + 24] - 1 == pytest.approx(c["return_24"])
    rows = analogs.csv_rows(out)
    assert len(rows) == 51 and rows[0][:3] == ["rank", "distance", "pool"] and "return_72" in rows[0]


def test_h10_2_nothing_after_the_query_is_read():
    panel = market(after=0.4)
    ts = T0 + 500 * 3600
    plain = analogs.query(panel, analogs.build(panel, W), "pool100", ts=ts)
    for p in panel.pools:                                                        # rewrite every bar after the query
        p.close[501:] = p.close[501:] * 3 + 1
        p.volume[501:] = 0
    changed = analogs.query(panel, analogs.build(panel, W), "pool100", ts=ts)
    assert changed == plain and plain["counts"]["candidates"] > 0


def test_h10_2_neighbours_do_not_overlap_each_other():
    out = ask(market())
    seen = {}
    for n in out["all_neighbors"]:
        assert all(abs(n["from_ts"] - t) >= W * 3600 for t in seen.get(n["pool"], [])), n
        seen.setdefault(n["pool"], []).append(n["from_ts"])


def test_h10_1_bad_queries_are_refused():
    panel = market()
    ix = analogs.build(panel, W)
    with pytest.raises(ValueError):
        analogs.query(panel, ix, "nope")
    with pytest.raises(ValueError):
        analogs.query(panel, ix, "pool999", ts=T0 + 10 * 3600)
