// The landing page, in the app's own look: a hero that is mostly a sped-up recording of the app
// (one rule from sentence to verdict), then how it works, then the call to open it.
import { Avatar } from "../Avatar";
import meta from "./landing.json";
import "./landing.css";

const fmt = (n: number) => n.toLocaleString("en-US");
const STEPS = [
  ["Say it", "Type or dictate the rule in your own words. Every value the tool filled in is listed for you to confirm."],
  ["Explore it", "Run it on the older 70% of the history as many times as you want. Every try is counted."],
  ["Freeze it", "The rule's fingerprint is signed on Solana. Then the last 30% runs, once."],
];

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
          <h1>Know if your trading rule works before you put money on it.</h1>
          <p>Say it in a sentence. FinDojo tests it on {fmt(meta.pools)} real Solana pools, the {meta.dead_pools} that died included, and gives a verdict anyone can check on chain.</p>
          <OpenApp big />
          <figure className="lp-video">
            <video src="/hero.mp4" poster="/hero.jpg" width={1152} height={720} autoPlay={!calm} controls={calm} muted loop playsInline preload="metadata"
              aria-label="Recording of the app: a rule typed in plain words becomes fields, is tested on the development period, is frozen on Solana, and gets the verdict Does not hold with its six tests." />
            <figcaption>A real session, sped up: one rule from sentence to verdict.</figcaption>
          </figure>
        </section>

        <section className="lp-how">
          <h2>Say it. Explore it. Freeze it.</h2>
          <ol>
            {STEPS.map(([title, text], i) => <li key={title} className="card"><span className="num" aria-hidden="true">{i + 1}</span><h3>{title}</h3><p>{text}</p></li>)}
          </ol>
          <p className="muted">Six tests decide: uncertainty, doubled costs, one bar late, {meta.placebo_sharpes.length} placebos, dead pools, benchmarks.</p>
          <a className="lp-memo" href={`https://explorer.solana.com/tx/${meta.signature}?cluster=devnet`} target="_blank" rel="noreferrer">
            <code>{meta.memo.slice(0, 34)}…</code><span>A frozen rule on Solana Explorer (devnet) ↗</span>
          </a>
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
