import { useEffect, useRef, useState } from "react";
import { Axes, BAD, COLORS, GOOD, B, H, L, R, T, W, dateOf, range, scale, tick } from "./Chart";

// The answer to a question: one chart that plays in a loop. It draws itself, then each caption takes its turn
// while the chart lights up what the caption points at. Every number on screen came from the server (engine/ask.py).
type Beat = { text: string; focus: string; tag: string };
export type Answer = { question: string; chart: any; headline: string; beats: Beat[]; source: "model" | "template" };
type Stage = { s: any; t: number; focus: string; hl: number; tag: string };

const INTRO = 1.9, BEAT = 3.6, OUTRO = 0.7;
const clamp = (x: number) => Math.max(0, Math.min(1, x));
const ease = (x: number) => 1 - (1 - clamp(x)) ** 3;
const back = (x: number) => { const c = clamp(x) - 1; return 1 + 2.4 * c ** 3 + 1.4 * c ** 2; };   // overshoots, then settles
const still = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Seconds into the loop. Stops while paused or off screen, so a long thread of charts costs nothing. */
function useLoop(total: number, playing: boolean, el: React.RefObject<Element | null>) {
  const [t, setT] = useState(0);
  const at = useRef(0);
  useEffect(() => {
    if (!playing) return;
    let raf = 0, last = performance.now(), seen = true;
    const io = new IntersectionObserver(([e]) => { seen = e.isIntersecting; last = performance.now(); });
    if (el.current) io.observe(el.current);
    const step = (now: number) => {
      if (seen) { at.current = (at.current + Math.min(now - last, 100) / 1000) % total; setT(at.current); }
      last = now; raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(raf); io.disconnect(); };
  }, [playing, total]);
  return t;
}

function Tag({ x, y, text, hl }: { x: number; y: number; text: string; hl: number }) {
  if (!text || hl <= 0) return null;
  const w = text.length * 6.6 + 18, cx = Math.max(L + w / 2, Math.min(W - R - w / 2, x)), cy = Math.max(T + 12, y);
  return (
    <g className="tag" transform={`translate(${cx} ${cy}) scale(${back(hl)})`} opacity={clamp(hl * 1.5)}>
      <rect x={-w / 2} y={-11} width={w} height={22} rx={11} />
      <text textAnchor="middle" y={4}>{text}</text>
    </g>
  );
}

const Ring = ({ x, y, t, hl, color }: { x: number; y: number; t: number; hl: number; color: string }) => (
  <g opacity={hl}>
    <circle cx={x} cy={y} r={7 + 9 * ((t * 0.9) % 1)} fill="none" stroke={color} strokeWidth={1.5} opacity={1 - ((t * 0.9) % 1)} />
    <circle cx={x} cy={y} r={4.5} fill={color} stroke="#0e0e10" strokeWidth={1.5} />
  </g>
);

function Bars({ s, t, focus, hl, tag }: Stage) {
  const vals: number[] = s.series[0].values, [lo, hi] = range(vals), y = scale(lo, hi, H - B, T + 26);
  const step = (W - L - R) / vals.length, bw = Math.min(90, step * 0.62);
  let pin: [number, number] | null = null;
  return (
    <>
      <Axes s={s} lo={lo} hi={hi} y={y} />
      {vals.map((v, i) => {
        const on = focus === `bar:${i}`, grown = back((t - 0.2 - i * Math.min(0.07, 0.9 / vals.length)) / 0.65);
        const live = v * grown * (1 + 0.02 * Math.sin(t * 2.4 + i * 1.3)), cx = L + step * (i + 0.5), top = Math.min(y(live), y(0));
        if (on) pin = [cx, top - 16];
        return (
          <g key={i} opacity={focus === "all" || on ? 1 : 1 - 0.8 * hl}>
            <rect x={cx - bw / 2} width={bw} y={top} height={Math.abs(y(live) - y(0))} rx={2} fill={v >= 0 ? GOOD : BAD} stroke={on ? COLORS[0] : "none"} strokeWidth={2 * hl} />
            {vals.length <= 24 && <text x={cx} y={H - 8} textAnchor="middle" opacity={clamp((t - 0.3 - i * 0.05) / 0.4)}>{String(s.categories[i]).slice(0, Math.max(3, Math.floor(step / 6.5)))}</text>}
          </g>);
      })}
      {pin && <Tag x={pin[0]} y={pin[1]} text={tag} hl={hl} />}
    </>
  );
}

