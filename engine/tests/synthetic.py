"""Synthetic markets with a fixed seed, where the right answer is known beforehand."""
import numpy as np
import pandas as pd

HOUR = 3600
T0 = 1_780_000_000 // HOUR * HOUR


def pool_candles(address: str, closes, volumes, start_bar: int = 0, t0: int = T0) -> pd.DataFrame:
    """Hourly candles from a close path. Bars with zero volume are omitted, as the API does."""
    closes, volumes = np.asarray(closes, float), np.asarray(volumes, float)
    opens = np.concatenate([[closes[0]], closes[:-1]])
    df = pd.DataFrame({
        "address": address,
        "ts": t0 + (start_bar + np.arange(len(closes))) * HOUR,
        "open": opens, "high": np.maximum(opens, closes), "low": np.minimum(opens, closes),
        "close": closes, "volume": volumes,
    })
    return df[df.volume > 0].reset_index(drop=True)


def pools_frame(addresses, dex: str = "raydium", fee: float = 0.0025) -> pd.DataFrame:
    return pd.DataFrame({"address": list(addresses), "dex": dex, "name": "", "created_at": "",
                         "first_seen_at": 0, "fee": fee})


def market(seed: int = 7, n_pools: int = 40, n_bars: int = 24 * 100, dead_share: float = 0.4,
           planted: bool = False, vol: float = 0.02, base_volume: float = 50_000.0,
           spike_prob: float = 0.01, edge: float = 0.06, edge_bars: int = 6, drift: float = 0.0):
    """Random-walk pools. A share of them dies (stops trading after a crash) at a random bar.

    planted=True: after every volume-spike bar the price drifts up `edge` over the next `edge_bars`
    bars, by construction. `drift` is added to every bar of every pool (a market that just goes up). A rule that buys volume spikes has a real edge on this market.
    """
    rng = np.random.default_rng(seed)
    frames, addresses = [], []
    for k in range(n_pools):
        address = f"pool{k:03d}"
        start = int(rng.integers(0, n_bars // 3))
        n = n_bars - start
        rets = rng.normal(0, vol, n) + drift
        volumes = base_volume * rng.lognormal(0, 0.5, n)
        spikes = np.flatnonzero(rng.random(n) < spike_prob)
        volumes[spikes] *= 8
        if planted:
            for s in spikes:
                rets[s + 1:s + 1 + edge_bars] += edge / edge_bars
        dies = rng.random() < dead_share
        if dies:
            death = int(rng.integers(n // 4, max(n // 4 + 1, n - 24 * 35)))
            rets[death - 12:death] -= 0.15          # the crash before the silence
            volumes[death:] = 0.0
        closes = 1.0 * np.exp(np.cumsum(rets))
        frames.append(pool_candles(address, closes, volumes, start))
        addresses.append(address)
    return pools_frame(addresses), pd.concat(frames, ignore_index=True), T0, T0 + n_bars * HOUR


def rule(**over):
    """A volume-spike rule over the whole synthetic sample. `over` replaces whole sections."""
    from engine.rule import parse

    base = {
        "name": "volume spike", "timeframe": "1h",
        "universe": {"min_volume_24h_usd": 0, "min_pool_age_hours": 0, "dexes": ["raydium"],
                     "period": {"from": "2026-01-01", "to": "2027-12-31"}},
        "entry": {"logic": "all", "conditions": [{"indicator": "volume_ratio", "window": 24, "operator": ">", "value": 4}]},
        "exit": {"max_bars": 6},
        "sizing": {"notional_usd": 100, "max_open_positions": 5, "max_pct_bar_volume": 100, "cooldown_bars": 0},
    }
    base.update(over)
    return parse(base)
