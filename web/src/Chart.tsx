import { useEffect, useState } from "react";
import { api } from "./api";
import { usd } from "./cards";

// One renderer per chart kind. The data comes ready from the server (engine/charts.py), the same spec the PNG and the CSV use.
export const W = 720, H = 280, L = 58, R = 12, T = 12, B = 30;
export const COLORS = ["#ececf0", "#4d8dff", "#8b8b93", "#e5a83b", "#a78bfa", "#3fb37f"], DASH = ["", "6 3", "2 3", "", "6 3", "2 3"];
export const GOOD = "#3fb37f", BAD = "#ef5b5b";

export const tick = (s: any, v: number) => (s.format === "pct" ? `${(v * 100).toFixed(Math.abs(v) < 0.1 && v !== 0 ? 1 : 0)}%` : s.format === "usd" ? usd(v) : String(Number(v.toPrecision(3))));
export const dateOf = (ts: number) => new Date(ts * 1000).toISOString().slice(5, 10);
export const range = (vals: number[]) => { const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals); return hi > lo ? [lo, hi] : [lo, lo + 1]; };
export const scale = (lo: number, hi: number, a: number, b: number) => (v: number) => a + ((v - lo) / (hi - lo || 1)) * (b - a);

export function Axes({ s, lo, hi, y, xLabels }: { s: any; lo: number; hi: number; y: (v: number) => number; xLabels?: [number, string][] }) {
  const ticks = [0, 1, 2, 3, 4].map((i) => lo + ((hi - lo) * i) / 4);
  return (
    <g className="axes">
      {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text x={L - 6} y={y(v) + 4} textAnchor="end">{tick(s, v)}</text></g>)}
      {lo < 0 && hi > 0 && <line className="zero" x1={L} x2={W - R} y1={y(0)} y2={y(0)} />}
      {xLabels?.map(([x, t]) => <text key={x} x={x} y={H - 8} textAnchor="middle">{t}</text>)}
    </g>
  );
}

function Lines({ s }: { s: any }) {
  const all = [...s.series.flatMap((x: any) => x.values), ...(s.band ? [...s.band.low, ...s.band.high] : []), ...(s.kind === "price" ? s.marks.map((m: any) => m.price) : [])];
  const [lo, hi] = s.kind === "price" ? [Math.min(...all), Math.max(...all)] : range(all);
  const x = scale(s.x[0], s.x[s.x.length - 1], L, W - R), y = scale(lo, hi, H - B, T);
  const path = (v: number[]) => v.map((p, i) => `${x(s.x[i])},${y(p)}`).join(" ");
  const mid = s.x[Math.floor(s.x.length / 2)], xl = s.x_kind === "offset" ? (v: number) => (v === 0 ? s.x_label : String(v)) : dateOf;
  if (!s.x.length) return <text x={W / 2} y={H / 2} textAnchor="middle">no trades</text>;
  return (
    <>
      <Axes s={s} lo={lo} hi={hi} y={y} xLabels={[[L + 16, xl(s.x[0])], [x(mid), xl(mid)], [W - R - 16, xl(s.x[s.x.length - 1])]]} />
      {s.x_kind === "offset" && <line x1={x(0)} x2={x(0)} y1={T} y2={H - B} stroke="#55555c" strokeDasharray="2 3" />}
      {s.band && <polygon className="band" points={`${path(s.band.high)} ${s.band.low.map((p: number, i: number) => `${x(s.x[i])},${y(p)}`).reverse().join(" ")}`} />}
      {s.series.map((ser: any, i: number) => <polyline key={ser.name} points={path(ser.values)} fill="none" stroke={COLORS[i % 6]} strokeWidth={i ? 1.4 : 2.2} strokeDasharray={DASH[i % 6]} />)}
      {s.kind === "price"
        ? s.marks.map((m: any, i: number) => { const cx = x(m.ts), cy = y(m.price), d = m.type === "buy" ? 7 : -7;
            return <polygon key={i} points={`${cx},${cy - d} ${cx - 5},${cy + d * 0.4} ${cx + 5},${cy + d * 0.4}`} fill={m.type === "buy" ? GOOD : BAD}><title>{`${m.type} at ${m.price}${m.reason ? ` (${m.reason})` : ""}`}</title></polygon>; })
        : (s.marks ?? []).map((m: any) => <g key={m.label}><line x1={x(m.ts)} x2={x(m.ts)} y1={T} y2={H - B} stroke={BAD} strokeDasharray="2 3" /><text x={x(m.ts) - 4} y={T + 10} textAnchor="end" className="mark">{m.label}</text></g>)}
    </>
  );
}

