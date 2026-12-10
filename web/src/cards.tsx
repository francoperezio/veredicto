import { Counters, Exploration, FreezeCard, Metrics, RuleCard, Scope } from "./api";
import { KV, Stat, StatRow, Disclosure } from "./ui";
import { GlassBadge, GlassCard } from "@/components/liquid-glass";

export const day = (iso: string) => iso.slice(0, 10);
export const pct = (x: number, digits = 1) => `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(digits)}%`;
export const usd = (x: number) => `${x < 0 ? "−" : ""}$${Math.abs(x).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
export const short = (s: string, n = 8) => (s.length > 2 * n ? `${s.slice(0, n)}…${s.slice(-n)}` : s);
export const when = (ts: number) => new Date(ts * 1000).toISOString().replace("T", " ").slice(0, 19) + " UTC";

export function ScopeLine({ scope }: { scope: Scope }) {
  return (
    <p className="scope">
      {scope.pools} pools, <strong>{scope.dead_pools} dead by the end of the sample</strong> · {scope.bars.toLocaleString()} bars of {scope.timeframe} ·{" "}
      {day(scope.from)} to {day(scope.to)} · final period from {day(scope.final.from)}
    </p>
  );
}

export function CountersLine({ c }: { c: Counters }) {
  return <p className="counters">Exploratory runs: <strong>{c.runs}</strong> · Different rules tried (N): <strong>{c.rules_tried}</strong></p>;
}

export function RuleCardView({ card, children }: { card: RuleCard; children?: React.ReactNode }) {
  return (
    <GlassCard material="tinted" className="card">
      <h3>{card.rule.name}</h3>
      {card.rule.original_text && <blockquote>{card.rule.original_text}</blockquote>}
      <p className="plain">{card.plain_text}</p>
      <ScopeLine scope={card.scope} />
      <p className="mono muted">rule {short(card.rule_sha256, 10)}</p>
      {children}
    </GlassCard>
  );
}

function Curve({ points }: { points: { ts: number; net_pnl_usd: number }[] }) {
  if (points.length < 2) return <p className="hint">Not enough days to draw the curve.</p>;
  const W = 640, H = 180, P = 6;
  const ys = points.map((p) => p.net_pnl_usd);
  const lo = Math.min(0, ...ys), hi = Math.max(0, ...ys), span = hi - lo || 1;
  const x = (i: number) => P + (i / (points.length - 1)) * (W - 2 * P);
  const y = (v: number) => P + (1 - (v - lo) / span) * (H - 2 * P);
  const last = ys[ys.length - 1];
  return (
    <figure className="curve">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Net result on the development period, ending at ${usd(last)}`}>
        <line x1={P} x2={W - P} y1={y(0)} y2={y(0)} className="zero" />
        <polyline points={points.map((p, i) => `${x(i)},${y(p.net_pnl_usd)}`).join(" ")} className={last >= 0 ? "line up" : "line down"} />
      </svg>
      <figcaption>Net result in USD, one point per day, costs included · {day(new Date(points[0].ts * 1000).toISOString())} to {day(new Date(points[points.length - 1].ts * 1000).toISOString())}</figcaption>
    </figure>
  );
}

export function MetricsRow({ m }: { m: Metrics }) {
  const items: [string, string][] = [
    ["Trades", String(m.trades)],
    ["Return on capital", pct(m.period_return)],
    ["Net result", usd(m.net_pnl_usd)],
    ["Max drawdown", pct(m.max_drawdown)],
    ["Winning trades", `${(m.win_rate * 100).toFixed(0)}%`],
    ["Trades in dead pools", String(m.trades_in_dead_pools)],
    ["Costs", usd(m.costs_usd.fees + m.costs_usd.impact + m.costs_usd.network)],
  ];
  return <StatRow>{items.map(([k, v]) => <Stat key={k} size="md" label={k} value={v} />)}</StatRow>;
}

export function ExplorationView({ e }: { e: Exploration }) {
  return (
    <section className="card">
      <p className="badge warn">{e.label}</p>
      <h3>Development period · {day(e.period.from)} to {day(e.period.to)}</h3>
      <Curve points={e.equity_curve} />
      <MetricsRow m={e.metrics} />
    </section>
  );
}

export function FreezeCardView({ card, children }: { card: FreezeCard; children?: React.ReactNode }) {
  return (
    <GlassCard material="tinted" className="card">
      <GlassBadge>Frozen</GlassBadge>
      <h3>Fingerprint to sign on Solana</h3>
      <p className="mono wrap" id="fingerprint">{card.commit_sha256}</p>
      <KV rows={[
        ["Memo", <span className="mono wrap">{card.memo}</span>],
        ["Signs", <span className="mono wrap">{card.signer}{card.signed_by_server && " (server wallet, not yours)"}</span>],
        ["Network", `Solana ${card.cluster}`],
        ["Estimated cost", `${card.estimated_fee_sol} SOL`],
      ]} />
      <Disclosure title="What is committed"><pre>{JSON.stringify(card.commit, null, 2)}</pre></Disclosure>
      {children}
    </GlassCard>
  );
}
