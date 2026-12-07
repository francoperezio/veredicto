// The hero's result card: one real pool's candles with the rule's trades on them, and the result in money.
// The same card shows the baked example (a final verdict) and what a visitor types (an exploratory run).
import { useEffect, useState } from "react";
import meteora from "../dex/meteora.svg";
import orca from "../dex/orca.png";
import pump from "../dex/pump.png";
import raydium from "../dex/raydium.png";

export type Mark = { entry: number; exit: number; entry_price: number; exit_price: number; net_pnl_usd: number; reason: string };
export type Pool = { address: string; name: string; dex: string; dead: boolean; trades: number; net_pnl_usd: number;
  bar_seconds: number; t0: number; candles: number[][]; marks: Mark[] };
export type Card = { kind: "verdict" | "exploratory"; period: { from: string; to: string }; capital_usd: number; net_pnl_usd: number;
  period_return: number; trades: number; win_rate: number; days: number; pools_traded: number;
  share_of_losses_from_dead_pools: number; pool: Pool | null };
export type Test = { id: string; name: string; passed: boolean };

const DEX_MARK: [string, string][] = [["meteora", meteora], ["orca", orca], ["pump", pump], ["raydium", raydium]];
const dexMark = (dex: string) => DEX_MARK.find(([k]) => dex.startsWith(k))?.[1];
const dexName = (dex: string) => dex.split("-")[0].replace(/^./, (c) => c.toUpperCase());

const money = (v: number) => `${v < 0 ? "−" : "+"}$${Math.abs(Math.round(v)).toLocaleString("en-US")}`;
const pct = (v: number) => `${v < 0 ? "−" : "+"}${Math.abs(v * 100).toFixed(1)}%`;
const price = (v: number) => `$${Number(v.toPrecision(3))}`;
const day = (ts: number | string) => new Date(typeof ts === "number" ? ts * 1000 : ts).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

const W = 600, H = 250, L = 8, R = 58, T = 26, B = 22;

function Candles({ pool }: { pool: Pool }) {
  const c = pool.candles, n = c.length;
  const lo = Math.min(...c.map((k) => k[2])), hi = Math.max(...c.map((k) => k[1]));
  const step = (W - L - R) / n, body = Math.max(step * 0.62, 1.5);
  const x = (i: number) => L + step * (i + 0.5);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B);
  const ticks = [0, 1, 2, 3].map((i) => lo + ((hi - lo) * i) / 3);
  const ts = (i: number) => pool.t0 + i * pool.bar_seconds;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={`Hourly price of ${pool.name} from ${day(ts(0))} to ${day(ts(n - 1))}, with ${pool.marks.length} of the rule's trades marked.`}>
      {ticks.map((v) => <g key={v} className="lp-grid"><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text x={W - R + 8} y={y(v) + 4}>{price(v)}</text></g>)}
      {[0, Math.floor(n / 2), n - 1].map((i) => <text key={i} className="lp-axis" x={x(i)} y={H - 5} textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"}>{day(ts(i))}</text>)}
      {c.map(([o, h, l, cl], i) => (
        <g key={i} className={cl >= o ? "up" : "down"}>
          <line x1={x(i)} x2={x(i)} y1={y(h)} y2={y(l)} />
          <rect x={x(i) - body / 2} width={body} y={y(Math.max(o, cl))} height={Math.max(Math.abs(y(o) - y(cl)), 1)} />
        </g>
      ))}
      {pool.marks.map((m, i) => {
        const win = m.net_pnl_usd >= 0, ex = x(m.entry), xx = x(m.exit);
        const top = Math.max(y(Math.max(...c.slice(m.entry, m.exit + 1).map((k) => k[1]))) - 8, T - 6);
        const mid = (ex + xx) / 2;
        return (
          <g key={i} className={`lp-trade ${win ? "win" : "loss"}`} style={{ animationDelay: `${0.35 + (m.entry / n) * 1.1}s` }}>
            <rect className="span" x={ex - step / 2} width={xx - ex + step} y={T - 4} height={H - T - B + 4} />
            <circle className="buy" cx={ex} cy={y(m.entry_price)} r={4} />
            <circle className="sell" cx={xx} cy={y(m.exit_price)} r={4} />
            <text x={Math.min(Math.max(mid, L + 18), W - R - 18)} y={top - 4} textAnchor="middle">{money(m.net_pnl_usd)}</text>
          </g>
        );
      })}
    </svg>
  );
}

// A figure that counts up to its value when the card plays.
function useCount(target: number, ms = 900) {
  const [v, setV] = useState(target);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return setV(target);
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => {
      const k = Math.min((t - t0) / ms, 1);
      setV(target * (1 - (1 - k) ** 3));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

export function Result({ card, tests, busy }: { card: Card; tests?: Test[]; busy?: string | null }) {
  const pnl = useCount(card.net_pnl_usd), ret = useCount(card.period_return);
  const tone = card.net_pnl_usd < 0 ? "loss" : "win";
  const pool = card.pool, mark = pool && dexMark(pool.dex);
  const verdict = card.kind === "verdict";
  const passed = tests?.filter((t) => t.passed).length ?? 0;
  return (
    <article className={`lp-card ${busy ? "busy" : ""}`} aria-busy={!!busy}>
      <header>
        <span className="lp-tag">{verdict ? "Example · final verdict" : "Your rule · exploratory run"}</span>
        <span className="lp-span">{day(card.period.from)} – {day(card.period.to)} · {card.days} days</span>
      </header>
      {pool ? (
        <figure>
          <figcaption>
            {mark && <img src={mark} alt="" width={20} height={20} />}
            <strong>{pool.name}</strong><span>{dexName(pool.dex)} · 1h candles</span>
            {pool.dead && <b className="lp-died">this pool died</b>}
          </figcaption>
          <div className="lp-chart"><Candles pool={pool} /></div>
          <p className="lp-key"><i className="buy" />buy<i className="sell" />sell · {pool.marks.length} of the {card.trades.toLocaleString("en-US")} trades the rule made, in {card.pools_traded} pools</p>
        </figure>
      ) : <p className="lp-none">The rule never fired: no trades in {card.days} days. Loosen a condition and try again.</p>}
      <div className="lp-money">
        <p className={`lp-pnl ${tone}`}><span>{money(pnl)}</span><small>{pct(ret)}</small></p>
        <p className="lp-of">on ${card.capital_usd.toLocaleString("en-US")}, after fees and price impact<br />
          {card.trades.toLocaleString("en-US")} trades · {Math.round(card.win_rate * 100)}% winners
          {card.share_of_losses_from_dead_pools >= 0.2 && <> · {Math.round(card.share_of_losses_from_dead_pools * 100)}% of the losses in pools that died</>}</p>
      </div>
      <footer>
        {verdict && tests ? (
          <>
            <strong className={passed === tests.length ? "win" : "loss"}>{passed === tests.length ? "It holds" : "It does not hold"}</strong>
            <ul aria-label={`${passed} of ${tests.length} tests passed`}>{tests.map((t) => <li key={t.id} className={t.passed ? "win" : "loss"} title={`${t.id} · ${t.name}: ${t.passed ? "passed" : "failed"}`}>{t.id}</li>)}</ul>
            <span>{passed} of {tests.length} tests passed</span>
          </>
        ) : <span>Run on the older 70% of the history. Not a verdict yet: freeze the rule and the last 30% runs once.</span>}
      </footer>
      {busy && <p className="lp-busy" role="status"><i /><i /><i />{busy}…</p>}
    </article>
  );
}
