# Veredicto

Rule backtester for Solana DEX pools. Product repo for the Long Tail hackathon. The full spec (in Spanish) lives two folders up, in `../../SPEC.md`; section 23 lists, per milestone, the criteria and how each is verified.

## Rules of this repo

- **Everything in English**: code, names, rule schema, tests, commands, UI and docs. `docs/naming.md` maps the Spanish names of the spec to the names used here.
- **A milestone is closed only when `make verify-through H=N` passes.** Tests are named `test_h<milestone>_<criterion>_<what>` so each maps to a criterion of the spec (H3.1 is `test_h3_1_*`).
- **No look-ahead.** Anything computed at bar t uses data up to and including bar t. Orders execute at the open of bar t+1.
- **Deterministic.** Same rule, snapshot, engine version and seed give the same report byte for byte.
- **Secrets** live in `.env.local` (repo root or the event folder) and in `.keys/`. Never print or commit them.
- Commits carry no co-author line.

## Layout

`engine/` data, simulation, tests and verdict · `engine/vendor/gs_quant/` extracted functions · `api/` FastAPI · `web/` Vite + React · `fixtures/` small offline snapshot · `docs/verification/` output of each milestone check.
