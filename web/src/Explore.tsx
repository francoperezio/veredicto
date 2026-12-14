// The pools a test traded most, to look through: candles, volume and the rule's own trades, with a crosshair
// that reads the bar under the cursor (or under the arrow keys).
import { useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Pool } from "./landing/Result";

const W = 720, H = 340, L = 8, R = 88, T = 14, PB = 232, VT = 250, VB = 314;
const money = (v: number) => `${v < 0 ? "−" : "+"}$${Math.abs(Math.round(v)).toLocaleString("en-US")}`;
const price = (v: number) => `$${Number(v.toPrecision(4))}`;
const usd = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;
const when = (ts: number) => `${new Date(ts * 1000).toISOString().slice(0, 16).replace("T", " ")} UTC`;
const REASONS: Record<string, string> = { take_profit: "take profit", stop_loss: "stop loss", trailing_stop: "trailing stop", time: "time limit", forced_liquidation: "the pool died", end_of_period: "end of the period" };

export function PoolExplorer({ pools }: { pools: Pool[] }) {
  const [k, setK] = useState(0);
  const [at, setAt] = useState<{ i: number; y: number | null } | null>(null);
  const pool = pools[Math.min(k, pools.length - 1)], c = pool.candles, n = c.length;
  const lo = Math.min(...c.map((b) => b[2])), hi = Math.max(...c.map((b) => b[1])), vmax = Math.max(...c.map((b) => b[4] ?? 0));
  const step = (W - L - R) / n, body = Math.max(step * 0.62, 1.5);
  const x = (i: number) => L + step * (i + 0.5);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo || 1)) * (PB - T);
  const vy = (v: number) => VB - (v / (vmax || 1)) * (VB - VT);
  const ts = (i: number) => pool.t0 + i * pool.bar_seconds;
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(e.currentTarget.getScreenCTM()!.inverse());
    setAt({ i: Math.max(0, Math.min(n - 1, Math.floor((p.x - L) / step))), y: p.y >= T && p.y <= PB ? p.y : null });
  };
  const key = (e: KeyboardEvent) => {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (d) { e.preventDefault(); setAt({ i: Math.max(0, Math.min(n - 1, (at?.i ?? n - 1) + d * (e.shiftKey ? 10 : 1))), y: null }); }
  };
  const b = at ? c[at.i] : null;
  const opened = at ? pool.marks.filter((m) => m.entry === at.i) : [], closed = at ? pool.marks.filter((m) => m.exit === at.i) : [];
  return (
    <figure className="explorer">
      <figcaption>The pools this rule traded most. Each chart is the stretch of the pool that holds the most trades.</figcaption>
      <div className="pool-tabs" role="tablist" aria-label="Pools">
        {pools.map((p, i) => (
          <button key={p.address} type="button" role="tab" aria-selected={i === k} className={i === k ? "on" : ""} onClick={() => { setK(i); setAt(null); }}>
            <strong>{p.name}</strong>{p.dead && <em>died</em>}<span>{p.trades} trades · <b className={p.net_pnl_usd < 0 ? "down" : "up"}>{money(p.net_pnl_usd)}</b></span>
          </button>
        ))}
      </div>
      <p className="readout" aria-live="polite">
        {b && at ? <><strong>{when(ts(at.i))}</strong><span>O {price(b[0])}</span><span>H {price(b[1])}</span><span>L {price(b[2])}</span><span>C {price(b[3])}</span>{b[4] != null && <span>Vol {usd(b[4])}</span>}
          {opened.map((m, j) => <span key={`o${j}`} className="buy">bought at {price(m.entry_price)}</span>)}
          {closed.map((m, j) => <span key={`c${j}`} className={m.net_pnl_usd < 0 ? "down" : "up"}>sold at {price(m.exit_price)} ({REASONS[m.reason] ?? m.reason}): {money(m.net_pnl_usd)}</span>)}</>
          : <span>Move the cursor over the chart, or focus it and use the arrow keys, to read each bar.</span>}
      </p>
      <svg viewBox={`0 0 ${W} ${H}`} tabIndex={0} role="img" onPointerMove={move} onPointerLeave={() => setAt(null)} onKeyDown={key} onBlur={() => setAt(null)}
        aria-label={`${pool.name}: price candles and traded volume from ${when(ts(0))} to ${when(ts(n - 1))}, with ${pool.marks.length} of the rule's trades marked.`}>
        {[0, 1, 2, 3].map((j) => { const v = lo + ((hi - lo) * j) / 3; return <g key={j} className="grid"><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text x={W - R + 8} y={y(v) + 4}>{price(v)}</text></g>; })}
        {vmax > 0 && <text className="axis" x={W - R + 8} y={VT + 10}>volume</text>}
        {c.map((d, i) => <rect key={`v${i}`} className={d[3] >= d[0] ? "vol up" : "vol down"} x={x(i) - body / 2} y={vy(d[4] ?? 0)} width={body} height={VB - vy(d[4] ?? 0)} />)}
        {c.map((d, i) => <g key={i} className={d[3] >= d[0] ? "candle up" : "candle down"}>
          <line x1={x(i)} x2={x(i)} y1={y(d[1])} y2={y(d[2])} /><rect x={x(i) - body / 2} y={y(Math.max(d[0], d[3]))} width={body} height={Math.max(1, Math.abs(y(d[0]) - y(d[3])))} /></g>)}
        {pool.marks.map((m, j) => <g key={j} className={m.net_pnl_usd < 0 ? "trade down" : "trade up"}>
          <line x1={x(m.entry)} y1={y(m.entry_price)} x2={x(m.exit)} y2={y(m.exit_price)} />
          <circle className="in" cx={x(m.entry)} cy={y(m.entry_price)} r={4} /><circle cx={x(m.exit)} cy={y(m.exit_price)} r={4} /></g>)}
        {[0, Math.floor(n / 2), n - 1].map((i) => <text key={i} className="axis" x={x(i)} y={H - 6} textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"}>{when(ts(i)).slice(5, 16)}</text>)}
        {at && <g className="cross">
          <line x1={x(at.i)} x2={x(at.i)} y1={T} y2={VB} />
          {at.y !== null && <><line x1={L} x2={W - R} y1={at.y} y2={at.y} /><rect x={W - R + 2} y={at.y - 9} width={R - 4} height={18} rx={4} /><text x={W - R + 8} y={at.y + 4}>{price(lo + (1 - (at.y - T) / (PB - T)) * (hi - lo))}</text></>}
        </g>}
      </svg>
      <p className="legend"><span><i className="swatch dot in" />buy</span><span><i className="swatch dot up" />sell with a gain</span><span><i className="swatch dot down" />sell with a loss</span><span>Prices and volume are the real candles of the pool.</span></p>
    </figure>
  );
}
