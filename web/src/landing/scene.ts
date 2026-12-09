// The landing's WebGPU scene, built on vgpu. One canvas, one device, one frame chain:
//   HDR scene with depth (floor, 16 pools, each a different chart, a travelling line under each, light curtain)
//   → bloom (bright pass, half and quarter resolution blurs) → composite (ACES, vignette, fade).
// The page drives it with the scroll (`setScroll`, in screens) and the pointer; `dive` flies the camera
// into the landscape and fades to the app's background before the app opens.
// ponytail: one fixed scene for four sections; a scene per section only if they need different data.
import {
  clock, draw, effect, frameLoop, geometry, init, sampler, surface, target,
  type FrameLoopHandle, type Gpu, type Target,
} from "vgpu";
import { group, perspective, viewMatrices } from "vgpu/scene";
import barsWgsl from "./bars.wgsl";
import blurWgsl from "./blur.wgsl";
import brightWgsl from "./bright.wgsl";
import compositeWgsl from "./composite.wgsl";
import floorWgsl from "./floor.wgsl";
import linesWgsl from "./lines.wgsl";
import { smooth, stages } from "./stages";

export interface LandingData {
  heights: Uint8Array;           // rows x steps, rows sorted by birth
  dead: number[];
  steps: number;
  placebo_sharpes: number[];
  sharpe: number;
  placebo_threshold: number;
}

export interface SceneHandle {
  setScroll(screens: number): void;
  setPointer(x: number, y: number): void;
  dive(): Promise<void>;
  dispose(): void;
}

const COLS = 90, DX = 0.14, ROWS = 16;      // ROWS and the spacing between them also live in bars.wgsl and lines.wgsl
const KINDS = 5, WICK = 5;                  // a chart per row: 0 bars, 1 candles, 2 line, 3 area, 4 dots (bars.wgsl draws them)
const CUT = Math.round(COLS * 0.7);
const CUT_X = (CUT - COLS / 2) * DX - DX / 2;
const HDR = "rgba16float" as const;
const CLEAR = [0, 0, 0, 1] as const;
const ADD = { color: { src: "one", dst: "one" }, alpha: { src: "one", dst: "one" } } as const;

/** Unit box: x and z in -0.5..0.5, y in 0..1; position and normal interleaved. */
function box(): Float32Array<ArrayBuffer> {
  const out: number[] = [];
  const faces = [
    [1, 0, 0, [[.5, 0, -.5], [.5, 1, -.5], [.5, 1, .5], [.5, 0, .5]]],
    [-1, 0, 0, [[-.5, 0, .5], [-.5, 1, .5], [-.5, 1, -.5], [-.5, 0, -.5]]],
    [0, 1, 0, [[-.5, 1, -.5], [-.5, 1, .5], [.5, 1, .5], [.5, 1, -.5]]],
    [0, -1, 0, [[-.5, 0, .5], [-.5, 0, -.5], [.5, 0, -.5], [.5, 0, .5]]],
    [0, 0, 1, [[-.5, 0, .5], [.5, 0, .5], [.5, 1, .5], [-.5, 1, .5]]],
    [0, 0, -1, [[.5, 0, -.5], [-.5, 0, -.5], [-.5, 1, -.5], [.5, 1, -.5]]],
  ] as const;
  for (const [nx, ny, nz, c] of faces) for (const i of [0, 1, 2, 0, 2, 3]) out.push(...c[i], nx, ny, nz);
  return new Float32Array(out);
}

/** The pools drawn: the ones that traded on most days, dead ones in their real share, in order of birth.
 *  Each row is a different chart of the same volume series. `cells` is one mark per traded step (two vec4s); `lines` is where each pool's line starts and ends (a dead pool's ends where it died). */
