// The landing's WebGPU scene, built on vgpu. One canvas, one device, one frame chain:
//   compute (embers) → HDR scene with depth (floor, 72k bars, placebo mound, light curtain, embers)
//   → bloom (bright pass, half and quarter resolution blurs) → composite (ACES, vignette, fade).
// The page drives it with the scroll (`setScroll`, in screens) and the pointer; `dive` flies the camera
// into the landscape and fades to the app's background before the app opens.
// ponytail: one fixed scene for four sections; a scene per section only if they need different data.
import {
  clock, compute, draw, effect, frameLoop, geometry, init, sampler, storage, surface, target,
  type FrameLoopHandle, type Gpu, type Target,
} from "vgpu";
import { group, perspective, viewMatrices } from "vgpu/scene";
import barsWgsl from "./bars.wgsl";
import blurWgsl from "./blur.wgsl";
import brightWgsl from "./bright.wgsl";
import compositeWgsl from "./composite.wgsl";
import embersSimWgsl from "./embers-sim.wgsl";
import embersWgsl from "./embers.wgsl";
import floorWgsl from "./floor.wgsl";
import placebosWgsl from "./placebos.wgsl";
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

const COLS = 90, DX = 0.14, DZ = 0.026;
const CUT = Math.round(COLS * 0.7);
const CUT_X = (CUT - COLS / 2) * DX - DX / 2;
const EMBERS = 24576;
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

/** Bars with something to show (a pool that existed and traded), and where each dead pool went quiet. */
function landscape(d: LandingData, rowStep: number) {
  const rows = d.dead.length;
  const cells: number[] = [];
  const graves: number[] = [];
  for (let r = 0; r < rows; r += rowStep) {
    let last = -1;
    for (let c = 0; c < d.steps; c++) {
      const h = d.heights[r * d.steps + c];
      if (h === 0) continue;
      cells.push(c, r, h / 255, d.dead[r]);
      last = c;
    }
    if (d.dead[r] && last >= 0) graves.push((last - COLS / 2) * DX, (r - rows / 2) * DZ, 0, 0);
  }
  return { cells: new Float32Array(cells), graves: new Float32Array(graves.length ? graves : [0, 0, 0, 0]) };
}

