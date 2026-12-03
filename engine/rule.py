"""rule.v1: the structured rule. Canonical JSON (sorted keys, no spaces) is what gets hashed."""
import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engine.config import DEXES

BASE_INDICATORS = ["return", "volume_ratio", "range_pct", "drawdown_from_high", "volatility",
                   "volume_usd_window", "age_bars"]
X2_INDICATORS = ["rsi", "ma_cross", "macd", "bollinger"]
INDICATORS = BASE_INDICATORS + X2_INDICATORS
TIMEFRAMES = {"1h": 3600, "4h": 14400}          # 5m, 15m and 1d are phase 2: no data for the whole universe


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Period(Strict):
    from_: str = Field(alias="from", pattern=r"^\d{4}-\d{2}-\d{2}$")
    to: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Universe(Strict):
    network: Literal["solana"] = "solana"
    dexes: list[str] = Field(default_factory=lambda: list(DEXES), min_length=1)
    min_volume_24h_usd: float = Field(ge=0)
    min_pool_age_hours: float = Field(ge=0)
    max_pool_age_hours: float | None = Field(default=None, gt=0)
    include_dead_pools: Literal[True] = True
    period: Period

    @model_validator(mode="after")
    def _known_dexes(self):
        unknown = sorted(set(self.dexes) - set(DEXES))
        if unknown:
            raise ValueError(f"universe.dexes: unknown dex {unknown}")
        return self


class Condition(Strict):
    indicator: str
    window: int = Field(ge=1, le=2000)
    params: dict[str, Any] | None = None
    operator: Literal[">", "<", ">=", "<="]
    value: float

    @model_validator(mode="after")
    def _known_indicator(self):
        if self.indicator not in INDICATORS:
            raise ValueError(f"entry.conditions.indicator: unknown indicator '{self.indicator}'")
        return self


class Entry(Strict):
    logic: Literal["all", "any"] = "all"
    conditions: list[Condition] = Field(min_length=1, max_length=8)


class Exit(Strict):
    max_bars: int = Field(ge=1, le=5000)
    stop_loss_pct: float | None = Field(default=None, gt=0, lt=100)
    take_profit_pct: float | None = Field(default=None, gt=0)
    trailing_stop_pct: float | None = Field(default=None, gt=0, lt=100)


class Sizing(Strict):
    notional_usd: float = Field(gt=0)
    max_open_positions: int = Field(ge=1, le=100)
    max_pct_bar_volume: float = Field(gt=0, le=100)
    cooldown_bars: int = Field(ge=0)


class Assumption(Strict):
    field: str = Field(min_length=1)
    value: Any
    reason: str = Field(min_length=1)


class Rule(Strict):
    version: Literal["rule.v1"] = "rule.v1"
    name: str = Field(min_length=1, max_length=120)
    timeframe: str
    universe: Universe
    entry: Entry
    exit: Exit
    sizing: Sizing
    assumptions: list[Assumption] = Field(default_factory=list)
    original_text: str = ""

    @model_validator(mode="after")
    def _timeframe(self):
        if self.timeframe not in TIMEFRAMES:
            raise ValueError(f"timeframe: '{self.timeframe}' is not supported yet (use 1h or 4h)")
        return self

    @property
    def bar_seconds(self) -> int:
        return TIMEFRAMES[self.timeframe]

    def canonical(self) -> str:
        return json.dumps(self.model_dump(by_alias=True), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical().encode()).hexdigest()


def parse(data: dict) -> Rule:
    return Rule.model_validate(data)


_NAMES = {"return": "the price change over {w} bars", "volume_ratio": "the bar's volume against the average of the previous {w} bars",
          "range_pct": "the high-low range of the last {w} bars", "drawdown_from_high": "the fall from the {w}-bar high",
          "volatility": "the volatility of the last {w} bars", "volume_usd_window": "the USD volume of the last {w} bars",
          "age_bars": "the pool's age in bars", "rsi": "the {w}-bar RSI", "ma_cross": "the fast moving average over the slow one",
          "macd": "the MACD histogram", "bollinger": "the position inside the {w}-bar Bollinger bands"}
_OPS = {">": "is above", "<": "is below", ">=": "is at least", "<=": "is at most"}


def describe(rule: Rule) -> str:
    """The rule in plain words, from a fixed template. No language model involved."""
    conds = [f"{_NAMES[c.indicator].format(w=c.window)} {_OPS[c.operator]} {c.value:g}" for c in rule.entry.conditions]
    joiner = " and " if rule.entry.logic == "all" else " or "
    x, s = rule.exit, rule.sizing
    exits = [f"after {x.max_bars} bars"]
    if x.take_profit_pct:
        exits.append(f"at +{x.take_profit_pct:g}%")
    if x.stop_loss_pct:
        exits.append(f"at -{x.stop_loss_pct:g}%")
    if x.trailing_stop_pct:
        exits.append(f"on a {x.trailing_stop_pct:g}% fall from the peak")
    return (f"On {rule.timeframe} bars, buy when {joiner.join(conds)}. Sell {', or '.join(exits)}. "
            f"USD {s.notional_usd:g} per trade, up to {s.max_open_positions} positions.")
