import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { accessKey } from "./api";
import { pct, short, when } from "./cards";
import { Arrow, KV, SectionHeader, Stat, StatRow, Tabs, Button, Disclosure, DateField } from "./ui";
import { GlassSearch, type GlassSearchLayer } from "@/components/liquid-glass/glass-search";

type Pool = { address: string; name: string; dex: string };
const get = async (path: string) => {
  const r = await fetch(`/api${path}`, { headers: { "X-Veredicto-Key": accessKey.get() } });
  const body = await r.json();
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "request failed");
  return body;
};
const share = (x: number) => `${(x * 100).toFixed(0)}%`;

// One neighbour: the look-alike stretch shaded, then what came after it. Prices are relative to the last bar of the stretch.
function Case({ c, horizons }: { c: any; horizons: number[] }) {
  const W = 240, H = 96, p: number[] = c.prices, lo = Math.min(...p), hi = Math.max(...p), n = p.length - 1;
  const x = (i: number) => (i / n) * W, y = (v: number) => H - 4 - ((v - lo) / (hi - lo || 1)) * (H - 10);
  const line = p.map((v, i) => `${x(i)},${y(v)}`).join(" ");
  const last = c[`return_${horizons[horizons.length - 1]}`];
  return (
    <figure className="case" id={`case-${c.rank}`}>
      <figcaption className="case__head">
        <strong>{c.name || short(c.pool, 4)}</strong>
        <span>#{c.rank} · {when(c.to_ts).slice(0, 10)}</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`Neighbour ${c.rank}: ${pct(last)} after ${horizons[horizons.length - 1]} bars`}>
        <rect className="case__window" x={0} y={0} width={x(c.window_bars - 1)} height={H} />
        <line className="case__base" x1={0} x2={W} y1={y(1)} y2={y(1)} />
        <polygon className="case__area" points={`0,${H} ${line} ${W},${H}`} />
        <polyline className="case__line" points={line} />
      </svg>
      <div className="case__stats">
        {horizons.map((h) => <Stat key={h} size="sm" label={`After ${h}h`} value={pct(c[`return_${h}`])} tone={c[`return_${h}`] >= 0 ? "up" : "down"} />)}
        <Stat size="sm" label="Distance" value={c.distance.toFixed(2)} />
      </div>
      {c.died_within_30d && <span className="badge bad">died within 30 days</span>}
    </figure>
  );
}

