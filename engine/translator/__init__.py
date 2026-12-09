"""Text to rule, edit by order, explain a verdict. The only part of the product that calls a language model.

The model never sees market data, results or tools. For a new rule it returns only what the person said;
this module fills everything else with fixed defaults and lists each one as an assumption, so a field the
person did not mention can never slip in unlabelled.
"""
import copy
import json
import logging
import os
import re
from typing import Literal

from pydantic import BaseModel, ValidationError

from engine.config import DEXES
from engine.rule import TIMEFRAMES, parse

MODEL = os.environ.get("VEREDICTO_MODEL", "claude-opus-5-5")
PROMPT_VERSION = "2026-12-03.2"

Indicator = Literal["return", "volume_ratio", "range_pct", "drawdown_from_high", "volatility", "volume_usd_window",
                    "rsi", "ma_cross", "macd", "bollinger"]
Dex = Literal["raydium", "raydium-clmm", "raydium-launchlab", "orca", "meteora", "meteora-dbc", "meteora-damm-v2",
              "meteora-dlmm-pro", "pump-fun", "pumpswap"]
assert list(Dex.__args__) == DEXES


class Question(BaseModel):
    question: str
    options: list[str]


class DraftCondition(BaseModel):
    indicator: Indicator
    operator: Literal[">", "<", ">=", "<="]
    value: float
    window_bars: int | None = None
    window_hours: float | None = None
    fast: int | None = None
    slow: int | None = None
    signal: int | None = None
    ma_type: Literal["simple", "exponential"] | None = None
    deviations: float | None = None


class Draft(BaseModel):
    title: str | None = None         # a short name for the rule, 2 to 5 words; it names the chat
    questions: list[Question] = []
    timeframe: Literal["1h", "4h"] | None = None
    dexes: list[Dex] | None = None
    min_volume_24h_usd: float | None = None
    min_pool_age_hours: float | None = None
    max_pool_age_hours: float | None = None
    logic: Literal["all", "any"] | None = None
    conditions: list[DraftCondition] = []
    max_hold_hours: float | None = None
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    trailing_stop_pct: float | None = None
    notional_usd: float | None = None
    max_open_positions: int | None = None
    max_pct_bar_volume: float | None = None
    cooldown_hours: float | None = None


# What the model fills. Same content as Draft with no optional fields: the API rejects a schema with this
# many nullable ones as too complex. "Not stated" is an empty list, 0 or "unstated".
Number = Literal["min_volume_24h_usd", "min_pool_age_hours", "max_pool_age_hours", "max_hold_hours", "stop_loss_pct",
                 "take_profit_pct", "trailing_stop_pct", "notional_usd", "max_open_positions", "max_pct_bar_volume", "cooldown_hours"]


class Stated(BaseModel):
    field: Number
    value: float


class Param(BaseModel):
    name: Literal["fast", "slow", "signal", "deviations"]
    value: float


class WireCondition(BaseModel):
    indicator: Indicator
    operator: Literal[">", "<", ">=", "<="]
    value: float
    window_bars: int
    window_hours: float
    ma_type: Literal["simple", "exponential", "unstated"]
    params: list[Param]


class Wire(BaseModel):
    title: str
    questions: list[Question]
    timeframe: Literal["1h", "4h", "unstated"]
    dexes: list[Dex]
    logic: Literal["all", "any", "unstated"]
    conditions: list[WireCondition]
    stated: list[Stated]

    def to_draft(self) -> Draft:
        said = lambda v: None if v == "unstated" else v
        ints = {"max_open_positions", "fast", "slow", "signal"}
        num = lambda k, v: int(v) if k in ints else v
        conds = [DraftCondition(indicator=c.indicator, operator=c.operator, value=c.value, window_bars=c.window_bars or None,
                                window_hours=c.window_hours or None, ma_type=said(c.ma_type),
                                **{p.name: num(p.name, p.value) for p in c.params}) for c in self.conditions]
        return Draft(title=self.title.strip() or None, questions=self.questions, timeframe=said(self.timeframe), dexes=self.dexes or None, logic=said(self.logic),
                     conditions=conds, **{x.field: num(x.field, x.value) for x in self.stated})


