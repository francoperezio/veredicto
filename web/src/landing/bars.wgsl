// The volume landscape: one bar per pool and two-day step, 800 x 90 = 72,000 instanced boxes.
// x is time (180 days, left to right), z is the pool (sorted by birth, so new pools form a front),
// height is the log of real traded volume. Dead pools are red; the scroll sinks them, lights the
// 70/30 cut and finally drops the whole field. Output is HDR: the bloom pass picks up the bright tips.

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
const ROWS: f32 = 800.0;
const DX: f32 = 0.14;
const DZ: f32 = 0.026;

struct VertexIn {
  @location(0) local_position: vec3f,  // unit box: x and z in -0.5..0.5, y in 0..1
  @location(1) local_normal: vec3f,
  @location(2) i_cell: vec4f,          // column, row, height 0..1, dead 0 or 1
}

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
  let dead = input.i_cell.w;
  let after = step(scene.cut, col);

  let wave = smoothstep(0.0, 1.0, clamp(scene.grow * 1.7 - col / COLS * 0.7, 0.0, 1.0));
  let sunk = dead * (1.0 - scene.survive);
  var h = pow(input.i_cell.z, 1.7) * 3.4 * wave * (1.0 - sunk) * (1.0 - scene.vanish);
  h = h + sin(scene.time * 1.3 + col * 0.21 + row * 0.05) * 0.03 * h;
  if (h < 0.004) {
    out.position = vec4f(2.0, 2.0, 2.0, 1.0);   // nothing to draw: the pool did not exist or traded nothing
    return out;
  }
  let base = vec3f((col - COLS * 0.5) * DX, -sunk * 0.6 - scene.vanish * 2.5, (row - ROWS * 0.5) * DZ);
  let world = base + input.local_position * vec3f(DX * 0.78, h, DZ * 0.8);
  out.position = scene.viewProjection * vec4f(world, 1.0);
  out.normal = input.local_normal;

  let alive = mix(vec3f(0.05, 0.22, 0.95), vec3f(0.30, 0.62, 1.0), input.i_cell.z);
  let red = mix(vec3f(0.95, 0.12, 0.10), vec3f(1.0, 0.40, 0.30), input.i_cell.z);
  var color = mix(alive, red, dead);
  let sealed = after * scene.split;
  color = mix(color, vec3f(0.06, 0.07, 0.10), sealed * 0.85);
  let edge = exp(-abs(col - scene.cut) * 1.6) * scene.split;
  out.color = color + vec3f(0.6, 0.85, 1.0) * edge * 3.0;
  out.glow = (0.25 + input.i_cell.z * 1.2) * (1.0 - sealed * 0.9) + dead * 0.6 * (1.0 - sunk);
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
