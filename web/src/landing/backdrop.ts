// The landing's WebGPU backdrops, on vgpu: one fragment shader straight to the canvas.
// It draws only while the canvas is on screen. Throws where WebGPU is missing: the page then keeps its plain gradient.
import { clock, effect, frameLoop, init, surface } from "vgpu";
import candles from "./candles.wgsl";

export type Scene = "candles" | "greyCandles";

export async function startBackdrop(canvas: HTMLCanvasElement, scene: Scene): Promise<() => void> {
  const grey = scene === "greyCandles" ? 1 : 0;
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const gpu = await init();
  try {
    const out = surface(gpu, canvas, { dpr: [1, 1.5] });
    const fx = effect(gpu, candles, { label: scene, set: { params: { time: 0, aspect: 1, height: 0, grey } } });
    await fx.compile(out);
    const time = clock(gpu);
    let visible = false;
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(canvas);
    const loop = frameLoop(gpu, (frame) => {
      if (!visible || document.hidden) return;
      const [w, h] = out.size;
      fx.set({ params: { time: still ? 0 : time.time, aspect: w / Math.max(h, 1), height: canvas.clientHeight, grey } });
      frame.pass({ target: out, clear: [0, 0, 0, 1] }, (p) => p.draw(fx));
    });
    return () => { loop.stop(); io.disconnect(); gpu.dispose(); };
  } catch (e) {
    gpu.dispose();
    throw e;
  }
}
