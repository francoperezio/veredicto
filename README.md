# Veredicto

Tell it a trading rule in your own words. Veredicto tells you, with evidence you can verify on Solana, whether the rule holds up on the real history of Solana DEX pools, including the pools that died.

Built for the Long Tail hackathon (CoinGecko API + Superteam), Trading & Financial Markets track. Work in progress: built in public since December 1, 2026.

## What it does

1. **No survivorship bias.** Rules are tested on the pools that existed at each moment, not on the ones that survived. Dead pools stay in the universe.
2. **No tuning after the fact.** You explore on the older 70% of the history. Then you freeze the rule: its hash is written to Solana in a Memo transaction you sign. Only then is the rule tested, once, on the final 30% it never saw.
3. **Costs in plain sight.** Pool fee, price impact, network cost and forced liquidations are reported separately.

The result is a verdict (holds, does not hold, not enough data) backed by six tests, never a single number.

## Status

| Milestone | What | State |
|---|---|---|
| H1 | Data verification against the CoinGecko API | done |
| H2 | Ingestion, point-in-time universe, snapshot | in progress |
| H3 | Simulation engine and risk metrics | pending |
| H4 | Train/final split, tests T1 to T6, verdict | pending |
| H5 | Rule schema, API, minimal chat | pending |
| H6 | On-chain commitment and public verification | pending |

Each milestone is closed only when its checks pass. The output of every run is kept in `docs/verification/`.

## Run the checks

```bash
uv sync
make verify H=1          # one milestone
make verify-through H=3  # milestones 1 to 3
```

Checks that call the live API need `COINGECKO_API_KEY` in `.env.local` (see `.env.example`); without it they are skipped. Everything else runs on synthetic data or on `fixtures/`.

## How CoinGecko API is used

Onchain DEX endpoints are the raw material: `megafilter` to discover pools by age (which is how dead pools are found), pool OHLCV for the candles the engine simulates on, and pool trades to check the cost model against real executions.

## How Solana is used

The universe is Solana DEX pools (Raydium, Orca, Meteora, pump.fun, PumpSwap). Before the final test, the user signs a Memo transaction carrying the hash of the frozen rule, the data snapshot, the engine version and the number of rules tried. Anyone can verify it later.

## Credits

Risk metrics, technical indicators and statistics are adapted from [gs-quant](https://github.com/goldmansachs/gs-quant) (Apache 2.0); see `engine/vendor/gs_quant/`. Market data by [CoinGecko](https://www.coingecko.com/en/api).
