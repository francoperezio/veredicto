// The landing's logo: the favicon's three candles, ticking, over two price lines that drift behind the name.
import { CSSProperties } from "react";

const CANDLES = [[17, 16, 48, 26, 16, "ok"], [32, 10, 50, 16, 24, "bad"], [47, 14, 48, 20, 18, "ok"]] as const;   // same drawing as favicon.svg: x, wick from, to, body y, height
// One period of each line, 12 px a step. It is drawn three times and slides by one period, so the loop has no seam.
const NEAR = [34, 30, 32, 24, 27, 18, 22, 12, 17, 14, 23, 20, 29, 26, 33, 31], FAR = [20, 24, 22, 29, 26, 34, 30, 36, 31, 33, 25, 28, 19, 23, 15, 18];
const STEP = 12, PERIOD = STEP * NEAR.length;
const line = (ys: number[]) => "M" + [...ys, ...ys, ...ys].map((y, i) => `${i * STEP} ${y}`).join("L");

export function Logo() {
  return (
    <span className="lp-logo">
      <svg className="lp-lines" width={PERIOD * 1.6} height="46" aria-hidden="true">
        <path className="far" d={line(FAR)} /><path className="near" d={line(NEAR)} />
      </svg>
      <svg className="lp-mark" viewBox="6 6 52 48" width="32" height="30" aria-hidden="true">
        {CANDLES.map(([x, from, to, y, h, tone], i) => (
          <g key={x} className={tone} style={{ "--i": i } as CSSProperties}><path d={`M${x} ${from}V${to}`} /><rect x={x - 6} y={y} width="12" height={h} rx="3" /></g>
        ))}
      </svg>
      <b>FinDojo</b>
    </span>
  );
}
