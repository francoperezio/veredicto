// How it works, as six cards seen at once: each answers one question with a real number of the example rule
// (landing.json) and a short animation that starts when the section comes on screen.
import { CSSProperties, ReactNode, useEffect, useRef, useState } from "react";
import meta from "./landing.json";

type Mark = { entry: number; exit: number; net_pnl_usd: number };
const EX = meta.example as unknown as { text: string; tests: { id: string }[];
  card: { share_of_losses_from_dead_pools: number; pool: { name: string; candles: number[][]; marks: Mark[] } } };
const at = (i: number, ms = 60, from = 0) => ({ "--d": `${from + i * ms}ms` }) as CSSProperties;   // stagger: the i-th piece starts later
const usd = (n: number) => `${n < 0 ? "−" : ""}$${Math.abs(Math.round(n)).toLocaleString("en-US")}`;
// The six tests of the engine (T1 to T6) in plain words; the example rule trades hourly bars, so one bar late is an hour.
const CHECKS: Record<string, [string, string]> = {
  T1: ["Profit with a margin", "above zero even in the pessimistic case"], T2: ["Double the costs", "still works with fees and impact at 2×"],
  T3: ["One hour late", "still works if every trade is delayed"], T4: ["Better than luck", `beats ${meta.placebo_sharpes.length} copies with random timing`],
  T5: ["Dead pools included", "still profitable with them in"], T6: ["Better than holding", "beats buy and hold, and dollars at 4%"],
};
const COSTS: [string, number][] = [["price impact", meta.costs_usd.impact], ["pool fees", meta.costs_usd.fees], ["network", meta.costs_usd.network]];
const DEAD_SHARE = Math.round(EX.card.share_of_losses_from_dead_pools * 100);

function Card({ n, title, text, area, children }: { n: number; title: string; text: string; area: string; children: ReactNode }) {
  return <li className="card" style={{ gridArea: area, ...at(n - 1, 90), "--n": n - 1 } as CSSProperties}><header><span className="num" aria-hidden="true">0{n}</span><h3>{title}</h3></header><p>{text}</p><div className="bn-fig">{children}</div></li>;
}

