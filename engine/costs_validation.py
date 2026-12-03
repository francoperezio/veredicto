"""Check the impact model against real trades.

    python -m engine.costs_validation --path data/snapshots/main [--pools 120]

For each sampled pool it downloads the latest trades and the hourly candles before them. The real impact of
a trade is how far its price moved from the previous trade's price, in the trade's direction. The model's
impact for the same trade is sigma_daily * sqrt(size / volume_24h), computed with candles that closed
before the trade. The result is saved next to the snapshot as cost_validation.json and is the same for
every rule: it never looks at a rule or at a final period.

With fewer than MIN_TRADES usable trades it says "not validated". If the model underestimates, Y is raised
to the fitted value and the engine uses it; it is never lowered.
"""
import argparse
import datetime
import json
from pathlib import Path

import numpy as np
import pandas as pd

from engine.vendor.gs_quant import statistics as stat

FILE = "cost_validation.json"
MIN_TRADES = 200
MIN_USD, MAX_USD = 50.0, 5000.0          # sizes near what a rule would trade
BUCKETS = [(50, 200), (200, 1000), (1000, 5000)]
DEFAULT_Y = 1.0


def parse_trades(raw: list[dict]) -> pd.DataFrame:
    """API trades -> ts, side (+1 buy, -1 sell), price of the base token in USD, size in USD. Oldest first."""
    rows = []
    for t in raw:
        a = t["attributes"]
        buy = a["kind"] == "buy"
        price = float(a["price_to_in_usd"] if buy else a["price_from_in_usd"])
        ts = int(datetime.datetime.fromisoformat(a["block_timestamp"].replace("Z", "+00:00")).timestamp())
        rows.append((ts, a.get("block_number", 0), 1 if buy else -1, price, float(a["volume_in_usd"])))
    df = pd.DataFrame(rows, columns=["ts", "block", "side", "price", "usd"])
    return df.sort_values(["ts", "block"], kind="stable").reset_index(drop=True)


def hourly_state(candles: list[list[float]]) -> pd.DataFrame:
    """Per hour: volume of the previous 24 bars and daily sigma from them (the engine's definitions)."""
    c = pd.DataFrame(candles, columns=["ts", "open", "high", "low", "close", "volume"]).sort_values("ts").set_index("ts")
    grid = np.arange(c.index[0], c.index[-1] + 3600, 3600)
    close = c["close"].reindex(grid).ffill()
    volume = c["volume"].reindex(grid).fillna(0.0)
    r = close.pct_change()
    return pd.DataFrame({"volume_24h": volume.rolling(24).sum().shift(1),
                         "sigma_daily": (r.rolling(24).std(ddof=0) * np.sqrt(24)).shift(1)}, index=grid)


def pool_sample(trades: pd.DataFrame, state: pd.DataFrame) -> pd.DataFrame:
    """One row per usable trade: real impact and the model's unit impact (the model with Y = 1)."""
    t = trades.copy()
    t["real"] = t["side"] * (t["price"] / t["price"].shift(1) - 1)
    hour = t["ts"] // 3600 * 3600
    t["volume_24h"] = hour.map(state["volume_24h"])
    t["sigma_daily"] = hour.map(state["sigma_daily"])
    t = t[(t["usd"] >= MIN_USD) & (t["usd"] <= MAX_USD) & (t["volume_24h"] > 0) & (t["sigma_daily"] > 0)].dropna(subset=["real"])
    t = t.assign(unit=t["sigma_daily"] * np.sqrt(t["usd"] / t["volume_24h"]))
    return t[["ts", "usd", "real", "unit"]]


