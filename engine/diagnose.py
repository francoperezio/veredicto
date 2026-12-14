"""Where a run lost its money, and which step of the rule holds that lever.

Every number is a sum over the run's own trades: reading it is no new look at the data, and nothing is
simulated again. A finding names one step of the rule (0 setup, 1 buy, 2 sell, 3 size) and at most one
change to try. The change is a direction to test, counted like any other rule once it runs.
"""
from collections import defaultdict

SETUP, BUY, SELL, SIZE = 0, 1, 2, 3
MIN_SHARE = 0.25          # a cost or a pool is named only when it explains at least this share of the loss
MIN_POOL_TRADES = 3


def _usd(x: float) -> str:
    return f"{'−' if x < 0 else ''}${abs(x):,.0f}"


def _num(x: float) -> float:
    return float(f"{x:.3g}")


def findings(trades: list, rule, names: dict | None = None, top: int = 3) -> list[dict]:
    """The `top` places where the result was lost, worst first. `trades` are simulate.Trade."""
    names = names or {}
    if not trades:
        return [{"kind": "no_trades", "step": BUY, "usd": 0.0, "title": "The rule never bought",
                 "detail": "No bar of the development period met the buy conditions. Loosen one of them.", "change": None}]
    n = len(trades)
    net = sum(t.net_pnl for t in trades)
    gross = sum(t.price_pnl + t.forced_loss for t in trades)
    losses = sum(t.net_pnl for t in trades if t.net_pnl < 0)
    wait = max(2 * rule.sizing.cooldown_bars, 43200 // rule.bar_seconds, 1)     # half a day, or twice what it has
    cooldown = {"field": "sizing.cooldown_bars", "value": wait, "label": f"Try waiting {wait} bars after a sell"}
    out = []

    parts = {k: sum(getattr(t, k) for t in trades) for k in ("fees", "impact", "network")}
    costs = sum(parts.values())
    if costs > 0 and net < 0 and (gross > 0 or costs >= MIN_SHARE * -net):
        if parts["impact"] >= max(parts["fees"], parts["network"]):
            v = _num(rule.sizing.max_pct_bar_volume / 2)
            change = {"field": "sizing.max_pct_bar_volume", "value": v, "label": f"Try at most {v:g}% of the previous bar's volume"}
            why = "Most of it is price impact: the orders are large for these pools."
        else:
            change, why = cooldown, "Most of it is fees: the rule trades often."
        out.append({"kind": "costs", "step": SIZE, "usd": -costs, "change": change,
                    "title": "Costs ate the edge" if gross > 0 else "Costs made the loss deeper",
                    "detail": f"{_usd(gross)} before costs, {_usd(costs)} in costs over {n} trades (${costs / n:,.2f} each). {why}"})

    dead = [t for t in trades if t.dead_pool]
    dead_net = sum(t.net_pnl for t in dead)
    if dead_net < 0:
        gone = [t for t in dead if t.reason == "forced_liquidation"]
        floor = _num(rule.universe.min_volume_24h_usd * 2) or 10000.0
        out.append({"kind": "dead_pools", "step": SETUP, "usd": dead_net,
                    "change": {"field": "universe.min_volume_24h_usd", "value": floor, "label": f"Try a 24h volume floor of {_usd(floor)}"},
                    "title": f"{len(dead)} of {n} trades were in pools that died",
                    "detail": f"They add up to {_usd(dead_net)}."
                              + (f" In {len(gone)} the pool stopped trading with the position open ({_usd(sum(t.net_pnl for t in gone))})." if gone else "")
                              + " The rule could not know that when it bought; a higher volume floor leaves out the thinnest pools."})

    by_reason = defaultdict(list)
    for t in trades:
        if t.reason != "forced_liquidation":       # those are told with the dead pools
            by_reason[t.reason].append(t)
    if by_reason:
        reason, ts = min(sorted(by_reason.items()), key=lambda kv: sum(t.net_pnl for t in kv[1]))
        lost = sum(t.net_pnl for t in ts)
        if lost < 0:
            step, title, detail = SELL, f"Exits by {reason.replace('_', ' ')}: {len(ts)} of {n} trades", f"They add up to {_usd(lost)}."
            sl, tp = rule.exit.stop_loss_pct, rule.exit.take_profit_pct
            if reason == "stop_loss":
                title = f"The stop closed {len(ts)} of {n} trades"
                if sl and tp:
                    need, won = sl / (sl + tp), sum(t.net_pnl > 0 for t in trades) / n
                    detail += f" At +{tp:g}% and −{sl:g}% the rule needs {need:.0%} winners before costs. It had {won:.0%}."
                    if won < need:
                        step, detail = BUY, detail + " The buy conditions let in too many losers."
            elif reason == "time":
                title = f"{len(ts)} of {n} trades ran out of time"
                detail = f"They closed after {rule.exit.max_bars} bars without reaching a target: {_usd(lost)}."
            out.append({"kind": f"exit_{reason}", "step": step, "usd": lost, "title": title, "detail": detail, "change": None})

    by_pool = defaultdict(list)
    for t in trades:
        by_pool[t.pool].append(t)
    repeated = sorted((kv for kv in by_pool.items() if len(kv[1]) >= MIN_POOL_TRADES))
    pool, ts = min(repeated, key=lambda kv: sum(t.net_pnl for t in kv[1]), default=("", []))
    worst = sum(t.net_pnl for t in ts)
    if len(by_pool) > 1 and worst < 0 and worst / losses >= MIN_SHARE:
        out.append({"kind": "one_pool", "step": SIZE, "usd": worst, "change": cooldown,
                    "title": f"One pool took {worst / losses:.0%} of the losses",
                    "detail": f"{len(ts)} trades in {names.get(pool, pool[:8])}: {_usd(worst)}. The rule kept going back to it."})

    out = sorted(out, key=lambda f: (f["usd"], f["kind"]))[:top]
    used = set()
    for f in out:                                   # one change per field: the worse finding keeps it
        if f["change"] and f["change"]["field"] in used:
            f["change"] = None
        elif f["change"]:
            used.add(f["change"]["field"])
    return out


def demo():
    from types import SimpleNamespace as NS
    rule = NS(bar_seconds=3600, sizing=NS(cooldown_bars=0, max_pct_bar_volume=2.0), universe=NS(min_volume_24h_usd=5000.0),
              exit=NS(stop_loss_pct=8.0, take_profit_pct=15.0, max_bars=24))
    t = lambda pool, gross, reason, dead=False, fees=1.0: NS(   # noqa: E731
        pool=pool, reason=reason, dead_pool=dead, fees=fees, impact=0.2, network=0.01,
        price_pnl=0.0 if reason == "forced_liquidation" else gross, forced_loss=gross if reason == "forced_liquidation" else 0.0,
        net_pnl=gross - fees - 0.21)
    assert findings([], rule)[0]["kind"] == "no_trades"
    # earns before costs, loses after: costs lead, fees are the larger part, so the change is the wait
    f = findings([t("a", 1.0, "take_profit"), t("b", 0.5, "time"), t("c", 0.4, "take_profit")], rule)
    assert f[0]["kind"] == "costs" and f[0]["title"] == "Costs ate the edge" and f[0]["change"] == {"field": "sizing.cooldown_bars", "value": 12, "label": "Try waiting 12 bars after a sell"}
    # stops with too few winners point at the buy step; the dead pool and the repeated pool are named with their money
    ts = [t("a", -16, "stop_loss", fees=0.1)] * 5 + [t("b", 30, "take_profit", fees=0.1), t("d", -200, "forced_liquidation", dead=True, fees=0.1)]
    f = findings(ts, rule, {"a": "AAA / SOL"})
    kinds = [x["kind"] for x in f]
    assert kinds == ["dead_pools", "exit_stop_loss", "one_pool"], kinds
    assert f[0]["change"]["value"] == 10000.0 and "$200" in f[0]["detail"]
    assert f[1]["step"] == BUY and "needs 35% winners" in f[1]["detail"]
    assert "AAA / SOL" in f[2]["detail"] and [x["usd"] for x in f] == sorted(x["usd"] for x in f)
    assert findings(ts, rule) == findings(ts, rule)
    print("diagnose ok")


if __name__ == "__main__":
    demo()
