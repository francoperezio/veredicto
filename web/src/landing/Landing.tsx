// The landing page: a hero that runs a rule (the baked example, or the one the visitor types), a view of the app,
// then three screens on why the verdict can be trusted, all over one WebGPU scene drawn from the real snapshot.
// "Open app" flies the camera into the landscape, then hands over to the app at /app.
import { FormEvent, useEffect, useRef, useState } from "react";
import appShot from "./app-report.jpg";
import binUrl from "./landing.bin?url";
import meta from "./landing.json";
import { Card, Result, Test } from "./Result";
import { startScene, type SceneHandle } from "./scene";
import { stages } from "./stages";
import "./landing.css";

const fmt = (n: number) => n.toLocaleString("en-US");
const TESTS = [["T1", "Uncertainty"], ["T2", "Costs doubled"], ["T3", "One bar late"], ["T4", "500 placebos"], ["T5", "Dead pools"], ["T6", "Benchmarks"]];
const VERDICT: Record<string, string> = { holds: "it holds", does_not_hold: "it does not hold", insufficient_data: "not enough data" };
const EXAMPLE = meta.example as unknown as { text: string; name: string; tests: Test[]; card: Card };
const OTHERS = [
  ["Dip buyer on young pools", "Buy pools younger than a week when the price falls 15% in 4 hours. Sell at +10% or -10%."],
  ["Trend with volume", "Buy when the price is above its 24-hour average and volume doubled. Exit after 12 hours."],
];
const lost = Math.abs(Math.round(EXAMPLE.card.net_pnl_usd)).toLocaleString("en-US");

type Tried = { status: "rule"; text: string; name: string; plain_text: string; assumptions: number; card: Card }
  | { status: "questions"; text: string; questions: { question: string; options: string[] }[] }
  | { status: "manual"; text: string; reason: string };

