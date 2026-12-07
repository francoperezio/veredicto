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

// Invented volume of one pool, bar by bar, as a share of the tallest bar.
const VOLUME = [.42, .58, 1, .66, .5, .56, .38, .46, .33, .44, .36, .5, .31, .4, .45, .35, .48, .39, .52, .6];
const PRE = 2, HOLD = 3, AFTER = 2, SB = 100, ST = 26;

export function SizeViz({ sizing }: { sizing: Rule["sizing"] }) {
  const n = Math.max(0, Math.min(sizing.max_open_positions || 0, 24)), wait = Math.max(0, Math.min(sizing.cooldown_bars || 0, 12));
  const share = Math.max(0, Math.min(sizing.max_pct_bar_volume || 0, 100));
  const total = PRE + 1 + HOLD + wait + AFTER, step = Math.min(44, (W - 32) / total), bw = step * .62, x0 = (W - total * step) / 2;
  const cx = (i: number) => x0 + (i + .5) * step, h = (i: number) => VOLUME[i % VOLUME.length] * (SB - ST);
  const buy = PRE, sell = PRE + HOLD, again = sell + wait + 1;
  const kind = (i: number) => i === buy ? "buy" : i > buy && i <= sell ? "held" : i > sell && i < again ? "skip" : i === again ? "again" : "";
  const slice = Math.max(3, h(buy) * share / 100);
  const full = share > 0 ? sizing.notional_usd / share * 100 : 0;
  return (
    <figure className="viz size">
      <div>
        <div className="slots">{Array.from({ length: n }, (_, i) => <span key={i} style={{ animationDelay: `${i * 70}ms` }}>{usd(sizing.notional_usd)}</span>)}
          {sizing.max_open_positions > n && <em>+{sizing.max_open_positions - n}</em>}</div>
        <figcaption>Up to {sizing.max_open_positions} positions of {usd(sizing.notional_usd)}: <strong>{usd(sizing.notional_usd * sizing.max_open_positions)}</strong> at work at most.</figcaption>
      </div>
      <div>
        <svg viewBox={`0 0 ${W} 140`} role="img" aria-label={`One pool bar by bar: a buy takes at most ${sizing.max_pct_bar_volume} percent of its bar's volume, and after the sell the pool is skipped for ${sizing.cooldown_bars} bars.`}>
          {Array.from({ length: total }, (_, i) => <rect key={i} className={`vol ${kind(i)}`} x={cx(i) - bw / 2} y={SB - h(i)} width={bw} height={h(i)} rx={3} style={{ animationDelay: `${i * 40}ms` }} />)}
          <rect className="slice" x={cx(buy) - bw / 2} y={SB - slice} width={bw} height={slice} rx={2} />
          <text className="mark" x={cx(buy)} y={14} textAnchor="middle">buy: up to {sizing.max_pct_bar_volume}% of this bar</text>
          <text x={cx(buy)} y={SB + 16} textAnchor="middle">buy</text>
          <text x={cx(sell)} y={SB + 16} textAnchor="middle">sell</text>
          <text className="mark" x={cx(again)} y={SB + 16} textAnchor="middle">buy again</text>
          {wait > 0 && <g className="skip-mark">
            <path pathLength={1} d={`M${cx(sell + 1) - bw / 2} ${SB + 22}v5H${cx(again - 1) + bw / 2}v-5`} />
            <text x={(cx(sell + 1) + cx(again - 1)) / 2} y={SB + 38} textAnchor="middle">{sizing.cooldown_bars} bar{sizing.cooldown_bars === 1 ? "" : "s"} skipped</text>
          </g>}
        </svg>
        <figcaption>One pool, bar by bar. The bar heights are invented volume. A buy takes at most <strong>{sizing.max_pct_bar_volume}%</strong> of its bar, so the full {usd(sizing.notional_usd)} needs a bar that traded <strong>{usd(full)}</strong> or more. On a thinner bar the buy shrinks.{" "}
          {sizing.cooldown_bars > 0 ? <>After the sell, the rule skips this pool for <strong>{sizing.cooldown_bars} bar{sizing.cooldown_bars === 1 ? "" : "s"}</strong>.</> : <>After the sell, the rule can buy this pool again on the next bar.</>}</figcaption>
      </div>
    </figure>
  );
}

