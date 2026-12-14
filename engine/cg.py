"""Coingecko Pro API client: rate limiting, retries with backoff, call counter."""
import os
import time

import httpx

from engine.config import NETWORK, load_env

BASE = "https://pro-api.coingecko.com/api/v3"


class Coingecko:
    def __init__(self, calls_per_minute: int = 400, api_key: str | None = None):
        load_env()
        key = api_key or os.environ.get("COINGECKO_API_KEY")
        if not key:
            raise RuntimeError("COINGECKO_API_KEY is not set (put it in .env.local)")
        self._http = httpx.Client(base_url=BASE, headers={"x-cg-pro-api-key": key}, timeout=40)
        self._min_gap = 60.0 / calls_per_minute
        self._last = 0.0
        self.calls = 0  # every request counts against the plan, errors included

    def get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        for attempt in range(6):
            wait = self._min_gap - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.calls += 1
            try:
                r = self._http.get(path, params=params)
            except httpx.TransportError:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(float(r.headers.get("retry-after", 2 ** attempt)))
                continue
            r.raise_for_status()
        raise RuntimeError(f"Coingecko: gave up on {path} after 6 attempts")

    # --- endpoints used by the product -------------------------------------------------
    def key_info(self) -> dict:
        return self.get("/key")

    def megafilter(self, page: int = 1, **filters) -> list[dict]:
        return self.get("/onchain/pools/megafilter", networks=NETWORK, page=page, **filters).get("data", [])

    def search_pools(self, query: str) -> list[dict]:
        return self.get("/onchain/search/pools", query=query, network=NETWORK).get("data", [])

    def pool(self, address: str) -> dict:
        return self.get(f"/onchain/networks/{NETWORK}/pools/{address}")["data"]

    def ohlcv(self, address: str, timeframe: str = "hour", aggregate: int = 1,
              before_timestamp: int | None = None, limit: int = 1000) -> list[list[float]]:
        """Candles newest first: [ts, open, high, low, close, volume_usd]. Empty intervals are omitted."""
        d = self.get(f"/onchain/networks/{NETWORK}/pools/{address}/ohlcv/{timeframe}",
                     aggregate=aggregate, limit=limit, currency="usd", before_timestamp=before_timestamp)
        return d["data"]["attributes"]["ohlcv_list"]

    def trades(self, address: str, cursor: str | None = None) -> tuple[list[dict], str | None]:
        d = self.get(f"/onchain/networks/{NETWORK}/pools/{address}/trades", cursor=cursor)
        return d.get("data", []), (d.get("meta") or {}).get("next_cursor")

    def sol_daily(self, from_ts: int, to_ts: int) -> list[tuple[int, float]]:
        """SOL price in USD, one point per UTC day (the last price of the day): [(day_ts, close)]."""
        d = self.get("/coins/solana/market_chart/range", vs_currency="usd", **{"from": from_ts, "to": to_ts})
        days = {}
        for ms, price in d["prices"]:
            days[int(ms // 1000 // 86400 * 86400)] = float(price)
        return sorted(days.items())
