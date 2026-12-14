import { PoolExplorer } from "./Explore";
import { Counters, Exploration, Finding, FreezeCard, Metrics, RuleCard, Scope } from "./api";
import { KV, Stat, StatRow } from "./ui";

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
    <section className="card">
      <h3>{card.rule.name}</h3>
      {card.rule.original_text && <blockquote>{card.rule.original_text}</blockquote>}
      <p className="plain">{card.plain_text}</p>
      <ScopeLine scope={card.scope} />
      <p className="mono muted">rule {short(card.rule_sha256, 10)}</p>
      {children}
    </section>
  );
}

type Point = { ts: number; net_pnl_usd: number };

// The curve stretches to its box, so the scale and the end values are text beside it, at a size that reads on a phone.
function Curve({ points, prev }: { points: Point[]; prev?: Point[] }) {
  if (points.length < 2) return <p className="hint">Not enough days to draw the curve.</p>;
  const ys = points.map((p) => p.net_pnl_usd), before = prev && prev.length > 1 ? prev.map((p) => p.net_pnl_usd) : null;
  const lo = Math.min(0, ...ys, ...(before ?? [])), hi = Math.max(0, ...ys, ...(before ?? [])), span = hi - lo || 1;
  const y = (v: number) => 4 + (1 - (v - lo) / span) * 92;
  const path = (vs: number[]) => vs.map((v, i) => `${(i / (vs.length - 1)) * 100},${y(v)}`).join(" ");
  const last = ys[ys.length - 1];
  const ticks = [hi, 0, lo].filter((v, i, all) => all.indexOf(v) === i && (v === 0 || Math.abs(v) / span > 0.12));   // a tick too close to zero would sit on it
  return (
    <figure className="curve">
      <div className="plot">
        <div className="yaxis" aria-hidden="true">{ticks.map((v) => <span key={v} style={{ top: `${y(v)}%` }}>{usd(v)}</span>)}</div>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img"
          aria-label={`Net result on the development period, ending at ${usd(last)}${before ? `. The previous rule ended at ${usd(before[before.length - 1])}` : ""}`}>
          <line x1="0" x2="100" y1={y(0)} y2={y(0)} className="zero" />
          {before && <polyline points={path(before)} className="line before" />}
          <polyline points={path(ys)} className={last >= 0 ? "line up" : "line down"} />
        </svg>
      </div>
      {before && <p className="legend"><span><i className={last >= 0 ? "key up" : "key down"} />This rule <strong>{usd(last)}</strong></span><span><i className="key before" />Previous rule <strong>{usd(before[before.length - 1])}</strong></span></p>}
      <figcaption>Net result in USD, one point per day, costs included · {day(new Date(points[0].ts * 1000).toISOString())} to {day(new Date(points[points.length - 1].ts * 1000).toISOString())}</figcaption>
    </figure>
  );
}

const costs = (m: Metrics) => m.costs_usd.fees + m.costs_usd.impact + m.costs_usd.network;

export function MetricsRow({ m, prev }: { m: Metrics; prev?: Metrics }) {
  const items: [string, (m: Metrics) => string][] = [
    ["Trades", (m) => String(m.trades)],
    ["Return on capital", (m) => pct(m.period_return)],
    ["Net result", (m) => usd(m.net_pnl_usd)],
    ["Max drawdown", (m) => pct(m.max_drawdown)],
    ["Winning trades", (m) => `${(m.win_rate * 100).toFixed(0)}%`],
    ["Trades in dead pools", (m) => String(m.trades_in_dead_pools)],
    ["Costs", (m) => usd(costs(m))],
  ];
  return <StatRow>{items.map(([k, f]) => <Stat key={k} size="md" label={k} value={f(m)} caption={prev && f(prev) !== f(m) ? `was ${f(prev)}` : undefined} />)}</StatRow>;
}

/** `children` is what went wrong: it sits right under the numbers, before the pools. */
export function ExplorationView({ e, prev, children }: { e: Exploration; prev?: Exploration; children?: React.ReactNode }) {
  return (
    <section className="card">
      <p className="badge warn">{e.label}</p>
      <h3>Development period · {day(e.period.from)} to {day(e.period.to)}</h3>
      <Curve points={e.equity_curve} prev={prev?.equity_curve} />
      <MetricsRow m={e.metrics} prev={prev?.metrics} />
      {children}
      <p className="hint" id="dead-pools-note"><strong>Dead pools</strong> are pools that had stopped trading by the end of the data: no trades for days, or a weekly volume down to a fraction of their best week. The rule could not know that when it bought them. Most backtests leave them out and look better for it, so here they stay in: {e.metrics.trades_in_dead_pools} of this rule's {e.metrics.trades} trades were in them.</p>
      {e.pools && e.pools.length > 0 && <PoolExplorer pools={e.pools} />}
    </section>
  );
}

export const STEP_NAMES = ["Setup", "Buy when", "Sell", "Size"];

/** Where the run lost its money, each finding with the step of the rule that holds the lever. `live` is false on an old
 *  result: the card stays as a record and its buttons are off. */
export function Diagnosis({ findings, lost, nextRule, live, busy, canAsk, onFinding, onStep }: {
  findings: Finding[]; lost: boolean; nextRule: number; live: boolean; busy: boolean; canAsk: boolean; onFinding: (f: Finding) => void; onStep: (step: number) => void }) {
  return (
    <section className="diagnosis" id={live ? "diagnosis" : undefined}>
      <h3>{findings.length === 0 ? "Change a step" : lost ? "What went wrong" : "What to check before freezing"}</h3>
      {findings.length > 0 && <p className="hint">Each line is a sum over this run's own trades. Nothing was simulated again.</p>}
      {live && <p className="cost">A change makes a new rule: it would be number <strong>{nextRule}</strong> tried in this study, and the report shows that count.</p>}
      {findings.length > 0 && <ol className="findings">{findings.map((f, i) => (
        <li key={f.kind}>
          <p className="head"><strong>{f.title}</strong><span className="badge">{STEP_NAMES[f.step]}</span></p>
          <p>{f.detail}</p>
          <button type="button" id={live ? `finding-${i}` : undefined} className={lost && i === 0 ? "primary" : undefined} disabled={!live || busy} onClick={() => onFinding(f)}>{f.change?.label ?? `Open "${STEP_NAMES[f.step]}"`}</button>
        </li>))}
      </ol>}
      {findings.length > 0 && <p className="or">Or change a step yourself</p>}
      <div className="actions steps">{STEP_NAMES.map((s, i) => <button type="button" key={s} id={live ? `step-${i}` : undefined} disabled={!live || busy} onClick={() => onStep(i)}>{s}</button>)}</div>
      {canAsk && findings.length > 0 && <p className="hint closing">For more detail, ask in the box below and the answer comes as a chart: which hours lose the most?</p>}
    </section>
  );
}

export function FreezeCardView({ card, children }: { card: FreezeCard; children?: React.ReactNode }) {
  return (
    <section className="card">
      <p className="badge">Frozen</p>
      <h3>Fingerprint to sign on Solana</h3>
      <p className="mono wrap" id="fingerprint">{card.commit_sha256}</p>
      <KV rows={[
        ["Memo", <span className="mono wrap">{card.memo}</span>],
        ["Signs", <span className="mono wrap">{card.signer}{card.signed_by_server && " (server wallet, not yours)"}</span>],
        ["Network", `Solana ${card.cluster}`],
        ["Estimated cost", `${card.estimated_fee_sol} SOL`],
      ]} />
      <details><summary>What is committed</summary><pre>{JSON.stringify(card.commit, null, 2)}</pre></details>
      {children}
    </section>
  );
}
