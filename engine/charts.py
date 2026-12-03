"""Chart catalog. Every chart is a small spec built from the stored report: the web app draws it as SVG,
`png` draws the same spec with matplotlib and `csv_rows` writes it as a table, so the three always agree.
Nothing here runs the simulation.

Kinds: lines (x = timestamps, or offsets when x_kind is "offset"), bars, hist, treemap, scatter, price.
"""
import io

import numpy as np

EXPLORATORY = "exploratory, on a final period already judged"

CATALOG = {
    "G1": {"title": "Net equity curve", "kind": "lines", "unit": "return on capital", "format": "pct",
           "look_for": "Whether the rule's line ends above both benchmarks, and how wide the 90% band is around it."},
    "G2": {"title": "Pool map", "kind": "treemap", "unit": "net result per pool, USD", "format": "usd",
           "look_for": "Whether the result comes from many pools or from a few. Dashed borders are pools that are dead today; grey ones had no trades."},
    "G3": {"title": "Placebo histogram", "kind": "hist", "unit": "Sharpe ratio", "format": "num",
           "look_for": "Whether the rule's Sharpe sits to the right of the threshold line. Left of it, random timing does as well."},
    "G4": {"title": "Where the result comes from", "kind": "bars", "unit": "% of capital per year", "format": "num",
           "look_for": "How much of the price result is eaten by fees, impact, network cost and forced liquidations."},
    "G5": {"title": "With and without dead pools", "kind": "bars", "unit": "return on capital", "format": "pct",
           "look_for": "The gap between the two bars is what a backtest that only sees surviving pools would hide."},
    "G6": {"title": "Drawdown", "kind": "lines", "unit": "fall from the previous peak", "format": "pct",
           "look_for": "How deep the account fell from its previous high and how long it stayed there."},
    "G7": {"title": "Pool price with the rule's trades", "kind": "price", "unit": "price, USD", "format": "num",
           "look_for": "Where the rule bought (up triangles) and sold (down triangles) on this pool's price."},
}
CATALOG.update({
    "A1": {"title": "Concentration", "kind": "bars", "unit": "net result, USD", "format": "usd",
           "look_for": "How much of the result is left once the 5 best pools or the 10 best trades are taken away."},
    "A2": {"title": "Result by hour of day or day of week", "kind": "bars", "unit": "net result, USD", "format": "usd",
           "look_for": "Whether the result depends on a time of day or a day of the week (UTC, by entry time)."},
    "A3": {"title": "Result by pool size", "kind": "bars", "unit": "net result, USD", "format": "usd",
           "look_for": "Whether it only works in small pools, where real price impact weighs more. Size is the pool's 24h volume at the signal."},
    "A4": {"title": "Result by pool age", "kind": "bars", "unit": "net result, USD", "format": "usd",
           "look_for": "Whether the result comes from pools that had just appeared. Age counts from the pool's first candle in the data."},
    "A5": {"title": "Distribution of returns per trade", "kind": "hist", "unit": "net return per trade", "format": "pct",
           "look_for": "How fat the losses are next to the gains: a long left tail means a few trades do most of the damage."},
    "A6": {"title": "Holding time against result", "kind": "scatter", "unit": "net return per trade", "format": "pct",
           "look_for": "Whether trades held longer lose more than short ones."},
    "A7": {"title": "Streaks", "kind": "bars", "unit": "trades in a row (winning above zero, losing below)", "format": "num",
           "look_for": "How long the runs of winning and losing trades are, in the order they happened."},
    "A8": {"title": "Open positions over time", "kind": "lines", "unit": "open positions", "format": "num",
           "look_for": "How much of the position limit was in use and when the rule sat idle."},
    "A9": {"title": "Cost against order size", "kind": "scatter", "unit": "costs as a share of the order", "format": "pct",
           "look_for": "Where fees and price impact start to eat the result as the order grows."},
    "A10": {"title": "Cumulative return by DEX", "kind": "lines", "unit": "return on capital", "format": "pct",
            "look_for": "Which venues add to the result and which take from it. The lines add up to the rule's net return."},
    "A11": {"title": "Before and after the signal", "kind": "lines", "unit": "average price change from the signal bar", "format": "pct",
            "look_for": "What the price did on average in the 24 bars before and after each signal. A flat or falling right side means the signal carries no edge."},
})
REPORT_CHARTS = ["G1", "G2", "G3", "G4", "G5", "G6", "G7"]
GALLERY = [f"A{i}" for i in range(1, 12)]


