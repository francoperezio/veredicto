"""Build fixtures/ from the main snapshot: every 4th pool by address, so the offline demo and the
tests run without an API key.    uv run python scripts/make_fixtures.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import snapshot  # noqa: E402
from engine.config import DATA_DIR, FIXTURES_DIR  # noqa: E402

s = snapshot.load(DATA_DIR / "snapshots" / "main")
keep = sorted(s.pools.address)[::4]
sid = snapshot.write(FIXTURES_DIR, s.pools[s.pools.address.isin(keep)], s.candles[s.candles.address.isin(keep)],
                     s.end_ts, f"coingecko-onchain, subset of {s.id[:12]}", s.sol)
validation = DATA_DIR / "snapshots" / "main" / "cost_validation.json"
if validation.exists():       # the cost model check is about the model, not about a subset of pools
    (FIXTURES_DIR / "cost_validation.json").write_text(validation.read_text())
print(sid)