export function AnalogsPage() {
  const found = useRef(new Map<string, Pool>());
  // ponytail: `get` takes no AbortSignal, so a stale request finishes and is dropped by the search itself
  const layers = useMemo<GlassSearchLayer[]>(() => [{ value: "pools", label: "Pools", icon: <Arrow />, search: async (query) => {
    const list: Pool[] = await get(`/pools?q=${encodeURIComponent(query)}&limit=6`);
    list.forEach((o) => found.current.set(o.address, o));
    return list.map((o) => ({ value: o.address, label: o.name || short(o.address, 6), description: `${o.dex} · ${short(o.address, 6)}` }));
  } }], []);
  const [pool, setPool] = useState<Pool | null>(null);
  const [date, setDate] = useState("");
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);
  const [horizon, setHorizon] = useState<string | null>(null);

  const query = (address: string) => `/analogs/query?pool=${address}${date ? `&ts=${Math.floor(Date.parse(date + "T23:00:00Z") / 1000)}` : ""}`;
  const run = async (target: Pool) => {
    setBusy(true); setError(null); setOut(null); setAll(false);
    try { const o = await get(query(target.address)); setOut(o); setHorizon(String(o.params.horizons[0])); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => {
    const address = new URLSearchParams(location.search).get("pool");
    if (address) get(`/pools?q=${address}&limit=1`).then((found: Pool[]) => { if (found[0]) { setPool(found[0]); run(found[0]); } });
  }, []);

  const hs: number[] = out?.params.horizons ?? [];
  const groups: [string, any][] = out?.status === "ok" ? [["Look-alikes", out.neighbors], ["Random stretches", out.random]] : [];
  const cell = (g: any, k: string) => (horizon && g.horizons[horizon] ? pct(g.horizons[horizon][k]) : "n/a");
  const beats = (d: { interval_90: number[] }) => d.interval_90[0] > 0 || d.interval_90[1] < 0;

  return (
    <div className="analogs">
      <header className="page__intro">
        <h2>What does this pool look like today?</h2>
        <p className="lede">Its last 48 hours against every 48-hour stretch in the data: what came after the closest ones, next to what came after random stretches.</p>
      </header>

      <form className="picker" onSubmit={(e: FormEvent) => { e.preventDefault(); if (pool) run(pool); }}>
        <SectionHeader title="Pool" meta={`${pool ? "picked · " : ""}Solana DEX pools`} />
        {pool ? (
          <div className="rows">
            <div className="rowlink is-selected">
              <strong id="picked">{pool.name || short(pool.address, 6)}</strong><span>{pool.dex}</span><span className="mono">{short(pool.address, 6)}</span>
              <button type="button" className="ghost" onClick={() => { setPool(null); setOut(null); }}>Change</button>
            </div>
          </div>
        ) : (
          <>
            <GlassSearch label="Pool" placeholder="Search by name or address" className="w-full" layers={layers} empty="No pool matches." onAction={(item) => { const o = found.current.get(item.value); if (o) setPool(o); }} />
          </>
        )}
        <div className="picker__run">
          <div className="field-inline"><span>As of</span><DateField id="as-of" label="As of" clearable className="" value={date} onChange={setDate} /></div>
          <span className="hint">Empty: the pool's last bar.</span>
          <Button type="submit" id="run-analogs" variant="primary" disabled={!pool || busy}>{busy ? "Searching…" : "Find look-alikes"}</Button>
        </div>
      </form>

      {error && <p className="error" role="alert">{error}</p>}

      {out && (
        <article id="analogs-result" className="result">
          <p className="eyebrow">{out.query.name || short(out.query.pool, 6)} · {when(out.query.from_ts).slice(0, 16)} to {when(out.query.to_ts).slice(0, 16)} · pool age {out.query.age_bucket}</p>
          <h2 id="analogs-conclusion">{out.conclusion}</h2>
          <StatRow id="analogs-counts">
            <Stat size="xl" label="Candidates" value={out.counts.candidates.toLocaleString()} />
            <Stat size="xl" label="Neighbours used" value={out.counts.neighbors} />
            {out.counts.median_distance !== null && <Stat size="xl" label="Median distance" value={out.counts.median_distance.toFixed(2)} />}
            {out.status === "ok" && <Stat size="xl" label="Dead 30 days later" value={share(out.neighbors.died_within_30d)} unit={`random ${share(out.random.died_within_30d)}`} />}
          </StatRow>
          <p className="hint">{out.label}.</p>
          <Disclosure className="how" title="How distance is measured"><code>{out.params.distance}</code></Disclosure>

          {out.status === "ok" && (<>
            <section>
              <SectionHeader title="What came after" meta="median and percentiles of the return" />
              <Tabs variant="glass" label="Horizon" items={hs.map((h) => [String(h), `${h} bars`] as const)} value={horizon} onChange={setHorizon} />
              <div className="table-scroll"><table id="analogs-table" className="data">
                <thead><tr><th>Group</th><th>Median</th><th>10%</th><th>25%</th><th>75%</th><th>90%</th><th>Fell over 50%</th></tr></thead>
                <tbody>{groups.map(([name, g]) => (
                  <tr key={name}><th scope="row">{name} <small>{g.n}</small></th><td className="big">{cell(g, "median")}</td><td>{cell(g, "p10")}</td><td>{cell(g, "p25")}</td>
                    <td>{cell(g, "p75")}</td><td>{cell(g, "p90")}</td><td>{horizon ? share(g.horizons[horizon].fell_more_than_half) : ""}</td></tr>))}</tbody>
              </table></div>
            </section>

            <section>
              <SectionHeader title="Against chance" meta={`decided on the ${out.against_chance.decided_on}`} />
              <KV id="against-chance" rows={[
                ...hs.map((h) => { const d = out.against_chance.horizons[String(h)]; return [`Median at ${h} bars`,
                  <><b>{pct(d.median_difference, 2)}</b> <span className="hint">90% interval {pct(d.interval_90[0], 2)} to {pct(d.interval_90[1], 2)}</span> <span className={beats(d) ? "badge ok" : "badge"}>{beats(d) ? "differs" : "like chance"}</span></>] as [string, React.ReactNode]; }),
                ["Dead pools", <><b>{(out.against_chance.died_within_30d.difference * 100).toFixed(1)} points</b> <span className="hint">90% interval {(out.against_chance.died_within_30d.interval_90[0] * 100).toFixed(1)} to {(out.against_chance.died_within_30d.interval_90[1] * 100).toFixed(1)}</span></>],
              ]} />
              <p className="hint">Different from chance only when the interval of the {out.against_chance.decided_on} leaves zero out.</p>
            </section>

            <section>
              <SectionHeader title="G8 · Twelve real cases" meta={`one of every ${Math.round(out.counts.neighbors / 12)} neighbours, by distance`} />
              <p className="hint">Never picked by how they ended. The shaded part is the stretch that looks like yours; the rest is what came after. The dashed line is the price at the end of the stretch.</p>
              <div className="cases">{out.cases.map((c: any) => <Case key={c.rank} c={c} horizons={hs} />)}</div>
              <div className="actions"><Button id="see-all" type="button" onClick={() => setAll(!all)}>{all ? "Hide the list" : `See all ${out.counts.neighbors}`}</Button> <a id="analogs-csv" className="button" href={`/api${query(out.query.pool)}&format=csv`}>Download CSV</a></div>
              {all && <div className="scroll"><table id="all-neighbors" className="data"><thead><tr><th>#</th><th>Pool</th><th>Ends</th><th>Distance</th>{hs.map((h) => <th key={h}>After {h}</th>)}<th>Died</th></tr></thead>
                <tbody>{out.all_neighbors.map((n: any) => <tr key={n.rank}><td>{n.rank}</td><td>{n.name || short(n.pool, 4)}</td><td>{when(n.to_ts).slice(0, 16)}</td><td>{n.distance.toFixed(2)}</td>
                  {hs.map((h) => <td key={h} className={n[`return_${h}`] >= 0 ? "up" : "down"}>{pct(n[`return_${h}`])}</td>)}<td>{n.died_within_30d ? "yes" : ""}</td></tr>)}</tbody></table></div>}
            </section>
          </>)}
          <p className="attribution"><a href={out.data_attribution.url} target="_blank" rel="noreferrer">{out.data_attribution.text}</a></p>
        </article>
      )}
    </div>
  );
}
