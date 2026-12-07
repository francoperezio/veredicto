"""Data for the landing page's 3D scenes, from the real snapshot. Run once; the output is committed.

    uv run python scripts/landing_data.py [--path data/snapshots/main]

Writes web/src/landing/landing.bin (one byte per pool and time step: log hourly volume, 0..255, rows sorted by
creation time) and web/src/landing/landing.json (the numbers the page prints, the dead flags, the placebo
Sharpe ratios of the example rule's report, a real devnet memo, and the hero's card: the example rule's result
in money with one traded pool's candles and trades).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import costs_validation, preview, snapshot, verdict  # noqa: E402
from engine.rule import parse  # noqa: E402
from engine.simulate import Costs  # noqa: E402
from engine.universe import Panel  # noqa: E402

STEPS = 90          # time steps across the 180 days: two days each


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", default=str(ROOT / "data" / "snapshots" / "main"))
    a = ap.parse_args()
    snap = snapshot.load(Path(a.path))
    panel = Panel.from_snapshot(snap)
    dead = panel.dead_at_end()
    order = np.argsort([p.start for p in panel.pools], kind="stable")

    edges = np.linspace(0, panel.n_bars, STEPS + 1).astype(int)
    grid = np.zeros((len(order), STEPS))
    for row, i in enumerate(order):
        p = panel.pools[i]
        v = np.zeros(panel.n_bars)
        v[p.start:p.start + len(p.volume)] = np.nan_to_num(p.volume)[:panel.n_bars - p.start]
        grid[row] = np.add.reduceat(v, edges[:-1])[:STEPS]
    logv = np.log10(1 + grid)
    heights = np.clip(np.round(logv / logv.max() * 255), 0, 255).astype(np.uint8)

    quality = costs_validation.load(Path(a.path))           # the same call as `python -m engine.verdict`
    rule = parse(json.loads((ROOT / "examples" / "volume_spike.json").read_text()))
    names = dict(zip(snap.pools.address, snap.pools.name))
    report = verdict.judge(panel, rule, snap.id, 1, costs=Costs(impact_y=quality["y_used"]), names=names,
                           sol=snap.sol, cost_quality=quality)
    example = {"text": rule.original_text, "name": rule.name,       # the hero: the rule in words and what it did to the money
               "tests": [{"id": t["id"], "name": t["name"], "passed": t["passed"]} for t in report["tests"]],
               "card": preview.card(panel, report["trades"], report["metrics"], rule.sizing.notional_usd * rule.sizing.max_open_positions,
                                    report["final_period"], names, "verdict")}
    t4 = next(t for t in report["tests"] if t["id"] == "T4")
    memo = dict(line.split(" ", 1) for line in (ROOT / "docs" / "verification" / "h6-devnet.txt").read_text().splitlines()
                if " " in line)

    out = ROOT / "web" / "src" / "landing"
    out.mkdir(exist_ok=True)
    (out / "landing.bin").write_bytes(heights.tobytes())
    meta = {"pools": len(order), "dead_pools": int(dead.sum()), "steps": STEPS, "candles": int(len(snap.candles)),
            "from": verdict._iso(snap.start_ts), "to": verdict._iso(snap.end_ts),
            "dead": [int(dead[i]) for i in order],
            "verdict": report["verdict"], "trades": len(report["trades"]),
            "placebo_sharpes": [round(float(s), 3) for s in report["charts"]["G3"]["placebo_sharpes"]],
            "sharpe": round(float(t4["sharpe"]), 3), "placebo_threshold": round(float(t4["placebo_threshold"]), 3),
            "share_of_placebos_beaten": round(float(t4["share_of_placebos_beaten"]), 3),
            "memo": memo["memo"], "signature": memo["signature"], "example": example}
    (out / "landing.json").write_text(json.dumps(meta, separators=(",", ":")))
    print(f"{meta['pools']} pools, {meta['dead_pools']} dead, {heights.size} bytes, verdict {meta['verdict']}, "
          f"sharpe {meta['sharpe']} vs placebo threshold {meta['placebo_threshold']}")


if __name__ == "__main__":
    main()
