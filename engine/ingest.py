"""Ingestion: discover pools by age (so dead ones are found too) and download hourly candles.

    python -m engine.ingest --pools 500 --days 180

Runs outside user requests. Resumable: a pool whose candle file exists is not downloaded again.
"""
import argparse
import time
from pathlib import Path

import pandas as pd

from engine import registry
from engine.config import DATA_DIR, DEXES

HOUR, DAY = 3600, 86400
COLS = ["ts", "open", "high", "low", "close", "volume"]


def discover(cg, db, days: int, target: int, dexes: list[str] = DEXES, window_days: int = 7) -> int:
    """Walk megafilter by pool-age windows, newest first inside each window.

    Ordering by creation date (never by current volume) keeps the sample blind to how each pool
    ended up. Pages are spread evenly over windows and DEX families so no age or DEX dominates.
    """
    windows = [(a, a + window_days) for a in range(0, days, window_days)]
    pages_per_window = max(1, -(-target // (20 * len(windows) * len(dexes))))
    found = 0
    for lo, hi in windows:
        for dex in dexes:
            for page in range(1, pages_per_window + 1):
                pools = cg.megafilter(page=page, dexes=dex, sort="pool_created_at_desc",
                                      pool_created_hour_min=lo * 24, pool_created_hour_max=hi * 24)
                found += registry.register(db, pools)
                if len(pools) < 20:
                    break
    return found


def download_pool(cg, address: str, since_ts: int, raw_dir: Path) -> bool:
    """Download hourly candles back to since_ts. Returns False if the file was already there."""
    out = raw_dir / f"{address}.parquet"
    if out.exists():
        return False
    rows, before = [], None
    while True:
        page = cg.ohlcv(address, "hour", before_timestamp=before)
        if not page:
            break
        rows += page
        oldest = int(page[-1][0])
        if oldest <= since_ts or len(page) < 1000:
            break
        before = oldest - 1
    df = pd.DataFrame(rows, columns=COLS).astype({"ts": "int64"})
    df = df[df.ts >= since_ts].drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    tmp = out.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.rename(out)  # atomic: a half-written file never counts as downloaded
    return True


def run(cg, data_dir: Path = DATA_DIR, pools: int = 500, days: int = 180, dexes: list[str] = DEXES,
        now: int | None = None) -> dict:
    now = int(now if now is not None else time.time()) // HOUR * HOUR
    raw_dir = data_dir / "raw" / "ohlcv_1h"
    raw_dir.mkdir(parents=True, exist_ok=True)
    db = registry.connect(data_dir / "veredicto.sqlite")
    known = len(registry.all_pools(db))
    if known < pools:
        discover(cg, db, days, pools - known, dexes)
    since = now - days * DAY
    downloaded = 0
    for address, *_ in registry.all_pools(db)[:pools]:
        downloaded += download_pool(cg, address, since, raw_dir)
    return {"registry": len(registry.all_pools(db)), "downloaded": downloaded, "calls": cg.calls, "end_ts": now}


if __name__ == "__main__":
    from engine.cg import Coingecko

    ap = argparse.ArgumentParser()
    ap.add_argument("--pools", type=int, default=500)
    ap.add_argument("--days", type=int, default=180)
    ap.add_argument("--dexes", default=",".join(DEXES))
    a = ap.parse_args()
    print(run(Coingecko(), pools=a.pools, days=a.days, dexes=a.dexes.split(",")))
