// The closing screen's backdrop: three rows of candles drifting sideways at different depths,
// in the app's green and red over its background colour, lit from below and dark where the text sits.
// With params.grey = 1 it is the backdrop of "How it works": the same rows in two greys, repeated down a tall section.

struct Params {
  time: f32,
  aspect: f32,
  height: f32,   // of the canvas, in CSS pixels
  grey: f32,     // 0 or 1
}

@group(0) @binding(0) var<uniform> params: Params;

fn hash(n: f32) -> f32 { return fract(sin(n * 127.1) * 43758.5453); }

fn noise(x: f32) -> f32 {
  let i = floor(x);
  let f = fract(x);
  return mix(hash(i), hash(i + 1.0), f * f * (3.0 - 2.0 * f));
}

// A price path in 0..1: a slow trend, a swing and some jitter.
fn price(x: f32) -> f32 { return noise(x * 0.06) * 0.62 + noise(x * 0.21) * 0.28 + noise(x * 0.83) * 0.10; }

// One row of candles. Returns its colour (rgb) and how much of the pixel it covers (a).
fn candles(uv: vec2f, columns: f32, speed: f32, seed: f32, base: f32, height: f32) -> vec4f {
  let x = uv.x * params.aspect * columns + params.time * speed + seed;
  let col = floor(x);
  let fx = abs(fract(x) - 0.5);
  let open = price(col + seed);
  let close = price(col + 1.0 + seed);
  let top = max(open, close);
  let bottom = min(open, close);
  let high = top + hash(col + seed * 3.0) * 0.05;
  let low = bottom - hash(col + seed * 5.0 + 7.0) * 0.05;
  let y = (1.0 - uv.y - base) / height;
  let soft = 0.6 * columns / 900.0;
  let body = (1.0 - smoothstep(0.30, 0.30 + soft, fx)) * step(bottom - 0.004, y) * step(y, top + 0.004);
  let wick = (1.0 - smoothstep(0.035, 0.035 + soft, fx)) * step(low, y) * step(y, high);
  let green = mix(vec3f(0.247, 0.702, 0.498), vec3f(0.62, 0.62, 0.65), params.grey);   // --ok, or light grey
  let red = mix(vec3f(0.937, 0.357, 0.357), vec3f(0.36, 0.36, 0.39), params.grey);     // --bad, or dark grey
  return vec4f(mix(red, green, step(open, close)), max(body, wick));
}

// "How it works": the rows repeat about every 850 CSS pixels, so they keep their shape however tall the section is.
fn grey_rows(uv: vec2f) -> vec4f {
  let bg = vec3f(0.055, 0.055, 0.063);
  let tiles = max(1.0, round(params.height / 850.0));
  let v = uv.y * tiles + 0.45;               // shifted so that the nearest row passes behind the title
  let t = vec2f(uv.x * tiles, fract(v));     // candles() scales x by the whole canvas' aspect: bring it to one repeat's
  let seed = floor(v) * 29.0;
  var c = bg;
  let g = vec2f(t.x * params.aspect, v) * 14.0;
  c = c + vec3f(0.02) * step(0.975, max(abs(fract(g.x) - 0.5), abs(fract(g.y) - 0.5)) * 2.0);
  let far = candles(t, 70.0, 0.9, 11.0 + seed, 0.42, 0.50);
  let mid = candles(t, 44.0, 1.3, 47.0 + seed, 0.22, 0.60);
  let near = candles(t, 26.0, 1.8, 83.0 + seed, 0.02, 0.70);
  c = mix(c, far.rgb, far.a * 0.10);
  c = mix(c, mid.rgb, mid.a * 0.20);
  c = mix(c, near.rgb, near.a * 0.38);
  c = c + vec3f(0.55, 0.55, 0.58) * pow(uv.y, 3.0) * 0.10;
  // dark behind the title, 120 pixels down, and a fade into the screens before and after
  let y = uv.y * params.height;
  let p = vec2f((uv.x - 0.5) * params.aspect * params.height, y - 120.0) / 850.0;
  c = mix(bg, c, smoothstep(0.12, 0.75, length(p * vec2f(1.2, 2.6))));
  c = mix(bg, c, smoothstep(0.0, 90.0, min(y, params.height - y)));
  return vec4f(c, 1.0);
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  if (params.grey > 0.5) { return grey_rows(uv); }
  let bg = vec3f(0.055, 0.055, 0.063);       // #0e0e10
  var c = bg;
  // a faint grid, like a chart's
  let g = vec2f(uv.x * params.aspect, uv.y) * 14.0;
  c = c + vec3f(0.02) * step(0.975, max(abs(fract(g.x) - 0.5), abs(fract(g.y) - 0.5)) * 2.0);
  let far = candles(uv, 70.0, 0.9, 11.0, 0.42, 0.50);
  let mid = candles(uv, 44.0, 1.3, 47.0, 0.22, 0.60);
  let near = candles(uv, 26.0, 1.8, 83.0, 0.02, 0.70);
  c = mix(c, far.rgb, far.a * 0.10);
  c = mix(c, mid.rgb, mid.a * 0.20);
  c = mix(c, near.rgb, near.a * 0.38);
  // light from below, in the accent blue
  c = c + vec3f(0.302, 0.553, 1.0) * pow(uv.y, 3.0) * 0.16;
  // dark where the text sits, and towards the edges
  let p = (uv - vec2f(0.5, 0.48)) * vec2f(params.aspect, 1.0);
  c = mix(bg, c, smoothstep(0.12, 0.75, length(p * vec2f(0.75, 1.5))));
  c = mix(c, bg, smoothstep(0.5, 0.98, abs(uv.x - 0.5) * 2.0));
  c = mix(c, bg, smoothstep(0.9, 1.0, uv.y));
  c = mix(c, bg, smoothstep(0.0, 0.14, 0.14 - uv.y));
  return vec4f(c, 1.0);
}