// --- Buy: one picture per condition. What the indicator measures on an invented pool, then where the threshold sits on its scale.
type Cond = Rule["entry"]["conditions"][number];
const PRICE = [100, 101, 99, 98, 100, 103, 102, 104, 107, 106, 104, 105, 108, 112, 111, 115, 119, 117, 121, 127, 125, 120, 121, 124];
const VOL = [30, 34, 28, 40, 36, 31, 45, 38, 33, 36, 42, 35, 39, 44, 37, 41, 36, 48, 40, 43, 38, 46, 41, 100];
const N = PRICE.length, END = N - 1, PW = 220, PT = 8, PB = 62;
const px = (i: number) => 8 + (i / END) * (PW - 16);
const scale = (xs: number[], lo = Math.min(...xs), hi = Math.max(...xs)) => (v: number) => PB - ((v - lo) / (hi - lo || 1)) * (PB - PT);
const path = (ys: (number | null)[], y: (v: number) => number) => ys.map((v, i) => (v === null ? "" : `${ys[i - 1] == null ? "M" : "L"}${px(i).toFixed(1)} ${y(v).toFixed(1)}`)).join(" ");
const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
const sd = (xs: number[]) => Math.sqrt(mean(xs.map((v) => (v - mean(xs)) ** 2)));
const sma = (xs: number[], w: number) => xs.map((_, i) => (i < w - 1 ? null : mean(xs.slice(i - w + 1, i + 1))));
const ema = (xs: number[], w: number) => xs.reduce<number[]>((out, v, i) => [...out, i ? out[i - 1] + (2 / (w + 1)) * (v - out[i - 1]) : v], []);
const RET = PRICE.map((p, i) => (i ? p / PRICE[i - 1] - 1 : 0));
const RSI = [52, 58, 49, 41, 36, 44, 55, 63, 71, 76, 69, 60, 52, 45, 38, 29, 24, 31, 42, 50, 47, 39, 33, 27];   // drawn by hand: it has to visit both zones
const MACD = (() => { const line = ema(PRICE, 3).map((v, i) => v - ema(PRICE, 8)[i]); return line.map((v, i) => v - ema(line, 3)[i]); })();
const BANDS = PRICE.map((_, i) => { if (i < 5) return null; const w = PRICE.slice(i - 5, i + 1); return [mean(w) - 2 * sd(w), mean(w) + 2 * sd(w)]; });

const pct = (v: number, sign = false) => `${sign && v > 0 ? "+" : ""}${+(v * 100).toFixed(2)}%`;
const bars = (w: number) => `${w} bar${w === 1 ? "" : "s"}`;
type Kind = { title: (c: Cond) => string; what: (c: Cond) => string; fmt: (v: number) => string; range: (v: number) => [number, number]; marks?: [number, string][] };
const around0 = (floor: number) => (v: number): [number, number] => { const s = Math.max(floor, Math.abs(v) * 2); return [-s, s]; };
const from0 = (floor: number) => (v: number): [number, number] => [0, Math.max(floor, v * 1.8)];
const P = (c: Cond, k: string, d: number) => Number(c.params?.[k] ?? d);
export const CONDITION_KINDS: Record<string, Kind> = {
  return: { title: (c) => `Price change over ${bars(c.window)}`, what: (c) => `How much the price moved between ${bars(c.window)} ago and now.`, fmt: (v) => pct(v, true), range: around0(.1), marks: [[0, "no change"]] },
  volume_ratio: { title: (c) => `Volume against the previous ${bars(c.window)}`, what: (c) => `This bar's volume divided by the average of the ${bars(c.window)} before it. 1× is a normal bar.`, fmt: (v) => `${+v.toFixed(2)}×`, range: from0(4), marks: [[1, "average"]] },
  range_pct: { title: (c) => `High-low range of ${bars(c.window)}`, what: (c) => `The gap between the highest and the lowest price of the last ${bars(c.window)}, as a share of the price at their start.`, fmt: (v) => pct(v), range: from0(.2), marks: [[0, "flat"]] },
  drawdown_from_high: { title: (c) => `Drop from the ${c.window}-bar high`, what: (c) => `How far the price sits under its highest point of the last ${bars(c.window)}. It is zero at the high and negative below it.`, fmt: (v) => pct(v), range: (v) => [Math.min(-.3, v * 1.8), 0], marks: [[0, "at the high"]] },
  volatility: { title: (c) => `Volatility over ${bars(c.window)}`, what: (c) => `How much the price jumps from one bar to the next over the last ${bars(c.window)}: the standard deviation of the bar-to-bar changes.`, fmt: (v) => pct(v), range: from0(.1), marks: [[0, "still"]] },
  volume_usd_window: { title: (c) => `USD traded in ${bars(c.window)}`, what: (c) => `Everything the pool traded, in USD, over the last ${bars(c.window)} added up.`, fmt: (v) => usd(v), range: from0(10000), marks: [[0, "$0"]] },
  age_bars: { title: () => "Pool age", what: () => "Bars since the pool's first candle. The window is not used here.", fmt: (v) => bars(v), range: from0(48), marks: [[0, "first candle"]] },
  rsi: { title: (c) => `${c.window}-bar RSI`, what: (c) => `Momentum from 0 to 100 over ${bars(c.window)}: the weight of the up bars against the down bars. Under 30 is read as oversold, over 70 as overbought.`, fmt: (v) => `${+v.toFixed(1)}`, range: () => [0, 100], marks: [[30, "oversold"], [70, "overbought"]] },
  ma_cross: { title: (c) => `${P(c, "fast", 7)}-bar average against the ${P(c, "slow", 25)}-bar one`, what: () => "The fast moving average over the slow one, minus 1. Above 0 the fast one is on top, which reads as an uptrend. The window is not used here.", fmt: (v) => pct(v, true), range: around0(.05), marks: [[0, "they cross"]] },
  macd: { title: (c) => `MACD histogram (${P(c, "fast", 12)}, ${P(c, "slow", 26)}, ${P(c, "signal", 9)})`, what: () => "The MACD line minus its signal line, as a share of the price. Above 0 momentum is turning up, below 0 it is turning down. The window is not used here.", fmt: (v) => pct(v, true), range: around0(.02), marks: [[0, "zero line"]] },
  bollinger: { title: (c) => `Position in the ${c.window}-bar Bollinger bands`, what: (c) => `Where the price sits between the bands (${P(c, "deviations", 2)} deviations around the ${c.window}-bar average): 0 is the lower band, 1 the upper band, and it goes past them when the price breaks out.`, fmt: (v) => `${+v.toFixed(2)}`, range: () => [-.25, 1.25], marks: [[0, "lower band"], [1, "upper band"]] },
};
const OPS: Record<string, string> = { ">": "is above", ">=": "is at least", "<": "is below", "<=": "is at most" };