function Lines({ s, t, focus, hl, tag }: Stage) {
  const all = [...s.series.flatMap((x: any) => x.values), ...(s.band ? [...s.band.low, ...s.band.high] : [])], [lo, hi] = range(all);
  if (!s.x.length) return <text x={W / 2} y={H / 2} textAnchor="middle">no trades</text>;
  const x = scale(s.x[0], s.x[s.x.length - 1], L, W - R), y = scale(lo, hi, H - B, T + 22);
  const path = (v: number[]) => v.map((p, i) => `${x(s.x[i])},${y(p)}`).join(" ");
  const xl = s.x_kind === "offset" ? String : dateOf, drawn = ease(t / 1.6);
  const [what, j] = focus.split(":"), fj = Number(j), fv: number[] | undefined = s.series[fj]?.values;
  const fi = !fv ? -1 : what === "end" ? fv.length - 1 : what === "min" ? fv.indexOf(Math.min(...fv)) : what === "max" ? fv.indexOf(Math.max(...fv)) : -1;
  const v0: number[] = s.series[0].values, at = ((t * 0.11) % 1) * (v0.length - 1), a = Math.floor(at), f = at - a;   // a spark that keeps running along the first line
  const mid = s.x[Math.floor(s.x.length / 2)];
  return (
    <>
      <Axes s={s} lo={lo} hi={hi} y={y} xLabels={[[L + 16, xl(s.x[0])], [x(mid), xl(mid)], [W - R - 16, xl(s.x[s.x.length - 1])]]} />
      {s.band && <polygon className="band" opacity={drawn} points={`${path(s.band.high)} ${s.band.low.map((p: number, i: number) => `${x(s.x[i])},${y(p)}`).reverse().join(" ")}`} />}
      <polygon points={`${x(s.x[0])},${y(0)} ${path(v0)} ${x(s.x[s.x.length - 1])},${y(0)}`} fill={COLORS[1]} opacity={0.1 * drawn * (focus === "all" || fj === 0 ? 1 : 1 - hl)} />
      {s.series.map((ser: any, i: number) => (
        <polyline key={ser.name} points={path(ser.values)} fill="none" stroke={COLORS[i % 6]} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - ease((t - i * 0.18) / 1.5)}
          strokeWidth={(i ? 1.5 : 2.4) + (fi >= 0 && fj === i ? 1.2 * hl : 0)} strokeLinejoin="round" opacity={fi < 0 || fj === i ? 1 : 1 - 0.75 * hl} />))}
      {drawn >= 1 && v0.length > 1 && <circle cx={x(s.x[a] + (s.x[Math.min(a + 1, v0.length - 1)] - s.x[a]) * f)} cy={y(v0[a] + (v0[Math.min(a + 1, v0.length - 1)] - v0[a]) * f)} r={3.2} fill={COLORS[0]} className="spark" />}
      {fi >= 0 && fv && <><Ring x={x(s.x[fi])} y={y(fv[fi])} t={t} hl={hl} color={COLORS[fj % 6]} /><Tag x={x(s.x[fi])} y={y(fv[fi]) - 22} text={tag} hl={hl} /></>}
    </>
  );
}

