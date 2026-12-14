# FinDojo

Tell it a trading rule in your own words. FinDojo tells you, with evidence anyone can verify on Solana, whether the rule holds up on the real history of Solana DEX pools, including the pools that died.

Built for the Long Tail hackathon (CoinGecko API + Superteam), Trading & Financial Markets track. Everything in this repository was written from December 1, 2026; the only code that existed before is the part adapted from gs-quant (see [Credits](#credits)).

## What it does

1. **No survivorship bias.** A rule is tested on the pools that existed at each moment, dead ones included. The report shows the result with and without them.
2. **No tuning after the fact.** You explore on the older 70% of the history, as often as you like, and every run is counted. Opening a new study does not reset the count: the rules an account already froze on the same final period count too. Then you freeze the rule: its fingerprint goes into a Solana Memo transaction you sign. Only then does the rule run, once, on the final 30% it never saw.
3. **Costs in plain sight.** Pool fee, price impact, network cost and forced liquidations are reported one by one, and the impact model is checked against real trades.
4. **A verdict, not a number.** "Holds", "does not hold" or "not enough data", from six tests (T1 to T6): uncertainty of the result, costs doubled, one bar of delay, random-timing placebos tightened by the number of rules you tried, dead pools, and two benchmarks.

Each strategy is a chat: you say the rule in words or by voice, see it as fields, try it, freeze it and read the report in the same thread. Ask a question about the result in that same chat ("where do the losses come from?") and the answer is one chart that plays in a loop with short captions: a language model picks the chart by filling a typed form and writes the captions, the engine draws it from its own numbers, and a caption that carries a figure of its own is dropped. Around that: a full report with charts G1 to G7, a gallery of eleven more charts, a second mode (Settings › Analogies) that looks up the past stretches that resemble a pool today, and an MCP server so an agent can do the same walk.

## Screenshots

| | |
|---|---|
| ![Each strategy is a chat: an empty one waiting for a rule](docs/screenshots/chat.png) | ![A rule in Spanish, confirmed and tried on the development period](docs/screenshots/explored.png) |
| ![The report: verdict and the six tests first](docs/screenshots/report.png) | ![Settings, Analogies tab: what came after the look-alikes, against chance](docs/screenshots/analogies.png) |

## Try it

Live at **https://getfindojo.vercel.app** (Solana devnet), MCP at `https://getfindojo.vercel.app/mcp`.

## Installation

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.12), Node 20 or newer with [pnpm](https://pnpm.io/), and `make`.

```bash
git clone https://github.com/francoperezio/veredicto.git
cd veredicto
make demo-offline
```

Open http://localhost:8000. That is the whole product on the small snapshot in `fixtures/` (200 pools, 45 of them dead): no API key, no wallet, no network. Start from the example rule, test it on development, freeze it and read the verdict; it takes a couple of minutes. In this mode the freeze is kept in a local file and every screen says "offline", because a commitment nobody else can see proves nothing.

Deployed on Vercel: `app.py` is the entry point, studies live in Postgres (`DATABASE_URL`) because the function's disk does not last, and the server keypair comes as `SERVER_KEYPAIR_JSON`.

Or with Docker: `docker build -t veredicto . && docker run -p 8000:8000 veredicto`.

### With keys

Copy `.env.example` to `.env.local` and fill in what you need:

| Variable | What it turns on | Without it |
|---|---|---|
| `COINGECKO_API_KEY` | Downloading data (Analyst plan or higher) | You use `fixtures/` |
| `ANTHROPIC_API_KEY` | Words to rule, edit by order, explain the verdict, chart requests | You fill the form |
| `XAI_API_KEY` | The microphone button | You type |
| `SOLANA_CLUSTER`, `SERVER_KEYPAIR` | Where the freeze is written (devnet by default) and the fallback wallet | Sign with your own wallet |

```bash
uv run python -m engine.ingest --pools 800 --days 180      # download pools and hourly candles
uv run python -m engine.snapshot build                     # freeze them into data/snapshots/main
uv run python -m engine.snapshot sol --path data/snapshots/main          # daily SOL price, for the beta
uv run python -m engine.costs_validation --path data/snapshots/main      # check the impact model on real trades
make serve                                                 # http://localhost:8000 on the full snapshot
```

**Majors.** `make majors` builds a second snapshot in `data/majors/snapshots/majors`: the top Solana pools by 24h volume today (SOL/USDC, cbBTC, WBTC, JUP and the like) plus xStocks pools (tokenized stocks), about 100 in all, with the swap fee of each pool read from its DEX's own public API instead of the per-DEX table. Serve it with `VEREDICTO_SNAPSHOT=data/majors/snapshots/majors make serve`. Every pool in it was picked because it is big today, so all are survivors: the snapshot's manifest says so and every report on it lists that first among its limitations. The main snapshot stays the one free of that bias.

A report from the command line, no server: `uv run python -m engine.verdict --rule examples/volume_spike.json --path fixtures --seed 1`.

## How CoinGecko API is used

CoinGecko's onchain (GeckoTerminal) endpoints are the raw material of every number in the product.

| Endpoint | Used for |
|---|---|
| `/onchain/pools/megafilter` | Discovering Solana pools by DEX (ten ids: Raydium, Orca, Meteora, pump.fun, PumpSwap and their variants) and creation date. Paging back in time is how dead pools get into the universe |
| `/onchain/networks/solana/pools/{address}/ohlcv/hour` | Six months of hourly candles per pool: what the engine simulates on. Also the live candles of a paper run: one call per watched pool when a new bar closes |
| `/onchain/networks/solana/pools/{address}/trades` | Real trades, to measure how far the price-impact model is from what happened |
| `/coins/solana/market_chart/range` | Daily SOL price, for the report's beta |

The data is frozen into a snapshot with a manifest and a hash. The hash goes into the on-chain commitment, so a verdict names the exact data it was computed on. "Data provided by CoinGecko" is shown wherever the data is: the sidebar, every report and the analogies screen.

## How Solana is used

- **The universe.** Every pool is a Solana DEX pool.
- **The commitment.** Freezing a rule builds a fingerprint: the SHA-256 of the rule, the snapshot hash, the engine version, the final period, the seed and the number of rules tried. It is written as `veredicto:v1:<fingerprint>` in a Memo transaction signed in the user's wallet (Phantom or any Wallet Standard wallet). The server reads the transaction back from the chain and refuses to run the final period unless the memo and the signer match.
- **Public verification.** `/verify/<signature>` recomputes the fingerprint from the published rule and compares it with the memo on chain. The block time shows the rule existed before its final test ran.
- **Fallback.** Without a wallet, the server's own wallet can sign, and the report says "signed by the server, not by the user".

Devnet by default; set `SOLANA_CLUSTER=mainnet-beta` for mainnet.

## MCP server

The service speaks MCP over HTTP at `/mcp`, so an agent can translate, validate, explore, freeze, ask for the verdict and get charts as images. It is a thin layer over the same API: counters, the hourly limit and the signature check are enforced by the server, not by the agent.

1. Start the service (`make serve` or `make demo-offline`).
2. In the web app, open Settings › Access key and copy your key.
3. Add the server to your MCP client. For Claude Code: `claude mcp add --transport http veredicto http://localhost:8000/mcp --header "X-Veredicto-Key: <your key>"`. Any client that takes a URL and a header works the same way.
4. Ask: "Test this rule with FinDojo: buy when hourly volume is 3 times its average and price rose 5%, sell at +15% or -8%."

Studies made by the agent appear in the web app under the same key. With `PRIVY_APP_ID` and `PRIVY_APP_SECRET` set, the web app offers Sign in (Privy: email, Google, GitHub or a wallet): signing in links the key of that browser to an account, so every key signed in to it, on any device or in an MCP client, sees the same studies. Each account comes with a Solana wallet that can sign the freeze; on devnet the server wallet sends it 0.002 SOL once to pay for the memo. With sign-in set up, making or changing anything needs an account (anonymous keys can only read), and `make users` lists who signed in. Without those variables the app stays anonymous, key only. Tools: `translate_rule`, `validate_rule`, `explore_rule`, `freeze_rule`, `request_verdict`, `make_chart`, `query_analogs`, `list_studies`, `get_study`, `start_run`, `list_runs`, `stop_run`.

## Runs

A paper run follows a study's rule on prices that keep arriving: real prices, simulated money, no order is ever sent. Start one from a study (`POST /api/studies/{id}/runs` with `{"duration_hours": 24 | 72 | 168}`, or the MCP tool `start_run`); it keeps its own copy of the rule, watches the 40 pools of the rule's DEXes with the most volume in the last 24 hours, asked from CoinGecko when it starts (offline, or if that call fails, the snapshot's most traded), and ends on its own. Every trade shows its order size, swap fee, price impact and network cost.

- **Same engine.** On every tick the run is recomputed from scratch with the simulator and the cost model of the backtest, over the closed bars since it started (`engine/live.py`). Nothing incremental is stored, so a missed tick loses nothing and a repeated one changes nothing. Positions still open are marked to market, net of the cost of selling now.
- **Background.** `GET /api/runs/tick` advances every running run and needs `Authorization: Bearer $CRON_SECRET`. `vercel.json` calls it once a day and `.github/workflows/tick.yml` every 15 minutes (repo secret `CRON_SECRET`, repo variable `VEREDICTO_URL`); reading a study's runs also catches them up.
- **Prices.** CoinGecko pool OHLCV when `COINGECKO_API_KEY` is set: one call per pool, and only when a new bar has closed. With `SOLANA_CLUSTER=offline` the last 30 days of the snapshot are replayed as if live (`VEREDICTO_REPLAY_SPEED=3600` plays an hour per second).
- **History that stays put.** Indicators warm up on a fixed 800 hours before the start, fetched up to the run's own last bar, so a later tick never rewrites an earlier one. A rule that needs more history than that (an indicator window over 800 bars at 1h or 200 at 4h, or a pool-age limit over 800 hours) is refused at start with the reason.
- **Limits.** The pools are picked once, at start; pool age counts from the first candle of the warm-up; fees of pools outside the snapshot come from the per-DEX table; three running runs per access key; and a paper run is not a verdict: it says what the rule did since you pressed start.

## Run the checks

```bash
make verify H=4            # one milestone
make verify-through H=11   # milestones 1 to 11
```

Each milestone of the spec has criteria, and each criterion has tests named after it (`test_h4_2_*` checks H4.2). A milestone is closed only when its checks pass; the output of every run is kept in `docs/verification/`. Checks that need a key (live API, language model, voice) are skipped without it; everything else runs on synthetic data or on `fixtures/`.

| Milestone | What | State |
|---|---|---|
| H1 | Data verification against the CoinGecko API | done |
| H2 | Ingestion, point-in-time universe, snapshot | done |
| H3 | Simulation engine and risk metrics | done |
| H4 | Development/final split, tests T1 to T6, verdict | done |
| H5 | Rule schema, API, chat | done |
| H6 | On-chain commitment and public verification | done with the server wallet on devnet; signing in Phantom still to be checked by hand |
| H7 | Text and voice to rule, edit by order, explain the verdict | done: 20 of 20 test sentences (English and Spanish); 16 of 20 gave the same rule in each of 5 runs (`python -m engine.translator.evaluate --repeats 5`), the rest differed in `>` against `>=` or in whether the timeframe was stated |
| H8 | Cost model checked against real trades, full report with charts G1 to G7 and exports | done: the impact model overestimates real impact by 75% on 1,444 trades |
| H9 | Gallery A1 to A11, event study, charts asked for in words | done |
| H10 | Historical analogies against random stretches, 12 real cases | done; session with a real trader pending |
| H11 | MCP server with twelve tools, access key shared with the web, duplicate and archive | done; test with Grok Bot pending |
| H12 | Repository closed: this README, offline run on a clean machine, public deployment | done: in a new container, 15 s from `git clone` to the verdict with no keys (`docs/verification/h12-container.txt`); live at https://getfindojo.vercel.app |
| H13 | Paper runs: a rule followed on live prices with simulated money, in the background | done on replayed prices (`api/tests/test_h13_runs.py`); a run on the live CoinGecko feed still to be watched by hand |

## What it does not do

It does not execute or sign trades: runs are paper runs. Liquidity is approximated by traded volume and price impact by a square-root model; candles are hourly; a pool the data source never listed is missing. An order is sized with the volume of the bar before it, never its own. Not modelled: the extra swap when a pool is quoted in SOL, MEV, failed transactions and priority fees above the fixed network cost; dynamic fees are taken at the table's or the measured day's value. The engine version in a commitment is a fingerprint of the engine's source; commitments made on the hosted service before 2026-12-15 carry `unknown` instead. One period and one data source: a rule that holds here is not a promise about the future. The report lists these limits next to its numbers.

## Phase 2

Designed, not built for the hackathon:

- Real execution from the user's wallet.
- Rules on 5-minute, 15-minute and daily bars.
- Analogies as a rule condition ("enter when the look-alikes ended up"), judged by the same six tests.

## Credits

- Risk metrics, technical indicators, statistics and the event-study window are adapted from [gs-quant](https://github.com/goldmansachs/gs-quant) by Goldman Sachs (Apache License 2.0). The extracted code, the original license and notice, and what was changed are in `engine/vendor/gs_quant/`. Each extracted function is checked against the original library to 1e-9 (`make contrast`).
- Market data: [CoinGecko API](https://www.coingecko.com/en/api).
- Language model: Claude, by Anthropic. Speech to text: xAI.

Everything else in this repository is original work for the hackathon.
