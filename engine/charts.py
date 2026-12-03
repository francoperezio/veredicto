"""Chart catalog. Every chart is a small spec built from the stored report: the web app draws it as SVG,
`png` draws the same spec with matplotlib and `csv_rows` writes it as a table, so the three always agree.
Nothing here runs the simulation.

Kinds: lines (x = timestamps), bars, hist, treemap, scatter, price.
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
REPORT_CHARTS = ["G1", "G2", "G3", "G4", "G5", "G6", "G7"]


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


BUILDERS = {"G1": _g1, "G2": _g2, "G3": _g3, "G4": _g4, "G5": _g5, "G6": _g6, "G7": _g7}


def spec(report: dict, chart_id: str, **params) -> dict:
    """The data of one chart, ready to draw. Raises KeyError for an id outside the catalog."""
    meta = CATALOG[chart_id]
    return {"id": chart_id, **meta, **BUILDERS[chart_id](report, **params)}


def csv_rows(s: dict) -> list[list]:
    """The chart's data as a table: header row first."""
    kind = s["kind"]
    if kind in ("lines", "price") and "points" not in s:
        band = s.get("band")
        head = ["ts"] + [x["name"] for x in s["series"]] + (["band low", "band high"] if band else [])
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


def _fmt(s: dict):
    from matplotlib.ticker import FuncFormatter
    if s["format"] == "pct":
        return FuncFormatter(lambda v, _: f"{v * 100:.0f}%")
    if s["format"] == "usd":
        return FuncFormatter(lambda v, _: f"${v:,.0f}")
    return FuncFormatter(lambda v, _: f"{v:g}")


def png(s: dict, label: str | None = None) -> bytes:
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
        x = dates(s["x"])
        if s.get("band"):
            ax.fill_between(x, s["band"]["low"], s["band"]["high"], color=MUTED, alpha=0.2, label=s["band"]["name"], linewidth=0)
        for i, ser in enumerate(s["series"]):
            ax.plot(x, ser["values"], label=ser["name"], color=[INK, "#3b6fb6", MUTED][i % 3], linewidth=2 if i == 0 else 1.2)
        for m in s.get("marks", []):
            if kind == "price":
                ax.scatter(dates([m["ts"]]), [m["price"]], marker="^" if m["type"] == "buy" else "v", color=GOOD if m["type"] == "buy" else BAD, zorder=3)
            else:
                ax.axvline(dates([m["ts"]])[0], color=BAD, linestyle=":", linewidth=1)
                ax.annotate(m["label"], (dates([m["ts"]])[0], ax.get_ylim()[0]), fontsize=8, color=BAD, rotation=90, va="bottom", ha="right")
        ax.axhline(0, color=MUTED, linewidth=0.6)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
        ax.set_xlabel("date (UTC)")
        ax.legend(fontsize=8, frameon=False)
    elif kind == "bars":
        vals = s["series"][0]["values"]
        ax.bar(s["categories"], vals, color=[GOOD if v >= 0 else BAD for v in vals])
        ax.axhline(0, color=MUTED, linewidth=0.6)
        ax.tick_params(axis="x", labelsize=8, rotation=15 if len(vals) > 4 else 0)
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
