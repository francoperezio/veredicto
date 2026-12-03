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
