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
| H2 | Ingestion, point-in-time universe, snapshot | done |
| H3 | Simulation engine and risk metrics | done |
| H4 | Train/final split, tests T1 to T6, verdict | done |
| H5 | Rule schema, API, minimal chat | done |
| H6 | On-chain commitment and public verification | done with the server wallet on devnet; signing in Phantom still to be checked by hand |
| H7 | Text and voice to rule, edit by order, explain the verdict | done: 20 of 20 test sentences (English and Spanish) |
| H8 | Cost model checked against real trades, full report with charts G1 to G7 and exports | done: impact model overestimates real impact by 75% on 1,444 trades |
| H9 | Gallery A1 to A11, event study (X4), charts asked for in words | done: 11 templates drawn from the stored report, none reruns the simulation |
| H10 | Historical analogies: neighbours of a pool's last 48 bars, against random stretches, 12 real cases | done: 35 of 40 planted stretches recovered on synthetic data; session with a real trader pending |
| H11 | MCP server over HTTP with nine tools, access key shared with the web, duplicate and archive | done: checked with an MCP client over HTTP; test with Grok Bot pending |

Each milestone is closed only when its checks pass. The output of every run is kept in `docs/verification/`.

## Run it

```
make demo-offline        # builds the web app and serves everything on http://localhost:8000 from fixtures/, no API key
make serve               # same, on the full snapshot in data/snapshots/main
uv run python -m engine.ingest --pools 800 --days 180 && uv run python -m engine.snapshot build   # download the data (needs COINGECKO_API_KEY)
uv run python -m engine.verdict --rule examples/volume_spike.json --path fixtures --seed 1       # a full report as JSON
```

The freeze writes `veredicto:v1:<fingerprint>` in a Solana Memo transaction (devnet by default, `SOLANA_CLUSTER` to change it). Without a browser wallet, the server's wallet in `.keys/server-signer.json` signs, and the report says so.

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