def _split(items: list, x: float, y: float, w: float, h: float, out: list) -> None:
    """Treemap by halving: split the items in two groups of similar total, cut the longer side in that proportion."""
    if len(items) == 1:
        out.append((items[0][1], x, y, w, h))
        return
    total, acc, k = sum(s for s, _ in items), 0.0, 0
    while k < len(items) - 1 and acc + items[k][0] <= total / 2:
        acc += items[k][0]
        k += 1
    k = max(k, 1)
    share = sum(s for s, _ in items[:k]) / total
    if w >= h:
        _split(items[:k], x, y, w * share, h, out)
        _split(items[k:], x + w * share, y, w * (1 - share), h, out)
    else:
        _split(items[:k], x, y, w, h * share, out)
        _split(items[k:], x, y + h * share, w, h * (1 - share), out)


def treemap(sizes: list[float]) -> list[tuple[float, float, float, float]]:
    """Rectangles (x, y, w, h) in the unit square, one per size, in the order given."""
    floor = max(sizes, default=0) * 1e-4 or 1.0
    items = sorted(((max(s, floor), i) for i, s in enumerate(sizes)), key=lambda t: (-t[0], t[1]))
    out: list = []
    if items:
        _split(items, 0.0, 0.0, 1.0, 1.0, out)
    rects = dict((i, r) for i, *r in out)
    return [tuple(rects[i]) for i in range(len(sizes))]


def _g1(r):
    p = r["charts"]["G1"]["points"]
    return {"x": [q["ts"] for q in p], "band": {"low": [q["low"] for q in p], "high": [q["high"] for q in p], "name": "90% bootstrap band"},
            "series": [{"name": "rule, net of costs", "values": [q["strategy"] for q in p]},
                       {"name": "buy and hold, equal weight", "values": [q["buy_and_hold"] for q in p]},
                       {"name": f"dollars at {r['tests'][5]['usd_annual_rate'] * 100:g}% a year", "values": [q["usd"] for q in p]}]}


def _g2(r):
    pools = r["charts"]["G2"]["pools"]
    rects = treemap([p["volume_usd"] for p in pools])
    return {"items": [{"label": p["name"] or p["address"][:6], "address": p["address"], "dex": p["dex"], "size": p["volume_usd"],
                       "value": p["net_pnl_usd"], "trades": p["trades"], "dashed": p["dead"], "rect": list(rects[i])}
                      for i, p in enumerate(pools)], "size_label": "volume in the period, USD"}


def _g3(r):
    g = r["charts"]["G3"]
    vals = g["placebo_sharpes"]
    lo, hi = min(vals + [g["real_sharpe"], g["threshold"]]), max(vals + [g["real_sharpe"], g["threshold"]])
    counts, edges = np.histogram(vals, bins=30, range=(lo, hi if hi > lo else lo + 1))
    return {"values": vals, "edges": [float(e) for e in edges], "counts": [int(c) for c in counts], "y_label": "placebos",
            "lines": [{"name": "this rule", "value": g["real_sharpe"]},
                      {"name": f"threshold (percentile {g['percentile'] * 100:.1f}, N = {g['n_rules']})", "value": g["threshold"]}]}


def _g4(r):
    b = r["charts"]["G4"]["bars"]
    return {"categories": [x["name"] for x in b], "series": [{"name": "% of capital per year", "values": [x["annual_pct_of_capital"] for x in b]},
                                                             {"name": "USD", "values": [x["usd"] for x in b]}]}


def _g5(r):
    g = r["charts"]["G5"]
    return {"categories": [x["name"] for x in g["bars"]], "series": [{"name": "return on capital", "values": [x["value"] for x in g["bars"]]}],
            "note": f"Difference: {g['difference_points']:+.1f} points"}


def _g6(r):
    g = r["charts"]["G6"]
    return {"x": [q["ts"] for q in g["points"]], "series": [{"name": "drawdown", "values": [q["drawdown"] for q in g["points"]]}],
            "marks": [{"ts": g["worst"]["peak_ts"], "label": "peak"}, {"ts": g["worst"]["trough_ts"], "label": f"worst: {g['worst']['value'] * 100:.1f}%"}]}


def _g7(r, pool=None, candles=None):
    trades = [t for t in r["trades"] if t["pool"] == pool]
    marks = [m for t in trades for m in ({"ts": t["entry_ts"], "price": t["entry_price"], "type": "buy"},
                                         {"ts": t["exit_ts"], "price": t["exit_price"], "type": "sell", "reason": t["reason"]})]
    ts, close = candles if candles is not None else ([], [])
    return {"pool": pool, "x": [int(v) for v in ts], "series": [{"name": "close", "values": [float(v) for v in close]}], "marks": marks,
            "net_pnl_usd": sum(t["net_pnl"] for t in trades)}


