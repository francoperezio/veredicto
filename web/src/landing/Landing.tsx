// The landing page, in the app's own look. Three screens: the pitch over the recording of the app (cut into its
// four steps, dimmed, as a backdrop), how it works in six cards over drifting candles in grey, and the call to open
// it over the same candles in colour. Both of those backdrops are WebGPU.
import { useEffect, useRef, useState } from "react";
import { Bento } from "./Bento";
import { Logo } from "./Logo";
import type { Scene } from "./backdrop";
import meta from "./landing.json";
import "./landing.css";

const fmt = (n: number) => n.toLocaleString("en-US");
const STATS = [
  [fmt(meta.pools), "Solana pools tested"],
  [fmt(meta.dead_pools), "pools that died, still counted"],
  [fmt(meta.candles), "hourly price candles"],
  [String(meta.example.tests.length), "checks before a verdict"],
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
  // take the loader of index.html away: it stays for at least 1.1 s since the page opened, so it never just flickers
  useEffect(() => {
    const t = setTimeout(() => {
      document.documentElement.classList.add("ready");
      setTimeout(() => document.getElementById("boot")?.remove(), 700);
    }, Math.max(0, 1100 - performance.now()));
    return () => clearTimeout(t);
  }, []);
  const OpenApp = ({ big }: { big?: boolean }) => (
    <a href="/app" className={big ? "lp-cta big" : "lp-cta"} onClick={(e) => { e.preventDefault(); onOpen(); }}>Test my rule <span aria-hidden="true">→</span></a>
  );
  return (
    <div className="lp">
      <header className="lp-top">
        <Logo />
        <nav><a href="#how">How it works</a><a href="https://github.com/francoperezio/veredicto" target="_blank" rel="noreferrer">GitHub</a><OpenApp /></nav>
      </header>

      <main>
        <section className="lp-hero">
          {/* the recording, cut into its four steps, behind the pitch: decoration, hidden from readers */}
          <div className="lp-tiles" aria-hidden="true">
            {[1, 2, 3, 4].map((i) => <video key={i} src={`/hero-${i}.mp4`} poster={`/hero-${i}.jpg`} autoPlay={!calm} muted loop playsInline preload="metadata" tabIndex={-1} />)}
          </div>
          <h1>Your backtest made money. <br />Your wallet didn’t.</h1>
          <p className="lp-sub">Describe your trading rule in plain words, no code. FinDojo tests it on real Solana history, with the pools that died and every fee included, and tells you if it holds before you risk real money.</p>
          <div className="lp-actions"><OpenApp big /><a className="lp-ghost" href="#how">See how it works</a></div>
          <dl className="lp-stats">
            {STATS.map(([n, label]) => <div key={label}><dt>{n}</dt><dd>{label}</dd></div>)}
          </dl>
        </section>

        <section className="lp-how" id="how">
          <Backdrop scene="greyCandles" />
          <p className="lp-eyebrow">How it works</p>
          <h2>How FinDojo tests your rule</h2>
          <Bento />
        </section>

        <section className="lp-last">
          <Backdrop scene="candles" />
          <h2>Find out before your money does.</h2>
          <p>One sentence in, no code. In minutes you get a verdict: holds, does not hold, or not enough data.</p>
          <OpenApp big />
        </section>
      </main>

      <footer className="lp-foot">
        <span>Data provided by CoinGecko</span><span>Rules locked on Solana, anyone can verify</span>
        <a href="https://github.com/francoperezio/veredicto" target="_blank" rel="noreferrer">GitHub</a>
      </footer>
    </div>
  );
}