class Change(BaseModel):
    field: str
    value_json: str


class Edit(BaseModel):
    changes: list[Change] = []
    note: str | None = None


class Explanation(BaseModel):
    text: str


TRANSLATE_PROMPT = """You turn a trader's sentence into the fields of a trading rule for Solana DEX pools. The rule buys a pool when entry conditions hold at the close of a bar, and sells by time, stop loss, take profit or trailing stop.

Report only what the person stated. Everything else stays unstated: the server applies its own defaults and labels them as assumptions, so guessing a value hides an assumption from the person. Never invent numbers. Unstated means: "unstated" for timeframe, logic and ma_type, an empty list for dexes and params, 0 for window_bars and window_hours, and no entry in `stated`.

Entry conditions, one per thing the person said must be true. Indicators and the unit of `value`:
- return: price change over the window, as a fraction (rose more than 5% is > 0.05, fell more than 30% is < -0.30).
- volume_ratio: this bar's volume divided by the average of the previous window (3 times the average is > 3).
- range_pct: high-low range of the window, as a fraction.
- drawdown_from_high: close against the highest price of the window, as a negative fraction (20% below the high is < -0.20).
- volatility: standard deviation of per-bar returns over the window, as a fraction.
- volume_usd_window: USD traded over the window.
- rsi: 0 to 100.
- ma_cross: fast moving average over slow, minus 1 (fast above slow is > 0). Lengths go in params `fast` and `slow`, kind in `ma_type`.
- macd: histogram over the close (turns positive is > 0). Lengths go in params `fast`, `slow`, `signal`.
- bollinger: position inside the bands, 0 is the lower band and 1 the upper (touches the lower band is <= 0). Band width goes in param `deviations`.
Window: when the person gives a time span ("in the last 4 hours", "48-hour high") put it in window_hours; when they give a count of periods ("RSI 14", "RSI de 14") put it in window_bars; otherwise leave both at 0.

timeframe: only when they name the bar size ("on 4h bars", "velas de 4 horas").
`stated` takes one entry per number the person gave for: min_volume_24h_usd, min_pool_age_hours, max_pool_age_hours, max_hold_hours, stop_loss_pct, take_profit_pct, trailing_stop_pct, notional_usd, max_open_positions, max_pct_bar_volume, cooldown_hours. max_hold_hours, cooldown_hours and pool ages are in hours (3 days is 72). Percent fields (stop_loss_pct, take_profit_pct, trailing_stop_pct, max_pct_bar_volume) are positive numbers in percent (a stop at -8% is 8). A filter on the pool's daily volume goes in min_volume_24h_usd, and "pools older than" or "newer than" go in min_pool_age_hours and max_pool_age_hours, not in a condition. logic is "any" only when the person says either condition is enough.
dexes: only when the person restricts venues. Raydium means raydium, raydium-clmm and raydium-launchlab; Meteora means the four meteora ids; pump.fun is pump-fun; PumpSwap is pumpswap.

If the sentence does not say what triggers the buy in a way that maps to an indicator and a threshold ("buy when it spikes"), return no conditions and instead 1 to 3 short questions, each with 2 to 4 concrete options, in the person's language. Do not ask about fields that have defaults.

title: a short name for the rule, 2 to 5 words, in the person's language, saying what it trades on ("Volume spike with momentum", "Rebote tras caída en pools nuevos"). No numbers unless they are the idea itself."""