function Hist({ s, t, focus, hl, tag }: Stage) {
  const e: number[] = s.edges, c: number[] = s.counts, top = Math.max(...c, 1);
  const x = scale(e[0], e[e.length - 1], L, W - R), y = scale(0, top, H - B, T + 30);
  const side = focus === "left" || focus === "right", li = focus.startsWith("line:") ? Number(focus.slice(5)) : -1;
  return (
    <>
      <Axes s={{ format: "num" }} lo={0} hi={top} y={y} xLabels={[[L + 16, tick(s, e[0])], [W - R - 16, tick(s, e[e.length - 1])]]} />
      {c.map((n, i) => {
        const centre = (e[i] + e[i + 1]) / 2, on = side && (focus === "left" ? centre < 0 : centre >= 0), live = n * ease((t - 0.15 - i * 0.03) / 0.5) * (1 + 0.025 * Math.sin(t * 2 + i * 0.7));
        return <rect key={i} x={x(e[i]) + 0.5} width={Math.max(x(e[i + 1]) - x(e[i]) - 1, 1)} y={y(live)} height={y(0) - y(live)} rx={1}
          fill={on ? (focus === "left" ? BAD : GOOD) : "#5a5a62"} fillOpacity={on ? 0.35 + 0.65 * hl : side ? 1 - 0.6 * hl : 1} />;
      })}
      {e[0] < 0 && e[e.length - 1] > 0 && <line x1={x(0)} x2={x(0)} y1={T + 24} y2={H - B} stroke="#77777f" strokeDasharray="3 4" strokeDashoffset={-t * 10} />}
      {s.lines.map((ln: any, i: number) => {
        const drop = ease((t - 1 - i * 0.2) / 0.5), on = li === i;
        return <line key={ln.name} x1={x(ln.value)} x2={x(ln.value)} y1={H - B - (H - B - T - 24) * drop} y2={H - B} stroke={i ? BAD : COLORS[0]} strokeWidth={2 + (on ? 2 * hl : 0)} strokeDasharray={i ? "5 3" : ""} opacity={li < 0 || on ? 1 : 1 - 0.7 * hl} />;
      })}
      {li >= 0 && s.lines[li] && <Tag x={x(s.lines[li].value)} y={T + 12} text={tag} hl={hl} />}
      {side && <Tag x={focus === "left" ? (L + x(0)) / 2 : (x(0) + W - R) / 2} y={T + 12} text={tag} hl={hl} />}
    </>
  );
}

function Scatter({ s, t, focus, hl, tag }: Stage) {
  const pts: { x: number; y: number }[] = s.points, xs = pts.map((p) => p.x), ys = pts.map((p) => p.y), [lo, hi] = range(ys);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), x = scale(x0, x1, L + 6, W - R - 6), y = scale(lo, hi, H - B, T + 26);
  const sorted = [...xs].sort((a, b) => a - b), mid = sorted[Math.floor((sorted.length - 1) / 2)], half = focus === "low" || focus === "high";
  const mine = pts.filter((p) => (focus === "low" ? p.x <= mid : p.x > mid)).map((p) => p.y).sort((a, b) => a - b), med = mine.length ? (mine[Math.floor((mine.length - 1) / 2)] + mine[Math.ceil((mine.length - 1) / 2)]) / 2 : 0;
  const from = focus === "low" ? L : x(mid), to = focus === "low" ? x(mid) : W - R;
  return (
    <>
      <Axes s={s} lo={lo} hi={hi} y={y} xLabels={[[L + 24, String(Number(x0.toPrecision(3)))], [(W + L) / 2, s.x_label], [W - R - 24, String(Number(x1.toPrecision(3)))]]} />
      {pts.map((p, i) => {
        const on = half && (focus === "low" ? p.x <= mid : p.x > mid), pop = back((t - 0.1 - ((p.x - x0) / (x1 - x0 || 1)) * 1.1) / 0.4);
        return <circle key={i} cx={x(p.x) + Math.sin(t * 1.3 + i) * 1.4} cy={y(p.y) + Math.cos(t * 1.1 + i * 1.7) * 1.4} r={3 * pop + (on ? hl : 0)} fill={p.y >= 0 ? GOOD : BAD} fillOpacity={half && !on ? 0.6 - 0.48 * hl : 0.65} />;
      })}
      {half && <><line x1={from} x2={from + (to - from) * ease(hl * 1.4)} y1={y(med)} y2={y(med)} stroke={COLORS[0]} strokeWidth={2} strokeDasharray="6 4" strokeDashoffset={-t * 14} opacity={hl} />
        <Tag x={(from + to) / 2} y={y(med) - 18} text={tag} hl={hl} /></>}
    </>
  );
}

