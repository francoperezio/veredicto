// The backdrop of "How it works": a chart's hairline grid that a slow light passes over. Grey, with a trace of amber.

struct Params {
  time: f32,
  aspect: f32,
  pad0: f32,
  pad1: f32,
}

@group(0) @binding(0) var<uniform> params: Params;

fn hash(p: vec2f) -> f32 { return fract(sin(dot(p, vec2f(127.1, 311.7))) * 43758.5453); }

fn noise(p: vec2f) -> f32 {
  let i = floor(p);
  let f = fract(p);
  let u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2f(1.0, 0.0)), u.x), mix(hash(i + vec2f(0.0, 1.0)), hash(i + vec2f(1.0, 1.0)), u.x), u.y);
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  let bg = vec3f(0.055, 0.055, 0.063);       // #0e0e10
  let grey = vec3f(0.60, 0.61, 0.66);
  let amber = vec3f(1.0, 0.624, 0.110);      // the card headers' amber
  // square cells of 48 CSS pixels whatever the section's shape (pad0: the height in CSS pixels)
  let p = vec2f(uv.x * params.aspect, uv.y) * params.pad0 / 48.0;
  let w = fwidth(p.x);
  let e = 0.5 - abs(fract(p) - 0.5);         // distance to the nearest line, in cells
  let line = 1.0 - smoothstep(0.4 * w, 1.4 * w, min(e.x, e.y));
  let t = params.time;
  let light = smoothstep(0.42, 0.80, noise(p * 0.16 + vec2f(t * 0.09, -t * 0.06)) * 0.7 + noise(p * 0.34 - vec2f(t * 0.07, t * 0.03)) * 0.3);
  // a cell here and there fills in and fades, very faint
  let cell = floor(p);
  let turn = t * 0.12 + hash(cell) * 7.0;
  let fill = step(0.90, hash(cell + floor(turn) * 13.0)) * pow(sin(fract(turn) * 3.14159), 2.0);
  var c = bg + grey * line * (0.07 + light * 0.17) + amber * line * light * light * 0.11;
  c = c + mix(grey, amber, 0.5) * fill * (1.0 - line) * 0.045;
  // quiet behind the title, and a fade into the screens before and after
  let q = (uv - vec2f(0.5, 0.13)) * vec2f(params.aspect, 1.0);
  c = mix(bg, c, 0.15 + 0.85 * smoothstep(0.15, 0.6, length(q * vec2f(0.8, 2.2))));
  c = mix(c, bg, 1.0 - smoothstep(0.0, 0.10, uv.y));
  c = mix(c, bg, smoothstep(0.90, 1.0, uv.y));
  return vec4f(c, 1.0);
}
