// Pictures of the Sell and Size fields. They draw themselves once and follow the fields as they change.
import { Rule } from "./api";

const usd = (n: number) => `$${n.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
// An invented price path, as a share of the room above (+) or below (-) the entry. It is a picture, not data.
const SHAPE = [0, -0.25, -0.1, 0.2, 0.05, 0.4, 0.3, 0.62, 0.45, 0.7, 0.5];
const W = 640, H = 170, L = 56, R = 500, T = 22, B = 148;

export function SellViz({ exit }: { exit: Rule["exit"] }) {
  const tp = exit.take_profit_pct ?? null, sl = exit.stop_loss_pct ?? null, trail = exit.trailing_stop_pct ?? null;
  const up = tp ?? 10, down = sl ?? trail ?? 10;
  const y = (pct: number) => T + ((up - pct) / (up + down)) * (B - T);
  const x = (i: number) => L + (i / (SHAPE.length - 1)) * (R - L);
  const pcts = SHAPE.map((f) => (f > 0 ? f * up : f * down));
  const line = (ys: number[]) => ys.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p).toFixed(1)}`).join(" ");
  let high = 0;
  const trailing = trail === null ? null : pcts.map((p) => Math.max(-down, (high = Math.max(high, p)) - trail));
  return (
    <figure className="viz">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`A trade closes after ${exit.max_bars} bars${tp !== null ? `, at plus ${tp} percent` : ""}${sl !== null ? `, at minus ${sl} percent` : ""}${trail !== null ? `, or ${trail} percent below its high` : ""}, whichever comes first.`}>
        {tp !== null && <g className="draw d2 up"><path pathLength={1} d={`M${L} ${T}H${R}`} /><text x={R + 10} y={T + 4}>+{tp}% take profit</text></g>}
        {sl !== null && <g className="draw d3 down"><path pathLength={1} d={`M${L} ${B}H${R}`} /><text x={R + 10} y={B + 4}>−{sl}% stop loss</text></g>}
        <g className="draw d1 entry" style={{ transform: `translateY(${y(0)}px)` }}><path pathLength={1} d={`M${L - 40} 0H${R}`} /><text x={L - 40} y={-7}>buy</text></g>
        <g className="draw d4 time"><path pathLength={1} d={`M${R} ${T - 10}V${B + 10}`} /><text x={R + 10} y={(T + B) / 2 + 4}>{exit.max_bars} bars: sell anyway</text></g>
        {trailing && <g className="draw d5 down trail"><path pathLength={1} d={line(trailing)} /><text x={x(7)} y={y(trailing[7]) + 14}>{trail}% under the high</text></g>}
        <path className="price" pathLength={1} d={line(pcts)} />
        <circle className="dot" cx={L} cy={y(0)} r={4} />
      </svg>
      <figcaption>The price path is invented. Whichever line it touches first closes the trade.</figcaption>
    </figure>
  );
}

export function SizeViz({ sizing }: { sizing: Rule["sizing"] }) {
  const n = Math.max(0, Math.min(sizing.max_open_positions || 0, 24)), wait = Math.max(0, Math.min(sizing.cooldown_bars || 0, 30));
  const share = Math.max(0, Math.min(sizing.max_pct_bar_volume || 0, 100));
  return (
    <figure className="viz size">
      <div>
        <div className="slots">{Array.from({ length: n }, (_, i) => <span key={i} style={{ animationDelay: `${i * 70}ms` }}>{usd(sizing.notional_usd)}</span>)}
          {sizing.max_open_positions > n && <em>+{sizing.max_open_positions - n}</em>}</div>
        <figcaption>Up to {sizing.max_open_positions} positions of {usd(sizing.notional_usd)}: <strong>{usd(sizing.notional_usd * sizing.max_open_positions)}</strong> at work at most.</figcaption>
      </div>
      <div>
        <div className="share"><i style={{ width: `${share}%` }} /></div>
        <figcaption>A buy takes at most <strong>{sizing.max_pct_bar_volume}%</strong> of the volume of its bar.</figcaption>
      </div>
      <div>
        <div className="wait"><b>sell</b>{Array.from({ length: wait }, (_, i) => <i key={i} style={{ animationDelay: `${300 + i * 60}ms` }} />)}
          {sizing.cooldown_bars > wait && <em>…</em>}<b style={{ animationDelay: `${300 + wait * 60}ms` }}>buy again</b></div>
        <figcaption>After a sell, the same pool waits <strong>{sizing.cooldown_bars} bars</strong>.</figcaption>
      </div>
    </figure>
  );
}