export default function Landing({ onOpen }: { onOpen: (first?: string) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const scene = useRef<SceneHandle | null>(null);
  const [mode, setMode] = useState<"loading" | "gpu" | "plain">("loading");
  const [leaving, setLeaving] = useState(false);
  const [survive, setSurvive] = useState(1);
  const dead = useRef<HTMLElement>(null);
  const still = useRef(matchMedia("(prefers-reduced-motion: reduce)").matches).current;
  const [text, setText] = useState(still ? EXAMPLE.text : "");
  const [typing, setTyping] = useState(!still);
  const [busy, setBusy] = useState<string | null>(null);
  const [tried, setTried] = useState<Tried | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // The example types itself in, then its card plays. Touching the box hands it over at once.
  useEffect(() => {
    if (!typing) return;
    const t0 = performance.now();      // by the clock, so a throttled tab still finishes on time
    const id = setInterval(() => {
      const i = Math.floor((performance.now() - t0) / 9);
      setText(EXAMPLE.text.slice(0, i));
      if (i >= EXAMPLE.text.length) setTyping(false);
    }, 28);
    return () => clearInterval(id);
  }, [typing]);

  const test = async (said: string) => {
    said = said.trim();
    if (busy || said.length < 12) return;
    setTyping(false); setText(said); setNotice(null);
    if (said === EXAMPLE.text) return setTried(null);
    setBusy("Reading your rule");
    const next = setTimeout(() => setBusy(`Running it on ${fmt(meta.pools)} pools`), 2600);
    try {
      const r = await fetch("/api/landing/try", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text: said }) });
      const out = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof out.detail === "string" ? out.detail : "The rule could not be tested right now. Open the app to try it there.");
      setTried(out);
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      clearTimeout(next); setBusy(null);
    }
  };
  const shown = tried?.status === "rule" ? tried : null;

  useEffect(() => {
    let gone = false;
    // The scene's story starts one screen before "dead pools": whatever sits above it leaves the opening shot alone.
    const onScroll = () => {
      const p = Math.max(0, (scrollY - (dead.current?.offsetTop ?? innerHeight)) / innerHeight + 1);
      scene.current?.setScroll(p);
      setSurvive(stages(p).survive);
    };
    (async () => {
      try {
        if (!("gpu" in navigator)) throw new Error("no WebGPU");
        const heights = new Uint8Array(await (await fetch(binUrl)).arrayBuffer());
        const s = await startScene(canvas.current!, { ...meta, heights });
        if (gone) return s.dispose();
        scene.current = s;
        onScroll();
        setMode("gpu");
      } catch {
        if (!gone) setMode("plain");
      }
    })();
    const onMove = (e: PointerEvent) => scene.current?.setPointer((e.clientX / innerWidth - 0.5) * 2, (e.clientY / innerHeight - 0.5) * 2);
    addEventListener("scroll", onScroll, { passive: true });
    addEventListener("pointermove", onMove, { passive: true });
    return () => {
      gone = true;
      removeEventListener("scroll", onScroll);
      removeEventListener("pointermove", onMove);
      scene.current?.dispose();
      scene.current = null;
    };
  }, []);

  const open = async (first?: string) => {
    if (leaving) return;
    setLeaving(true);
    await (scene.current ? scene.current.dive() : new Promise((r) => setTimeout(r, 250)));
    onOpen(first);
  };
  const OpenApp = ({ big }: { big?: boolean }) => (
    <a href="/app" className={big ? "lp-cta big" : "lp-cta"} onClick={(e) => { e.preventDefault(); open(); }}>Open app <span aria-hidden="true">→</span></a>
  );
  const inTest = Math.round(meta.pools - meta.dead_pools * (1 - survive));

  return (
    <div className={`lp ${mode} ${leaving ? "leaving" : ""}`}>
      <canvas ref={canvas} className="lp-canvas" aria-hidden="true" />
      <div className="lp-plain" aria-hidden="true" />
      <header className="lp-top">
        <span className="lp-brand">FinDojo</span>
        <OpenApp />
      </header>

      <main>
        <section className="lp-screen lp-hero">
          <div className="lp-pitch">
            <p className="lp-kicker">Rule backtests for Solana DEX pools</p>
            <h1>Find out if your trading rule actually holds up.</h1>
            <form className="lp-try" onSubmit={(e: FormEvent) => { e.preventDefault(); test(text); }}>
              <label htmlFor="lp-rule">Your rule, in your own words</label>
              <textarea id="lp-rule" rows={3} maxLength={400} value={text} disabled={!!busy} spellCheck={false}
                placeholder="When to buy, when to sell"
                onFocus={() => { if (typing) { setTyping(false); setText(EXAMPLE.text); } }}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); test(text); } }} />
              <div className="lp-try-row">
                <p>or try{OTHERS.map(([label, rule]) => <button key={label} type="button" disabled={!!busy} onClick={() => test(rule)}>{label}</button>)}</p>
                <button className="lp-run" disabled={!!busy || typing || text.trim().length < 12}>Test it <span aria-hidden="true">↵</span></button>
              </div>
            </form>
            <div className="lp-said" aria-live="polite">
              {notice && <p className="red">{notice}</p>}
              {tried?.status === "manual" && <p className="red">{tried.reason}</p>}
              {tried?.status === "questions" && tried.questions.slice(0, 1).map((q) => (
                <p key={q.question}>{q.question}{q.options.map((o) => <button key={o} type="button" onClick={() => test(`${tried.text} ${o}.`)}>{o}</button>)}</p>))}
              {shown && <p><b>Read as</b> {shown.plain_text}{shown.assumptions > 0 && <> What you did not say was filled with {shown.assumptions} defaults; the app lists each one.</>}</p>}
              {!tried && !notice && <p>{fmt(meta.pools)} real pools, six months of hourly prices, the {meta.dead_pools} that died included. A verdict anyone can check on Solana.</p>}
            </div>
            <div className="lp-actions">
              {shown ? <a href="/app" className="lp-cta big" onClick={(e) => { e.preventDefault(); open(shown.text); }}>Freeze it and get the verdict <span aria-hidden="true">→</span></a> : <OpenApp big />}
              <a className="lp-ghost" href="#app">See how</a>
            </div>
          </div>
          <Result key={shown ? shown.text : typing ? "typing" : "example"} card={shown ? shown.card : EXAMPLE.card} tests={shown ? undefined : EXAMPLE.tests}
            busy={busy ?? (typing ? "Waiting for the rule" : null)} />
        </section>

        <section className="lp-screen lp-app" id="app">
          <div>
            <p className="lp-kicker">The app</p>
            <h2>From a sentence to a verdict you can check.</h2>
            <ol>
              <li><b>Say it.</b> Type or dictate the rule. Every detail you left out is listed as an assumption.</li>
              <li><b>Explore it.</b> Run it on the older 70% of the history as often as you want. Every run is counted.</li>
              <li><b>Freeze it.</b> Sign the rule on Solana, then the last 30% runs once and six tests give the verdict.</li>
            </ol>
            <OpenApp big />
          </div>
          <figure><img src={appShot} alt={`The report of the example rule in the app: the verdict, the six tests with their results and the equity curve.`} width={1135} height={900} loading="lazy" /></figure>
        </section>

        <section className="lp-screen" id="dead" ref={dead}>
          <p className="lp-kicker">Why trust the verdict · 01 · Dead pools stay in</p>
          <h2>A normal backtest only sees the survivors.</h2>
          <p>Leave out the {meta.dead_pools} pools that died and almost any rule looks smarter. FinDojo tests on the pools that existed at each moment, dead ones included, and reports the result both ways.</p>
          <p className="lp-count"><span>{inTest}</span> pools in the test</p>
          <p className="lp-legend">Each bar is one pool and two days of its real trading volume. <b className="red">Red</b> means the pool died.</p>
        </section>

        <section className="lp-screen">
          <p className="lp-kicker">Why trust the verdict · 02 · Freeze before the final test</p>
          <h2>Explore on 70%. Freeze. Then the last 30%, once.</h2>
          <p>Try as many versions as you like on the older history; every run is counted. Freezing writes the rule's fingerprint into a Solana memo you sign. Only then does the rule meet the data it never saw.</p>
          <a className="lp-memo" href={`https://explorer.solana.com/tx/${meta.signature}?cluster=devnet`} target="_blank" rel="noreferrer">
            <code>{meta.memo.slice(0, 34)}…</code><span>View on Solana Explorer (devnet) ↗</span>
          </a>
        </section>

        <section className="lp-screen lp-last">
          <p className="lp-kicker">Why trust the verdict · 03 · Six tests</p>
          <h2>The example rule against {meta.placebo_sharpes.length} placebos.</h2>
          <p>The rule above lost <b className="red">${lost}</b> of ${fmt(EXAMPLE.card.capital_usd)}. Fired at random times, {meta.placebo_sharpes.length} times, the same rule sets the bar a real edge has to clear.
            Sharpe <b className="red">{meta.sharpe.toFixed(1)}</b> against a bar of <b>{meta.placebo_threshold.toFixed(1)}</b>: {VERDICT[meta.verdict] ?? meta.verdict}.</p>
          <ul className="lp-tests">{TESTS.map(([id, name]) => <li key={id}><b>{id}</b>{name}</li>)}</ul>
          <OpenApp big />
        </section>
      </main>

      <footer className="lp-foot">
        <span>Data provided by CoinGecko</span><span>Commitments on Solana</span>
        <a href="https://github.com/francoperezio/veredicto" target="_blank" rel="noreferrer">GitHub</a>
      </footer>
    </div>
  );
}