function landscape(d: LandingData) {
  const rows = d.dead.length;
  const days = (r: number) => { let n = 0; for (let c = 0; c < d.steps; c++) n += d.heights[r * d.steps + c] > 0 ? 1 : 0; return n; };
  const busiest = (dead: number, n: number) => [...Array(rows).keys()].filter((r) => d.dead[r] === dead).sort((a, b) => days(b) - days(a) || a - b).slice(0, n);
  const nDead = Math.max(1, Math.round(ROWS * d.dead.reduce((a, b) => a + b, 0) / rows));
  const picked = [...busiest(1, nDead), ...busiest(0, ROWS - nDead)].sort((a, b) => a - b);
  const cells: number[] = [], lines: number[] = [];
  const x = (c: number) => (c - COLS / 2) * DX;
  picked.forEach((r, k) => {
    const kind = k % KINDS;
    const traded: [number, number][] = [];
    for (let c = 0; c < d.steps; c++) { const h = d.heights[r * d.steps + c]; if (h > 0) traded.push([c, h / 255]); }
    traded.forEach(([c, h], i) => {
      const [pc, ph] = traded[i - 1] ?? [c, h];
      const nh = (traded[i + 1] ?? [c, h])[1];
      const flags = d.dead[r] + (h >= ph ? 2 : 0);
      cells.push(c, k, h, flags, ph, kind, c - pc, 0);
      // A candle's wick: the range of the step before, this one and the next.
      if (kind === 1) cells.push(c, k, h, flags, Math.min(ph, h, nh), WICK, Math.max(ph, h, nh), 0);
    });
    if (traded.length) lines.push(x(traded[0][0]) - DX, d.dead[r] ? x(traded[traded.length - 1][0]) + DX : x(COLS) + 6, k, d.dead[r]);
  });
  return { cells: new Float32Array(cells), lines: new Float32Array(lines) };
}

function camera(eye: number[], at: number[], aspect: number) {
  const node = group({ position: eye }).lookAt(at);
  const projection = perspective({ fov: 38, near: 0.1, far: 120 }, aspect, new Float32Array(16));
  const m = { view: new Float32Array(16), viewProjection: new Float32Array(16) };
  viewMatrices({ position: new Float32Array(node.worldPosition), quaternion: new Float32Array(node.quaternion) }, projection, m);
  return m;
}

type Shot = { at: [number, number, number]; yaw: number; pitch: number; dist: number };
const SHOTS: Shot[] = [
  { at: [0, 0.5, 0], yaw: 0.78, pitch: 0.42, dist: 16 },
  { at: [-1.2, 0.4, 0], yaw: 0.25, pitch: 0.4, dist: 16 },
  { at: [CUT_X, 0.9, 0], yaw: -1.05, pitch: 0.26, dist: 11 },
  { at: [1.2, 1.0, 0], yaw: 0.05, pitch: 0.22, dist: 10.5 },
];
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