function Bars({ s }: { s: any }) {
  const vals: number[] = s.series[0].values, [lo, hi] = range(vals), y = scale(lo, hi, H - B, T + 12);
  const step = (W - L - R) / vals.length, bw = Math.min(90, step * 0.6), few = vals.length <= 8, some = vals.length <= 24;
  return (
    <>
      <Axes s={s} lo={lo} hi={hi} y={y} />
      {vals.map((v, i) => { const cx = L + step * (i + 0.5); return (
        <g key={i}>
          <rect x={cx - bw / 2} width={bw} y={Math.min(y(v), y(0))} height={Math.abs(y(v) - y(0))} fill={v >= 0 ? GOOD : BAD} />
          {few && <text x={cx} y={(v >= 0 ? y(v) : y(0)) - 4} textAnchor="middle" className="mark">{tick(s, v)}</text>}
          {some && <text x={cx} y={H - 8} textAnchor="middle">{s.categories[i]}</text>}
          <title>{`${s.categories[i]}: ${tick(s, v)}`}</title>
        </g>); })}
    </>
  );
}

function Hist({ s }: { s: any }) {
  const e: number[] = s.edges, c: number[] = s.counts, top = Math.max(...c, 1);
  const x = scale(e[0], e[e.length - 1], L, W - R), y = scale(0, top, H - B, T + 14);
  return (
    <>
      <Axes s={{ format: "num" }} lo={0} hi={top} y={y} xLabels={[[L + 14, tick(s, e[0])], [W - R - 14, tick(s, e[e.length - 1])]]} />
      {c.map((n, i) => <rect key={i} x={x(e[i]) + 0.5} width={Math.max(x(e[i + 1]) - x(e[i]) - 1, 1)} y={y(n)} height={y(0) - y(n)} fill="#5a5a62" />)}
      {s.lines.map((ln: any, i: number) => <g key={ln.name}><line x1={x(ln.value)} x2={x(ln.value)} y1={T} y2={H - B} stroke={i ? BAD : COLORS[0]} strokeWidth={2} strokeDasharray={i ? "5 3" : ""} />
        <text x={x(ln.value) + (x(ln.value) > W / 2 ? -4 : 4)} y={T + 10 + i * 12} textAnchor={x(ln.value) > W / 2 ? "end" : "start"} className="mark">{ln.name}: {tick(s, ln.value)}</text></g>)}
    </>
  );
}

function Treemap({ s, onPick }: { s: any; onPick?: (address: string) => void }) {
  const top = Math.max(...s.items.map((i: any) => Math.abs(i.value)), 1);
  return (
    <>
      {s.items.map((i: any) => { const [x, y, w, h] = i.rect, traded = i.trades > 0;
        return (
          <g key={i.address} onClick={() => traded && onPick?.(i.address)} className={traded && onPick ? "pick" : ""}>
            <rect x={x * W} y={y * H} width={w * W} height={h * H} fill={!traded ? "#2a2a2e" : i.value >= 0 ? GOOD : BAD} fillOpacity={traded ? 0.25 + 0.75 * Math.min(Math.abs(i.value) / top, 1) : 1}
              stroke={i.dashed ? COLORS[0] : "#0e0e10"} strokeDasharray={i.dashed ? "4 3" : ""} />
            {w * h > 0.012 && <text x={(x + w / 2) * W} y={(y + h / 2) * H + 4} textAnchor="middle">{i.label.slice(0, Math.max(4, Math.floor(w * 90)))}</text>}
            <title>{`${i.label} · ${i.dex}${i.dashed ? " · dead today" : ""}\nvolume ${usd(i.size)} · ${i.trades} trades · result ${usd(i.value)}`}</title>
          </g>); })}
    </>
  );
}

