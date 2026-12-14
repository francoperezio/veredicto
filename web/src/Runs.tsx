import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, DataStatus, Report, Run, RunDetail, RunTrade, Study, api, serverNow } from "./api";
import { pct, short } from "./cards";
import { Tabs } from "./ui";

// Paper runs of a study: a pill in the thread header and the panel it opens. Real prices (or a labelled replay), simulated money.
const DURATIONS = [["24", "24 h"], ["72", "3 d"], ["168", "7 d"]] as const;
type Hours = (typeof DURATIONS)[number][0];
const OWNER_ONLY = "Only the owner of this strategy can run it. Duplicate it to run your own.";

const count = (x: unknown) => (Array.isArray(x) ? x.length : Number(x) || 0);   // the list sends counts; a list of items counts too
// ponytail: percent comes from balance / capital, so it never disagrees with the balance shown next to it
const gain = (r: { balance_usd: number; capital_usd: number }) => (r.capital_usd ? r.balance_usd / r.capital_usd - 1 : 0);
const tone = (x: number) => (x > 0 ? "up" : x < 0 ? "down" : "");
const money = (x: number, signed = false) =>
  `${x < 0 ? "−" : signed && x > 0 ? "+" : ""}$${Math.abs(x).toLocaleString("en-US", { maximumFractionDigits: Math.abs(x) < 100 && x % 1 ? 2 : 0 })}`;
