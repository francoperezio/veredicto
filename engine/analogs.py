"""Mode 2 · historical analogies (spec 14).

"The recent stretch of this pool looks like others. How did they end, all of them?"
A stretch is W bars of one pool. Every stretch of every pool, sliding by W/4 bars, is a candidate. The k
closest to the query are its neighbours; what happened after them is compared with what happened after
random stretches of the same age and volatility. Nothing after the query's last bar is ever read.

Weights and buckets are fixed and declared here; none was tuned by looking at results.
"""
import zlib
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from engine.universe import LIQUIDATION_DAYS, Panel, PoolSeries
from engine.vendor.gs_quant import statistics as stat

WINDOW, HORIZONS, K, MIN_NEIGHBORS = 48, (24, 72), 50, 30
N_RANDOM, RESAMPLES, CASES = 1000, 1000, 12
W_VOL = W_RATIO = 0.5                    # weights of the two scalar terms of the distance
AGE_EDGES = (24, 168, 720)               # bars of 1h: under 1 day, 1 to 7 days, 7 to 30, over 30
AGE_NAMES = ["under 1 day", "1 to 7 days", "7 to 30 days", "over 30 days"]
PRIOR_BARS, DEATH_BARS = 168, 720        # volume baseline: the 7 days before; death: checked 30 days after


def features(p: PoolSeries, starts: np.ndarray, w: int):
    """Shape, volatility, volume ratio, age bucket and "traded at all" for the stretches starting at `starts`."""
    lc = np.log(np.maximum(p.close, 1e-300))
    win = sliding_window_view(lc, w)[starts]
    path = win - win[:, :1]
    sd = path.std(axis=1, keepdims=True)
    shape = (path - path.mean(axis=1, keepdims=True)) / np.where(sd > 0, sd, 1)
    vol = np.log(np.maximum(np.diff(win, axis=1).std(axis=1), 1e-6))
    cs = np.concatenate([[0.0], np.cumsum(p.volume)])
    inside = (cs[starts + w] - cs[starts]) / w
    before = np.maximum(starts - PRIOR_BARS, 0)
    prior = (cs[starts] - cs[before]) / np.maximum(starts - before, 1)
    ratio = np.log((inside + 1) / (prior + 1))           # +1 USD keeps silent stretches finite
    return shape, vol, ratio, np.searchsorted(AGE_EDGES, starts, side="right"), inside > 0


@dataclass
class Index:
    """Every candidate stretch of the panel, as flat arrays."""
    w: int
    pool: np.ndarray      # position of the pool in panel.pools
    start: np.ndarray     # first bar of the stretch, in the pool's own index
    end: np.ndarray       # last bar of the stretch, on the panel grid
    shape: np.ndarray
    vol: np.ndarray
    ratio: np.ndarray
    age: np.ndarray
    last_traded: list     # per pool: index of the last bar with volume at or before each bar (-1 if none)


