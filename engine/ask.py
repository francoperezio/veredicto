"""A question about a result, answered with the chart that shows it. All of it code, no language model.

The model (engine/translator) only fills a form: which table, which fields, which mark. This module checks
the form, draws the chart from numbers the engine already computed, and lists the facts of that chart a
caption may point at, each with its value already formatted. A caption never carries a number of its own.
"""
from datetime import datetime, timezone
from typing import Literal

import numpy as np
from pydantic import BaseModel

from engine import charts, report as full_report
from engine.simulate import Prepared, Result

MAX_POINTS = 800        # ponytail: a scatter keeps every k-th trade past this; bin it if the cloud ever hides the shape
MAX_BARS = 12
MAX_SERIES = 5
FINAL, DEVELOPMENT = "final period", "development period, exploratory"

# field -> (kind, format, how it reads). kind: num | cat | time
FIELDS = {
    "trades": {
        "net_return": ("num", "pct", "net return of the trade, on its size"),
        "net_pnl_usd": ("num", "usd", "net result of the trade in USD"),
        "cost_share": ("num", "pct", "fees, price impact and network cost as a share of the order"),
        "notional_usd": ("num", "usd", "order size in USD"),
        "hold_hours": ("num", "num", "hours the position was held"),
        "pool_age_hours": ("num", "num", "age of the pool at the signal, in hours"),
        "pool_volume_24h_usd": ("num", "usd", "24h volume of the pool at the signal"),
        "entry_hour": ("cat", "num", "hour of day of the entry, UTC"),
        "weekday": ("cat", "num", "day of the week of the entry, UTC"),
        "dex": ("cat", "num", "venue"),
        "pool": ("cat", "num", "pool name"),
        "exit_reason": ("cat", "num", "why the position was closed"),
        "pool_fate": ("cat", "num", "whether the pool is dead today"),
        "outcome": ("cat", "num", "winning or losing trade"),
        "entry_day": ("time", "num", "day of the entry"),
    },
    "days": {
        "day": ("time", "num", "calendar day, UTC"),
        "equity_return": ("num", "pct", "cumulative net return on capital at the end of the day"),
        "drawdown": ("num", "pct", "fall of the account from its previous peak"),
        "daily_return": ("num", "pct", "net return on capital of that day alone"),
    },
    "pools": {
        "pool": ("cat", "num", "pool name"),
        "dex": ("cat", "num", "venue"),
        "pool_fate": ("cat", "num", "whether the pool is dead today"),
        "net_pnl_usd": ("num", "usd", "net result of the rule in the pool, USD"),
        "trades": ("num", "num", "trades of the rule in the pool"),
        "volume_usd": ("num", "usd", "volume of the pool in the period, USD"),
    },
}
ROW = {"trades": "trades", "days": "days", "pools": "pools"}
AGGS = {"sum": "total", "mean": "average", "median": "median", "count": "number of", "win_rate": "share of winning"}


class Form(BaseModel):
    """What the model fills in. Empty strings mean "not used"."""
    catalog: str = ""                                   # an id of the fixed catalog, or "" for a chart built from fields
    by: str = ""                                        # A2 only: hour | weekday
    dataset: Literal["trades", "days", "pools"] = "trades"
    mark: Literal["bars", "line", "scatter", "hist"] = "bars"
    x: str = ""
    y: str = ""
    agg: Literal["sum", "mean", "median", "count", "win_rate"] = "sum"
    split: str = ""                                     # line only: one line per value of this field
    cumulative: bool = False                            # line over trades only: running total
    title: str = ""


class Invalid(ValueError):
    """The form asks for something the tables cannot give."""


# --- the tables ---------------------------------------------------------------------------------