function Scatter({ s }: { s: any }) {
  const xs = s.points.map((p: any) => p.x), ys = s.points.map((p: any) => p.y), [lo, hi] = range(ys);
  const x = scale(Math.min(...xs), Math.max(...xs), L, W - R), y = scale(lo, hi, H - B, T);
  return (
    <>
      <Axes s={s} lo={lo} hi={hi} y={y} xLabels={[[L + 20, String(Number(Math.min(...xs).toPrecision(3)))], [(W + L) / 2, s.x_label], [W - R - 20, String(Number(Math.max(...xs).toPrecision(3)))]]} />
      {s.points.map((p: any, i: number) => <circle key={i} cx={x(p.x)} cy={y(p.y)} r={3} fill={p.y >= 0 ? GOOD : BAD} fillOpacity={0.6} />)}
    </>
  );
}

export function ChartView({ s, base, onPick, thumb }: { s: any; base: string; onPick?: (address: string) => void; thumb?: boolean }) {
  const label = s.label;
  const body = s.kind === "bars" ? <Bars s={s} /> : s.kind === "hist" ? <Hist s={s} /> : s.kind === "treemap" ? <Treemap s={s} onPick={onPick} /> : s.kind === "scatter" ? <Scatter s={s} /> : <Lines s={s} />;
  const sep = base.includes("?") ? "&" : "?";
  if (thumb) return <svg viewBox={`0 0 ${W} ${H}`} aria-hidden="true">{body}</svg>;
  return (
    <figure className="chart" id={`chart-${s.id}`}>
      <figcaption><strong>{s.id} · {s.title}</strong>{s.pool_name || s.pool ? ` · ${s.pool_name || s.pool.slice(0, 8)}` : ""} <span className="unit">{s.kind === "hist" ? `${s.y_label} by ${s.unit}` : s.unit}{s.kind === "treemap" ? ` · size: ${s.size_label}` : ""}</span></figcaption>
      {label && <p className="badge warn">{label}</p>}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${s.title}. ${s.look_for}`}>{body}</svg>
      {(s.kind === "lines" || s.kind === "price") && (
        <p className="legend">{s.band && <span><i className="swatch band" />{s.band.name}</span>}
          {s.series.map((ser: any, i: number) => <span key={ser.name}><i className="swatch" style={{ borderTop: `${i ? 2 : 3}px ${i ? "dashed" : "solid"} ${COLORS[i % 6]}` }} />{ser.name}</span>)}</p>
      )}
      {s.note && <p className="plain">{s.note}</p>}
      <p className="look">{s.look_for}</p>
      <p className="downloads"><a href={`${base}${sep}format=png`} target="_blank" rel="noreferrer">PNG</a> · <a href={`${base}${sep}format=csv`}>CSV</a></p>
    </figure>
  );
}

export function Chart({ study, id, pool, by, onPick, thumb }: { study: string; id: string; pool?: string; by?: string; onPick?: (address: string) => void; thumb?: boolean }) {
  const [s, setS] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const query = pool ? `?pool=${pool}` : by ? `?by=${by}` : "";
  useEffect(() => { setS(null); api.chart(study, id, query).then(setS).catch((e) => setError(e.message)); }, [study, id, query]);
  if (error) return <p className="error">{id}: {error}</p>;
  if (!s) return <p className="hint">Drawing {id}…</p>;
  return <ChartView s={s} base={`/api/reports/${study}/charts/${id}${query}`} onPick={onPick} thumb={thumb} />;
}
