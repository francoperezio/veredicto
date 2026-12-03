import { FormEvent, useEffect, useState } from "react";
import { pct, short, when } from "./cards";

type Pool = { address: string; name: string; dex: string };
const get = async (path: string) => { const r = await fetch(`/api${path}`); const body = await r.json(); if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "request failed"); return body; };

// One neighbour: the look-alike stretch shaded, then what came after it. Prices are relative to the last bar of the stretch.
function Case({ c, horizons }: { c: any; horizons: number[] }) {
  const W = 220, H = 110, p: number[] = c.prices, lo = Math.min(...p), hi = Math.max(...p), n = p.length - 1;
  const x = (i: number) => (i / n) * W, y = (v: number) => H - 6 - ((v - lo) / (hi - lo || 1)) * (H - 12);
  const last = c[`return_${horizons[horizons.length - 1]}`];
  return (
    <figure className="case" id={`case-${c.rank}`}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Neighbour ${c.rank}: ${pct(last)} after ${horizons[horizons.length - 1]} bars`}>
        <rect x={0} y={0} width={x(c.window_bars - 1)} height={H} fill="#8a8a8f" fillOpacity={0.16} />
        <line x1={0} x2={W} y1={y(1)} y2={y(1)} stroke="#9a9aa0" strokeDasharray="2 3" />
        <polyline points={p.map((v, i) => `${x(i)},${y(v)}`).join(" ")} fill="none" stroke="#1a1a1e" strokeWidth={1.5} />
      </svg>
      <figcaption><strong>#{c.rank} · {c.name || short(c.pool, 4)}</strong> <span className="hint">{when(c.to_ts).slice(0, 10)} · distance {c.distance.toFixed(2)}</span><br />
        {horizons.map((h) => <span key={h} className={c[`return_${h}`] >= 0 ? "up" : "down"}>{pct(c[`return_${h}`])} at {h}h </span>)}{c.died_within_30d && <span className="badge bad">died</span>}</figcaption>
    </figure>
  );
}

export function AnalogsPage() {
  const params = new URLSearchParams(location.search);
  const [q, setQ] = useState("");
  const [options, setOptions] = useState<Pool[]>([]);
  const [pool, setPool] = useState<Pool | null>(null);
  const [date, setDate] = useState("");
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);

  const query = (address: string) => `/analogs/query?pool=${address}${date ? `&ts=${Math.floor(Date.parse(date + "T23:00:00Z") / 1000)}` : ""}`;
  const run = async (target: Pool) => {
    setBusy(true); setError(null); setOut(null); setAll(false);
    try { setOut(await get(query(target.address))); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { if (!pool) get(`/pools?q=${encodeURIComponent(q)}&limit=8`).then(setOptions).catch(() => setOptions([])); }, [q, pool]);
  useEffect(() => {
    const address = params.get("pool");
    if (address) get(`/pools?q=${address}&limit=1`).then((found: Pool[]) => { if (found[0]) { setPool(found[0]); run(found[0]); } });
  }, []);

  const hs: number[] = out?.params.horizons ?? [];
  const cell = (g: any, h: number, k: string) => (g?.horizons[String(h)] ? pct(g.horizons[String(h)][k]) : "n/a");
  return (
    <main className="analogs">
      <p><a href="/">← Veredicto</a></p>
      <h1>What does this pool look like today?</h1>
      <p className="plain">Pick a pool. Its last 48 hours are compared with every 48-hour stretch of every pool in the data, and you see what came after the closest ones: all of them, next to what came after random stretches.</p>
      <form className="ask" onSubmit={(e: FormEvent) => { e.preventDefault(); if (pool) run(pool); }}>
        <label htmlFor="pool-search">Pool</label>
        {pool ? <p className="row"><strong id="picked">{pool.name || short(pool.address, 6)}</strong> <span className="hint">{pool.dex} · {short(pool.address, 6)}</span> <button type="button" onClick={() => { setPool(null); setOut(null); }}>Change</button></p>
          : <><input id="pool-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or address" autoComplete="off" />
            <div className="row options">{options.map((o) => <button type="button" key={o.address} onClick={() => setPool(o)}>{o.name || short(o.address, 6)} <small>{o.dex}</small></button>)}</div></>}
        <label htmlFor="as-of">As of (empty: the pool's last bar)</label>
        <div className="row"><input id="as-of" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          <button id="run-analogs" className="primary" disabled={!pool || busy}>{busy ? "Searching…" : "Find look-alikes"}</button></div>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {out && (
        <article className="card" id="analogs-result">
          <p className="eyebrow">{out.query.name || short(out.query.pool, 6)} · {when(out.query.from_ts).slice(0, 16)} to {when(out.query.to_ts).slice(0, 16)} · pool age {out.query.age_bucket}</p>
          <h2 id="analogs-conclusion">{out.conclusion}</h2>
          <p id="analogs-counts">Candidates: <strong>{out.counts.candidates.toLocaleString()}</strong> · Neighbours used: <strong>{out.counts.neighbors}</strong>{out.counts.median_distance !== null && <> · Median distance: <strong>{out.counts.median_distance.toFixed(2)}</strong></>}</p>
          <p className="hint">{out.label}. Distance: {out.params.distance}.</p>
          {out.status === "ok" && (<>
            <h3>What came after</h3>
            <table id="analogs-table">
              <thead><tr><th>After</th><th>Group</th><th>Median</th><th>10%</th><th>25%</th><th>75%</th><th>90%</th><th>Fell over 50%</th></tr></thead>
              <tbody>{hs.flatMap((h) => [["look-alikes", out.neighbors], ["random", out.random]].map(([name, g]: any) => (
                <tr key={h + name}><th scope="row">{h} bars</th><td>{name} ({g.n})</td><td>{cell(g, h, "median")}</td><td>{cell(g, h, "p10")}</td><td>{cell(g, h, "p25")}</td>
                  <td>{cell(g, h, "p75")}</td><td>{cell(g, h, "p90")}</td><td>{(g.horizons[String(h)].fell_more_than_half * 100).toFixed(0)}%</td></tr>)))}</tbody>
            </table>
            <p>Pools dead 30 days later: look-alikes <strong>{(out.neighbors.died_within_30d * 100).toFixed(0)}%</strong>, random <strong>{(out.random.died_within_30d * 100).toFixed(0)}%</strong>.</p>
            <h3>Against chance</h3>
            <ul id="against-chance">
              {hs.map((h) => { const d = out.against_chance.horizons[String(h)]; return <li key={h}>Median at {h} bars: {pct(d.median_difference, 2)} against random, 90% interval {pct(d.interval_90[0], 2)} to {pct(d.interval_90[1], 2)}.</li>; })}
              <li>Dead pools: {(out.against_chance.died_within_30d.difference * 100).toFixed(1)} points against random, 90% interval {(out.against_chance.died_within_30d.interval_90[0] * 100).toFixed(1)} to {(out.against_chance.died_within_30d.interval_90[1] * 100).toFixed(1)}.</li>
            </ul>
            <p className="hint">Decided on the {out.against_chance.decided_on}: different from chance only when that interval leaves zero out.</p>
            <h3>G8 · Twelve real cases</h3>
            <p className="hint">One of every {Math.round(out.counts.neighbors / 12)} neighbours in order of distance, never picked by how they ended. The shaded part is the stretch that looks like yours; the rest is what came after. The dashed line is the price at the end of the stretch.</p>
            <div className="cases">{out.cases.map((c: any) => <Case key={c.rank} c={c} horizons={hs} />)}</div>
            <p className="row"><button id="see-all" onClick={() => setAll(!all)}>{all ? "Hide the list" : `See all ${out.counts.neighbors}`}</button> <a id="analogs-csv" href={`/api${query(out.query.pool)}&format=csv`}>CSV</a></p>
            {all && <div className="scroll"><table id="all-neighbors"><thead><tr><th>#</th><th>Pool</th><th>Ends</th><th>Distance</th>{hs.map((h) => <th key={h}>After {h}</th>)}<th>Died</th></tr></thead>
              <tbody>{out.all_neighbors.map((n: any) => <tr key={n.rank}><td>{n.rank}</td><td>{n.name || short(n.pool, 4)}</td><td>{when(n.to_ts).slice(0, 16)}</td><td>{n.distance.toFixed(2)}</td>
                {hs.map((h) => <td key={h} className={n[`return_${h}`] >= 0 ? "up" : "down"}>{pct(n[`return_${h}`])}</td>)}<td>{n.died_within_30d ? "yes" : ""}</td></tr>)}</tbody></table></div>}
          </>)}
          <p className="attribution"><a href={out.data_attribution.url} target="_blank" rel="noreferrer">{out.data_attribution.text}</a></p>
        </article>
      )}
    </main>
  );
}