const price = (p: number) => `$${p.toLocaleString("en-US", { maximumSignificantDigits: 4 })}`;
// ponytail: relative times are computed at render, so they are as fresh as the last poll (60 s), no ticking clock.
// A replay faster than 1x puts the server clock ahead of this one: negative spans clamp to zero.
const span = (seconds: number) => { const m = Math.round(Math.max(0, seconds) / 60); return m < 1 ? "under a minute" : m < 60 ? `${m} min` : m < 2880 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} d`; };
const REASONS: Record<string, string> = { end_of_period: "closed at the end of the run", take_profit: "take profit", stop_loss: "stop loss", trailing_stop: "trailing stop", time: "time limit", forced_liquidation: "forced liquidation, the pool died" };
const why = (t: { open: boolean; reason: string }) => (t.open ? "open, marked at the last close" : REASONS[t.reason] ?? t.reason.replace(/_/g, " "));
// Costs of a trade, already inside its result. Runs stored before the costs were kept have none: nothing is shown for them.
const costs = (t: RunTrade) => (t.fees == null || t.impact == null || t.network == null ? null : { fees: t.fees, impact: t.impact, network: t.network });
const costLine = (c: { fees: number; impact: number; network: number }) => `swap fees ${money(c.fees)} · slippage ${money(c.impact)} · network ${money(c.network)}`;
const dayOf = (ts: number) => new Date(ts * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric" });

function useDetail(run: Run) {
  const [d, setD] = useState<RunDetail | null>(null);
  useEffect(() => {
    let on = true;
    api.run(run.id).then((x) => { if (on) setD(x); }).catch(() => {});
    return () => { on = false; };
  }, [run.id, run.updated_at]);
  return d;
}

function Spark({ equity, capital }: { equity: [number, number][]; capital: number }) {
  if (equity.length < 2) return null;
  const W = 320, H = 48, P = 3, ys = equity.map((p) => p[1]);
  const lo = Math.min(capital, ...ys), hi = Math.max(capital, ...ys), t0 = equity[0][0], dt = equity[equity.length - 1][0] - t0 || 1;
  const y = (v: number) => P + (1 - (v - lo) / (hi - lo || 1)) * (H - 2 * P), last = ys[ys.length - 1];
  return (
    <svg className="runs-spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`Balance over the run, from ${money(capital)} to ${money(last)}`}>
      <line x1={0} x2={W} y1={y(capital)} y2={y(capital)} />
      <polyline className={last >= capital ? "up" : "down"} points={equity.map(([ts, v]) => `${(((ts - t0) / dt) * W).toFixed(1)},${y(v).toFixed(1)}`).join(" ")} />
    </svg>
  );
}

function Trades({ d, limit, none }: { d: RunDetail | null; limit?: number; none: string }) {
  if (!d) return <p className="hint">Loading trades…</p>;
  const all = [...d.trades].sort((a, b) => b.entry_ts - a.entry_ts), shown = limit ? all.slice(0, limit) : all;
  if (!all.length) return <p className="hint">{none}</p>;
  const known = all.flatMap((t) => costs(t) ?? []);
  const total = known.length === all.length ? known.reduce((s, c) => ({ fees: s.fees + c.fees, impact: s.impact + c.impact, network: s.network + c.network })) : null;
  return (
    <>
      {total && <p className="hint runs-costs" title="Assumed: each DEX's usual swap fee on both legs, slippage from a square-root price impact model on the order size against the pool's 24 h volume, and a fixed network fee per transaction.">
        Costs paid, already taken out of every result: {money(total.fees + total.impact + total.network)} ({costLine(total)}).</p>}
      <ul className="runs-trades">
        {shown.map((t, i) => (
          <li key={i} title={why(t)}>
            <span className="runs-name"><strong>{t.name || short(t.pool, 4)}</strong><small>{t.dex}</small></span>
            <span className="runs-px">{price(t.entry_price)} → {t.open || t.exit_price == null ? <em>open</em> : price(t.exit_price)}</span>
            <b className={tone(t.net_pnl)}>{money(t.net_pnl, true)}</b>
            {costs(t) && <small className="runs-px" style={{ gridColumn: "1 / -1", whiteSpace: "normal" }}>{money(t.notional_usd)} order · {costLine(costs(t)!)}{t.size_capped ? " · size capped by the bar's volume" : ""}</small>}
          </li>
        ))}
      </ul>
      {all.length > shown.length && <p className="hint">Latest {shown.length} of {all.length} trades.</p>}
    </>
  );
}

const RuleUsed = ({ d }: { d: RunDetail | null }) => (d?.plain_text ? <details className="runs-rule"><summary>Rule this run uses</summary><p>{d.plain_text}</p></details> : null);

function Current({ run, busy, onStop }: { run: Run; busy: boolean; onStop: () => void }) {
  const d = useDetail(run), g = gain(run), now = serverNow();
  return (
    <div className="runs-current">
      <p className="runs-balance">
        <strong>{money(run.balance_usd)}</strong>
        <span className={tone(g)}>{money(run.balance_usd - run.capital_usd, true)} · {pct(g)}</span>
        {run.feed === "replay" && <span className="badge warn" title="Recorded prices played back as if live. Not today's market.">offline replay</span>}
      </p>
      {d && <Spark equity={d.equity} capital={run.capital_usd} />}
      <dl className="runs-facts">
        <div><dt>Trades</dt><dd>{count(run.trades)}</dd></div>
        <div><dt>Open positions</dt><dd>{run.open_positions}</dd></div>
        <div><dt>Pools watched</dt><dd>{count(run.pools)}</dd></div>
        <div><dt>Next bar</dt><dd>{run.next_bar_ts > now ? `in ${span(run.next_bar_ts - now)}` : "due now"}</dd></div>
        <div><dt>Started</dt><dd>{span(now - run.started_at)} ago</dd></div>
        <div><dt>Ends</dt><dd>{run.ends_at > now ? `in ${span(run.ends_at - now)}` : "now"}</dd></div>
      </dl>
      <Trades d={d} limit={5} none="No trades yet. The rule is checked each time a bar closes." />
      <RuleUsed d={d} />
      {/* ponytail: no confirm step, the money is simulated; add one if stopping by mistake becomes a complaint */}
      <button type="button" id="run-stop" disabled={busy} onClick={onStop}>Stop run</button>
    </div>
  );
}

function Past({ run }: { run: Run }) {
  const d = useDetail(run);
  return (
    <div className="runs-past" id={`run-${run.id}`}>
      <p className="hint">Started with {money(run.capital_usd)} · {count(run.trades)} trades · {count(run.pools)} pools{run.feed === "replay" ? " · offline replay" : ""}</p>
      {d && <Spark equity={d.equity} capital={run.capital_usd} />}
      <Trades d={d} none="This run made no trades." />
      <RuleUsed d={d} />
    </div>
  );
}

export function Runs({ study, status, verdict }: { study: Study; status: DataStatus; verdict?: Report["verdict"] }) {
  const feed = status.runs?.feed;
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [open, setOpen] = useState(false);
  const [hours, setHours] = useState<Hours>("24");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const root = useRef<HTMLSpanElement>(null), pill = useRef<HTMLButtonElement>(null);

  // Thread is keyed by study id, so a change of study unmounts this and every timer with it.
  const load = useCallback(() => api.runs(study.id).then(setRuns).catch(() => {}), [study.id]);
  useEffect(() => { if (feed) load(); }, [feed, load]);

  const live = !!runs?.some((r) => r.status === "running");
  useEffect(() => {
    if (!live) return;
    const tick = () => { if (document.visibilityState === "visible") load(); };
    const timer = setInterval(tick, 60_000);
    document.addEventListener("visibilitychange", tick);   // coming back to the tab catches up at once
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
  }, [live, load]);

  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); pill.current?.focus(); } };
    const outside = (e: PointerEvent) => {
      if (root.current?.contains(e.target as Node)) return;
      if (root.current?.contains(document.activeElement)) pill.current?.focus();
      setOpen(false);
    };
    document.addEventListener("keydown", key); document.addEventListener("pointerdown", outside);
    return () => { document.removeEventListener("keydown", key); document.removeEventListener("pointerdown", outside); };
  }, [open]);

  if (!feed || !runs || (!runs.length && !study.rule)) return null;

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setNotice(null);
    try { await fn(); } catch (e) { setNotice(e instanceof ApiError && e.status === 403 ? OWNER_ONLY : (e as Error).message); }
    finally { await load(); setBusy(false); }
  };

  const running = runs.filter((r) => r.status === "running"), past = runs.filter((r) => r.status !== "running");
  const current = running[0], latest = runs[0];
  const warning = !study.has_report ? "This rule has no verdict yet. Nothing has tested it outside the development period."
    : verdict === "does_not_hold" ? "The verdict for this rule was “does not hold”. The run will follow it anyway."
    : verdict === "insufficient_data" ? "The verdict for this rule was “insufficient data”. The run will follow it anyway." : null;

  return (
    <span className="runs" ref={root}>
      <button type="button" id="runs-pill" ref={pill} className="sm runs-pill" aria-expanded={open} aria-controls="runs-panel" onClick={() => setOpen(!open)}
        title={current?.feed === "replay" ? "Paper run on an offline replay of recorded prices" : "Paper runs: real prices, simulated money"}>
        {current ? <><i className="runs-dot" aria-hidden="true" /><span className="runs-wide">{current.feed === "replay" ? "Replay" : "Running"} · {money(current.balance_usd)} · </span><b className={tone(gain(current))}>{pct(gain(current))}</b></>
          : latest ? <><span className="runs-wide">Last run · </span><b className={tone(gain(latest))}>{pct(gain(latest))}</b></>
          : "Run"}
      </button>
      {open && (
        <section id="runs-panel" className="runs-panel" role="dialog" aria-label="Paper runs">
          <header>
            <h3>Paper runs</h3>
            <button type="button" className="ghost" onClick={() => { setOpen(false); pill.current?.focus(); }}>Close</button>
          </header>
          <p className="hint">{feed === "replay"
            ? "Paper run on an offline replay: recorded prices played back as if live, simulated money. No orders are sent."
            : "Paper run: real prices, simulated money. No orders are sent."}</p>

          {running.map((r) => <Current key={r.id} run={r} busy={busy} onStop={() => act(() => api.stopRun(r.id))} />)}

          {/* ponytail: one run per study at a time in this panel; the server allows 3 per owner */}
          {!current && study.rule && (
            <form className="runs-start" onSubmit={(e) => { e.preventDefault(); act(() => api.startRun(study.id, Number(hours))); }}>
              <span className="runs-label">Run for</span>
              <Tabs variant="pill" label="Run duration" items={DURATIONS} value={hours} onChange={setHours} />
              <button id="run-start" className="primary" disabled={busy}>{busy ? "Starting…" : "Start run"}</button>
              {warning && <p className="runs-warn">{warning}</p>}
            </form>
          )}
          {notice && <p className="error" role="alert">{notice}</p>}

          {past.length > 0 && (
            <div className="runs-history">
              <h4>Earlier runs</h4>
              <ul>
                {past.map((r) => {
                  const g = gain(r), from = dayOf(r.started_at), to = dayOf(r.finished_at ?? r.ends_at), isOpen = expanded === r.id;
                  return (
                    <li key={r.id}>
                      <button type="button" className="runs-row" aria-expanded={isOpen} aria-controls={`run-${r.id}`} onClick={() => setExpanded(isOpen ? null : r.id)}>
                        <span className="runs-dates">{from === to ? from : `${from} → ${to}`}</span>
                        <span className="badge">{r.status}</span>
                        <span className="runs-num">{money(r.balance_usd)}</span>
                        <b className={tone(g)}>{pct(g)}</b>
                      </button>
                      {isOpen && <Past run={r} />}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>
      )}
    </span>
  );
}