def _trade(t: dict, name: dict) -> dict:
    n = t["notional_usd"] or 0.0
    return {"net_return": t["net_pnl"] / n if n else 0.0, "net_pnl_usd": t["net_pnl"],
            "cost_share": (t["fees"] + t["impact"] + t["network"]) / n if n else 0.0, "notional_usd": n,
            "hold_hours": (t["exit_ts"] - t["entry_ts"]) / 3600, "pool_age_hours": t["pool_age_hours"],
            "pool_volume_24h_usd": t["pool_volume_24h_usd"], "entry_hour": f"{t['entry_ts'] % 86400 // 3600:02d}",
            "weekday": charts.DAYS[(t["entry_ts"] // 86400 + 3) % 7], "dex": t["dex"], "pool": name.get(t["pool"]) or t["pool"][:6],
            "exit_reason": t["reason"].replace("_", " "), "pool_fate": "dead today" if t["dead_pool"] else "alive today",
            "outcome": "winning" if t["net_pnl"] > 0 else "losing", "entry_day": t["entry_ts"] // 86400 * 86400}


def _tables(trades: list[dict], pools: list[dict], days: list[dict], basis: str) -> dict:
    name = {p["address"]: p["name"] for p in pools}
    for i, d in enumerate(days):
        d["daily_return"] = d["equity_return"] - (days[i - 1]["equity_return"] if i else 0.0)
    return {"basis": basis, "trades": [_trade(t, name) for t in trades], "days": days,
            "pools": [{"pool": p["name"] or p["address"][:6], "dex": p["dex"], "pool_fate": "dead today" if p["dead"] else "alive today",
                       "net_pnl_usd": p["net_pnl_usd"], "trades": p["trades"], "volume_usd": p["volume_usd"]} for p in pools if p["trades"]]}


def tables_of_report(r: dict) -> dict:
    """The three tables of a stored report: nothing is recomputed."""
    g1, g6 = r["charts"]["G1"]["points"], r["charts"]["G6"]["points"]
    days = [{"day": a["ts"], "equity_return": a["strategy"], "drawdown": b["drawdown"]} for a, b in zip(g1, g6)]
    return _tables(r["trades"], r["charts"]["G2"]["pools"], days, FINAL)


def tables_of_run(prep: Prepared, lo: int, hi: int, run: Result, names: dict) -> dict:
    """The same tables from a run on the development period (a rule that was already explored there)."""
    ends = full_report.day_ends(run)
    dd = full_report.drawdown(run)[0]
    starts = np.concatenate([[0], ends[:-1] + 1])
    days = [{"day": int(prep.panel.ts(lo + e)), "equity_return": float(run.equity[e] / run.capital), "drawdown": float(dd[s:e + 1].min())}
            for s, e in zip(starts, ends)]
    return _tables([row for row, _, _ in full_report.trade_rows(prep, run.trades)],
                   full_report.pool_rows(prep, lo, hi, run.trades, names), days, DEVELOPMENT)


# --- form -> chart ------------------------------------------------------------------------------

def _field(form: Form, name: str, kinds: tuple[str, ...]) -> tuple[str, str]:
    f = FIELDS[form.dataset].get(name)
    if f is None or f[0] not in kinds:
        raise Invalid(f"{form.dataset}.{name or '(empty)'} is not a {' or '.join(kinds)} field")
    return f[1], f[2]


def _agg(rows: list[dict], y: str, agg: str) -> float:
    if agg == "count":
        return float(len(rows))
    vals = [r[y] for r in rows]
    if not vals:
        return 0.0
    if agg == "win_rate":
        return float(np.mean([v > 0 for v in vals]))
    return float({"sum": np.sum, "mean": np.mean, "median": np.median}[agg](vals))


def _measure(form: Form) -> tuple[str, str]:
    """(format, unit text) of the bar or line being drawn."""
    if form.agg == "count":
        return "num", f"number of {ROW[form.dataset]}"
    fmt, reads = _field(form, form.y, ("num",))
    if form.agg == "win_rate":
        return "pct", f"share of {ROW[form.dataset]} with a positive {form.y.replace('_', ' ')}"
    return fmt, f"{AGGS[form.agg]} {reads}"


def _buckets(rows: list[dict], x: str, fmt: str) -> tuple[list[str], list[list[dict]]]:
    """Quartile buckets of a numeric field, labelled with their edges."""
    q = [float(v) for v in np.quantile([r[x] for r in rows], [0.25, 0.5, 0.75])]
    k = (lambda v: f"${v / 1000:,.0f}k" if abs(v) >= 1000 else f"${v:,.0f}") if fmt == "usd" else (lambda v: f"{v * 100:.1f}%") if fmt == "pct" else (lambda v: f"{v:,.0f}")
    keys = [f"under {k(q[0])}", f"{k(q[0])} to {k(q[1])}", f"{k(q[1])} to {k(q[2])}", f"over {k(q[2])}"]
    groups = [[] for _ in keys]
    for r in rows:
        groups[sum(r[x] > v for v in q)].append(r)
    return keys, groups


def _bars(form: Form, rows: list[dict]) -> dict:
    kind = FIELDS[form.dataset].get(form.x, ("", "", ""))[0]
    fmt, unit = _measure(form)
    if kind == "num":
        keys, groups = _buckets(rows, form.x, FIELDS[form.dataset][form.x][1])
    else:
        _field(form, form.x, ("cat",))
        by = {}
        for r in rows:
            by.setdefault(r[form.x], []).append(r)
        if form.x in ("entry_hour", "weekday"):
            keys = [k for k in ([f"{h:02d}" for h in range(24)] if form.x == "entry_hour" else charts.DAYS) if k in by]
        else:       # the groups with most rows; the rest is left out and said so
            keys = sorted(by, key=lambda k: (-len(by[k]), k))[:MAX_BARS]
            keys.sort(key=lambda k: (-_agg(by[k], form.y, form.agg), k))
        groups = [by[k] for k in keys]
        left = len(by) - len(keys)
    out = {"kind": "bars", "format": fmt, "unit": unit, "categories": [str(k) for k in keys],
           "series": [{"name": unit, "values": [_agg(g, form.y, form.agg) for g in groups]}]}
    if kind != "num" and left > 0:
        out["note"] = f"The {len(keys)} groups with most {ROW[form.dataset]}; {left} smaller ones are not drawn."
    return out


def _line(form: Form, rows: list[dict]) -> dict:
    _field(form, form.x, ("time",))
    if form.dataset == "days":
        fmt, reads = _field(form, form.y, ("num",))
        return {"kind": "lines", "format": fmt, "unit": reads, "x": [r["day"] for r in rows], "series": [{"name": form.y.replace("_", " "), "values": [r[form.y] for r in rows]}]}
    fmt, unit = _measure(form)
    xs = sorted({r[form.x] for r in rows})
    names = [None]
    if form.split:
        _field(form, form.split, ("cat",))
        count = {}
        for r in rows:
            count[r[form.split]] = count.get(r[form.split], 0) + 1
        names = sorted(count, key=lambda k: (-count[k], k))[:MAX_SERIES]
    series = []
    for n in names:
        mine = [r for r in rows if n is None or r[form.split] == n]
        vals = [_agg([r for r in mine if r[form.x] == x], form.y, form.agg) for x in xs]
        series.append({"name": str(n) if n is not None else unit, "values": [float(v) for v in (np.cumsum(vals) if form.cumulative else vals)]})
    return {"kind": "lines", "format": fmt, "unit": ("running " if form.cumulative else "") + unit + ", by day of entry", "x": xs, "series": series}


def _scatter(form: Form, rows: list[dict]) -> dict:
    _, xr = _field(form, form.x, ("num",))
    fmt, yr = _field(form, form.y, ("num",))
    step = -(-len(rows) // MAX_POINTS) or 1
    return {"kind": "scatter", "format": fmt, "unit": yr, "x_label": xr, "points": [{"x": float(r[form.x]), "y": float(r[form.y])} for r in rows[::step]],
            **({"note": f"Every {step}th of {len(rows)} {ROW[form.dataset]} is drawn."} if step > 1 else {})}


def _hist(form: Form, rows: list[dict]) -> dict:
    fmt, reads = _field(form, form.x, ("num",))
    vals = [float(r[form.x]) for r in rows]
    counts, edges = np.histogram(vals, bins=30)
    return {"kind": "hist", "format": fmt, "unit": reads, "y_label": ROW[form.dataset], "values": vals, "edges": [float(e) for e in edges], "counts": [int(c) for c in counts],
            "lines": [{"name": "median", "value": float(np.median(vals))}, {"name": "average", "value": float(np.mean(vals))}]}


def build(form: Form, tables: dict, report: dict | None = None) -> dict:
    """The chart the form describes, in the spec every renderer already draws. Raises Invalid."""
    if form.catalog:
        if report is None or form.catalog not in charts.CATALOG or form.catalog == "G7":
            raise Invalid(f"no chart {form.catalog} for this result")
        s = charts.spec(report, form.catalog, **({"by": "weekday" if form.by == "weekday" else "hour"} if form.catalog == "A2" else {}))
        s.pop("label", None)
        return {**s, "basis": tables["basis"]}
    rows = tables[form.dataset]
    if not rows:
        raise Invalid(f"there are no {ROW[form.dataset]} to draw")
    body = {"bars": _bars, "line": _line, "scatter": _scatter, "hist": _hist}[form.mark](form, rows)
    title = " ".join(form.title.split())[:80]
    if not title or any(c.isdigit() for c in title):        # a title is words: a figure in it would be the model's own
        title = body["unit"][:1].upper() + body["unit"][1:] + (f" by {form.x.replace('_', ' ')}" if form.mark == "bars" else "")
    return {"id": "Q", "title": title, "look_for": f"{body['unit']}, from the {ROW[form.dataset]} of the {tables['basis']}.", "basis": tables["basis"], **body}


# --- what a caption may point at ----------------------------------------------------------------

def fmt(value: float, how: str) -> str:
    sign = "−" if value < 0 else ""
    v = abs(value)
    if how == "pct":
        return f"{sign}{v * 100:.1f}%"
    if how == "usd":
        return f"{sign}${v:,.0f}"
    return f"{sign}{v:,.2f}".rstrip("0").rstrip(".") if v < 100 else f"{sign}{v:,.0f}"


def _day(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%b %d")


def facts(s: dict) -> list[dict]:
    """Each thing on the chart a caption can focus: {"key", "says", "tag"}. `tag` is the label drawn next to it."""
    how, kind, out = s.get("format", "num"), s["kind"], []
    add = lambda key, says, tag: out.append({"key": key, "says": says, "tag": tag})
    if kind == "bars":
        vals = s["series"][0]["values"]
        for i in sorted(range(len(vals)), key=lambda i: -abs(vals[i]))[:8]:
            add(f"bar:{i}", f"{s['categories'][i]}: {fmt(vals[i], how)}", f"{s['categories'][i]} {fmt(vals[i], how)}")
    elif kind == "lines":
        date = (lambda i: f"{s['x'][i]:+d}") if s.get("x_kind") == "offset" else (lambda i: _day(s["x"][i]))
        many = len(s["series"]) > 1        # with several lines the label has to say which one
        for j, ser in enumerate(s["series"][:4]):
            v = ser["values"]
            if not v:
                continue
            for what, i in (("end", len(v) - 1), ("min", int(np.argmin(v))), ("max", int(np.argmax(v)))):
                word = {"end": "ends at", "min": "lowest point", "max": "highest point"}[what]
                add(f"{what}:{j}", f"{ser['name']}, {word}: {fmt(v[i], how)} ({date(i)})", f"{ser['name']} " * many + fmt(v[i], how))
    elif kind == "hist":
        for i, ln in enumerate(s["lines"]):
            add(f"line:{i}", f"{ln['name']}: {fmt(ln['value'], how)}", f"{ln['name'].split(' (')[0]} {fmt(ln['value'], how)}")
        vals = s.get("values") or []
        if vals and min(vals) < 0 < max(vals):
            below = float(np.mean([v < 0 for v in vals]))
            add("left", f"share of {s['y_label']} below zero: {fmt(below, 'pct')}", f"{fmt(below, 'pct')} below zero")
            add("right", f"share of {s['y_label']} above zero: {fmt(1 - below, 'pct')}", f"{fmt(1 - below, 'pct')} above zero")
    elif kind == "scatter" and len(s["points"]) >= 4:
        mid = float(np.median([p["x"] for p in s["points"]]))
        for key, side, pts in (("low", "lower", [p["y"] for p in s["points"] if p["x"] <= mid]), ("high", "upper", [p["y"] for p in s["points"] if p["x"] > mid])):
            if pts:
                m = float(np.median(pts))
                add(key, f"median {s['unit']} in the {side} half of {s['x_label']}: {fmt(m, how)}", f"median {fmt(m, how)}")
    elif kind == "treemap":
        traded = sorted((i for i in s["items"] if i["trades"]), key=lambda i: i["value"])
        for i in traded[:3] + traded[-3:][::-1] if len(traded) > 6 else traded:
            add(f"tile:{i['address']}", f"{i['label']} ({i['dex']}{', dead today' if i['dashed'] else ''}): {fmt(i['value'], 'usd')} in {i['trades']} trades", f"{i['label']} {fmt(i['value'], 'usd')}")
    return out


def story(headline: str, beats: list[dict], s: dict) -> dict:
    """Check a headline and its beats against the chart: unknown focus keys point at the whole chart, and each
    beat gets the tag of what it points at. With no beats, the chart's own top facts are the story."""
    known = {f["key"]: f for f in facts(s)}
    kept = [{"text": " ".join(b["text"].split())[:120], "focus": b["focus"] if b["focus"] in known else "all",
             "tag": known[b["focus"]]["tag"] if b["focus"] in known else ""} for b in beats[:4] if b.get("text", "").strip()]
    if not kept:
        kept = [{"text": f["says"], "focus": f["key"], "tag": f["tag"]} for f in list(known.values())[:3]] or [{"text": s["look_for"], "focus": "all", "tag": ""}]
    return {"headline": " ".join(headline.split())[:120] or s["title"], "beats": kept}


def menu(report: bool) -> str:
    """The form's options, as the model reads them."""
    lines = []
    if report:
        lines += ["Ready-made charts (set `catalog` to the id):"]
        lines += [f"- {k}: {v['title']}. {v['look_for']}" for k, v in charts.CATALOG.items() if k != "G7"]
    lines += ["", "Tables and their fields (for a chart built from fields, leave `catalog` empty):"]
    for table, fields in FIELDS.items():
        lines += [f"{table}: " + "; ".join(f"{k} ({kind}: {reads})" for k, (kind, _, reads) in fields.items())]
    return "\n".join(lines)
