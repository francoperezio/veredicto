# Functions extracted from gs-quant

Source: https://github.com/goldmansachs/gs-quant (Apache License 2.0), commit `0e3cc8e` of 2026-11-27.
`LICENSE` and `NOTICE` are the originals. Each file keeps the original copyright header and states what changed.

| File | From | Used for |
|---|---|---|
| `econometrics.py` (X1) | `gs_quant/timeseries/econometrics.py` | risk metrics of the report and tests T1, T4, T6 |
| `statistics.py` (X3) | `gs_quant/timeseries/statistics.py` | placebos (T4), analogies, gallery |
| `event_study.py` (X4) | `gs_quant/timeseries/_event_study/event_study_frame.py` | chart A11: price before and after each signal of the rule |
| `technicals.py` (X2) | `gs_quant/timeseries/technicals.py` | `rsi`, `ma_cross`, `macd`, `bollinger` in `rule.v1` |

Everything else in this repository is original work written for the hackathon.

## What is different from the original

- Integer windows only, counted in closed bars. No business-day calendars.
- Annualization uses 365 days (crypto trades every day), or 8,760 hourly bars. The original defaults to 252.
- `event_study.py` takes events as positions in the series (bars) where the original takes calendar dates; `average_path` in that file is new code.
- `sharpe_ratio` is **rewritten**, not extracted: the original computes a rolling ratio on excess returns with an Actual/360 day count. Ours is mean / standard deviation of daily returns times sqrt(365). The contrast test does not apply to it.

## Contrast tests

`engine/vendor/tests/` compares each extracted function with the original library on a sample series, with a tolerance of 1e-9. They need gs-quant installed, so they run in a separate environment: `make contrast`.