EDIT_PROMPT = """You receive a trading rule as JSON and an order from its author to change it. Return the list of changes, each as a field path and its new value encoded as JSON. Change only what the order asks for and leave every other field alone.

Paths: timeframe, name, universe.dexes, universe.min_volume_24h_usd, universe.min_pool_age_hours, universe.max_pool_age_hours, universe.period.from, universe.period.to, entry.logic, entry.conditions (the whole list, to add or remove a condition), entry.conditions.N.window, entry.conditions.N.operator, entry.conditions.N.value, entry.conditions.N.params (N counts from 0), exit.max_bars, exit.stop_loss_pct, exit.take_profit_pct, exit.trailing_stop_pct, sizing.notional_usd, sizing.max_open_positions, sizing.max_pct_bar_volume, sizing.cooldown_bars.

Units: windows, exit.max_bars and sizing.cooldown_bars are in bars of the rule's timeframe. Percent fields are positive numbers in percent (a stop at -5% is 5). `return` and `drawdown_from_high` values are fractions (5% is 0.05). To remove a stop or target set it to null.

You have no market data and no results. If the order asks for advice, for a better value, or for anything that is not a concrete change, return no changes and say in `note`, in the person's language, that you can only apply changes they state."""

EXPLAIN_PROMPT = """You explain the verdict of a trading-rule backtest to its author in plain words, using only the fact sheet in the message. Write 4 to 8 sentences in the language of the person's question (English when there is none): what the verdict is, which tests failed or passed and what each of those means, and what the costs and dead pools did.

Copy every number exactly as it is written in the fact sheet. Do not compute new numbers, do not round, and do not mention any figure that is not there.
You do not give advice. Do not propose rules, changes, parameters or values, and do not say what might work better. If the person asks how to improve the rule or which value to use, say in one sentence that this tool only reports what was measured and that any change has to be tested as a new rule on a development period, then explain the verdict."""

DEFAULTS = {"timeframe": "1h", "universe.min_volume_24h_usd": 5000, "universe.min_pool_age_hours": 24,
            "universe.max_pool_age_hours": None, "exit.max_bars": 24, "exit.stop_loss_pct": None,
            "exit.take_profit_pct": None, "exit.trailing_stop_pct": None, "sizing.notional_usd": 200,
            "sizing.max_open_positions": 5, "sizing.max_pct_bar_volume": 5, "sizing.cooldown_bars": 6}
REASONS = {"timeframe": "bar size not stated", "universe.dexes": "no venue named: all 10 Solana DEX ids",
           "universe.min_volume_24h_usd": "liquidity floor not stated", "universe.min_pool_age_hours": "skips a pool's first day",
           "universe.max_pool_age_hours": "no upper limit on pool age", "universe.period": "the whole period of the data",
           "exit.max_bars": "holding time not stated", "exit.stop_loss_pct": "no stop loss stated",
           "exit.take_profit_pct": "no take profit stated", "exit.trailing_stop_pct": "no trailing stop stated",
           "sizing.notional_usd": "trade size not stated", "sizing.max_open_positions": "position limit not stated",
           "sizing.max_pct_bar_volume": "share of the bar's volume not stated", "sizing.cooldown_bars": "wait before re-entering a pool not stated"}
WINDOWS = {"return": 4, "volume_ratio": 24, "range_pct": 24, "drawdown_from_high": 24, "volatility": 24,
           "volume_usd_window": 24, "rsi": 14, "ma_cross": 25, "macd": 26, "bollinger": 20}
PARAMS = {"ma_cross": {"fast": 7, "slow": 25, "type": "simple"}, "macd": {"fast": 12, "slow": 26, "signal": 9},
          "bollinger": {"deviations": 2}}


def client_from_env():
    """An Anthropic client when a key is configured, else None (the product then works with the form only)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    return anthropic.Anthropic(timeout=45)      # a stalled request must not hang the chat: the caller falls back


def _ask(client, system: str, user: str, schema):
    """One request: the fixed prompt, the person's text and the output schema. No tools, no data."""
    r = client.messages.parse(model=MODEL, max_tokens=4000, system=system, messages=[{"role": "user", "content": user}],
                              output_format=schema, output_config={"effort": "low"})
    return r.parsed_output if r.stop_reason == "end_turn" else None


