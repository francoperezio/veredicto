"""The walk a judge does on the offline demo, through the HTTP API: example rule, explore, freeze, verdict,
report, charts, analogies, verification. Prints one line per step with the time it took.

    python scripts/offline_flow.py http://localhost:8000
"""
import json
import sys
import time
from pathlib import Path

import httpx

EXAMPLE = json.loads((Path(__file__).resolve().parent.parent / "examples" / "volume_spike.json").read_text())


def flow(http) -> dict:
    """`http` is anything with get/post that answers like httpx (a TestClient works too)."""
    steps, t0 = {}, time.perf_counter()

    def step(name, r):
        assert r.status_code == 200, (name, r.status_code, r.text[:300])
        steps[name] = round(time.perf_counter() - t0, 2)
        return r.json() if r.headers["content-type"].startswith("application/json") else r.content

    status = step("status", http.get("/api/data/status"))
    sid = step("new study", http.post("/api/studies", json={}))["id"]
    step("rule", http.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": EXAMPLE}))
    run = step("explore on development", http.post("/api/rules/explore", json={"study_id": sid}))
    card = step("freeze", http.post("/api/rules/freeze", json={"study_id": sid}))
    report = step("verdict on the final period", http.post("/api/rules/verdict", json={"study_id": sid}))
    png = step("chart G1 as PNG", http.get(f"/api/reports/{sid}/charts/G1", params={"format": "png"}))
    step("gallery chart A11", http.get(f"/api/reports/{sid}/charts/A11"))
    pool = step("pools", http.get("/api/pools", params={"limit": 1}))[0]["address"]
    analogs = step("analogies", http.post("/api/analogs/query", json={"pool": pool}))
    check = step("verify the commitment", http.get(f"/api/verify/{report['commitment']['signature']}"))
    assert png[:4] == b"\x89PNG" and check["match"] and run["counters"]["runs"] == 1 and card["commit_sha256"] == report["commitment"]["commit_sha256"]
    return {"cluster": status["cluster"], "pools": status["pools"], "verdict": report["verdict"], "trades": report["metrics"]["trades"],
            "analogs": analogs["status"], "attribution": report["data_attribution"]["text"], "steps": steps, "seconds": steps["verify the commitment"]}


if __name__ == "__main__":
    base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
    with httpx.Client(base_url=base, timeout=600) as client:
        out = flow(client)
    print(json.dumps(out, indent=1))
    print(f"[h12 offline flow] verdict reached in {out['seconds']} s on cluster {out['cluster']}")
