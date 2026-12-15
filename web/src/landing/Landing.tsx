// The landing page, in the app's own look: a hero over a dimmed, sped-up recording of the app
// (one rule from sentence to verdict), then how it works, then the call to open it.
import { Avatar } from "../Avatar";
import { Flow } from "./Flow";
import meta from "./landing.json";
import "./landing.css";

const fmt = (n: number) => n.toLocaleString("en-US");
export default function Landing({ onOpen }: { onOpen: () => void }) {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;   // no autoplay for people who asked for less motion
  const OpenApp = ({ big }: { big?: boolean }) => (
    <a href="/app" className={big ? "lp-cta big" : "lp-cta"} onClick={(e) => { e.preventDefault(); onOpen(); }}>Open app <span aria-hidden="true">→</span></a>
  );
  return (
    <div className="lp">
      <header className="lp-top">
        <span className="brand"><Avatar id="strategies1" size={26} />FinDojo</span>
        <OpenApp />
      </header>

      <main>
        <section className="lp-hero">
          {/* the recording plays behind the pitch, dimmed and slightly blurred: decoration, so it is hidden from readers */}
          <video className="lp-bg" src="/hero.mp4" poster="/hero.jpg" autoPlay={!calm} muted loop playsInline preload="metadata" aria-hidden="true" tabIndex={-1} />
          <h1>Know if your trading rule works before you put money on it.</h1>
          <p>Say it in a sentence. FinDojo tests it on {fmt(meta.pools)} real Solana pools, the {meta.dead_pools} that died included, and gives a verdict anyone can check on chain.</p>
          <OpenApp big />
        </section>

        <section className="lp-how">
          <h2>Say it. Explore it. Freeze it.</h2>
          <Flow />
        </section>

        <section className="lp-last">
          <h2>Test your rule before the market does.</h2>
          <p>Say it in a sentence. Get the verdict in minutes.</p>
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
