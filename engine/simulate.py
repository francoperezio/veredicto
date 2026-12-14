"""Simulation engine.

Signals are evaluated at the close of bar t and executed at the open of bar t + delay (delay >= 1).
Long only, spot. Nothing is random here: same inputs give the same trades.

    python -m engine.simulate --rule examples/volume_spike.json --path fixtures
"""
import argparse
import heapq
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from engine import indicators
from engine.rule import Rule, parse
from engine.universe import LIQUIDATION_DAYS, Panel, PoolSeries, in_universe, rolling_sum

MAX_IMPACT = 0.5        # an order is never modelled as losing more than half its value to impact
MIN_ORDER_USD = 1.0     # below this the order is not worth a transaction


@dataclass(frozen=True)
class Costs:
    """Cost model. T2 doubles fee, impact and network; T3 adds one bar of delay."""
    fee_mult: float = 1.0
    impact_y: float = 1.0          # square-root law: impact = Y * sigma_daily * sqrt(order / volume_24h)
    network_usd: float = 0.10      # per transaction, two per round trip
    delay_bars: int = 1

    def scaled(self, k: float) -> "Costs":
        return Costs(self.fee_mult * k, self.impact_y * k, self.network_usd * k, self.delay_bars)

    def delayed(self, extra: int = 1) -> "Costs":
        return Costs(self.fee_mult, self.impact_y, self.network_usd, self.delay_bars + extra)


NO_COSTS = Costs(0.0, 0.0, 0.0, 1)


@dataclass
class Trade:
    pool: str
    dex: str
    signal_ts: int
    entry_ts: int
    exit_ts: int
    entry_price: float
    exit_price: float
    notional_usd: float
    reason: str               # stop_loss, take_profit, trailing_stop, time, forced_liquidation, end_of_period
    price_pnl: float          # gross result of normal exits
    forced_loss: float        # gross result of forced liquidations (negative)
    fees: float
    impact: float
    network: float
    net_pnl: float
    size_capped: bool
    dead_pool: bool
    bars_held: int


@dataclass
class Result:
    trades: list[Trade]
    equity: np.ndarray        # net PnL in USD at the close of each bar of [lo, hi), open positions net of selling
    capital: float
    lo: int
    hi: int
    t0: int
    bar_seconds: int
    skipped: dict = field(default_factory=dict)   # signals not taken, by reason
    pools_in_scope: int = 0
    dead_pools_in_scope: int = 0

    @property
    def net_pnl(self) -> float:
        return float(sum(t.net_pnl for t in self.trades))

    def daily_pnl(self) -> np.ndarray:
        """Net PnL per calendar day (UTC) of the period, from the mark-to-market curve."""
        per_day = 86400 // self.bar_seconds
        ts = self.t0 + np.arange(self.lo, self.hi) * self.bar_seconds
        day = ts // 86400
        last_of_day = np.flatnonzero(np.diff(day, append=day[-1] + 1))
        closes = self.equity[last_of_day]
        del per_day
        return np.diff(closes, prepend=0.0)

    def to_dict(self) -> dict:
        return {
            "capital": self.capital,
            "net_pnl": self.net_pnl,
            "period": {"from_ts": int(self.t0 + self.lo * self.bar_seconds), "to_ts": int(self.t0 + self.hi * self.bar_seconds)},
            "pools_in_scope": self.pools_in_scope,
            "dead_pools_in_scope": self.dead_pools_in_scope,
            "skipped": dict(sorted(self.skipped.items())),
            "trades": [asdict(t) for t in self.trades],
        }


@dataclass
class Prepared:
    """Everything that depends on the rule and the data but not on costs: computed once, reused by
    every re-run (cost stress, delay, placebos)."""
    panel: Panel
    rule: Rule
    pools: list[PoolSeries]          # pools of the rule's DEXes
    signals: list[np.ndarray]        # per pool: entry conditions hold and pool is in the universe at t
    volume_24h: list[np.ndarray]     # per pool: USD volume of the 24h ending at t
    sigma_daily: list[np.ndarray]    # per pool: daily volatility estimated with the last 24h, known at t
    dead: np.ndarray                 # per pool: dead at the end of the sample (label only)


def prepare(panel: Panel, rule: Rule) -> Prepared:
    u, per_day = rule.universe, panel.bars_per_day
    pools = [p for p in panel.pools if p.dex in u.dexes]
    dead_all = dict(zip([p.address for p in panel.pools], panel.dead_at_end()))
    signals, v24s, sigmas = [], [], []
    for p in pools:
        mask = in_universe(p, per_day, u.min_volume_24h_usd, u.min_pool_age_hours, u.max_pool_age_hours)
        signals.append(indicators.entry_signal(p, rule.entry) & mask)
        v24s.append(rolling_sum(p.volume, per_day))
        r = indicators.bar_returns(p.close)
        r[np.isnan(r)] = 0.0
        w = max(per_day, 6)
        mean = rolling_sum(r, w) / w
        var = np.maximum(rolling_sum(r * r, w) / w - mean * mean, 0.0)
        sigmas.append(np.sqrt(var * per_day))
    return Prepared(panel, rule, pools, signals, v24s, sigmas, np.array([dead_all[p.address] for p in pools], bool))


