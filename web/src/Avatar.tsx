import { useId, type CSSProperties } from "react";

// One colour per study, picked from its id, so the same study looks the same everywhere. The landing's four tones.
const PALETTE = ["#4d8dff", "#3fb37f", "#ef5b5b", "#e5a83b"];
const DARK = "#0e0e10", HORN = "#ececf0";

function hash(id: string): number {
  let h = 2166136261;   // FNV-1a: spreads short ids across the palette better than a plain sum
  for (const ch of id) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return h;
}

export function colorOf(id: string): string {
  return PALETTE[hash(id) % PALETTE.length];
}

// The left horn of each kind of bull; the right one is its mirror.
const HORNS = [
  "M14.2 15.6C8.6 16 4.6 12 5.6 5.4c1.6 3.7 4.6 5.6 9.6 5.6z",          // classic: out and up
  "M14 15.8C8.5 17.4 3.6 15.6 1.6 9.8c2.9 2.2 6.6 2.7 12.6 1.4z",        // longhorn: wide and almost level
  "M14.6 14.2c-3-.4-5-2.7-5.1-6.4 1.9 1.9 3.9 2.6 6.5 2.7z",       // yearling: two short stubs
  "M15.2 14.6C9.4 13.4 6.6 8 9.6 2.2c.5 4.3 2.7 6.9 7 8.2z",         // lyre: tall and close
];

// The mascot you talk to: a bull per study, in the study's colour on a dark tile. Its kind comes from the id: four sets
// of horns, a blaze, an eye patch or spots, a forelock, drooping ears, a frown and a nose ring, mixed freely.
// Flat, and alive: it sways, blinks, looks around and flicks an ear, each on its own beat (see `.avatar` in style.css).
export function Avatar({ id, size = 36, color }: { id: string; size?: number; color?: string }) {
  const c = color ?? colorOf(id), h = hash(id), glow = useId();
  const k = Math.imul(h ^ (h >>> 15), 2246822519) >>> 0;   // a second stir, so the kind does not follow the colour
  const horns = k & 3, mark = (k >>> 2) & 3, tuft = (k >>> 4) & 1, droop = ((k >>> 5) & 3) === 0, frown = ((k >>> 7) & 3) === 0, ring = ((k >>> 9) & 3) === 0;
  const light = `color-mix(in srgb, ${c} 58%, #fff)`, deep = `color-mix(in srgb, ${c} 62%, #000)`;
  const beat = { "--d": `-${(h >>> 3) % 60 / 10}s` } as CSSProperties;   // each one starts somewhere else in its loop
  const ear = droop ? "rotate(24 12.5 18.5)" : undefined;
  return (
    <svg className="avatar" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" style={beat}>
      <defs><radialGradient id={glow} cx=".5" cy="1" r=".9"><stop offset="0" stopColor={c} stopOpacity=".42" /><stop offset="1" stopColor={c} stopOpacity="0" /></radialGradient></defs>
      <rect x=".75" y=".75" width="38.5" height="38.5" rx="11.5" fill={DARK} />
      <rect x=".75" y=".75" width="38.5" height="38.5" rx="11.5" fill={`url(#${glow})`} stroke={c} strokeOpacity=".5" strokeWidth="1.5" />
      <g className="m-head">
        <g transform={ear}><path className="m-ear" fill={deep} d="M13 18.2c-3.4-2-6.9-1.3-8.6 1.5 2.9 1.9 6.3 1.9 8.9.2z" /></g>
        <g transform="matrix(-1 0 0 1 40 0)"><g transform={ear}><path className="m-ear m-ear2" fill={deep} d="M13 18.2c-3.4-2-6.9-1.3-8.6 1.5 2.9 1.9 6.3 1.9 8.9.2z" /></g></g>
        <path fill={HORN} d={HORNS[horns]} /><path fill={HORN} d={HORNS[horns]} transform="matrix(-1 0 0 1 40 0)" />
        <path fill={c} d="M10.8 15c0-2.6 4-4.4 9.2-4.4s9.2 1.8 9.2 4.4l-1.5 10.6c-.5 3.8-2.3 5.4-7.7 5.4s-7.2-1.6-7.7-5.4z" />
        {mark === 1 && <path fill={light} d="M18.3 10.7c1.1-.15 2.3-.15 3.4 0l1.5 14.5h-6.4z" />}
        {mark === 2 && <ellipse cx="24.9" cy="19.9" rx="3.5" ry="3.9" fill={light} />}
        {mark === 3 && <path fill={deep} d="M11.1 13.8c1.2-1.3 3.2-2.3 5.6-2.8.9 1.9.2 3.8-1.7 4.6-1.7.7-3.3-.1-3.9-1.8zM28.2 22.2c-1.9-.5-3.3.5-3.5 2-.1 1.3 1 2.3 3 2.3z" />}
        {tuft === 1 && <path fill={deep} d="M15.2 12.6c.3-2.6 1.7-3.9 3.2-2.2.6-2.2 2.6-2.2 3.2 0 1.5-1.7 2.9-.4 3.2 2.2-1.7 1.9-3.2 1.2-4.8 2.9-1.6-1.7-3.1-1-4.8-2.9z" />}
        <rect x="12.4" y="24.6" width="15.2" height="10.2" rx="5.1" fill={light} />
        <ellipse cx="17.3" cy="29.7" rx="1.15" ry="1.5" fill={DARK} /><ellipse cx="22.7" cy="29.7" rx="1.15" ry="1.5" fill={DARK} />
        {ring && <path fill="none" stroke={HORN} strokeWidth="1.3" strokeLinecap="round" d="M17.3 32.1a2.9 2.9 0 0 0 5.4 0" />}
        <g className="m-eyes" fill={DARK}>
          <ellipse cx="15.1" cy="20" rx="1.75" ry="2.05" /><ellipse cx="24.9" cy="20" rx="1.75" ry="2.05" />
          <circle cx="15.7" cy="19.25" r=".6" fill="#fff" /><circle cx="25.5" cy="19.25" r=".6" fill="#fff" />
        </g>
        {frown && <path fill="none" stroke={DARK} strokeWidth="1.3" strokeLinecap="round" d="M12.8 16.2l4.3 1.4M27.2 16.2l-4.3 1.4" />}
      </g>
    </svg>
  );
}