function Treemap({ s, t, focus, hl, tag }: Stage) {
  const top = Math.max(...s.items.map((i: any) => Math.abs(i.value)), 1);
  let pin: [number, number] | null = null;
  return (
    <>
      {s.items.map((i: any, k: number) => {
        const [x, y, w, h] = i.rect, traded = i.trades > 0, on = focus === `tile:${i.address}`, g = ease((t - Math.min(k * 0.006, 1)) / 0.55);
        const cx = (x + w / 2) * W, cy = (y + h / 2) * H, live = g * (1 + (traded ? 0.012 * Math.sin(t * 2 + k) : 0));
        if (on) pin = [cx, cy];
        return (
          <g key={i.address} opacity={focus.startsWith("tile:") && !on ? 1 - 0.7 * hl : 1}>
            <rect x={cx - (w * W * live) / 2} y={cy - (h * H * live) / 2} width={w * W * live} height={h * H * live} fill={!traded ? "#2a2a2e" : i.value >= 0 ? GOOD : BAD}
              fillOpacity={traded ? 0.25 + 0.75 * Math.min(Math.abs(i.value) / top, 1) : 1} stroke={on ? COLORS[0] : "#0e0e10"} strokeWidth={on ? 1 + 2 * hl : 1} strokeDasharray={i.dashed && !on ? "4 3" : ""} />
            {w * h > 0.012 && <text x={cx} y={cy + 4} textAnchor="middle" opacity={g}>{i.label.slice(0, Math.max(4, Math.floor(w * 90)))}</text>}
          </g>);
      })}
      {pin && <Tag x={pin[0]} y={pin[1] - 20} text={tag} hl={hl} />}
    </>
  );
}

const KINDS: Record<string, (p: Stage) => React.ReactNode> = { bars: Bars, hist: Hist, scatter: Scatter, treemap: Treemap, lines: Lines };
const Words = ({ text }: { text: string }) => <>{text.split(" ").map((w, i) => <span key={i} className="word" style={{ animationDelay: `${i * 45}ms` }}>{w} </span>)}</>;

export function MotionChart({ a }: { a: Answer }) {
  const s = a.chart, n = a.beats.length, total = INTRO + n * BEAT + OUTRO, calm = still();
  const [playing, setPlaying] = useState(!calm);
  const box = useRef<HTMLElement>(null);
  const clock = useLoop(total, playing, box), t = calm ? INTRO : clock;       // reduced motion: the finished chart, every caption listed
  const bi = t < INTRO ? -1 : Math.min(n - 1, Math.floor((t - INTRO) / BEAT)), u = bi < 0 ? 0 : (t - INTRO - bi * BEAT) / BEAT;
  const beat = !calm && bi >= 0 ? a.beats[bi] : null, hl = beat ? Math.min(clamp(u / 0.1), clamp((1 - u) / 0.1)) : 0;
  const Body = KINDS[s.kind] ?? Lines;
  return (
    <figure className="chart motion" ref={box}>
      <figcaption>
        <h3><Words text={a.headline} /></h3>
        <span className="unit">{s.title} · {s.kind === "hist" ? `${s.y_label} by ${s.unit}` : s.unit} · {s.basis}</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${a.headline}. ${a.beats.map((b) => `${b.text} ${b.tag}`).join(" ")}`}
        style={{ opacity: calm ? 1 : Math.min(clamp(t / 0.3), clamp((total - t) / OUTRO)) }}>
        {Body({ s, t, focus: beat?.focus ?? "all", hl, tag: beat?.tag ?? "" })}
      </svg>
      {calm
        ? <ol className="beats">{a.beats.map((b, i) => <li key={i}>{b.text}{b.tag && <strong> {b.tag}</strong>}</li>)}</ol>
        : <>
            <p className="beat" aria-hidden="true">{beat ? <span key={bi}><Words text={beat.text} /></span> : <span className="muted">{s.look_for}</span>}</p>
            <div className="steps">
              {a.beats.map((_, i) => <i key={i}><b style={{ width: `${(i < bi ? 1 : i === bi ? u : 0) * 100}%` }} /></i>)}
              <button type="button" className="link" aria-pressed={!playing} onClick={() => setPlaying((p) => !p)}>{playing ? "Pause" : "Play"}</button>
            </div>
          </>}
      {s.note && <p className="plain">{s.note}</p>}
      <p className="hint">{a.source === "model" ? "A language model chose this chart and wrote the captions. Every number is the engine's." : "Chart and captions built from the engine's numbers."}
        {s.basis !== "final period" && " Exploratory: development period, not a verdict."}</p>
    </figure>
  );
}
