"""Paths and environment. Secrets are read from .env.local and never printed."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("VEREDICTO_DATA", ROOT / "data"))
FIXTURES_DIR = ROOT / "fixtures"

# The 10 Solana DEX ids of the universe (measured against the API on 2026-12-03).
DEXES = [
    "raydium", "raydium-clmm", "raydium-launchlab",
    "orca",
    "meteora", "meteora-dbc", "meteora-damm-v2", "meteora-dlmm-pro",
    "pump-fun", "pumpswap",
]
NETWORK = "solana"


def load_env() -> None:
    """Load KEY=VALUE pairs from the first .env.local found (repo root, then the event folder)."""
    for path in (ROOT / ".env.local", ROOT.parent.parent / ".env.local"):
        if path.is_file():
            for line in path.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return