def _impact(costs: Costs, prep: Prepared, k: int, j, order_usd):
    """Price impact of an order executed at pool bar j >= 1, using only data up to bar j - 1.
    j and order_usd may be arrays (one order per bar). A pool with no volume in the 24h before the
    order gets the worst case: the volume of bar j itself is not known when the order goes out."""
    j = np.asarray(j)
    if costs.impact_y == 0:
        return np.zeros(j.shape)
    v = prep.volume_24h[k][j - 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        x = costs.impact_y * prep.sigma_daily[k][j - 1] * np.sqrt(order_usd / v)
    return np.where(v > 0, np.minimum(x, MAX_IMPACT), MAX_IMPACT)


def _find_exit(p: PoolSeries, e: int, end: int, rule: Rule, per_day: int) -> tuple[int, float, str]:
    """Walk forward from entry bar e (pool index) to the exit. `end` is the last usable bar + 1.

    Order inside a bar: gap at the open, then stop loss, then take profit, then trailing stop.
    When stop and take profit are both touched in the same bar, the stop is assumed first.
    Returns (exit bar, exit price, reason). A price of 0 is a forced liquidation.
    """
    x = rule.exit
    pe = p.open[e]
    stop = pe * (1 - x.stop_loss_pct / 100) if x.stop_loss_pct else None
    take = pe * (1 + x.take_profit_pct / 100) if x.take_profit_pct else None
    trail = x.trailing_stop_pct / 100 if x.trailing_stop_pct else None
    silence_limit = LIQUIDATION_DAYS * per_day
    # an entry into a silent bar: the silence is counted from the last bar that did trade
    peak, last_traded, time_bar = pe, (e if p.volume[e] > 0 else e - 1), e + x.max_bars
    for j in range(e, end):
        traded = p.volume[j] > 0
        if not traded:
            if j - last_traded >= silence_limit:
                return j, 0.0, "forced_liquidation"
            continue
        last_traded = j
        o, hi, lo = p.open[j], p.high[j], p.low[j]
        if j >= time_bar:                       # time exit: first bar with volume at or after the limit
            return j, o, "time"
        if j > e:
            if stop is not None and o <= stop:
                return j, o, "stop_loss"
            if take is not None and o >= take:
                return j, o, "take_profit"
            if trail is not None and o <= peak * (1 - trail):
                return j, o, "trailing_stop"
        if stop is not None and lo <= stop:
            return j, stop, "stop_loss"
        if take is not None and hi >= take:
            return j, take, "take_profit"
        if trail is not None and lo <= peak * (1 - trail):
            return j, peak * (1 - trail), "trailing_stop"
        peak = max(peak, hi)
    return end - 1, p.close[end - 1], "end_of_period"


def run(prep: Prepared, lo: int = 0, hi: int | None = None, costs: Costs = Costs(),
        signals: list[np.ndarray] | None = None, exclude_dead: bool = False) -> Result:
    """Simulate the rule over grid bars [lo, hi). Positions still open at hi are closed at the last close.

    `signals` replaces the entry signals (the placebo test uses it). `exclude_dead` drops pools that
    are dead at the end of the sample: it is the survivorship-biased variant, for comparison only.
    """
    panel, rule = prep.panel, prep.rule
    hi = panel.n_bars if hi is None else hi
    per_day, size = panel.bars_per_day, rule.sizing
    sigs = prep.signals if signals is None else signals
    skipped = {"position_limit": 0, "pool_busy": 0, "no_volume_before_execution": 0, "order_too_small": 0, "no_capital": 0}
    capital = size.notional_usd * size.max_open_positions
    assert costs.delay_bars >= 1, "an order cannot execute in the bar of its own signal"
    cash = capital                         # the account: orders are funded from it, results come back to it

    candidates = []                       # (grid bar of the signal, -rank, address, pool index, pool bar)
    in_scope = dead_in_scope = 0
    for k, p in enumerate(prep.pools):
        if exclude_dead and prep.dead[k]:
            continue
        a, b = max(lo - p.start, 0), min(hi - p.start, len(p))
        if b <= a:
            continue
        in_scope += 1
        dead_in_scope += int(prep.dead[k])
        for t in np.flatnonzero(sigs[k][a:b]) + a:
            candidates.append((int(t) + p.start, -float(prep.volume_24h[k][t]), p.address, k, int(t)))
    candidates.sort()

    equity = np.zeros(hi - lo)
    trades: list[Trade] = []
    open_heap: list[tuple] = []               # (grid bar the slot frees for new entries, tiebreak, cash coming back)
    busy_until: dict[int, int] = {}           # pool index -> first signal bar allowed again

    for g, _, address, k, t in candidates:
        p = prep.pools[k]
        e = t + costs.delay_bars
        ge = e + p.start
        if ge >= hi or e >= len(p):
            continue
        while open_heap and open_heap[0][0] <= ge:
            cash += heapq.heappop(open_heap)[2]
        if t < busy_until.get(k, -1):
            skipped["pool_busy"] += 1
            continue
        if len(open_heap) >= size.max_open_positions:
            skipped["position_limit"] += 1
            continue
        # the order goes out at the open of bar e: bar e - 1 is the last one known, nothing of bar e is
        known_volume = p.volume[e - 1]
        if known_volume <= 0:
            skipped["no_volume_before_execution"] += 1
            continue
        cap = size.max_pct_bar_volume / 100 * known_volume
        notional = min(size.notional_usd, cap)
        if notional < MIN_ORDER_USD:
            skipped["order_too_small"] += 1
            continue
        if cash < MIN_ORDER_USD:
            skipped["no_capital"] += 1         # the account is spent: it cannot lose more than it had
            continue
        notional = min(notional, cash)

        end = min(hi - p.start, len(p))
        j, exit_price, reason = _find_exit(p, e, end, rule, per_day)
        fee = p.fee * costs.fee_mult
        entry_price = p.open[e]
        i_in = float(_impact(costs, prep, k, e, notional))
        tokens = notional * max(1 - fee - i_in, 0.0) / entry_price
        forced = reason == "forced_liquidation"
        ratio = 0.0 if forced else exit_price / entry_price
        gross_exit = tokens * exit_price
        i_out = 0.0 if forced else float(_impact(costs, prep, k, j, gross_exit))
        gross = notional * (ratio - 1)
        fees = notional * ratio * fee + gross_exit * fee
        impact = notional * ratio * i_in + gross_exit * i_out
        network = costs.network_usd * (1 if forced else 2)
        net = gross - fees - impact - network

        trades.append(Trade(
            pool=address, dex=p.dex, signal_ts=int(panel.ts(g)), entry_ts=int(panel.ts(ge)),
            exit_ts=int(panel.ts(j + p.start)), entry_price=float(entry_price), exit_price=float(exit_price),
            notional_usd=float(notional), reason=reason,
            price_pnl=0.0 if forced else float(gross), forced_loss=float(gross) if forced else 0.0,
            fees=float(fees), impact=float(impact), network=float(network), net_pnl=float(net),
            size_capped=bool(cap < size.notional_usd), dead_pool=bool(prep.dead[k]), bars_held=int(j - e),
        ))
        # mark to market: while open, what selling at each close would leave (exit fee, impact with the data
        # up to that bar, second network transaction); from the exit bar on, the net result
        a, b = ge - lo, j + p.start - lo
        value = tokens * p.close[e:j]
        i_mark = _impact(costs, prep, k, np.arange(e, j) + 1, value)
        equity[a:b] += value * (1 - fee - i_mark) - notional - 2 * costs.network_usd
        equity[b:] += net
        # an exit at the open frees the slot for entries at that same bar; an intrabar exit, from the next
        frees = j + p.start + (0 if reason == "time" else 1)
        heapq.heappush(open_heap, (frees, len(trades), notional + net))
        cash -= notional
        busy_until[k] = j + size.cooldown_bars + 1 - costs.delay_bars

    return Result(trades, equity, capital, lo, hi, panel.t0,
                  panel.bar_seconds, skipped, in_scope, dead_in_scope)


def period_bars(panel: Panel, rule: Rule) -> tuple[int, int]:
    """Grid range [lo, hi) of the rule's period, clipped to the data."""
    def ts(day: str) -> int:
        return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())

    lo = max(0, -(-(ts(rule.universe.period.from_) - panel.t0) // panel.bar_seconds))
    hi = min(panel.n_bars, (ts(rule.universe.period.to) - panel.t0) // panel.bar_seconds)
    return int(lo), int(hi)


def simulate(panel: Panel, rule: Rule, mode: str = "normal", costs: Costs = Costs()) -> Result:
    """Whole period of the rule. mode='naive' is the common backtest: survivors only and no costs."""
    lo, hi = period_bars(panel, rule)
    prep = prepare(panel, rule)
    if mode == "naive":
        return run(prep, lo, hi, NO_COSTS, exclude_dead=True)
    return run(prep, lo, hi, costs)


def dumps(obj) -> str:
    """Deterministic JSON: sorted keys, no spaces."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


if __name__ == "__main__":
    from engine import snapshot

    ap = argparse.ArgumentParser()
    ap.add_argument("--rule", required=True)
    ap.add_argument("--path", default="fixtures")
    ap.add_argument("--mode", default="normal", choices=["normal", "naive"])
    a = ap.parse_args()
    rule = parse(json.loads(Path(a.rule).read_text()))
    snap = snapshot.load(Path(a.path))
    result = simulate(Panel.from_snapshot(snap, bar_seconds=rule.bar_seconds), rule, a.mode)
    print(dumps({"snapshot": snap.id, "rule_sha256": rule.sha256(), "mode": a.mode, **result.to_dict()}))
