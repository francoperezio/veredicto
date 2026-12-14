"""Majors snapshot: the biggest Solana pools of today, with the fee each one really charges.

    python -m engine.majors                      -> data/majors/snapshots/majors   (make majors)
    VEREDICTO_SNAPSHOT=data/majors/snapshots/majors uv run uvicorn api.main:app

Separate from the main snapshot on purpose. The main one samples pools by creation date, blind to
how they ended. This one picks pools by today's volume and liquidity, which is survivorship bias:
every pool in it is a survivor by construction. The manifest says so ("selection").
"""
import argparse
import json
import time
from pathlib import Path

from engine import ingest, registry, snapshot
from engine.config import DEXES, ROOT
from engine.fees import measured_fee

HOUR, DAY = 3600, 86400
MIN_LIQUIDITY, MIN_VOLUME = 250_000, 250_000        # USD, for the crypto majors
STOCK_MIN_LIQUIDITY, STOCK_MIN_VOLUME = 100_000, 50_000
MAX_LIQUIDITY = 1_000_000_000   # megafilter lists pools with fake reserves of trillions
MAX_TURNOVER = 50               # 24h volume over liquidity; above this it is wash trading, not a major
MIN_AGE_HOURS = 720             # 30 days, so there is some history to test on
# xStocks tickers looked up by name. Their mints start with "Xs", which is how a pool is told apart
# from a token that only copies the ticker.
STOCK_TICKERS = ["TSLAx", "NVDAx", "SPYx", "QQQx", "CRCLx", "AAPLx", "GOOGLx", "METAx", "MSTRx",
                 "COINx", "HOODx", "AMZNx", "MSFTx", "GLDx"]
QUOTES = {"USDC", "USDT", "SOL"}
BIAS = ("Pools picked by their volume and liquidity on the selection date, so all of them are survivors. "
        "Past results on this set overstate what was knowable at the time: nobody knew in advance which "
        "pools would be the big ones today. Use the main snapshot for results free of this bias.")


