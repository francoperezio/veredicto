"""pool_registry: every pool ever seen, with the date it was first seen. Lives in SQLite."""
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pool_registry (
  address TEXT PRIMARY KEY,
  dex TEXT NOT NULL,
  name TEXT,
  created_at TEXT,
  first_seen_at INTEGER NOT NULL
);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def register(db: sqlite3.Connection, pools: list[dict], now: int | None = None) -> int:
    """Insert megafilter results. A pool already known keeps its first_seen_at. Returns new rows."""
    now = int(now if now is not None else time.time())
    before = db.total_changes
    db.executemany(
        "INSERT OR IGNORE INTO pool_registry (address, dex, name, created_at, first_seen_at) VALUES (?,?,?,?,?)",
        [(p["attributes"]["address"], p["relationships"]["dex"]["data"]["id"], p["attributes"].get("name"),
          p["attributes"].get("pool_created_at"), now) for p in pools],
    )
    db.commit()
    return db.total_changes - before


def all_pools(db: sqlite3.Connection) -> list[tuple]:
    return db.execute("SELECT address, dex, name, created_at, first_seen_at FROM pool_registry ORDER BY address").fetchall()