def _twice(fn):
    """Run fn up to two times; None when both attempts give invalid output, a refusal or an API error."""
    for _ in range(2):
        try:
            out = fn()
            if out is not None:
                return out
        except Exception as e:      # ponytail: any failure means "fall back to the form"; narrow it if that hides bugs
            if not isinstance(e, (ValidationError, ValueError)) and type(e).__module__.split(".")[0] != "anthropic":
                raise
            logging.getLogger("veredicto.translator").warning("model output rejected: %s: %s", type(e).__name__, str(e)[:300])
    return None


def build(d: Draft, text: str, period: dict) -> dict:
    """Draft (what was said) -> full rule dict, with one assumption per value the server had to fill."""
    assumed = []

    def pick(field, value, default=None):
        if value is not None:
            return value
        default = DEFAULTS[field] if default is None and field in DEFAULTS else default
        assumed.append({"field": field, "value": default, "reason": REASONS.get(field, "default for this indicator")})
        return default

    tf = pick("timeframe", d.timeframe)
    hours = TIMEFRAMES[tf] / 3600
    bars = lambda h: None if h is None else max(1, round(h / hours))
    conditions = []
    for i, c in enumerate(d.conditions):
        window = c.window_bars or bars(c.window_hours)
        params = None
        if c.indicator in PARAMS:
            said = {"fast": c.fast, "slow": c.slow, "signal": c.signal, "type": c.ma_type, "deviations": c.deviations}
            params = {k: pick(f"entry.conditions.{i}.params.{k}", said[k], v) for k, v in PARAMS[c.indicator].items()}
            if c.indicator != "bollinger":
                window = params["slow"]            # these two take their lengths from params
        if window is None:
            window = pick(f"entry.conditions.{i}.window", None, WINDOWS[c.indicator])
        conditions.append({"indicator": c.indicator, "window": window, "params": params, "operator": c.operator, "value": c.value})
    return {
        "name": " ".join((d.title or text).split())[:60] or "Rule", "timeframe": tf,
        "universe": {"dexes": pick("universe.dexes", d.dexes, list(DEXES)),
                     "min_volume_24h_usd": pick("universe.min_volume_24h_usd", d.min_volume_24h_usd),
                     "min_pool_age_hours": pick("universe.min_pool_age_hours", d.min_pool_age_hours),
                     "max_pool_age_hours": pick("universe.max_pool_age_hours", d.max_pool_age_hours),
                     "period": pick("universe.period", None, period)},
        "entry": {"logic": d.logic or "all", "conditions": conditions},
        "exit": {"max_bars": pick("exit.max_bars", bars(d.max_hold_hours)), "stop_loss_pct": pick("exit.stop_loss_pct", d.stop_loss_pct),
                 "take_profit_pct": pick("exit.take_profit_pct", d.take_profit_pct),
                 "trailing_stop_pct": pick("exit.trailing_stop_pct", d.trailing_stop_pct)},
        "sizing": {"notional_usd": pick("sizing.notional_usd", d.notional_usd),
                   "max_open_positions": pick("sizing.max_open_positions", d.max_open_positions),
                   "max_pct_bar_volume": pick("sizing.max_pct_bar_volume", d.max_pct_bar_volume),
                   "cooldown_bars": pick("sizing.cooldown_bars", bars(d.cooldown_hours))},
        "assumptions": assumed, "original_text": text,
    }


def translate(client, text: str, period: dict) -> dict:
    """-> {"status": "rule", "rule"} | {"status": "questions", "questions"} | {"status": "manual", "original_text"}"""
    def attempt():
        d = _ask(client, TRANSLATE_PROMPT, text, Wire)
        if d is None:
            return None
        d = d.to_draft() if isinstance(d, Wire) else d
        if not d.conditions:
            qs = [q.model_dump() for q in d.questions[:3] if q.options]
            return {"status": "questions", "questions": qs} if qs else None
        return {"status": "rule", "rule": parse(build(d, text, period)).model_dump(by_alias=True)}

    return _twice(attempt) or {"status": "manual", "original_text": text}


