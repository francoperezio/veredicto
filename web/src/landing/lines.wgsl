// One line on the floor per pool, running through time under its candles, with a pulse of light that
// travels along it. A living pool's line runs on past the last day; a dead pool's line stops where it died.

struct Scene {
  viewProjection: mat4x4f,
  time: f32,
  grow: f32,
  survive: f32,
  split: f32,
  cut: f32,      // column of the cut
  vanish: f32,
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
  @location(2) i_line: vec4f,          // x of the start, x of the end, row, dead 0 or 1
}

struct VertexOut {
  @builtin(position) position: vec4f,
  @location(0) x: f32,
  @location(1) row: f32,
  @location(2) dead: f32,
}

@vertex fn vs_main(input: VertexIn) -> VertexOut {
  var out: VertexOut;
  let sunk = input.i_line.w * (1.0 - scene.survive);
  let x = mix(input.i_line.x, input.i_line.y, input.local_position.x + 0.5);
  let world = vec3f(x, input.local_position.y * 0.012 + 0.003 - sunk * 0.6 - scene.vanish * 2.5,
                    (input.i_line.z - ROWS * 0.5 + 0.5) * DZ + input.local_position.z * 0.035);
  out.position = scene.viewProjection * vec4f(world, 1.0);
  out.x = x;
  out.row = input.i_line.z;
  out.dead = input.i_line.w;
  return out;
}

@fragment fn fs_main(in: VertexOut) -> @location(0) vec4f {
  let col = in.x / DX + COLS * 0.5;
  let shown = smoothstep(0.0, 0.15, scene.grow * 1.7 - col / COLS * 0.7);
  let sealed = step(scene.cut, col) * scene.split;
  let head = pow(fract(in.x * 0.11 - scene.time * 0.22 + in.row * 0.37), 10.0);   // moves forward in time
  let base = mix(vec3f(0.10, 0.34, 1.0), vec3f(1.0, 0.20, 0.14), in.dead);
  let live = (1.0 - sealed * 0.9) * (1.0 - in.dead * (1.0 - scene.survive)) * (1.0 - scene.vanish) * shown;
  return vec4f(base * (0.22 + head * 5.0) * live, 1.0);
}
