// The landing page: four short screens over one WebGPU scene drawn from the real snapshot.
// "Open app" flies the camera into the landscape, then hands over to the app at /app.
import { useEffect, useRef, useState } from "react";
import binUrl from "./landing.bin?url";
import meta from "./landing.json";
import { startScene, type SceneHandle } from "./scene";
import { stages } from "./stages";
import "./landing.css";

const fmt = (n: number) => n.toLocaleString("en-US");
const TESTS = [["T1", "Uncertainty"], ["T2", "Costs doubled"], ["T3", "One bar late"], ["T4", "500 placebos"], ["T5", "Dead pools"], ["T6", "Benchmarks"]];
const VERDICT: Record<string, string> = { holds: "it holds", does_not_hold: "it does not hold", insufficient_data: "not enough data" };

export default function Landing({ onOpen }: { onOpen: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const scene = useRef<SceneHandle | null>(null);
  const [mode, setMode] = useState<"loading" | "gpu" | "plain">("loading");
  const [leaving, setLeaving] = useState(false);
  const [survive, setSurvive] = useState(1);

  useEffect(() => {
    let gone = false;
    (async () => {
      try {
        if (!("gpu" in navigator)) throw new Error("no WebGPU");
        const heights = new Uint8Array(await (await fetch(binUrl)).arrayBuffer());
        const s = await startScene(canvas.current!, { ...meta, heights });
        if (gone) return s.dispose();
        scene.current = s;
        s.setScroll(scrollY / innerHeight);
        setMode("gpu");
      } catch {
        if (!gone) setMode("plain");
      }
    })();
    const onScroll = () => {
      const p = scrollY / innerHeight;
      scene.current?.setScroll(p);
      setSurvive(stages(p).survive);
    };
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

  const open = async () => {
    if (leaving) return;
    setLeaving(true);
    await (scene.current ? scene.current.dive() : new Promise((r) => setTimeout(r, 250)));
    onOpen();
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
        <span className="lp-brand">Veredicto</span>
        <OpenApp />
      </header>

      <main>
        <section className="lp-screen lp-hero">
          <p className="lp-kicker">Rule backtests for Solana DEX pools</p>
          <h1>Find out if your trading rule actually holds up.</h1>
          <p className="lp-lead">Say a rule in your own words. Veredicto tests it on six months of real Solana pool history,
            the pools that died included, and gives you a verdict anyone can check on chain.</p>
          <div className="lp-actions">
            <OpenApp big />
            <a className="lp-ghost" href="#dead">See how</a>
          </div>
          <p className="lp-legend">Each bar is one pool and two days of its real trading volume · {fmt(meta.pools)} pools · {fmt(meta.candles)} hourly candles · <b className="red">red</b> = the pool died</p>
        </section>

        <section className="lp-screen" id="dead">
          <p className="lp-kicker">01 · Dead pools stay in</p>
          <h2>A normal backtest only sees the survivors.</h2>
          <p>Leave out the {meta.dead_pools} pools that died and almost any rule looks smarter. Veredicto tests on the pools that existed at each moment, dead ones included, and reports the result both ways.</p>
          <p className="lp-count"><span>{inTest}</span> pools in the test</p>
        </section>

        <section className="lp-screen">
          <p className="lp-kicker">02 · Freeze before the final test</p>
          <h2>Explore on 70%. Freeze. Then the last 30%, once.</h2>
          <p>Try as many versions as you like on the older history; every run is counted. Freezing writes the rule's fingerprint into a Solana memo you sign. Only then does the rule meet the data it never saw.</p>
          <a className="lp-memo" href={`https://explorer.solana.com/tx/${meta.signature}?cluster=devnet`} target="_blank" rel="noreferrer">
            <code>{meta.memo.slice(0, 34)}…</code><span>View on Solana Explorer (devnet) ↗</span>
          </a>
        </section>

        <section className="lp-screen lp-last">
          <p className="lp-kicker">03 · A verdict from six tests</p>
          <h2>The example rule against {meta.placebo_sharpes.length} placebos.</h2>
          <p>The same rule, fired at random times, {meta.placebo_sharpes.length} times. To hold up, it has to clear the bar the placebos set.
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