// A number that counts up once the section is on screen.
function Count({ to, on }: { to: number; on: boolean }) {
  const [v, setV] = useState(0);
  useEffect(() => {
    if (!on) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return setV(to);
    let raf = 0; const t0 = performance.now();
    const step = (t: number) => { const k = Math.min((t - t0 - 600) / 1800, 1); setV(Math.round(to * Math.max(k, 0))); if (k < 1) raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [on, to]);
  return <>{v.toLocaleString("en-US")}</>;
}

// The example's traded pool, replayed: a window of its real candles that moves one bar at a time, with the rule's trades.
const CANDLES = EX.card.pool.candles, WINDOW = 30;
function Live({ on }: { on: boolean }) {
  const [end, setEnd] = useState(WINDOW);
  useEffect(() => {
    if (!on || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = setInterval(() => setEnd((e) => (e >= CANDLES.length ? WINDOW : e + 1)), 700);
    return () => clearInterval(t);
  }, [on]);
  const shown = CANDLES.slice(end - WINDOW, end);
  const lo = Math.min(...shown.map((c) => c[2])), hi = Math.max(...shown.map((c) => c[1]));
  const y = (v: number) => 76 - ((v - lo) / (hi - lo || 1)) * 72;
  const marks = EX.card.pool.marks;
  const open = marks.filter((m) => m.entry < end && m.exit >= end).length;
  const result = marks.filter((m) => m.exit < end).reduce((a, m) => a + m.net_pnl_usd, 0);
  return <>
    <svg className="bn-live" viewBox="0 0 300 80" aria-hidden="true">
      {shown.map(([o, h, l, c], i) => { const x = 5 + i * 10, up = c >= o; return <g key={end - WINDOW + i} className={up ? "up" : "down"}>
        <line x1={x} x2={x} y1={y(h)} y2={y(l)} /><rect x={x - 3} width={6} y={y(Math.max(o, c))} height={Math.max(Math.abs(y(o) - y(c)), 1)} rx={1} />
        {marks.some((m) => m.entry === end - WINDOW + i) && <circle cx={x} cy={y(l) + 5} r={2.5} className="buy" />}
        {marks.some((m) => m.exit === end - WINDOW + i) && <circle cx={x} cy={y(h) - 5} r={2.5} className="sell" />}
      </g>; })}
    </svg>
    <p className="bn-row"><span className="bn-dot" />live · paper money<b>{open} open</b><b className={result < 0 ? "bad" : "ok"}>{usd(result)}</b></p>
    <p className="hint">Illustrative: {EX.card.pool.name}'s real candles from the backtest, replayed.</p>
  </>;
}

export function Bento() {
  const [on, setOn] = useState(false);
  const box = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setOn(true); io.disconnect(); } }, { threshold: 0.15 });
    io.observe(box.current!);
    return () => io.disconnect();
  }, []);
  const words = EX.text.split(" ");
  const hash = meta.memo.split(":").pop()!;
  return (
    <ol className={on ? "bn on" : "bn"} ref={box}>
      <Card n={1} area="say" title="Describe your rule, no code" text="Say it like you would tell a friend. FinDojo turns it into exact rules you confirm.">
        <div className="bn-say">
          <p className="bubble">{words.map((w, i) => <span key={i} style={at(i, 40, 300)}>{w} </span>)}</p>
          <ul>
            {[["Buy when", "volume 3× its average · price +5%"], ["Sell", "+15% · −8% · after 24 bars"], ["Size", "$200 per trade · up to 5 positions"]].map(([k, v], i) =>
              <li key={k} style={at(i, 250, 1900)}><b>{k}</b>{v}</li>)}
            <li className="warn" style={at(3, 250, 1900)}>Every value you did not say is listed for you to confirm.</li>
          </ul>
        </div>
      </Card>
      <Card n={2} area="dead" title="Dead pools still count" text="Dead tokens vanish from the charts, so most backtests only see survivors.">
        <div className="bn-pools" aria-hidden="true">{(meta.dead as number[]).map((d, i) => <i key={i} className={d ? "dead" : undefined} style={d ? at(i % 97, 22, 700) : undefined} />)}</div>
        <p className="bn-row"><b className="bad"><Count to={meta.dead_pools} on={on} /></b>of {meta.pools.toLocaleString("en-US")} pools died<span className="hint">they caused {DEAD_SHARE}% of this rule's losses</span></p>
      </Card>
      <Card n={3} area="count" title="Tweaking won’t fool it" text="Change the settings enough and one version looks perfect by luck. We count every try.">
        <div className="bn-split"><i style={{ flex: 70 }} className="on">explore · 70%</i><i style={{ flex: 30 }}>final · 30%</i></div>
        <p className="bn-row">Rules tried<b className="bn-roll"><span>1</span><span>2</span><span>3</span></b><span className="hint">each one raises the bar to pass</span></p>
      </Card>
      {/* the line that takes step 3, at the end of the first row, to step 4, at the start of the second */}
      <li className="bn-turn" aria-hidden="true"><i /><i /><b /></li>
      <Card n={4} area="frozen" title="Locked on Solana" text="The rule is signed on chain before its final test. No quiet edits after a bad result, and anyone can check.">
        <p className="bn-hash mono">{(hash.match(/.{1,8}/g) ?? []).map((c, i) => <span key={i} style={at(i, 110, 900)}>{c}</span>)}</p>
        <p className="bn-row"><b className="ok bn-in" style={at(0, 0, 2000)}>✓ signed</b><a className="bn-in" style={at(0, 0, 2300)} href={`https://explorer.solana.com/tx/${meta.signature}?cluster=devnet`} target="_blank" rel="noreferrer">Solana Explorer (devnet) ↗</a></p>
      </Card>
      <Card n={5} area="tests" title="Six checks, every fee and slippage" text="The rule runs once on history it never saw, with every cost taken out.">
        {/* a pass, drawn: the real example fails all six, and the line under the tests says so */}
        <p className="bn-row"><span className="bn-verdict">✓ Holds</span><span className="hint">Example of a pass. The rule in 01 fails: its real costs are below.</span></p>
        <ul className="bn-tests">
          {EX.tests.map((t, i) => <li key={t.id} style={at(i, 220, 1200)}><code>{t.id}</code><span>{CHECKS[t.id][0]}<small>{CHECKS[t.id][1]}</small></span><b className="ok">pass</b></li>)}
        </ul>
        <ul className="bn-costs">
          {COSTS.map(([k, v], i) => <li key={k} style={at(i, 200, 2700)}><span>{k}</span><i style={{ "--w": `${Math.max((v / COSTS[0][1]) * 100, 2)}%` } as CSSProperties} /><b>{usd(-v)}</b></li>)}
        </ul>
      </Card>
      <Card n={6} area="run" title="Paper money first" text="Follow the rule live on real prices with simulated money, before you risk your own.">
        <Live on={on} />
      </Card>
    </ol>
  );
}
