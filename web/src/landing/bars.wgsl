// The charts: 16 pools, each a single file of up to 90 marks, one per two-day step.
// x is time (180 days, left to right), z is the pool (in order of birth), height is the log of real traded
// volume. Each row draws that same series as a different chart: bars, candles (previous step to this one,
// wick = range of the three steps around it), a line, an area, dots. A mark is green when volume rose from
// the one before and red when it fell; dead pools are faded. Every 5 seconds the marks beat twice in their
// own colour. The scroll sinks the dead pools, lights the 70/30 cut and finally drops the whole field.
// Output is HDR: the bloom pass picks up the bright tips.

struct Scene {
  viewProjection: mat4x4f,
  time: f32,
  grow: f32,     // 0..1 intro: the bars rise in a wave from the first day
  survive: f32,  // 1 shows the dead pools, 0 sinks them (what a normal backtest sees)
  split: f32,    // 0..1 the cut at 70% of the period lights up; the last 30% goes dark
  cut: f32,      // column of the cut
  vanish: f32,   // 0..1 the field drops away
  pad0: f32,
  pad1: f32,
}
@group(0) @binding(0) var<uniform> scene: Scene;

const COLS: f32 = 90.0;
const ROWS: f32 = 16.0;
const DX: f32 = 0.14;
const DZ: f32 = 1.1;

struct VertexIn {
  @location(0) local_position: vec3f,  // unit box: x and z in -0.5..0.5, y in 0..1
  @location(1) local_normal: vec3f,
  @location(2) i_cell: vec4f,          // column, row, height 0..1, dead (0 or 1) + 2 if volume rose
  @location(3) i_more: vec4f,          // previous height, kind, columns back to the previous step, unused
                                       // (a wick, kind 5: low, 5, high)
}

fn tall(v: f32) -> f32 { return pow(v, 1.7) * 2.0; }

struct VertexOut {
  @builtin(position) position: vec4f,
  @location(0) normal: vec3f,
  @location(1) color: vec3f,
  @location(2) glow: f32,
  @location(3) top: f32,
}

@vertex fn vs_main(input: VertexIn) -> VertexOut {
  var out: VertexOut;
  let col = input.i_cell.x;
  let row = input.i_cell.y;
  let up = step(1.5, input.i_cell.w);
  let dead = input.i_cell.w - 2.0 * up;
  let after = step(scene.cut, col);

  let wave = smoothstep(0.0, 1.0, clamp(scene.grow * 1.7 - col / COLS * 0.7, 0.0, 1.0));
  let sunk = dead * (1.0 - scene.survive);
  var s = wave * (1.0 - sunk) * (1.0 - scene.vanish);
  s = s + sin(scene.time * 1.3 + col * 0.21 + row * 0.9) * 0.03 * s;
  let h = tall(input.i_cell.z) * s;
  if (h < 0.004) {
    out.position = vec4f(2.0, 2.0, 2.0, 1.0);   // nothing to draw: the pool did not exist or traded nothing
    return out;
  }
  let base = vec3f((col - COLS * 0.5) * DX, -sunk * 0.6 - scene.vanish * 2.5, (row - ROWS * 0.5 + 0.5) * DZ);
  let p = input.local_position;
  let kind = u32(input.i_more.y + 0.5);
  // Two-day volume moves little from step to step, so a candle stretches its move 2.5 times around its close to be readable.
  let candle = kind == 1u || kind == 5u;
  let stretch = select(1.0, 2.5, candle);
  let a = max(h + (tall(input.i_more.x) * s - h) * stretch, 0.0);   // previous step (a wick: its low)
  let u = p.x + 0.5;                            // line and area run from the previous step (0) to this one (1)
  let between = mix(a, h, u);
  let back = (u - 1.0) * input.i_more.z * DX;
  var off = vec3f(p.x * DX * 0.5, p.y * h, p.z * DX * 0.5);                                         // bar
  if (kind == 1u) {                                                                                 // candle body
    let lo = min(a, h);
    off = vec3f(p.x * DX * 0.62, lo + p.y * max(abs(h - a), 0.04), p.z * DX * 0.62);
  } else if (kind == 2u) { off = vec3f(back, between + (p.y - 0.5) * 0.07, p.z * 0.12);             // line
  } else if (kind == 3u) { off = vec3f(back, p.y * between, p.z * DX * 0.4);                        // area
  } else if (kind == 4u) { off = vec3f(p.x * DX * 0.6, h + (p.y - 0.5) * DX * 0.6, p.z * DX * 0.6); // dot
  } else if (kind == 5u) { off = vec3f(p.x * DX * 0.12, a + p.y * (h + (tall(input.i_more.z) * s - h) * stretch - a), p.z * DX * 0.12); }  // wick
  let world = base + off;
  out.position = scene.viewProjection * vec4f(world, 1.0);
  out.normal = input.local_normal;

  let green = mix(vec3f(0.04, 0.55, 0.30), vec3f(0.25, 0.95, 0.55), input.i_cell.z);
  let red = mix(vec3f(0.80, 0.10, 0.10), vec3f(1.0, 0.36, 0.30), input.i_cell.z);
  var color = mix(mix(red, green, up), vec3f(0.22, 0.23, 0.28), dead * 0.75);
  // A heartbeat every 5 seconds: two quick beats of the candle's own colour, rippling forward through time.
  let t = fract(scene.time / 5.0) * 5.0 - col / COLS * 0.9 - row * 0.03;
  let flash = (exp(-pow((t - 0.25) / 0.11, 2.0)) + 0.6 * exp(-pow((t - 0.62) / 0.13, 2.0))) * step(0.001, scene.time) * (1.0 - dead);
  let sealed = after * scene.split;
  color = mix(color, vec3f(0.06, 0.07, 0.10), sealed * 0.85);
  let edge = exp(-abs(col - scene.cut) * 1.6) * scene.split;
  out.color = color * (1.0 + flash * 1.3) + vec3f(0.6, 0.85, 1.0) * edge * 3.0;
  out.glow = (0.25 + input.i_cell.z * 1.2) * (1.0 - sealed * 0.9) + flash * 0.9;
  out.top = input.local_position.y;
  return out;
}

@fragment fn fs_main(in: VertexOut) -> @location(0) vec4f {
  let n = normalize(in.normal);
  let light = max(dot(n, normalize(vec3f(0.4, 0.9, 0.3))), 0.0) * 0.55 + 0.18;
  let rim = select(0.0, 1.0, n.y > 0.5);                 // the top face glows: the bloom picks it up
  let tip = pow(in.top, 6.0) * 0.8;
  let c = in.color * (light + (rim * 0.8 + tip * 0.6) * in.glow);
  return vec4f(c, 1.0);
}
