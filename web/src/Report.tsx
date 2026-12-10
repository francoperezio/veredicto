import { useState } from "react";
import { Report, Test } from "./api";
import { Chart } from "./Chart";
import { Gallery } from "./Gallery";
import { day, pct, short, usd, when } from "./cards";
import { KV, SectionHeader, Stat, StatRow, Tabs, Disclosure } from "./ui";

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

const Pairs = ({ rows }: { rows: [string, React.ReactNode][] }) => <KV rows={rows} />;
const TABS = [["pools", "Pools"], ["trades", "Trades"], ["costs", "Costs and survivorship"], ["verification", "Verification"]] as const;

export function ReportView({ r, children, voice }: { r: Report; children?: React.ReactNode; voice?: boolean }) {
  const [tab, setTab] = useState<string | null>(null);
  const [pool, setPool] = useState<string | null>(null);
  const c = r.commitment, m = r.metrics as any, sid = r.study_id, t5 = r.survivorship, w = r.worst, q = r.cost_quality;
  const pick = (address: string) => { setPool(address); setTab("pools"); setTimeout(() => document.getElementById("tabs")?.scrollIntoView({ behavior: "smooth" }), 50); };
  const tradeName = (x: any) => x.name || short(x.pool, 5);
  return (
    <article className={`card report ${r.verdict}`} id="report">
      <section id="s-verdict">
        <p className="eyebrow">Report · {r.rule.name} · verdict on the final period</p>
        <h2 id="verdict" className="verdict">{VERDICTS[r.verdict]}</h2>
        <table>
          <thead><tr><th>Test</th><th>Result</th><th>Passes if</th><th>Status</th></tr></thead>
          <tbody>
            {r.tests.map((t) => { const [value, threshold] = testValue(t); return (
              <tr key={t.id}><th scope="row">{t.id} · {t.name}</th><td>{value}</td><td>{threshold}</td>
                <td><span className={t.passed ? "badge ok" : "badge bad"}>{t.passed ? "✓ Pass" : "✕ Fail"}</span></td></tr>); })}
          </tbody>
        </table>
        <Chart study={sid} id="G1" />
        <p className="hint">{r.note}</p>
        {children}
      </section>

      <section id="s-header">
        <SectionHeader title="Rule and provenance" meta="what was frozen, and where" />
        <p className="plain">{r.plain_text}</p>
        <Pairs rows={[
          ["Fingerprint", <span className="mono wrap">{c.commit_sha256}</span>],
          ["Solana", <span className="stack"><a href={c.explorer_url} target="_blank" rel="noreferrer">{short(c.signature, 10)}</a><small>{c.signed_by} · {when(c.block_time)} · {c.cluster}</small></span>],
          ["Data", <span className="mono">snapshot {short(r.snapshot, 8)} · engine {r.engine} · seed {r.seed}</span>],
          ["Final period", `${day(r.final_period.from)} to ${day(r.final_period.to)}`],
        ]} />
      </section>

      <section id="s-net">
        <SectionHeader title="Net result" meta="final period" />
        <StatRow>
          {([["Return on capital", pct(m.period_return)], ["Annualized", pct(m.annual_return)], ["Sharpe", m.sharpe.toFixed(2)], ["Max drawdown", pct(m.max_drawdown)]] as [string, string][])
            .map(([k, v]) => <Stat key={k} size="xl" label={k} value={v} />)}
        </StatRow>
        <StatRow>
          {([["Volatility, annual", pct(m.volatility)], ["Beta to SOL", m.beta_sol === null ? "n/a" : m.beta_sol.toFixed(2)], ["Trades", String(m.trades)],
            ["Winning trades", `${(m.win_rate * 100).toFixed(0)}%`], ["Average exposure", `${(m.average_exposure * 100).toFixed(0)}% of capital`]] as [string, string][])
            .map(([k, v]) => <Stat key={k} size="md" label={k} value={v} />)}
        </StatRow>
        <p className="hint">Capital: {usd(m.capital_usd)} (trade size times the position limit). Against buy and hold {pct(r.tests[5].buy_and_hold_return as number)} and dollars {pct(r.tests[5].usd_return as number, 2)}.</p>
      </section>

      <section id="s-source">
        <SectionHeader title="Where it comes from" meta="USD and % of capital a year" />
        <table className="data"><thead><tr><th>Part</th><th>USD</th><th>% of capital per year</th></tr></thead>
          <tbody>{r.charts.G4.bars.map((b: any) => <tr key={b.name}><th scope="row">{b.name}</th><td>{usd(b.usd)}</td><td>{b.annual_pct_of_capital.toFixed(1)}%</td></tr>)}
            <tr><th scope="row">Net result</th><td><strong>{usd(m.net_pnl_usd)}</strong></td><td /></tr></tbody></table>
      </section>

      <section id="s-survivorship">
        <SectionHeader title="Survivorship" meta="test T5" />
        <p>With dead pools: <strong>{pct(t5.return_with_dead_pools)}</strong>. Without them: <strong>{pct(t5.return_without_dead_pools)}</strong>. The difference is <strong>{t5.difference_points.toFixed(1)} points</strong>.</p>
        <p className="hint">{t5.dead_pools_in_scope} of the {m.pools_in_scope} pools are dead today. The rule traded {t5.dead_pools_traded} of them ({t5.trades_in_dead_pools} trades), and {(t5.share_of_losses_from_dead_pools * 100).toFixed(0)}% of all losses came from there.</p>
      </section>

      <section id="s-pools">
        <SectionHeader title="Pool map" meta="click a pool to see its trades" />
        <Chart study={sid} id="G2" onPick={pick} />
        <p className="hint">Click a pool with trades to see its price and the rule's entries and exits.</p>
        <Chart study={sid} id="G3" />
      </section>

      <section id="s-worst">
        <SectionHeader title="Worst cases" />
        <Pairs rows={[
          ["Worst trade", w.worst_trade ? `${usd(w.worst_trade.net_pnl_usd)} in ${tradeName(w.worst_trade)} (${w.worst_trade.reason.replace(/_/g, " ")})` : "none"],
          ["Longest losing streak", `${w.losing_streak.trades} trades in a row, ${usd(w.losing_streak.net_pnl_usd)}`],
          ["Max drawdown", `${pct(w.max_drawdown.value)}, from ${when(w.max_drawdown.peak_ts).slice(0, 10)} to ${when(w.max_drawdown.trough_ts).slice(0, 10)}`],
          ["Five largest losses", w.largest_losses.map((x: any) => `${usd(x.net_pnl_usd)} ${tradeName(x)}${x.dead_pool ? " (dead)" : ""}`).join(" · ") || "none"],
        ]} />
      </section>

      <section id="s-costs">
        <SectionHeader title="Quality of the cost model" meta="impact model against real trades" />
        <p id="cost-quality">{q.summary}</p>
        {q.status === "validated" && <p className="hint">Measured {q.measured_at.slice(0, 10)} on {q.trades.toLocaleString()} real trades of USD {q.size_usd[0]} to {q.size_usd[1]} in {q.pools} pools. Real impact averaged {(q.real_mean * 100).toFixed(2)}%, the model {(q.model_mean * 100).toFixed(2)}%. Y in use: {q.y_used.toFixed(2)}.</p>}
      </section>

      <section id="s-attempts">
        <SectionHeader title="Attempts" meta="counted since the study started" />
        <p className="counters">Exploratory runs before freezing: <strong>{r.exploratory_runs}</strong> · Different rules tried (N): <strong>{r.rules_tried}</strong>{r.rules_judged_before > 0 && <> · of which frozen earlier by this account on the same final period: <strong>{r.rules_judged_before}</strong></>}</p>
        <p className="hint">{r.attempts.note}</p>
        {r.final_period_reuse && <p id="reuse" className="badge warn" style={{ textTransform: "none" }}>{r.final_period_reuse.note}</p>}
      </section>

      <section id="s-limits">
        <SectionHeader title="Data and limits" />
        <p>{day(r.data_limits.period.from)} to {day(r.data_limits.period.to)} · {r.data_limits.pools} pools, {r.data_limits.dead_pools} dead · {r.data_limits.bar} bars. Approximated: {r.data_limits.approximations.join("; ")}.</p>
        <Disclosure title="Limitations"><ul>{r.data_limits.limitations.map((x: string) => <li key={x}>{x}</li>)}</ul></Disclosure>
      </section>

      <section id="s-attribution">
        <p className="attribution"><a href={r.data_attribution.url} target="_blank" rel="noreferrer">{r.data_attribution.text}</a>. {r.data_attribution.detail}</p>
        <p className="downloads">Export: <a href={`/api/reports/${sid}/export`}>report (JSON)</a> · <a href={`/api/reports/${sid}/export?what=trades`}>trades (CSV)</a></p>
      </section>

      <Tabs id="tabs" label="Advanced views" items={TABS} value={tab} onChange={(v) => setTab(tab === v ? null : v)} />
      {tab === "pools" && (
        <section className="tab">
          <Chart study={sid} id="G2" onPick={setPool} />
          {pool ? <><Chart study={sid} id="G7" pool={pool} /><p><a href={`/analogs?pool=${pool}`}>What does this pool look like today?</a></p></> : <p className="hint">Pick a pool with trades on the map to draw its price with the rule's entries and exits (G7).</p>}
        </section>
      )}
      {tab === "trades" && (
        <section className="tab">
          <Chart study={sid} id="G6" />
          <div className="scroll"><table id="trades-table">
            <thead><tr><th>Pool</th><th>Entry</th><th>Exit</th><th>Why</th><th>Size</th><th>Price result</th><th>Costs</th><th>Net</th></tr></thead>
            <tbody>{r.trades.map((x: any, i: number) => (
              <tr key={i}><td><button className="link" onClick={() => { setPool(x.pool); setTab("pools"); }}>{short(x.pool, 4)}</button>{x.dead_pool ? " (dead)" : ""}</td>
                <td>{when(x.entry_ts).slice(5, 16)}</td><td>{when(x.exit_ts).slice(5, 16)}</td><td>{x.reason.replace(/_/g, " ")}</td><td>{usd(x.notional_usd)}</td>
                <td>{usd(x.price_pnl + x.forced_loss)}</td><td>{usd(x.fees + x.impact + x.network)}</td><td className={x.net_pnl >= 0 ? "up" : "down"}>{usd(x.net_pnl)}</td></tr>))}</tbody>
          </table></div>
        </section>
      )}
      {tab === "costs" && <section className="tab"><Chart study={sid} id="G4" /><Chart study={sid} id="G5" /></section>}
      {tab === "verification" && (
        <section className="tab">
          <Pairs rows={[["Fingerprint", <span className="mono wrap">{c.commit_sha256}</span>], ["Signer", <span className="mono wrap">{c.signer}</span>],
            ["Transaction", <a href={c.explorer_url} target="_blank" rel="noreferrer">{short(c.signature, 12)}</a>], ["Slot", String(c.slot)],
            ["Snapshot", <span className="mono wrap">{r.snapshot}</span>], ["Engine", r.engine]]} />
          <p className="hint">{c.what_it_proves}</p>
          <p><a href={`/verify/${c.signature}`}>Verify this report against the chain</a></p>
          <Chart study={sid} id="G3" />
        </section>
      )}
      <Gallery study={sid} voice={!!voice} />
    </article>
  );
}
