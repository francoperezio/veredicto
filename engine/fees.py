"""Swap fee per pool.

Measured on 2026-12-03: the Coingecko pool endpoint returns pool_fee_percentage = null for all
30 Solana pools sampled across the 10 DEXes of the universe. So the fee comes from this table.
The values are conservative defaults (the higher common tier where a DEX has several), not a
per-pool measurement. The report says so, and test T2 doubles every cost anyway.
"""

DEFAULT_FEE = 0.0030

DEX_FEE = {
    "raydium": 0.0025,            # constant-product pools
    "raydium-clmm": 0.0025,       # tiers from 0.01% to 1%; 0.25% is the common volatile tier
    "raydium-launchlab": 0.0100,  # launch bonding curve
    "orca": 0.0030,               # whirlpool tiers from 0.01% to 2%
    "meteora": 0.0030,
    "meteora-dbc": 0.0100,        # dynamic bonding curve
    "meteora-damm-v2": 0.0030,    # dynamic fee, starts higher on new pools
    "meteora-dlmm-pro": 0.0030,
    "pump-fun": 0.0125,           # bonding curve
    "pumpswap": 0.0030,
}


def fee_for(dex: str, api_fee_percentage: float | None = None) -> float:
    """Fee as a fraction per leg. Uses the API value when it exists, else the table."""
    if api_fee_percentage is not None:
        return float(api_fee_percentage) / 100.0
    return DEX_FEE.get(dex, DEFAULT_FEE)


# --- measured fee per pool (used by engine.majors) ----------------------------------------------
# Coingecko still returns pool_fee_percentage = null (re-checked 2026-12-14 on the top Solana
# pools), so the tier of a pool is read from the public API of its own DEX.
FEE_URL = {
    "orca": "https://api.orca.so/v2/solana/pools/{address}",
    "raydium": "https://api-v3.raydium.io/pools/info/ids?ids={address}",
    "raydium-clmm": "https://api-v3.raydium.io/pools/info/ids?ids={address}",
    "meteora": "https://dlmm.datapi.meteora.ag/pools/{address}",
}


def parse_fee(dex: str, payload: dict) -> float | None:
    """Fee as a fraction per leg out of a DEX API answer. None when the answer does not carry it."""
    try:
        if dex == "orca":                       # feeRate in millionths: 400 is 0.04%
            fee = float(payload["data"]["feeRate"]) / 1e6
        elif dex in ("raydium", "raydium-clmm"):  # feeRate already a fraction
            fee = float(payload["data"][0]["feeRate"])
        elif dex == "meteora":                  # DLMM: base fee in percent plus a variable part in volatile hours.
            fee = float(payload["pool_config"]["base_fee_pct"]) / 100
            volume = float((payload.get("volume") or {}).get("24h") or 0)
            if volume > 0:                      # the higher of the base and what the pool charged over 24 h
                fee = max(fee, float(payload["fees"]["24h"]) / volume)
        else:
            return None
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return fee if 0 < fee < 0.05 else None


def measured_fee(dex: str, address: str, fetch) -> tuple[float, str]:
    """(fee, source). source is "<dex>-api" when the DEX answered, "default" when the table was used.
    fetch(url) returns the parsed JSON, or raises."""
    if dex in FEE_URL:
        try:
            fee = parse_fee(dex, fetch(FEE_URL[dex].format(address=address)))
        except Exception:  # a DEX API that is down must not stop the build: the pool keeps the default, marked
            fee = None
        if fee is not None:
            return fee, f"{dex.split('-')[0]}-api"
    return fee_for(dex), "default"