def build(panel: Panel, w: int = WINDOW) -> Index:
    cols = {k: [] for k in ("pool", "start", "end", "shape", "vol", "ratio", "age")}
    last = []
    for k, p in enumerate(panel.pools):
        last.append(np.maximum.accumulate(np.where(p.volume > 0, np.arange(len(p)), -1)))
        if len(p) < w:
            continue
        starts = np.arange(0, len(p) - w + 1, max(w // 4, 1))
        shape, vol, ratio, age, traded = features(p, starts, w)
        starts, shape, vol, ratio, age = starts[traded], shape[traded], vol[traded], ratio[traded], age[traded]
        for name, v in (("pool", np.full(len(starts), k)), ("start", starts), ("end", p.start + starts + w - 1),
                        ("shape", shape), ("vol", vol), ("ratio", ratio), ("age", age)):
            cols[name].append(v)
    cat = {k: (np.concatenate(v) if v else np.zeros((0, w) if k == "shape" else 0)) for k, v in cols.items()}
    return Index(w, cat["pool"].astype(int), cat["start"].astype(int), cat["end"].astype(int), cat["shape"], cat["vol"], cat["ratio"],
                 cat["age"].astype(int), last)


def _outcomes(panel: Panel, ix: Index, ids: np.ndarray, horizons, tq: int):
    """Forward return at each horizon and whether the pool was dead 30 days later (or at the query bar, if sooner)."""
    rets = {h: np.empty(len(ids)) for h in horizons}
    died = np.empty(len(ids), bool)
    for n, i in enumerate(ids):
        p = panel.pools[ix.pool[i]]
        e = ix.start[i] + ix.w - 1
        for h in horizons:
            rets[h][n] = p.close[e + h] / p.close[e] - 1
        check = min(e + DEATH_BARS, tq - p.start, len(p) - 1)
        died[n] = check - ix.last_traded[ix.pool[i]][check] >= LIQUIDATION_DAYS * 24
    return rets, died


def _summary(rets: dict, died: np.ndarray) -> dict:
    out = {"n": int(len(died)), "died_within_30d": float(died.mean()) if len(died) else None, "horizons": {}}
    for h, r in rets.items():
        s = pd.Series(r)
        out["horizons"][str(h)] = None if not len(r) else {
            "median": float(stat.percentile(s, 50)), **{f"p{q}": float(stat.percentile(s, q)) for q in (10, 25, 75, 90)},
            "mean_winsorized": float(stat.winsorize(s).mean()), "fell_more_than_half": float((r < -0.5).mean())}
    return out


def _interval(rng, a: np.ndarray, b: np.ndarray, f) -> list[float]:
    """90% bootstrap interval of f(a) - f(b), resampling each group on its own."""
    d = [f(a[rng.integers(0, len(a), len(a))]) - f(b[rng.integers(0, len(b), len(b))]) for _ in range(RESAMPLES)]
    return [float(v) for v in np.percentile(d, [5, 95])]


def query(panel: Panel, ix: Index, address: str, ts: int | None = None, horizons=HORIZONS, k: int = K,
          min_neighbors: int = MIN_NEIGHBORS, names: dict | None = None) -> dict:
    """Neighbours of the W bars of `address` ending at `ts` (default: the pool's last bar), and what followed them."""
    w, names, horizons = ix.w, names or {}, tuple(sorted(horizons))
    kq = next((i for i, p in enumerate(panel.pools) if p.address == address), None)
    if kq is None:
        raise ValueError("pool not in this snapshot")
    p = panel.pools[kq]
    last = p.start + len(p) - 1
    tq = last if ts is None else int((ts - panel.t0) // panel.bar_seconds)
    if not p.start + w - 1 <= tq <= last:
        raise ValueError(f"the pool needs {w} bars of history ending at that date")
    sq = tq - p.start - w + 1
    shape, vol, ratio, age, _ = (v[0] for v in features(p, np.array([sq]), w))
    label = lambda kk, s: {"pool": panel.pools[kk].address, "name": names.get(panel.pools[kk].address, ""), "dex": panel.pools[kk].dex,
                           "from_ts": int(panel.ts(panel.pools[kk].start + s)), "to_ts": int(panel.ts(panel.pools[kk].start + s + w - 1))}
    out = {"query": {**label(kq, sq), "window_bars": w, "age_bucket": AGE_NAMES[age], "prices": [float(v) for v in p.close[sq:sq + w] / p.close[sq + w - 1]]},
           "params": {"window_bars": w, "horizons": list(horizons), "k": k, "min_neighbors": min_neighbors, "step_bars": max(w // 4, 1),
                      "distance": f"|shape difference| / sqrt(W) + {W_VOL} |log volatility difference| + {W_RATIO} |log volume ratio difference|, same age bucket only"}}

    # candidates: same age bucket, the whole horizon observed by the query bar, no overlap with the query itself
    ok = (ix.age == age) & (ix.end + horizons[-1] <= tq) & ~((ix.pool == kq) & (ix.start + w > sq))
    ids = np.flatnonzero(ok)
    d = (np.linalg.norm(ix.shape[ids] - shape, axis=1) / np.sqrt(w) + W_VOL * np.abs(ix.vol[ids] - vol) + W_RATIO * np.abs(ix.ratio[ids] - ratio))
    order = np.lexsort((ids, d))
    chosen, taken = [], {}                    # neighbours never overlap each other inside one pool
    for j in order:
        i = ids[j]
        if all(abs(ix.start[i] - s) >= w for s in taken.get(ix.pool[i], ())):
            chosen.append(j)
            taken.setdefault(ix.pool[i], []).append(ix.start[i])
            if len(chosen) == k:
                break
    near, dist = ids[chosen], d[chosen]
    out["counts"] = {"candidates": int(len(ids)), "neighbors": int(len(near)), "median_distance": float(np.median(dist)) if len(near) else None}
    if len(near) < min_neighbors:
        return {**out, "status": "no_basis", "conclusion": f"No basis for an opinion: {len(near)} similar stretches, the minimum is {min_neighbors}."}

    rets, died = _outcomes(panel, ix, near, horizons, tq)
    rng = np.random.default_rng(zlib.crc32(f"{address}:{tq}:{w}".encode()))
    reach = np.abs(ix.vol[near] - vol).max()                # random stretches cover the same volatility range as the neighbours
    pool_ids = np.setdiff1d(ids[np.abs(ix.vol[ids] - vol) <= reach], near)
    rand = rng.choice(pool_ids, min(N_RANDOM, len(pool_ids)), replace=False) if len(pool_ids) else pool_ids
    out["neighbors"] = _summary(rets, died)
    if len(rand) < min_neighbors:
        return {**out, "status": "no_basis", "conclusion": f"No basis for an opinion: only {len(rand)} random stretches to compare with."}
    r_rets, r_died = _outcomes(panel, ix, rand, horizons, tq)
    out["random"] = _summary(r_rets, r_died)
    diff = {str(h): {"median_difference": float(np.median(rets[h]) - np.median(r_rets[h])),
                     "interval_90": _interval(rng, rets[h], r_rets[h], np.median)} for h in horizons}
    dead = {"difference": float(died.mean() - r_died.mean()), "interval_90": _interval(rng, died.astype(float), r_died.astype(float), np.mean)}
    lo, hi = diff[str(horizons[0])]["interval_90"]
    differs = bool(lo > 0 or hi < 0)                        # declared rule: the median at the first horizon
    out["against_chance"] = {"horizons": diff, "died_within_30d": dead, "differs": differs, "decided_on": f"median return at {horizons[0]} bars"}
    out["status"] = "ok"
    out["conclusion"] = ("The look-alikes predict something different from chance." if differs
                         else "The look-alikes cannot be told apart from chance.")

    def row(n: int, rank: int) -> dict:
        i = near[n]
        return {"rank": rank, "distance": float(dist[n]), **label(ix.pool[i], ix.start[i]),
                **{f"return_{h}": float(rets[h][n]) for h in horizons}, "died_within_30d": bool(died[n])}

    out["all_neighbors"] = [row(n, n + 1) for n in range(len(near))]
    cases = []
    for n in sorted({int(c * len(near) / CASES) for c in range(CASES)}):      # every k/12 positions of the distance order, never by outcome
        i = near[n]
        q = panel.pools[ix.pool[i]]
        e = ix.start[i] + w - 1
        cases.append({**row(n, n + 1), "window_bars": w, "prices": [float(v) for v in q.close[ix.start[i]:e + horizons[-1] + 1] / q.close[e]]})
    out["cases"] = cases
    return out


CSV_HEAD = ["rank", "distance", "pool", "name", "dex", "from_ts", "to_ts"]


def csv_rows(result: dict) -> list[list]:
    rows = result.get("all_neighbors", [])
    head = CSV_HEAD + [c for c in (rows[0] if rows else {}) if c.startswith("return_")] + ["died_within_30d"]
    return [head] + [[r[c] for c in head] for r in rows]