_PATH = re.compile(r"^(timeframe|name|universe\.(dexes|min_volume_24h_usd|min_pool_age_hours|max_pool_age_hours|period\.(from|to))"
                   r"|entry\.(logic|conditions(\.\d+\.(window|operator|value|params))?)"
                   r"|exit\.(max_bars|stop_loss_pct|take_profit_pct|trailing_stop_pct)"
                   r"|sizing\.(notional_usd|max_open_positions|max_pct_bar_volume|cooldown_bars))$")


def flatten(o, prefix="") -> dict:
    if isinstance(o, dict):
        return {k2: v2 for k, v in o.items() for k2, v2 in flatten(v, f"{prefix}{k}.").items()}
    if isinstance(o, list) and o and isinstance(o[0], dict):
        return {k2: v2 for i, v in enumerate(o) for k2, v2 in flatten(v, f"{prefix}{i}.").items()}
    return {prefix[:-1]: o}


def _set(rule: dict, path: str, value) -> None:
    *head, last = path.split(".")
    node = rule
    for k in head:
        node = node[int(k)] if isinstance(node, list) else node[k]
    if isinstance(node, list):
        node[int(last)] = value
    else:
        node[last] = value


def edit(client, rule: dict, order: str) -> dict:
    """-> {"status": "rule", "rule", "changed": [paths]} | {"status": "unchanged", "note"} | {"status": "manual", ...}"""
    rule = parse(rule).model_dump(by_alias=True)
    core = {k: v for k, v in rule.items() if k not in ("assumptions", "original_text")}
    user = f"Rule:\n{json.dumps(core, sort_keys=True)}\n\nOrder:\n{order}"

    def attempt():
        e = _ask(client, EDIT_PROMPT, user, Edit)
        if e is None:
            return None
        if not e.changes:
            return {"status": "unchanged", "note": e.note or "No change was stated."}
        new = copy.deepcopy(rule)
        for ch in e.changes:
            if not _PATH.match(ch.field):
                raise ValueError(f"unknown field {ch.field}")
            _set(new, ch.field, json.loads(ch.value_json))
        new = parse(new).model_dump(by_alias=True)
        before, after = flatten({**rule, "assumptions": 0}), flatten({**new, "assumptions": 0})
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        if not changed:
            return {"status": "unchanged", "note": "The rule already had that value."}
        new["assumptions"] = [a for a in new["assumptions"]
                              if not any(c == a["field"] or c.startswith(a["field"] + ".") or a["field"].startswith(c + ".") for c in changed)]
        return {"status": "rule", "rule": new, "changed": changed}

    return _twice(attempt) or {"status": "manual", "original_text": order}


# --- explaining a verdict -------------------------------------------------------------------------

_VERDICTS = {"holds": "Holds", "does_not_hold": "Does not hold", "insufficient_data": "Insufficient data"}


def _pct(x) -> str:
    return f"{x * 100:.1f}%"