def measure(samples: list[pd.DataFrame], y: float = DEFAULT_Y, now: str = "") -> dict:
    """Error of the model over all sampled trades, and the Y that fits them."""
    pools = [s for s in samples if len(s)]
    n = int(sum(len(s) for s in pools))
    base = {"version": "cost_validation.v1", "measured_at": now, "pools": len(pools), "trades": n, "min_trades": MIN_TRADES,
            "size_usd": [MIN_USD, MAX_USD], "y_model": y}
    if n < MIN_TRADES:
        return {**base, "status": "not_validated", "y_used": y,
                "summary": f"Cost model not validated: {n} real trades, {MIN_TRADES} needed."}
    all_ = pd.concat(pools, ignore_index=True)
    real = stat.winsorize(all_["real"], 3)            # single prints far from the rest do not set the average
    unit = all_["unit"]
    model = y * unit
    y_fit = float((real * unit).sum() / (unit * unit).sum())
    err = float(real.mean() / model.mean() - 1)       # > 0: real impact is larger than the model says
    per_pool = [float(stat.winsorize(s["real"], 3).mean() / (y * s["unit"]).mean() - 1) for s in pools if len(s) >= 20]
    buckets = []
    for lo, hi in BUCKETS:
        m = (all_["usd"] >= lo) & (all_["usd"] < hi)
        if m.sum():
            buckets.append({"from_usd": lo, "to_usd": hi, "trades": int(m.sum()), "real_mean": float(real[m].mean()),
                            "model_mean": float(model[m].mean())})
    under = y_fit > y
    word = "underestimated" if err > 0 else "overestimated"
    return {**base, "status": "validated", "real_mean": float(real.mean()), "model_mean": float(model.mean()),
            "error": err, "error_range": [float(np.percentile(per_pool, 10)), float(np.percentile(per_pool, 90))] if per_pool else None,
            "y_fit": y_fit, "y_used": y_fit if under else y, "by_size": buckets,
            "summary": f"The cost model {word} real price impact by {abs(err) * 100:.0f}% over {n} real trades in {len(pools)} pools. "
                       + (f"Y raised from {y:g} to {y_fit:.2f}." if under else f"Y kept at {y:g} (the fit, {y_fit:.2f}, would lower costs).")}


def load(snapshot_path: Path) -> dict:
    """The saved validation of a snapshot, or the "not validated" record when there is none."""
    f = Path(snapshot_path) / FILE
    return json.loads(f.read_text()) if f.exists() else measure([])


def run(cg, snapshot_path: Path, n_pools: int = 120) -> dict:
    from engine import snapshot
    snap = snapshot.load(snapshot_path)
    recent = snap.candles[snap.candles.ts > snap.end_ts - 86400].groupby("address").volume.sum().sort_values(ascending=False)
    picked = list(recent.index[::max(1, len(recent) // n_pools)][:n_pools])      # spread over the whole range of liquidity
    samples = []
    for address in picked:
        raw, _ = cg.trades(address)
        candles = cg.ohlcv(address, "hour", limit=96)
        if len(raw) >= 2 and len(candles) >= 26:
            samples.append(pool_sample(parse_trades(raw), hourly_state(candles)))
    out = measure(samples, now=datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    out["pools_sampled"], out["api_calls"] = len(picked), cg.calls
    (Path(snapshot_path) / FILE).write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return out


if __name__ == "__main__":
    from engine.cg import Coingecko

    ap = argparse.ArgumentParser()
    ap.add_argument("--path", default="data/snapshots/main")
    ap.add_argument("--pools", type=int, default=120)
    a = ap.parse_args()
    out = run(Coingecko(), Path(a.path), a.pools)
    print(out["summary"])
    if out["status"] == "validated":
        lo, hi = out["error_range"]
        print(f"real trades used: {out['trades']} in {out['pools']} pools · mean error {out['error'] * 100:+.0f}% · "
              f"range across pools {lo * 100:+.0f}% to {hi * 100:+.0f}% · Y in use {out['y_used']:.2f}")
        for b in out["by_size"]:
            print(f"  USD {b['from_usd']:>4}-{b['to_usd']:<5} {b['trades']:5d} trades · real {b['real_mean'] * 100:.3f}% · model {b['model_mean'] * 100:.3f}%")
