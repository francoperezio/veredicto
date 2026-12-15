// The landing page, in the app's own look. Three screens: the pitch over the recording of the app (cut into its
// four steps, dimmed, as a backdrop), how it works in six cards over a fan of price paths, and the call to open it over a
// field of candles. Both of those backdrops are WebGPU.
import { useEffect, useRef, useState } from "react";
import { Avatar } from "../Avatar";
import { Bento } from "./Bento";
import type { Scene } from "./backdrop";
import meta from "./landing.json";
import "./landing.css";

const fmt = (n: number) => n.toLocaleString("en-US");
const STATS = [
  [fmt(meta.pools), "Solana pools"],
  [fmt(meta.dead_pools), "dead pools, kept in"],
  [fmt(meta.candles), "hourly candles"],
  [String(meta.example.tests.length), "tests per verdict"],
];

// A shader behind a section. vgpu loads on its own, after the page: without WebGPU the section keeps its plain gradient.
function Backdrop({ scene }: { scene: Scene }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [on, setOn] = useState(false);
  useEffect(() => {
    let stop: (() => void) | undefined, gone = false;
    if ("gpu" in navigator) import("./backdrop").then((m) => m.startBackdrop(canvas.current!, scene)).then((s) => { if (gone) s(); else { stop = s; setOn(true); } }).catch(() => {});
    return () => { gone = true; stop?.(); };
  }, [scene]);
  return <canvas ref={canvas} className={on ? "on" : undefined} aria-hidden="true" />;
}

export default function Landing({ onOpen }: { onOpen: () => void }) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;   // no autoplay for people who asked for less motion
  const OpenApp = ({ big }: { big?: boolean }) => (
    <a href="/app" className={big ? "lp-cta big" : "lp-cta"} onClick={(e) => { e.preventDefault(); onOpen(); }}>Open app <span aria-hidden="true">→</span></a>
  );
  return (
    <div className="lp">
      <header className="lp-top">
        <span className="brand"><Avatar id="strategies1" size={26} />FinDojo</span>
        <nav><a href="#how">How it works</a><a href="https://github.com/francoperezio/veredicto" target="_blank" rel="noreferrer">GitHub</a><OpenApp /></nav>
      </header>

      <main>
        <section className="lp-hero">
          {/* the recording, cut into its four steps, behind the pitch: decoration, hidden from readers */}
          <div className="lp-tiles" aria-hidden="true">
            {[1, 2, 3, 4].map((i) => <video key={i} src={`/hero-${i}.mp4`} poster={`/hero-${i}.jpg`} autoPlay={!calm} muted loop playsInline preload="metadata" tabIndex={-1} />)}
          </div>
          <h1>Your backtest made money. <br />Your wallet didn’t.</h1>
          <p className="lp-sub">Dead pools left out, endless retries, fees ignored: that is how a losing rule looks like a winner. FinDojo puts all three back and gives you a verdict before you put money in.</p>
          <div className="lp-actions"><OpenApp big /><a className="lp-ghost" href="#how">See how it works</a></div>
          <dl className="lp-stats">
            {STATS.map(([n, label]) => <div key={label}><dt>{n}</dt><dd>{label}</dd></div>)}
          </dl>
        </section>

        <section className="lp-how" id="how">
          <Backdrop scene="paths" />
          <p className="lp-eyebrow">How it works</p>
          <h2>See what your backtest left out.</h2>
          <Bento />
        </section>

        <section className="lp-last">
          <Backdrop scene="candles" />
          <h2>Find out here. It’s cheaper.</h2>
          <p>One sentence in. A verdict in minutes, before your money is in.</p>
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