def fact_sheet(report: dict) -> str:
    """Everything the explanation may say, already formatted. A number that is not in here is not allowed out."""
    m, t = report["metrics"], {x["id"]: x for x in report["tests"]}
    st = lambda x: "passed" if x["passed"] else "failed"
    lines = [
        f"Rule: {report.get('plain_text', '')}",
        f"Verdict: {_VERDICTS[report['verdict']]}. Final period {report['final_period']['from'][:10]} to {report['final_period']['to'][:10]}.",
        *(f"Reason: {r}" for r in report["reasons"]),
        f"Trades: {m['trades']} (minimum {report['min_trades']}). Winning trades: {_pct(m['win_rate'])}.",
        f"Net return on capital: {_pct(m['period_return'])} (USD {m['net_pnl_usd']:.0f}). Before costs: USD {m['gross_pnl_usd']:.0f}.",
        f"Costs in USD: pool fees {m['costs_usd']['fees']:.0f}, price impact {m['costs_usd']['impact']:.0f}, network {m['costs_usd']['network']:.0f}.",
        f"Max drawdown: {_pct(m['max_drawdown'])}. Sharpe: {m['sharpe']:.2f}.",
        f"Pools in scope: {m['pools_in_scope']}, of which dead by the end of the sample: {m['dead_pools_in_scope']}. "
        f"Trades in dead pools: {m['trades_in_dead_pools']}. Forced liquidations at zero: {m['forced_liquidations']}.",
        f"T1 {st(t['T1'])}: is the net result above zero beyond luck (90% bootstrap interval of daily results).",
        f"T2 {st(t['T2'])}: with costs doubled the return is {_pct(t['T2']['period_return'])}.",
        f"T3 {st(t['T3'])}: executing one bar later the return is {_pct(t['T3']['period_return'])}.",
        f"T4 {st(t['T4'])}: the rule's Sharpe is {t['T4']['sharpe']:.2f}; the bar set by {t['T4']['placebos']} random-timing placebos is "
        f"{t['T4']['placebo_threshold']:.2f}, adjusted for {t['T4']['n_rules']} rules tried. It beat {_pct(t['T4']['share_of_placebos_beaten'])} of them.",
        f"T5 {st(t['T5'])}: return with dead pools {_pct(t['T5']['period_return'])}, without them "
        f"{_pct(t['T5']['period_return_without_dead_pools'])}.",
        f"T6 {st(t['T6'])}: buy and hold of the same pools returned {_pct(t['T6']['buy_and_hold_return'])}, "
        f"dollars at interest {_pct(t['T6']['usd_return'])}.",
        f"Exploratory runs before freezing: {report.get('exploratory_runs', 0)}. Rules tried: {report.get('rules_tried', 1)}.",
        report["note"],
    ]
    return "\n".join(lines)


def numbers(text: str) -> set[str]:
    out = set()
    for n in re.findall(r"\d+(?:[.,]\d+)*", text):
        n = n.replace(",", "")
        out.add(n.rstrip("0").rstrip(".") if "." in n else n)
    return out


def explain(client, report: dict, question: str = "") -> dict:
    """-> {"text", "source": "model" | "template"}. The model's text is dropped if it carries a number of its own."""
    sheet = fact_sheet(report)
    allowed = numbers(sheet)
    user = f"Fact sheet:\n{sheet}\n\nQuestion from the author:\n{question or '(none)'}"

    def attempt():
        e = _ask(client, EXPLAIN_PROMPT, user, Explanation)
        if e is None or not e.text.strip() or not numbers(e.text) <= allowed:
            return None
        return {"text": e.text.strip(), "source": "model"}

    return (_twice(attempt) if client else None) or {"text": sheet, "source": "template"}


# --- chart requests (spec 13.4) -----------------------------------------------------------------

class Pick(BaseModel):
    chart: str            # an id of the catalog, or "none"
    by: str               # A2 only: "hour" or "weekday"; "" otherwise
    nearest: list[str]    # when chart is "none": up to 3 ids of the closest templates


PICK_PROMPT = """You route a request for a chart about a backtest report to one template of a fixed catalog. You never compute numbers and you never describe a chart that is not in the catalog.

Catalog (id: what it shows):
{catalog}

Answer with `chart` set to the id of the one template that shows what the person asks for. For A2, set `by` to "hour" or "weekday" as asked ("hour" when unclear); otherwise leave `by` empty.
If no template shows what they ask for (for example it needs data that is not in the catalog, such as another asset's price), set `chart` to "none" and put in `nearest` the ids of up to 3 templates that come closest."""


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", text.lower())}