function Picture({ c }: { c: Cond }) {
  const k = Math.max(1, Math.min(c.window || 1, 12)), a = END - k, yp = scale(PRICE), yv = scale(VOL, 0), bw = 5;
  const price = <path className="faint" d={path(PRICE, yp)} />;
  const volume = (lit: (i: number) => boolean) => VOL.map((v, i) => <rect key={i} className={lit(i) ? "lit" : "vol"} x={px(i) - bw / 2} y={yv(v)} width={bw} height={PB - yv(v)} rx={1.5} />);
  const span = (from: number, to: number, label: string) => <g className="span"><path d={`M${px(from)} 68v4H${px(to)}v-4`} /><text x={(px(from) + px(to)) / 2} y={85} textAnchor="middle">{label}</text></g>;
  switch (c.indicator) {
    case "return": return <>{price}<path className="dash" d={`M${px(a)} ${yp(PRICE[a])}H${px(END)}`} /><path className="lit-line" d={`M${px(END)} ${yp(PRICE[a])}V${yp(PRICE[END])}`} />
      <circle cx={px(a)} cy={yp(PRICE[a])} r={3} /><circle className="now" cx={px(END)} cy={yp(PRICE[END])} r={3} />{span(a, END, bars(c.window))}</>;
    case "volume_ratio": { const avg = mean(VOL.slice(a, END)); return <>{volume((i) => i === END)}<path className="dash" d={`M${px(a) - bw} ${yv(avg)}H${px(END - 1) + bw}`} />{span(a, END - 1, `previous ${bars(c.window)}`)}</>; }
    case "range_pct": { const w = PRICE.slice(a); return <><rect className="zone" x={px(a)} y={yp(Math.max(...w))} width={px(END) - px(a)} height={yp(Math.min(...w)) - yp(Math.max(...w))} />{price}{span(a, END, bars(c.window))}</>; }
    case "drawdown_from_high": { const hi = Math.max(...PRICE.slice(a)), at = PRICE.lastIndexOf(hi); return <>{price}<path className="dash" d={`M${px(at)} ${yp(hi)}H${px(END)}`} /><path className="lit-line" d={`M${px(END)} ${yp(hi)}V${yp(PRICE[END])}`} />
      <circle cx={px(at)} cy={yp(hi)} r={3} /><circle className="now" cx={px(END)} cy={yp(PRICE[END])} r={3} />{span(a, END, bars(c.window))}</>; }
    case "volatility": { const yr = scale(RET, -.06, .06), s = sd(RET.slice(a + 1)); return <><rect className="zone" x={px(a + 1) - 3} y={yr(s)} width={px(END) - px(a + 1) + 6} height={yr(-s) - yr(s)} /><path className="dash" d={`M${px(0)} ${yr(0)}H${px(END)}`} />
      {RET.map((r, i) => i > 0 && <path key={i} className={i > a ? "lit-line" : "faint"} d={`M${px(i)} ${yr(0)}V${yr(r)}`} />)}{span(a + 1, END, bars(c.window))}</>; }
    case "volume_usd_window": return <>{volume((i) => i > a)}{span(a + 1, END, `${bars(c.window)} added up`)}</>;
    case "age_bars": return <><path className="faint" d={path(PRICE.map((p, i) => (i < 4 ? null : p)), yp)} /><path className="dash" d={`M${px(4)} ${PT}V${PB}`} /><circle cx={px(4)} cy={yp(PRICE[4])} r={3} /><circle className="now" cx={px(END)} cy={yp(PRICE[END])} r={3} />{span(4, END, "bars since the first candle")}</>;
    case "rsi": { const y = scale([], 0, 100); return <><rect className="zone" x={px(0)} y={y(70)} width={px(END) - px(0)} height={y(30) - y(70)} /><path className="dash" d={`M${px(0)} ${y(70)}H${px(END)}M${px(0)} ${y(30)}H${px(END)}`} />
      <path className="lit-line" d={path(RSI, y)} /><circle className="now" cx={px(END)} cy={y(RSI[END])} r={3} /><text x={px(0)} y={y(70) - 3}>70</text><text x={px(0)} y={y(30) + 11}>30</text>{span(a, END, bars(c.window))}</>; }
    case "ma_cross": return <>{price}<path className="dash" d={path(sma(PRICE, 8), yp)} /><path className="lit-line" d={path(sma(PRICE, 3), yp)} /><text className="mark" x={px(8)} y={PT + 6}>fast</text><text x={px(14)} y={PB}>slow</text></>;
    case "macd": { const m = Math.max(...MACD.map(Math.abs)), y = scale([], -m, m); return <><path className="dash" d={`M${px(0)} ${y(0)}H${px(END)}`} />{MACD.map((m, i) => <rect key={i} className={m >= 0 ? "lit" : "vol"} x={px(i) - bw / 2} y={Math.min(y(m), y(0))} width={bw} height={Math.max(1, Math.abs(y(m) - y(0)))} rx={1} />)}
      <text className="mark" x={px(0)} y={PT + 4}>above 0</text><text x={px(0)} y={PB + 2}>below 0</text></>; }
    case "bollinger": { const all = BANDS.flatMap((b) => b ?? []), y = scale(all.concat(PRICE)); return <><path className="zone" d={`${path(BANDS.map((b) => b && b[1]), y)} ${path(BANDS.map((b) => b && b[0]), y).replace(/M[^L]*/, "").split("L").filter(Boolean).reverse().map((p) => `L${p}`).join(" ")} L${px(END)} ${y(BANDS[END]![0])} Z`} />
      <path className="dash" d={path(BANDS.map((b) => b && b[1]), y)} /><path className="dash" d={path(BANDS.map((b) => b && b[0]), y)} /><path className="lit-line" d={path(PRICE, y)} /><circle className="now" cx={px(END)} cy={y(PRICE[END])} r={3} />
      <text x={px(5)} y={y(BANDS[5]![1]) - 4}>1</text><text x={px(5)} y={y(BANDS[5]![0]) + 12}>0</text>{span(a, END, bars(c.window))}</>; }
    default: return price;
  }
}