def _num(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def facts(p: dict) -> dict:
    """The fields of a megafilter/search pool that the selection uses."""
    a, r = p["attributes"], p["relationships"]
    tokens = [r.get(k, {}).get("data", {}).get("id", "") for k in ("base_token", "quote_token")]
    name = a.get("name") or ""
    return {"address": a["address"], "dex": r["dex"]["data"]["id"], "name": name,
            "volume_24h": _num((a.get("volume_usd") or {}).get("h24")), "liquidity": _num(a.get("reserve_in_usd")),
            # a stock pool is an xStock against a plain quote; a memecoin paired with an xStock is not one
            "stock": any(t.startswith("solana_Xs") for t in tokens) and bool(set(name.split(" / ")) & QUOTES)}


def select(pools: list[dict], target: int, dexes: list[str] = DEXES) -> list[dict]:
    """Keep real, liquid pools of the universe's DEXes. Stocks first (lower bar), then by 24h volume."""
    seen, out = set(), []
    for p in pools:
        f = facts(p)
        min_liq, min_vol = (STOCK_MIN_LIQUIDITY, STOCK_MIN_VOLUME) if f["stock"] else (MIN_LIQUIDITY, MIN_VOLUME)
        if (f["address"] in seen or f["dex"] not in dexes or not min_liq <= f["liquidity"] <= MAX_LIQUIDITY
                or f["volume_24h"] < min_vol or f["volume_24h"] > MAX_TURNOVER * f["liquidity"]):
            continue
        seen.add(f["address"])
        out.append((f, p))
    out.sort(key=lambda fp: (not fp[0]["stock"], -fp[0]["volume_24h"], fp[0]["address"]))
    return [p for _, p in out[:target]]


def discover(cg, target: int, dexes: list[str] = DEXES) -> list[dict]:
    found = []
    for page in range(1, 11):   # other DEX ids take part of each page, so read past target / 20
        pools = cg.megafilter(page=page, dexes=",".join(dexes), sort="h24_volume_usd_desc",
                              reserve_in_usd_min=STOCK_MIN_LIQUIDITY, reserve_in_usd_max=MAX_LIQUIDITY,
                              h24_volume_usd_min=STOCK_MIN_VOLUME, pool_created_hour_min=MIN_AGE_HOURS)
        found += pools
        if len(pools) < 20:
            break
    for ticker in STOCK_TICKERS:
        found += [p for p in cg.search_pools(ticker) if facts(p)["stock"] and ticker in facts(p)["name"].split(" / ")]
    return select(found, target, dexes)


def _http_fetch():
    import httpx

    http = httpx.Client(timeout=20, headers={"user-agent": "findojo-majors"})

    def fetch(url: str) -> dict:
        time.sleep(0.25)   # public DEX APIs, no key: stay slow
        r = http.get(url)
        r.raise_for_status()
        return r.json()
    return fetch


def run(cg, data_dir: Path, target: int = 100, days: int = 180, now: int | None = None, fetch=None,
        dexes: list[str] = DEXES) -> dict:
    """Discover, measure fees, download candles and write data_dir/snapshots/majors."""
    selected_at = int(now if now is not None else time.time())
    end = selected_at // HOUR * HOUR
    pools = discover(cg, target, dexes)
    db = registry.connect(data_dir / "veredicto.sqlite")
    registry.register(db, pools, now=selected_at)
    raw = data_dir / "raw" / "ohlcv_1h"
    raw.mkdir(parents=True, exist_ok=True)
    fetch = fetch or _http_fetch()
    meta = {}
    for p in pools:
        f = facts(p)
        ingest.download_pool(cg, f["address"], end - days * DAY, raw)
        fee, source = measured_fee(f["dex"], f["address"], fetch)
        meta[f["address"]] = {"fee": fee, "fee_source": source, "kind": "stock" if f["stock"] else "crypto",
                              "volume_24h_at_selection": f["volume_24h"], "liquidity_at_selection": f["liquidity"]}
    measured = sum(m["fee_source"] != "default" for m in meta.values())
    selection = {
        "method": "top Solana pools by 24h volume on the selection date, plus xStocks pools",
        "selected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(selected_at)),
        "filters": {"dexes": dexes, "min_liquidity_usd": MIN_LIQUIDITY, "min_volume_24h_usd": MIN_VOLUME,
                    "stock_min_liquidity_usd": STOCK_MIN_LIQUIDITY, "stock_min_volume_24h_usd": STOCK_MIN_VOLUME,
                    "max_liquidity_usd": MAX_LIQUIDITY, "max_turnover_24h": MAX_TURNOVER, "min_pool_age_hours": MIN_AGE_HOURS},
        "bias": BIAS,
        "fees": {"measured": measured, "default": len(meta) - measured,
                 "note": "measured fees come from each DEX's public API on the selection date and are applied "
                         "to the whole period; pools marked default use the per-DEX table"},
    }
    out = data_dir / "snapshots" / "majors"
    snapshot.build(data_dir, out, end_ts=end, pool_meta=meta, extra={"selection": selection})
    sid = snapshot.add_sol(cg, out)
    return {"snapshot": sid, "path": str(out), "pools": len(meta), "fees_measured": measured, "calls": cg.calls}


if __name__ == "__main__":
    from engine.cg import Coingecko

    ap = argparse.ArgumentParser()
    ap.add_argument("--pools", type=int, default=100)
    ap.add_argument("--days", type=int, default=180)
    ap.add_argument("--data", default=str(ROOT / "data" / "majors"), help="never the main data dir")
    a = ap.parse_args()
    assert Path(a.data).resolve() != (ROOT / "data").resolve(), "majors must not share the main data dir"
    print(json.dumps(run(Coingecko(), Path(a.data), target=a.pools, days=a.days)))
