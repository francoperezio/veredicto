// The flow, step by step: each step plays a small animation built from the example rule's real numbers (landing.json),
// then hands over to the next. Clicking a step jumps to it. It only runs while on screen.
import { CSSProperties, useEffect, useRef, useState } from "react";
import meta from "./landing.json";

type Mark = { entry: number; exit: number; net_pnl_usd: number };
const EX = meta.example as unknown as { text: string; tests: { id: string; name: string; passed: boolean }[];
  card: { capital_usd: number; net_pnl_usd: number; trades: number; share_of_losses_from_dead_pools: number; pool: { name: string; candles: number[][]; marks: Mark[] } } };
const STEP_MS = 5600;
const STEPS = [
  ["Say it", "Type or dictate the rule in your own words. It becomes fields you confirm."],
  ["Explore it", "Run it on the older 70% of the history as often as you want. Every run is counted."],
  ["Freeze it", "The rule's fingerprint is signed on Solana. After that it cannot change."],
  ["Get the verdict", "The last 30% runs once. Six tests decide if the rule holds."],
];
const at = (i: number, ms = 60, from = 0) => ({ "--d": `${from + i * ms}ms` }) as CSSProperties;   // stagger: the i-th piece starts later
const usd = (n: number) => `${n < 0 ? "−" : ""}$${Math.abs(Math.round(n)).toLocaleString("en-US")}`;

// The traded pool's closes as a line in a 300 x 90 box, with the rule's entries and exits on it.
const closes = EX.card.pool.candles.map((c) => c[3]);
const lo = Math.min(...closes), hi = Math.max(...closes);
const px = (i: number) => 4 + (i / (closes.length - 1)) * 292;
const py = (v: number) => 84 - ((v - lo) / (hi - lo || 1)) * 78;
const line = closes.map((v, i) => `${i ? "L" : "M"}${px(i).toFixed(2)} ${py(v).toFixed(2)}`).join("");

function Say() {
  const words = EX.text.split(" ");
  const after = words.length * 45 + 500;
  return <>
    <p className="bubble fl-said">{words.map((w, i) => <span key={i} style={at(i, 45)}>{w} </span>)}</p>
    <p className="hint fl-in" style={at(0, 0, after)}>Your words as a rule</p>
    <ul className="fl-fields">
      {[["Buy when", "volume 3× its average · price +5%"], ["Sell", "+15% · −8% · after 24 bars"], ["Size", "$200 per trade · up to 5 positions"]].map(([k, v], i) =>
        <li key={k} style={at(i, 260, after + 200)}><b>{k}</b>{v}</li>)}
    </ul>
  </>;
}

function Explore() {
  return <>
    <p className="fl-in fl-row"><b>{EX.card.pool.name}</b><span className="hint">one of the pools the rule traded · real candles</span></p>
    <svg className="fl-chart" viewBox="0 0 300 90" aria-hidden="true">
      <path d={line} pathLength={1} />
      {EX.card.pool.marks.map((m, i) => <g key={i} style={at(i, 350, 1500)}>
        <circle cx={px(m.entry)} cy={py(closes[m.entry])} r="3" className="buy" />
        <circle cx={px(m.exit)} cy={py(closes[m.exit])} r="3" className={m.net_pnl_usd < 0 ? "loss" : "gain"} />
      </g>)}
    </svg>
    <div className="fl-split"><i style={{ flex: 70 }} className="on">explored · 70%</i><i style={{ flex: 30 }}>final · 30% · untouched</i></div>
    <p className="fl-in hint" style={at(0, 0, 2600)}>Runs on this study: <b className="fl-count"><span>1</span><span>2</span><span>3</span></b>. The count goes into the verdict.</p>
  </>;
}

function Freeze() {
  const hash = meta.memo.split(":").pop()!;
  return <>
    <p className="fl-in hint">Fingerprint of the rule</p>
    <p className="fl-hash mono">{(hash.match(/.{1,8}/g) ?? []).map((c, i) => <span key={i} style={at(i, 110, 200)}>{c}</span>)}</p>
    <p className="fl-signed fl-in" style={at(0, 0, 1500)}><span aria-hidden="true">✓</span> Signed on Solana, before the final period runs</p>
    <div className="fl-split run" style={at(0, 0, 2500)}><i style={{ flex: 70 }}>explored · 70%</i><i style={{ flex: 30 }} className="go">final · 30% · runs once</i></div>
    <a className="fl-in" style={at(0, 0, 3200)} href={`https://explorer.solana.com/tx/${meta.signature}?cluster=devnet`} target="_blank" rel="noreferrer">See this transaction on Solana Explorer (devnet) ↗</a>
  </>;
}

function Verdict() {
  const held = EX.tests.every((t) => t.passed);
  return <>
    <p className={held ? "fl-verdict ok" : "fl-verdict"}>{held ? "Holds" : "Does not hold"}</p>
    <ul className="fl-tests">
      {EX.tests.map((t, i) => <li key={t.id} style={at(i, 280, 500)}><code>{t.id}</code><span>{t.name}</span><b className={t.passed ? "ok" : ""}>{t.passed ? "✓ pass" : "✕ fail"}</b></li>)}
    </ul>
    <p className="fl-in hint" style={at(0, 0, 500 + EX.tests.length * 280)}>{usd(EX.card.net_pnl_usd)} of {usd(EX.card.capital_usd)} in {EX.card.trades} trades. {Math.round(EX.card.share_of_losses_from_dead_pools * 100)}% of the losses came from pools that died.</p>
  </>;
}

const PANELS = [Say, Explore, Freeze, Verdict];

export function Flow() {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [step, setStep] = useState(0);
  const [seen, setSeen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const io = new IntersectionObserver(([e]) => setSeen(e.isIntersecting), { threshold: 0.4 });
    io.observe(box.current!);
    return () => io.disconnect();
  }, []);
  useEffect(() => {
    if (!seen || calm) return;
    const t = setTimeout(() => setStep((s) => (s + 1) % STEPS.length), STEP_MS);
    return () => clearTimeout(t);
  }, [step, seen, calm]);
  const Panel = PANELS[step];
  return (
    <div className={seen ? "fl playing" : "fl"} ref={box} style={{ "--step": `${STEP_MS}ms` } as CSSProperties}>
      <ol className="fl-steps">
        {STEPS.map(([title, text], i) => (
          <li key={title}>
            <button type="button" className={i === step ? "current" : i < step ? "done" : ""} aria-current={i === step ? "step" : undefined} onClick={() => setStep(i)}>
              <span className="num" aria-hidden="true">{i < step ? "✓" : i + 1}</span>
              <span><strong>{title}</strong><small>{text}</small></span>
              {i === step && !calm && <i className="fl-bar" key={`${step}-${seen}`} />}
            </button>
          </li>
        ))}
      </ol>
      {/* keyed by step (and by coming into view), so every animation starts over */}
      <div className="card fl-panel" key={`${step}-${seen}`} aria-live="off"><Panel /></div>
    </div>
  );
}
