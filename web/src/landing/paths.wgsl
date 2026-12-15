// The backdrop of "How it works": many price paths a rule could have taken, fanning out from one start.
// Some die on the way and fade out in red; light pulses travel along the ones that stay.

struct Params {
  time: f32,
  aspect: f32,
  pad0: f32,
  pad1: f32,
}

@group(0) @binding(0) var<uniform> params: Params;

const PATHS: i32 = 30;

fn hash(n: f32) -> f32 { return fract(sin(n * 127.1) * 43758.5453); }

fn noise(x: f32) -> f32 {
  let i = floor(x);
  let f = fract(x);
  return mix(hash(i), hash(i + 1.0), f * f * (3.0 - 2.0 * f));
}

// Height of path k at x: it opens like a fan, wanders, and drifts slowly with time.
fn path(x: f32, k: f32) -> f32 {
  let t = params.time * 0.035;
  let lane = (k + 0.5) / f32(PATHS) - 0.5;
  let open = 0.10 + 1.15 * sqrt(max(x, 0.0));
  let wander = (noise(x * 4.0 + k * 17.3 - t * 2.0) - 0.5) * 0.30 + (noise(x * 15.0 + k * 5.1 - t * 5.0) - 0.5) * 0.07 + (noise(x * 60.0 + k * 9.7) - 0.5) * 0.014;
  return 0.5 + lane * open + wander * (0.25 + x);
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  let bg = vec3f(0.055, 0.055, 0.063);       // #0e0e10
  let amber = vec3f(1.0, 0.624, 0.110);      // the card headers' amber
  let blue = vec3f(0.302, 0.553, 1.0);       // --accent
  let red = vec3f(0.937, 0.357, 0.357);      // --bad
  let px = fwidth(uv.y);
  let stepx = fwidth(uv.x);
  var c = bg;
  let g = vec2f(uv.x * params.aspect, uv.y) * 14.0;
  c = c + vec3f(0.016) * step(0.975, max(abs(fract(g.x) - 0.5), abs(fract(g.y) - 0.5)) * 2.0);
  for (var i = 0; i < PATHS; i = i + 1) {
    let k = f32(i);
    let y = path(uv.x, k);
    let slope = (path(uv.x + stepx, k) - y) / px;
    let d = abs(uv.y - y) / (px * sqrt(1.0 + slope * slope));   // distance to the line, in pixels
    let dies = step(hash(k + 3.0), 0.3);
    let end = 0.35 + hash(k + 40.0) * 0.5;
    let alive = mix(1.0, 1.0 - smoothstep(end - 0.10, end, uv.x), dies);
    var tint = mix(amber, blue, step(0.62, hash(k + 9.0)));
    tint = mix(tint, red, dies * smoothstep(end - 0.35, end - 0.05, uv.x));
    let head = fract(params.time * (0.05 + hash(k + 21.0) * 0.05) + hash(k + 60.0)) * 1.3;
    let pulse = smoothstep(head - 0.16, head, uv.x) * step(uv.x, head);
    let line = 1.0 - smoothstep(0.4, 1.5, d);
    let glow = exp(-d * 0.22);
    c = c + tint * alive * (line * (0.20 + pulse * 0.65) + glow * (0.025 + pulse * 0.13));
  }
  // warm light from above, dark behind the title, and a fade into the screens before and after
  c = c + amber * pow(1.0 - uv.y, 4.0) * 0.05;
  let p = (uv - vec2f(0.5, 0.13)) * vec2f(params.aspect, 1.0);
  c = mix(bg, c, 0.12 + 0.88 * smoothstep(0.15, 0.6, length(p * vec2f(0.8, 2.2))));
  c = mix(c, bg, 1.0 - smoothstep(0.0, 0.06, uv.y));
  c = mix(c, bg, smoothstep(0.94, 1.0, uv.y));
  return vec4f(c, 1.0);
}
