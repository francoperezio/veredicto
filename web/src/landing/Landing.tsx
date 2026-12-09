// The landing page: a hero with the baked example rule and its result,
// then four short screens (what you get, what we solve, what we do, what we want to be), all over one WebGPU scene drawn from the real snapshot.
// "Open app" flies the camera into the landscape, then hands over to the app at /app.
import { useEffect, useRef, useState } from "react";
import appShot from "./app-holds.jpg";
import binUrl from "./landing.bin?url";
import meta from "./landing.json";
import { Card, Result, Test } from "./Result";
import { startScene, type SceneHandle } from "./scene";
import { stages } from "./stages";
import "./landing.css";

const fmt = (n: number) => n.toLocaleString("en-US");
const EXAMPLE = meta.example as unknown as { text: string; name: string; tests: Test[]; card: Card };
const lost = fmt(Math.abs(Math.round(EXAMPLE.card.net_pnl_usd)));
const deadShare = Math.round(EXAMPLE.card.share_of_losses_from_dead_pools * 100);

export default function Landing({ onOpen }: { onOpen: (first?: string) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const scene = useRef<SceneHandle | null>(null);
  const [mode, setMode] = useState<"loading" | "gpu" | "plain">("loading");
  const [leaving, setLeaving] = useState(false);
  const [survive, setSurvive] = useState(1);
  const dead = useRef<HTMLElement>(null);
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
            <h1>Know if your trading rule works before you put money on it.</h1>
            <p className="lp-rule">“{EXAMPLE.text}”</p>
            <p className="lp-facts">{fmt(meta.pools)} real pools, six months of hourly prices, the {meta.dead_pools} that died included. A verdict anyone can check on Solana.</p>
            <div className="lp-actions">
              <OpenApp big />
              <a className="lp-ghost" href="#gain">See how</a>
            </div>
          </div>
          <Result card={EXAMPLE.card} tests={EXAMPLE.tests} busy={null} />
        </section>

        <section className="lp-screen" id="gain">
          <h2>A clear answer, with the proof attached.</h2>
          <ul className="lp-gains">
            <li><span>{EXAMPLE.tests.length} tests</span><b>A verdict in minutes.</b>It holds, it does not hold, or there is not enough data.</li>
            <li><span className="red">−${lost}</span><b>The reasons.</b>What the example rule lost of ${fmt(EXAMPLE.card.capital_usd)}, {deadShare}% of it in pools that died.</li>
            <li><span>70 / 30</span><b>Proof you did not peek.</b>Explore on 70% of the history. The rule is signed on Solana before the last 30% runs, once.</li>
          </ul>
        </section>

        <section className="lp-screen" id="dead" ref={dead}>
          <h2>Most backtests tell you what you want to hear.</h2>
          <p>They leave out the {meta.dead_pools} pools that died, ignore real costs and let you retry until something looks good. In the example rule, {deadShare}% of the losses came from those pools.</p>
          <p className="lp-count"><span>{inTest}</span> pools in the test</p>
          <p className="lp-legend">Each row is one pool; each candle, two days of its real trading volume: <b className="green">green</b> when it rose, <b className="red">red</b> when it fell. Faded rows are pools that died.</p>
        </section>

        <section className="lp-screen lp-app">
          <div>
            <h2>Say it. Explore it. Freeze it.</h2>
            <ol>
              <li><b>Say it.</b> Type or dictate the rule in your own words.</li>
              <li><b>Explore it.</b> Run it on the older 70% of the history. Every run is counted.</li>
              <li><b>Freeze it.</b> Sign it on Solana. The last 30% runs once.</li>
            </ol>
            <p>Six tests decide: uncertainty, doubled costs, one bar late, {meta.placebo_sharpes.length} placebos, dead pools, benchmarks.</p>
            <a className="lp-memo" href={`https://explorer.solana.com/tx/${meta.signature}?cluster=devnet`} target="_blank" rel="noreferrer">
              <code>{meta.memo.slice(0, 34)}…</code><span>A frozen rule on Solana Explorer (devnet) ↗</span>
            </a>
          </div>
          <figure>
            <img src={appShot} alt="A report in the app with the verdict Holds: the six tests passed and the equity curve above both benchmarks. Illustrative numbers." width={761} height={856} loading="lazy" />
            <figcaption>Illustrative example. The numbers are made up to show what a rule that holds looks like.</figcaption>
          </figure>
        </section>

        <section className="lp-screen lp-last">
          <h2>The check every trading idea passes before it gets capital.</h2>
          <p>Today: {fmt(meta.pools)} Solana pools, {fmt(meta.candles)} hourly candles, {meta.placebo_sharpes.length} placebos per rule. Next: any DEX pool, any strategy, for people and for agents.</p>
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
