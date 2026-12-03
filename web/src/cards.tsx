import { Counters, Exploration, FreezeCard, Metrics, Report, RuleCard, Scope, Test } from "./api";

export const day = (iso: string) => iso.slice(0, 10);
export const pct = (x: number, digits = 1) => `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(digits)}%`;
export const usd = (x: number) => `${x < 0 ? "−" : ""}$${Math.abs(x).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
export const short = (s: string, n = 8) => (s.length > 2 * n ? `${s.slice(0, n)}…${s.slice(-n)}` : s);
const when = (ts: number) => new Date(ts * 1000).toISOString().replace("T", " ").slice(0, 19) + " UTC";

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

function MetricsRow({ m }: { m: Metrics }) {
  const items: [string, string][] = [
    ["Trades", String(m.trades)],
    ["Return on capital", pct(m.period_return)],
    ["Net result", usd(m.net_pnl_usd)],
    ["Max drawdown", pct(m.max_drawdown)],
    ["Winning trades", `${(m.win_rate * 100).toFixed(0)}%`],
    ["Trades in dead pools", String(m.trades_in_dead_pools)],
    ["Costs", usd(m.costs_usd.fees + m.costs_usd.impact + m.costs_usd.network)],
  ];
  return <dl className="metrics">{items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

export function ExplorationView({ e }: { e: Exploration }) {
  return (
    <section className="card">
      <p className="badge warn">{e.label}</p>
      <h3>Development period · {day(e.period.from)} to {day(e.period.to)}</h3>
      <Curve points={e.equity_curve} />
      <MetricsRow m={e.metrics} />
      <CountersLine c={e.counters} />
    </section>
  );
}

export function FreezeCardView({ card, children }: { card: FreezeCard; children?: React.ReactNode }) {
  return (
    <section className="card">
      <p className="badge">Frozen</p>
      <h3>Fingerprint to sign on Solana</h3>
      <p className="mono wrap" id="fingerprint">{card.commit_sha256}</p>
      <dl className="pairs">
        <dt>Memo</dt><dd className="mono wrap">{card.memo}</dd>
        <dt>Signs</dt><dd className="mono wrap">{card.signer}{card.signed_by_server && " (server wallet, not yours)"}</dd>
        <dt>Network</dt><dd>Solana {card.cluster}</dd>
        <dt>Estimated cost</dt><dd>{card.estimated_fee_sol} SOL</dd>
      </dl>
      <details><summary>What is committed</summary><pre>{JSON.stringify(card.commit, null, 2)}</pre></details>
      {children}
    </section>
  );
}

const VERDICTS = { holds: "Holds", does_not_hold: "Does not hold", insufficient_data: "Not enough data" } as const;

function testValue(t: Test): [string, string] {
  const n = (k: string) => t[k] as number;
  switch (t.id) {
    case "T1": return [`${pct(n("annual_return"))} a year, 90% interval ${pct((t.interval_90 as number[])[0])} to ${pct((t.interval_90 as number[])[1])}`, "lower end above 0"];
    case "T2": return [`${pct(n("period_return"))} with costs doubled`, "above 0"];
    case "T3": return [`${pct(n("period_return"))} executing one bar later`, "above 0"];
    case "T4": return [`Sharpe ${n("sharpe").toFixed(2)}, beats ${(n("share_of_placebos_beaten") * 100).toFixed(0)}% of ${t.placebos} placebos`, `above ${n("placebo_threshold").toFixed(2)} (percentile ${(n("percentile") * 100).toFixed(1)}, N = ${t.n_rules})`];
    case "T5": return [`${pct(n("period_return"))} with dead pools, ${pct(n("period_return_without_dead_pools"))} without them`, "above 0 with dead pools"];
    default: return [`${pct(n("period_return"))} against buy and hold ${pct(n("buy_and_hold_return"))} and dollars ${pct(n("usd_return"), 2)}`, "above both"];
  }
}

export function ReportView({ r, children }: { r: Report; children?: React.ReactNode }) {
  const c = r.commitment;
  return (
    <section className={`card report ${r.verdict}`}>
      <p className="eyebrow">Verdict on the final period · {day(r.final_period.from)} to {day(r.final_period.to)}</p>
      <h2 id="verdict">{VERDICTS[r.verdict]}</h2>
      {r.reasons.length > 0 && <ul className="reasons">{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul>}
      <p className="plain">{r.plain_text}</p>
      <table>
        <thead><tr><th>Test</th><th>Result</th><th>Passes if</th><th>Status</th></tr></thead>
        <tbody>
          {r.tests.map((t) => { const [value, threshold] = testValue(t); return (
            <tr key={t.id}><th scope="row">{t.id} · {t.name}</th><td>{value}</td><td>{threshold}</td>
              <td><span className={t.passed ? "badge ok" : "badge bad"}>{t.passed ? "Pass" : "Fail"}</span></td></tr>); })}
        </tbody>
      </table>
      <MetricsRow m={r.metrics} />
      <p className="counters">Exploratory runs before freezing: <strong>{r.exploratory_runs}</strong> · Different rules tried (N): <strong>{r.rules_tried}</strong></p>
      <p className="hint">{r.note}</p>
      {children}
      <h3>Commitment on Solana</h3>
      <dl className="pairs">
        <dt>Signed</dt><dd>{c.signed_by} · {when(c.block_time)} · slot {c.slot} · {c.cluster}</dd>
        <dt>Signer</dt><dd className="mono wrap">{c.signer}</dd>
        <dt>Fingerprint</dt><dd className="mono wrap">{c.commit_sha256}</dd>
        <dt>Transaction</dt><dd className="mono wrap"><a href={c.explorer_url} target="_blank" rel="noreferrer">{short(c.signature, 12)}</a></dd>
      </dl>
      <p className="hint">{c.what_it_proves}</p>
      <p><a href={`/verify/${c.signature}`}>Verify this report against the chain</a></p>
    </section>
  );
}