const GW = 320, GL = 10, GR = 310;
function Gauge({ c, kind }: { c: Cond; kind: Kind }) {
  const v = Number(c.value) || 0, [lo, hi] = kind.range(v);
  const gx = (n: number) => GL + Math.max(0, Math.min(1, (n - lo) / (hi - lo || 1))) * (GR - GL);
  const anchor = (x: number) => (x < 60 ? "start" : x > GW - 60 ? "end" : "middle");
  const up = c.operator.startsWith(">"), t = gx(v);
  return (
    <svg className="gauge" viewBox={`0 0 ${GW} 46`} role="img" aria-label={`The condition holds when the value ${OPS[c.operator]} ${kind.fmt(v)}.`}>
      <rect className="track" x={GL} y={18} width={GR - GL} height={8} rx={4} />
      <rect className="pass" x={up ? t : GL} y={18} width={Math.max(0, up ? GR - t : t - GL)} height={8} rx={4} />
      {kind.marks?.map(([m, label]) => <g key={m}><path className="tick" d={`M${gx(m)} 15v14`} /><text x={gx(m)} y={42} textAnchor={anchor(gx(m))}>{label}</text></g>)}
      <path className="at" d={`M${t} 11v22`} /><text className="mark" x={t} y={8} textAnchor={anchor(t)}>{kind.fmt(v)}</text>
    </svg>
  );
}

export function ConditionViz({ c }: { c: Cond }) {
  const kind = CONDITION_KINDS[c.indicator];
  if (!kind) return null;
  return (
    <figure className="viz cond-viz">
      <svg className="picture" viewBox={`0 0 ${PW} 90`} role="img" aria-label={kind.what(c)}><Picture c={c} /></svg>
      <div>
        <p><strong>{kind.title(c)}</strong> {OPS[c.operator]} <strong>{kind.fmt(Number(c.value) || 0)}</strong></p>
        <Gauge c={c} kind={kind} />
        <figcaption>{kind.what(c)}</figcaption>
      </div>
    </figure>
  );
}