def _ret(t):
    return t["net_pnl"] / t["notional_usd"] if t["notional_usd"] else 0.0


def _grouped(trades, keys, key):
    """Net result per group, in the order of `keys`. Every trade lands in exactly one group."""
    total = dict.fromkeys(keys, 0.0)
    for t in trades:
        total[key(t)] += t["net_pnl"]
    return {"categories": list(keys), "series": [{"name": "net result, USD", "values": [total[k] for k in keys]}]}


def _a1(r):
    net = r["metrics"]["net_pnl_usd"]
    pools = sorted((p["net_pnl_usd"] for p in r["charts"]["G2"]["pools"]), reverse=True)[:5]
    best = sorted((t["net_pnl"] for t in r["trades"]), reverse=True)[:10]
    top_pools, top_trades = sum(v for v in pools if v > 0), sum(v for v in best if v > 0)
    return {"categories": ["all trades", "without the 5 best pools", "without the 10 best trades"],
            "series": [{"name": "net result, USD", "values": [net, net - top_pools, net - top_trades]}],
            "note": f"The 5 best pools made ${top_pools:,.0f} and the 10 best trades ${top_trades:,.0f}."}


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _a2(r, by="hour"):
    if by == "weekday":
        return {**_grouped(r["trades"], DAYS, lambda t: DAYS[(t["entry_ts"] // 86400 + 3) % 7]), "by": "weekday"}   # 1970-01-01 was a Thursday
    return {**_grouped(r["trades"], [f"{h:02d}" for h in range(24)], lambda t: f"{t['entry_ts'] % 86400 // 3600:02d}"), "by": "hour"}


def _a3(r):
    sizes = [t["pool_volume_24h_usd"] for t in r["trades"]]
    q = [float(v) for v in np.quantile(sizes, [0.25, 0.5, 0.75])] if sizes else [0, 0, 0]
    k = lambda v: f"${v / 1000:,.0f}k"
    keys = [f"under {k(q[0])}", f"{k(q[0])} to {k(q[1])}", f"{k(q[1])} to {k(q[2])}", f"over {k(q[2])}"]
    return _grouped(r["trades"], keys, lambda t: keys[sum(t["pool_volume_24h_usd"] > v for v in q)])


def _a4(r):
    keys = ["under 1 day", "1 to 7 days", "7 to 30 days", "over 30 days"]
    return _grouped(r["trades"], keys, lambda t: keys[sum(t["pool_age_hours"] >= h for h in (24, 168, 720))])


def _a5(r):
    vals = [_ret(t) for t in r["trades"]]
    counts, edges = np.histogram(vals, bins=30) if vals else (np.zeros(1, int), np.array([0.0, 1.0]))
    return {"values": vals, "edges": [float(e) for e in edges], "counts": [int(c) for c in counts], "y_label": "trades",
            "lines": [{"name": "average", "value": float(np.mean(vals)) if vals else 0.0},
                      {"name": "median", "value": float(np.median(vals)) if vals else 0.0}]}


def _a6(r):
    return {"x_label": "bars held", "points": [{"x": t["bars_held"], "y": _ret(t)} for t in r["trades"]]}


def _a7(r):
    runs = []
    for t in sorted(r["trades"], key=lambda t: (t["exit_ts"], t["entry_ts"], t["pool"])):
        sign = 1 if t["net_pnl"] >= 0 else -1
        if runs and runs[-1] * sign > 0:
            runs[-1] += sign
        else:
            runs.append(sign)
    return {"categories": [str(i + 1) for i in range(len(runs))], "series": [{"name": "trades in a row", "values": runs}],
            "note": f"Longest winning streak: {max([v for v in runs if v > 0], default=0)}. Longest losing streak: {-min([v for v in runs if v < 0], default=0)}."}


def _a8(r):
    trades = r["trades"]
    if not trades:
        return {"x": [], "series": [{"name": "open positions", "values": []}]}
    t0, t1 = min(t["entry_ts"] for t in trades), max(t["exit_ts"] for t in trades)
    change = np.zeros((t1 - t0) // 3600 + 2, int)
    for t in trades:
        change[(t["entry_ts"] - t0) // 3600] += 1
        change[(t["exit_ts"] - t0) // 3600] -= 1
    held = np.cumsum(change)[:-1]
    return {"x": [int(t0 + 3600 * i) for i in range(len(held))], "series": [{"name": "open positions", "values": [int(v) for v in held]}],
            "note": f"Limit: {r['rule']['sizing']['max_open_positions']} positions. Peak: {int(held.max())}."}


def _a9(r):
    return {"x_label": "order size, USD", "points": [{"x": t["notional_usd"], "y": (t["fees"] + t["impact"] + t["network"]) / t["notional_usd"]}
                                                     for t in r["trades"] if t["notional_usd"]]}


def _a10(r):
    xs, cap = [p["ts"] for p in r["charts"]["G1"]["points"]], r["metrics"]["capital_usd"]
    count = {}
    for t in r["trades"]:
        count[t["dex"]] = count.get(t["dex"], 0) + 1
    top = sorted(count, key=lambda d: (-count[d], d))[:5]
    names = top + (["other"] if len(count) > 5 else [])
    series = []
    for name in names:
        mine = [t for t in r["trades"] if (t["dex"] == name if name != "other" else t["dex"] not in top)]
        series.append({"name": name, "values": [sum(t["net_pnl"] for t in mine if i == len(xs) - 1 or t["exit_ts"] <= x) / cap for i, x in enumerate(xs)]})
    return {"x": xs, "series": series}


def _a11(r):
    p = r["event_study"]["points"]
    return {"x": [q["offset"] for q in p], "x_kind": "offset", "x_label": "bars from the signal",
            "band": {"low": [q["low"] for q in p], "high": [q["high"] for q in p], "name": "90% interval of the average"},
            "series": [{"name": f"average over {r['event_study']['events']} signals", "values": [q["mean"] for q in p]}]}


BUILDERS = {"A1": _a1, "A2": _a2, "A3": _a3, "A4": _a4, "A5": _a5, "A6": _a6, "A7": _a7, "A8": _a8, "A9": _a9, "A10": _a10, "A11": _a11,
            "G1": _g1, "G2": _g2, "G3": _g3, "G4": _g4, "G5": _g5, "G6": _g6, "G7": _g7}


def spec(report: dict, chart_id: str, **params) -> dict:
    """The data of one chart, ready to draw. Raises KeyError for an id outside the catalog."""
    meta = CATALOG[chart_id]
    label = {"label": EXPLORATORY} if chart_id in GALLERY else {}
    return {"id": chart_id, **meta, **label, **BUILDERS[chart_id](report, **params)}


def csv_rows(s: dict) -> list[list]:
    """The chart's data as a table: header row first."""
    kind = s["kind"]
    if kind in ("lines", "price") and "points" not in s:
        band = s.get("band")
        head = [s.get("x_label", "ts")] + [x["name"] for x in s["series"]] + (["band low", "band high"] if band else [])
        rows = [[t] + [x["values"][i] for x in s["series"]] + ([band["low"][i], band["high"][i]] if band else []) for i, t in enumerate(s["x"])]
        if kind == "price":
            rows += [["trade", m["ts"], m["type"], m["price"]] for m in s["marks"]]
        return [head] + rows
    if kind == "bars":
        return [["category"] + [x["name"] for x in s["series"]]] + [[c] + [x["values"][i] for x in s["series"]] for i, c in enumerate(s["categories"])]
    if kind == "hist":
        return [["value"]] + [[v] for v in s["values"]] + [[f"{ln['name']}: {ln['value']}"] for ln in s["lines"]]
    if kind == "treemap":
        return [["label", "address", "dex", s["size_label"], s["unit"], "trades", "dead"]] + \
               [[i["label"], i["address"], i["dex"], i["size"], i["value"], i["trades"], i["dashed"]] for i in s["items"]]
    if kind == "scatter":
        return [[s["x_label"], s["unit"]]] + [[p["x"], p["y"]] for p in s["points"]]
    raise ValueError(kind)


def to_csv(rows: list[list]) -> str:
    import csv
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


# --- PNG ----------------------------------------------------------------------------------------

GOOD, BAD, INK, MUTED = "#1a7f4b", "#b3261e", "#1a1a1e", "#8a8a8f"
LINES = [INK, "#3b6fb6", MUTED, "#c77d0a", "#7a4fb5", "#1a7f4b"]


def _fmt(s: dict):
    from matplotlib.ticker import FuncFormatter
    if s["format"] == "pct":
        return FuncFormatter(lambda v, _: f"{v * 100:.0f}%")
    if s["format"] == "usd":
        return FuncFormatter(lambda v, _: f"${v:,.0f}")
    return FuncFormatter(lambda v, _: f"{v:g}")


def png(s: dict, label: str | None = None) -> bytes:
    label = label or s.get("label")
    """Draw a spec. `label` is stamped on the image (the exploratory tag of charts made after the verdict)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from datetime import datetime, timezone

    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=110)
    kind = s["kind"]
    dates = lambda xs: [datetime.fromtimestamp(t, tz=timezone.utc) for t in xs]
    if kind in ("lines", "price"):
        offsets = s.get("x_kind") == "offset"
        x = s["x"] if offsets else dates(s["x"])
        if s.get("band"):
            ax.fill_between(x, s["band"]["low"], s["band"]["high"], color=MUTED, alpha=0.2, label=s["band"]["name"], linewidth=0)
        for i, ser in enumerate(s["series"]):
            ax.plot(x, ser["values"], label=ser["name"], color=LINES[i % len(LINES)], linewidth=2 if i == 0 else 1.2)
        for m in s.get("marks", []):
            if kind == "price":
                ax.scatter(dates([m["ts"]]), [m["price"]], marker="^" if m["type"] == "buy" else "v", color=GOOD if m["type"] == "buy" else BAD, zorder=3)
            else:
                ax.axvline(dates([m["ts"]])[0], color=BAD, linestyle=":", linewidth=1)
                ax.annotate(m["label"], (dates([m["ts"]])[0], ax.get_ylim()[0]), fontsize=8, color=BAD, rotation=90, va="bottom", ha="right")
        ax.axhline(0, color=MUTED, linewidth=0.6)
        if offsets:
            ax.axvline(0, color=MUTED, linewidth=0.6)
            ax.set_xlabel(s["x_label"])
        else:
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
            ax.set_xlabel("date (UTC)")
        ax.legend(fontsize=8, frameon=False)
    elif kind == "bars":
        vals = s["series"][0]["values"]
        ax.bar(s["categories"], vals, color=[GOOD if v >= 0 else BAD for v in vals])
        ax.axhline(0, color=MUTED, linewidth=0.6)
        ax.tick_params(axis="x", labelsize=8, rotation=15 if 4 < len(vals) <= 12 else 0)
        if len(vals) > 24:
            ax.set_xticks([])
    elif kind == "hist":
        ax.bar(s["edges"][:-1], s["counts"], width=np.diff(s["edges"]), align="edge", color=MUTED)
        for ln, c in zip(s["lines"], [INK, BAD]):
            ax.axvline(ln["value"], color=c, linewidth=1.6, label=ln["name"])
        ax.set_xlabel(s["unit"])
        ax.legend(fontsize=8, frameon=False)
    elif kind == "treemap":
        top = max((abs(i["value"]) for i in s["items"]), default=1) or 1
        for i in s["items"]:
            x, y, w, h = i["rect"]
            shade = min(abs(i["value"]) / top, 1) * 0.75 + 0.25
            color = "#d9d9dc" if i["trades"] == 0 else (GOOD if i["value"] >= 0 else BAD)
            ax.add_patch(plt.Rectangle((x, 1 - y - h), w, h, facecolor=color, alpha=1 if i["trades"] == 0 else shade,
                                       edgecolor=INK if i["dashed"] else "white", linestyle="--" if i["dashed"] else "-", linewidth=0.8))
            if w * h > 0.012:
                ax.text(x + w / 2, 1 - y - h / 2, i["label"][:14], ha="center", va="center", fontsize=7)
        ax.set_xlim(0, 1), ax.set_ylim(0, 1), ax.set_xticks([]), ax.set_yticks([])
    elif kind == "scatter":
        ax.scatter([p["x"] for p in s["points"]], [p["y"] for p in s["points"]], s=12, color=INK, alpha=0.6)
        ax.axhline(0, color=MUTED, linewidth=0.6)
        ax.set_xlabel(s["x_label"])
    if kind != "treemap":
        ax.yaxis.set_major_formatter(_fmt(s) if kind != "hist" else ax.yaxis.get_major_formatter())
        ax.set_ylabel(s.get("y_label") if kind == "hist" else s["unit"])
        ax.spines[["top", "right"]].set_visible(False)
    ax.set_title(s["title"] + (f" · {s['unit']}" if kind == "treemap" else ""), loc="left", fontsize=12, fontweight="bold")
    fig.text(0.01, 0.01, s["look_for"] + (f"  [{label}]" if label else ""), fontsize=7.5, color=MUTED, wrap=True)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()