export async function startScene(canvas: HTMLCanvasElement, data: LandingData): Promise<SceneHandle> {
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const phone = matchMedia("(pointer: coarse)").matches;
  const gpu: Gpu = await init();
  let loop: FrameLoopHandle | undefined;   // gpu.dispose() frees every buffer and target made from it
  try {
    const out = surface(gpu, canvas, { dpr: phone ? [1, 1.25] : [1, 1.75] });
    const samp = sampler(gpu, { minFilter: "linear", magFilter: "linear", addressModeU: "clamp-to-edge", addressModeV: "clamp-to-edge" });
    const cube = box();

    const land = landscape(data);
    const bars = draw(gpu, {
      shader: barsWgsl, label: "bars",
      geometry: geometry(gpu, {
        buffers: [
          { data: cube.buffer, stride: 24, attributes: { local_position: "float32x3", local_normal: "float32x3" } },
          { data: land.cells.buffer as ArrayBuffer, stride: 32, stepMode: "instance", attributes: { i_cell: "float32x4", i_more: "float32x4" } },
        ],
      }),
    });
    const lines = draw(gpu, {
      shader: linesWgsl, label: "lines",
      geometry: geometry(gpu, {
        buffers: [
          { data: cube.buffer, stride: 24, attributes: { local_position: "float32x3", local_normal: "float32x3" } },
          { data: land.lines.buffer as ArrayBuffer, stride: 16, stepMode: "instance", attributes: { i_line: "float32x4" } },
        ],
      }),
    });
    const floor = draw(gpu, { shader: floorWgsl, label: "floor", vertices: 6, entry: { vertex: "vs_floor", fragment: "fs_floor" } });
    const curtain = draw(gpu, { shader: floorWgsl, label: "curtain", vertices: 6, blend: ADD, depth: { write: false },
                               entry: { vertex: "vs_curtain", fragment: "fs_curtain" } });

    const bright = effect(gpu, brightWgsl, { label: "bright", set: { samp, bright: { threshold: 0.55, smoothing: 0.6 } } });
    const blurs = [[1, 0, 1.4], [0, 1, 1.4], [1, 0, 2.4], [0, 1, 2.4]].map(([x, y, r], i) =>
      effect(gpu, blurWgsl, { label: `blur-${i}`, set: { samp, blur: { texelSize: [1, 1], direction: [x, y], radius: r } } }));
    const composite = effect(gpu, compositeWgsl, {
      label: "composite", set: { samp, params: { bloom: 0.55, exposure: 0.8, fade: 1, time: 0, aspect: 1, pad0: 0, pad1: 0, pad2: 0 } },
    });

    // Render targets follow the canvas size.
    let t: { scene: Target; near: [Target, Target]; far: [Target, Target] } | undefined;
    const sized = () => {
      const [w, h] = out.size;
      const s = (d: number): [number, number] => [Math.max(1, Math.round(w / d)), Math.max(1, Math.round(h / d))];
      for (const old of t ? [t.scene, ...t.near, ...t.far] : []) (old as unknown as { destroy(): void }).destroy();
      t = {
        scene: target(gpu, { size: [w, h], format: HDR, depth: true, label: "scene" }),
        near: [target(gpu, { size: s(2), format: HDR }), target(gpu, { size: s(2), format: HDR })],
        far: [target(gpu, { size: s(4), format: HDR }), target(gpu, { size: s(4), format: HDR })],
      };
      bright.set({ src: t.scene });
      blurs[0].set({ src: t.near[0], blur: { texelSize: t.near[0].texelSize } });
      blurs[1].set({ src: t.near[1], blur: { texelSize: t.near[1].texelSize } });
      blurs[2].set({ src: t.near[0], blur: { texelSize: t.near[0].texelSize } });
      blurs[3].set({ src: t.far[0], blur: { texelSize: t.far[0].texelSize } });
      composite.set({ scene: t.scene, bloomNear: t.near[0], bloomFar: t.far[1], params: { aspect: w / Math.max(h, 1) } });
    };
    sized();
    const unResize = out.onResize(sized);

    const view0 = new Float32Array(16);
    for (const d of [bars, lines]) d.set({ scene: { viewProjection: view0, time: 0, grow: 0, survive: 1, split: 0, cut: CUT, vanish: 0, pad0: 0, pad1: 0 } });
    floor.set({ scene: { viewProjection: view0, time: 0, grow: 0, survive: 1, split: 0, cutX: CUT_X, vanish: 0, pad0: 0, pad1: 0 } });
    curtain.set({ scene: { viewProjection: view0, time: 0, grow: 0, survive: 1, split: 0, cutX: CUT_X, vanish: 0, pad0: 0, pad1: 0 } });

    // Compile every pipeline before the first frame: the scene appears whole, without a hitch.
    await Promise.all([
      bars.compile(t!.scene), lines.compile(t!.scene), floor.compile(t!.scene), curtain.compile(t!.scene),
      bright.compile(t!.near[0]),
      ...blurs.map((b, i) => b.compile(i < 2 ? t!.near[0] : t!.far[0])), composite.compile(out),
    ]);

    let scroll = 0, shown = 0;
    let px = 0, py = 0, sx = 0, sy = 0;
    let diveStart = -1, diveDone: (() => void) | undefined;
    let visible = !document.hidden;
    const onVis = () => (visible = !document.hidden);
    document.addEventListener("visibilitychange", onVis);
    const time = clock(gpu);
    let last = 0;
    const born = performance.now();

    loop = frameLoop(gpu, (frame) => {
      if (!visible || !t) return;
      const now = still ? 0 : time.time;
      const dt = still ? 0 : Math.min(now - last, 0.05);
      last = now;
      const k = 1 - Math.exp(-dt * 5);
      shown = still ? scroll : shown + (scroll - shown) * k;
      sx += (px - sx) * k; sy += (py - sy) * k;
      const st = stages(shown);
      const intro = still ? 1 : smooth(0, 2.4, (performance.now() - born) / 1000);

      // Camera: blend the two shots around the scroll position, drift with the pointer, dive on demand.
      const i = Math.min(Math.floor(shown), SHOTS.length - 2);
      const f = smooth(0, 1, Math.min(Math.max(shown - i, 0), 1));
      const a = SHOTS[i], b = SHOTS[i + 1];
      let at = [0, 1, 2].map((n) => mix(a.at[n], b.at[n], f));
      let yaw = mix(a.yaw, b.yaw, f) + sx * 0.18 + (still ? 0 : Math.sin(now * 0.07) * 0.12);
      let pitch = mix(a.pitch, b.pitch, f) + sy * 0.07;
      let dist = mix(a.dist, b.dist, f) * mix(1.35, 1, intro);
      let fade = 1 - smooth(0, 0.6, intro);
      if (diveStart >= 0) {
        const d = smooth(0, 1, (performance.now() - diveStart) / 850);
        at = [mix(at[0], CUT_X - 1, d), mix(at[1], 0.25, d), at[2]];
        dist = mix(dist, 0.8, d);
        pitch = mix(pitch, 0.04, d);
        yaw = mix(yaw, yaw + 0.6, d);
        fade = Math.max(fade, smooth(0.55, 1, d));
        if (d >= 1 && diveDone) { diveDone(); diveDone = undefined; }
      }
      const [w, h] = out.size;
      const eye = [at[0] + dist * Math.cos(pitch) * Math.sin(yaw), at[1] + dist * Math.sin(pitch), at[2] + dist * Math.cos(pitch) * Math.cos(yaw)];
      const cam = camera(eye, at, w / Math.max(h, 1));

      const common = { viewProjection: cam.viewProjection, time: now, grow: intro, survive: st.survive, split: st.split, vanish: st.vanish };
      bars.set({ scene: common });
      lines.set({ scene: common });
      floor.set({ scene: common });
      curtain.set({ scene: common });
      composite.set({ params: { fade: Math.max(fade, st.appear), time: now } });   // the last screen is text alone: the scene fades out

      frame.pass({ target: t.scene, clear: CLEAR }, (p) => {
        p.draw(floor);
        p.draw(lines);
        p.draw(bars);
        p.draw(curtain);
      });
      frame.pass({ target: t.near[0], clear: CLEAR }, (p) => p.draw(bright));
      frame.pass({ target: t.near[1], clear: CLEAR }, (p) => p.draw(blurs[0]));
      frame.pass({ target: t.near[0], clear: CLEAR }, (p) => p.draw(blurs[1]));
      frame.pass({ target: t.far[0], clear: CLEAR }, (p) => p.draw(blurs[2]));
      frame.pass({ target: t.far[1], clear: CLEAR }, (p) => p.draw(blurs[3]));
      frame.pass({ target: out, clear: CLEAR }, (p) => p.draw(composite));
    });

    return {
      setScroll: (s) => (scroll = s),
      setPointer: (x, y) => { px = x; py = y; },
      dive: () => new Promise<void>((done) => {
        if (still) return done();
        diveStart = performance.now();
        diveDone = done;
      }),
      dispose: () => {
        loop?.stop();
        unResize?.();
        document.removeEventListener("visibilitychange", onVis);
        gpu.dispose();
      },
    };
  } catch (e) {
    loop?.stop();
    gpu.dispose();
    throw e;
  }
}
