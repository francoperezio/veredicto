"""Snapshot: an immutable, hashed copy of the data every run reads from.

    python -m engine.snapshot build --name main        raw candles + registry -> data/snapshots/main
    python -m engine.snapshot verify --path fixtures   recompute every hash
    python -m engine.snapshot id --path fixtures

    python -m engine.snapshot sol --path fixtures      add the daily SOL price (for the beta in the report)

Layout: pools.parquet, ohlcv_1h.parquet, optionally sol_daily.parquet, manifest.json.
data_snapshot_id = SHA-256 of manifest.json. Same id + same rule + same seed = same result.
"""
import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from engine import registry
from engine.config import DATA_DIR
from engine.fees import fee_for

FILES = ["pools.parquet", "ohlcv_1h.parquet"]
SOL = "sol_daily.parquet"
HOUR = 3600


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


STANDARD_KEYS = {"version", "source", "end_ts", "start_ts", "pools", "candles", "files"}


def write(out: Path, pools: pd.DataFrame, candles: pd.DataFrame, end_ts: int, source: str,
          sol: pd.DataFrame | None = None, extra: dict | None = None) -> str:
    """Write a snapshot from in-memory frames. Returns its id.

    extra: more manifest keys (e.g. "selection": how and when the pools were picked). Without it the
    manifest is exactly the snapshot.v1 one, so existing snapshots keep their id."""
    out.mkdir(parents=True, exist_ok=True)
    pools = pools.sort_values("address").reset_index(drop=True)
    candles = candles.sort_values(["address", "ts"]).reset_index(drop=True)
    pools.to_parquet(out / "pools.parquet", index=False)
    candles.to_parquet(out / "ohlcv_1h.parquet", index=False)
    files = list(FILES)
    if sol is not None and len(sol):
        sol.sort_values("ts").reset_index(drop=True).to_parquet(out / SOL, index=False)
        files.append(SOL)
    manifest = {
        "version": "snapshot.v1",
        "source": source,
        "end_ts": int(end_ts),
        "start_ts": int(candles.ts.min()) if len(candles) else int(end_ts),
        "pools": int(len(pools)),
        "candles": int(len(candles)),
        "files": [{"path": f, "sha256": _sha(out / f)} for f in files],
    }
    if extra:
        assert not STANDARD_KEYS & set(extra), "extra manifest keys cannot replace the standard ones"
        manifest.update(extra)
    (out / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")))
    return snapshot_id(out)


def build(data_dir: Path, out: Path, end_ts: int | None = None, pool_meta: dict[str, dict] | None = None,
          extra: dict | None = None) -> str:
    """Consolidate raw per-pool candle files and the registry into one snapshot.

    pool_meta: per-address columns that override or extend the pool row (a measured "fee" and its
    "fee_source", see engine.majors). When given, only the pools in it enter the snapshot."""
    db = registry.connect(data_dir / "veredicto.sqlite")
    raw = data_dir / "raw" / "ohlcv_1h"
    rows, frames = [], []
    for address, dex, name, created_at, first_seen in registry.all_pools(db):
        f = raw / f"{address}.parquet"
        if not f.exists() or (pool_meta is not None and address not in pool_meta):
            continue
        df = pd.read_parquet(f)
        if df.empty:
            continue
        df.insert(0, "address", address)
        frames.append(df)
        rows.append({"address": address, "dex": dex, "name": name or "", "created_at": created_at or "",
                     "first_seen_at": int(first_seen), "fee": fee_for(dex),
                     **(pool_meta or {}).get(address, {})})
    candles = pd.concat(frames, ignore_index=True)
    end = int(end_ts if end_ts is not None else candles.ts.max() + HOUR)
    return write(out, pd.DataFrame(rows), candles[candles.ts < end], end, "coingecko-onchain", extra=extra)


def snapshot_id(path: Path) -> str:
    return _sha(Path(path) / "manifest.json")


def verify(path: Path) -> bool:
    path = Path(path)
    manifest = json.loads((path / "manifest.json").read_text())
    return all(_sha(path / f["path"]) == f["sha256"] for f in manifest["files"])


@dataclass
class Snapshot:
    id: str
    end_ts: int
    start_ts: int
    pools: pd.DataFrame     # address, dex, name, created_at, first_seen_at, fee
    candles: pd.DataFrame   # address, ts, open, high, low, close, volume (USD), hourly, gaps omitted
    sol: pd.DataFrame | None = None     # ts (UTC day), close: SOL in USD, when the snapshot carries it
    selection: dict | None = None       # how the pools were picked, when the manifest declares it (engine.majors)


def load(path: Path) -> Snapshot:
    path = Path(path)
    if not verify(path):
        raise ValueError(f"snapshot at {path} does not match its manifest")
    m = json.loads((path / "manifest.json").read_text())
    return Snapshot(snapshot_id(path), m["end_ts"], m["start_ts"],
                    pd.read_parquet(path / "pools.parquet"), pd.read_parquet(path / "ohlcv_1h.parquet"),
                    pd.read_parquet(path / SOL) if any(f["path"] == SOL for f in m["files"]) else None,
                    m.get("selection"))


def add_sol(cg, path: Path) -> str:
    """Download the daily SOL price for the snapshot's period and rewrite the snapshot with it. New id."""
    s = load(path)
    sol = pd.DataFrame(cg.sol_daily(s.start_ts - 2 * 86400, s.end_ts), columns=["ts", "close"])
    m = json.loads((Path(path) / "manifest.json").read_text())
    return write(Path(path), s.pools, s.candles, s.end_ts, m["source"], sol[sol.ts < s.end_ts],
                 extra={k: v for k, v in m.items() if k not in STANDARD_KEYS})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "verify", "id", "status", "sol"])
    ap.add_argument("--path", default=None)
    ap.add_argument("--name", default="main")
    a = ap.parse_args()
    path = Path(a.path) if a.path else DATA_DIR / "snapshots" / a.name
    if a.cmd == "build":
        print(build(DATA_DIR, path))
    elif a.cmd == "verify":
        ok = verify(path)
        print("OK" if ok else "MISMATCH", snapshot_id(path))
        raise SystemExit(0 if ok else 1)
    elif a.cmd == "sol":
        from engine.cg import Coingecko

        print(add_sol(Coingecko(), path))
    elif a.cmd == "id":
        print(snapshot_id(path))
    else:
        from engine.universe import Panel

        s = load(path)
        p = Panel.from_snapshot(s)
        print(json.dumps({"snapshot": s.id, "start_ts": s.start_ts, "end_ts": s.end_ts, "pools": len(p.pools),
                          "dead_at_end": int(sum(p.dead_at_end())), "candles": len(s.candles),
                          "dexes": sorted(s.pools.dex.unique())}))