def pick_chart(client, text: str, catalog: dict) -> dict:
    """{"chart": id, "by": ...} for a request inside the catalog, else {"chart": None, "nearest": [ids]}.
    The answer is checked against the catalog here: an id the model made up never gets through."""
    out = None
    if client is not None:
        lines = "\n".join(f"{k}: {v['title']}. {v['look_for']}" for k, v in catalog.items())
        out = _twice(lambda: _ask(client, PICK_PROMPT.format(catalog=lines), text, Pick))
    if out is not None and out.chart in catalog:
        return {"chart": out.chart, "by": out.by if out.by in ("hour", "weekday") else "hour"}
    near = [k for k in (out.nearest if out else []) if k in catalog][:3]
    if not near:      # ponytail: word overlap with the catalog text; enough to offer something when there is no model
        want = _words(text)
        score = {k: len(want & _words(v["title"] + " " + v["look_for"])) for k, v in catalog.items()}
        near = sorted(catalog, key=lambda k: -score[k])[:3]
    return {"chart": None, "nearest": near}


# --- a question answered with a chart (engine/ask.py) ----------------------------------------------

class Beat(BaseModel):
    text: str             # one short sentence, no figures of its own
    focus: str            # a key of the chart's facts, or "all"


class Story(BaseModel):
    headline: str
    beats: list[Beat]


VIEW_PROMPT = """You choose the one chart that best answers a question about the result of a trading-rule backtest. You fill a form; the server draws the chart from its own numbers. You never compute, estimate or state a number.

{menu}

Either set `catalog` to the id of a ready-made chart (and `by` to "hour" or "weekday" for A2), or leave `catalog` empty and describe a chart from fields:
- mark "bars": `x` is a cat field, or a num field (it is cut into four buckets); the bar is `agg` of `y`. agg is one of sum, mean, median, count, win_rate. With count, leave `y` empty.
- mark "line": `x` is a time field. On `days`, `y` is the series. On `trades`, the line is `agg` of `y` per day of entry; `cumulative` true makes it a running total; `split` set to a cat field draws one line per value.
- mark "scatter": `x` and `y` are num fields of the same table.
- mark "hist": the distribution of the num field `x`.
Prefer the chart that shows the cause the person is asking about over a general one. Use a ready-made chart when it is exactly that; otherwise build one from fields. `title`: 3 to 7 words in the person's language, no figures.

What is known about this result:
{sheet}"""

STORY_PROMPT = """You write the captions of an animated chart that answers a question about a trading-rule backtest. The chart is already drawn. The captions play one after another while the chart highlights what each one points at.

Return a `headline` (at most 10 words: the answer to the question, as this chart shows it) and 2 to 4 `beats`. Each beat is one sentence of at most 14 words, in the language of the question, and has a `focus`: the key of the fact it talks about, copied from the list, or "all". The value of that fact is drawn next to it by the server, so do not repeat it. Order the beats so they build the answer: what to look at first, then what it means.

Write no figures unless you copy them exactly as written in the facts or in the sheet. Do not compute, round or compare numbers into new ones. Give no advice: do not propose rules, changes or values.

Chart: {title}. {look_for}
Facts on the chart (key | what it is):
{facts}

What is known about this result:
{sheet}"""


def pick_view(client, question: str, sheet: str, menu: str, form):
    """The form for the chart that answers `question`, or None. `form` is engine.ask.Form."""
    return _twice(lambda: _ask(client, VIEW_PROMPT.format(menu=menu, sheet=sheet), question, form)) if client else None


def tell(client, question: str, sheet: str, chart: dict, facts: list[dict]) -> dict | None:
    """{"headline", "beats": [{"text", "focus"}]} for a chart, or None. A caption with a figure that is not in
    the facts or the sheet is dropped whole, the same rule as the explanation."""
    if client is None:
        return None
    listing = "\n".join(f"{f['key']} | {f['says']}" for f in facts) or "(none)"
    allowed = numbers(sheet) | numbers(listing) | numbers(chart["title"])

    def attempt():
        s = _ask(client, STORY_PROMPT.format(title=chart["title"], look_for=chart["look_for"], facts=listing, sheet=sheet), question, Story)
        if s is None or not s.beats or not numbers(s.headline + " " + " ".join(b.text for b in s.beats)) <= allowed:
            return None
        return {"headline": s.headline, "beats": [b.model_dump() for b in s.beats]}

    return _twice(attempt)