/** The placebo mound: each placebo a cube stacked in its Sharpe bin; the rule a needle; the bar to clear a slab. */
function mound(d: LandingData) {
  const all = [...d.placebo_sharpes, d.sharpe, d.placebo_threshold];
  const lo = Math.min(...all), hi = Math.max(...all);
  const SHIFT = 2.6;   // the mound sits right of centre, clear of the text
  const x = (s: number) => ((s - lo) / (hi - lo || 1) - 0.5) * 9 + SHIFT;
  const BINS = 44, S = 0.13;
  const fill = new Array(BINS).fill(0);
  const out: number[] = [];
  let seed = 1;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (const s of d.placebo_sharpes) {
    const b = Math.min(BINS - 1, Math.floor(((s - lo) / (hi - lo || 1)) * BINS));
    const j = fill[b]++;
    const lane = (j % 7) - 3, level = Math.floor(j / 7);
    out.push(((b + 0.5) / BINS - 0.5) * 9 + SHIFT, level * S, lane * S, 0, S * 0.82, S * 0.82, S * 0.82, rnd());
  }
  out.push(x(d.sharpe), 0, 0, 1, 0.14, 2.8, 0.14, 0.95);
  out.push(x(d.placebo_threshold), 0, 0, 2, 0.035, 2.6, 1.6, 0.9);
  return new Float32Array(out);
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
  { at: [-1.2, 0.4, 0], yaw: 0.25, pitch: 0.32, dist: 12.5 },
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

    const land = landscape(data, phone ? 2 : 1);
    const bars = draw(gpu, {
      shader: barsWgsl, label: "bars",
      geometry: geometry(gpu, {
        buffers: [
          { data: cube.buffer, stride: 24, attributes: { local_position: "float32x3", local_normal: "float32x3" } },
          { data: land.cells.buffer as ArrayBuffer, stride: 16, stepMode: "instance", attributes: { i_cell: "float32x4" } },
        ],
      }),
    });
    const placebo = mound(data);
    const placebos = draw(gpu, {
      shader: placebosWgsl, label: "placebos",
      geometry: geometry(gpu, {
        buffers: [
          { data: cube.buffer, stride: 24, attributes: { local_position: "float32x3", local_normal: "float32x3" } },
          { data: placebo.buffer as ArrayBuffer, stride: 32, stepMode: "instance", attributes: { i_pos: "float32x4", i_size: "float32x4" } },
        ],
      }),
    });
    const floor = draw(gpu, { shader: floorWgsl, label: "floor", vertices: 6, entry: { vertex: "vs_floor", fragment: "fs_floor" } });
    const curtain = draw(gpu, { shader: floorWgsl, label: "curtain", vertices: 6, blend: ADD, depth: { write: false },
                               entry: { vertex: "vs_curtain", fragment: "fs_curtain" } });

    const particles = storage(gpu, EMBERS * 32, "read-write");
    const seed = new Float32Array(EMBERS * 8);
    for (let i = 0; i < EMBERS; i++) seed[i * 8 + 3] = Math.random() * 4;   // staggered lives: no first-frame burst
    particles.write(seed);
    const graves = storage(gpu, land.graves.byteLength, "read");
    graves.write(land.graves);
    const sim = compute(gpu, embersSimWgsl, {
      label: "embers-sim",
      set: { particles, graves, sim: { time: 0, dt: 0, split: 0, survive: 1, vanish: 0, cutX: CUT_X, count: EMBERS, graves: land.graves.length / 4 } },
    });
    const embers = draw(gpu, { shader: embersWgsl, label: "embers", vertices: 6, instances: EMBERS, blend: ADD, depth: { write: false },
                              set: { drawn: particles } });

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
    bars.set({ scene: { viewProjection: view0, time: 0, grow: 0, survive: 1, split: 0, cut: CUT, vanish: 0, pad0: 0, pad1: 0 } });
    floor.set({ scene: { viewProjection: view0, time: 0, grow: 0, survive: 1, split: 0, cutX: CUT_X, vanish: 0, pad0: 0, pad1: 0 } });
    curtain.set({ scene: { viewProjection: view0, time: 0, grow: 0, survive: 1, split: 0, cutX: CUT_X, vanish: 0, pad0: 0, pad1: 0 } });
    placebos.set({ scene: { viewProjection: view0, time: 0, appear: 0, pad0: 0, pad1: 0 } });
    embers.set({ view: { viewProjection: view0, right: [1, 0, 0], size: 0.035, up: [0, 1, 0], fade: 1, survive: 1, vanish: 0, pad0: 0, pad1: 0 } });

    // Compile every pipeline before the first frame: the scene appears whole, without a hitch.
    await Promise.all([
      bars.compile(t!.scene), placebos.compile(t!.scene), floor.compile(t!.scene), curtain.compile(t!.scene),
      embers.compile(t!.scene), sim.compile(), bright.compile(t!.near[0]),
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
      const v = cam.view;

      const common = { viewProjection: cam.viewProjection, time: now, grow: intro, survive: st.survive, split: st.split, vanish: st.vanish };
      bars.set({ scene: common });
      floor.set({ scene: common });
      curtain.set({ scene: common });
      placebos.set({ scene: { viewProjection: cam.viewProjection, time: now, appear: st.appear } });
      sim.set({ sim: { time: now, dt, split: st.split, survive: st.survive, vanish: st.vanish } });
      embers.set({ view: { viewProjection: cam.viewProjection, right: [v[0], v[4], v[8]], up: [v[1], v[5], v[9]],
                           fade: intro, survive: st.survive, vanish: st.vanish } });
      composite.set({ params: { fade, time: now } });

      frame.computePass((p) => p.dispatch(sim, Math.ceil(EMBERS / 64)));
      frame.pass({ target: t.scene, clear: CLEAR }, (p) => {
        p.draw(floor);
        p.draw(bars);
        if (st.appear > 0) p.draw(placebos);
        p.draw(curtain);
        p.draw(embers);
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
