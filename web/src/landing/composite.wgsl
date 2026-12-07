// Final pass: the HDR scene plus two bloom levels, ACES tone mapping, a vignette, fine grain, and a fade
// to the app's background colour (the intro, and the dive into the app).

struct Params {
  bloom: f32,
  exposure: f32,
  fade: f32,     // 0 shows the scene, 1 is the plain background
  time: f32,
  aspect: f32,
  pad0: f32,
  pad1: f32,
  pad2: f32,
}

@group(0) @binding(0) var scene: texture_2d<f32>;
@group(0) @binding(1) var bloomNear: texture_2d<f32>;
@group(0) @binding(2) var bloomFar: texture_2d<f32>;
@group(0) @binding(3) var samp: sampler;
@group(0) @binding(4) var<uniform> params: Params;

fn aces(x: vec3f) -> vec3f {
  return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), vec3f(0.0), vec3f(1.0));
}

@fragment fn fs_main(@location(0) uv: vec2f) -> @location(0) vec4f {
  let base = textureSampleLevel(scene, samp, uv, 0.0).rgb;
  let near = textureSampleLevel(bloomNear, samp, uv, 0.0).rgb;
  let far = textureSampleLevel(bloomFar, samp, uv, 0.0).rgb;
  var c = aces((base + near * params.bloom + far * params.bloom * 1.3) * params.exposure);
  let p = (uv - 0.5) * vec2f(params.aspect, 1.0);
  c = c * (1.0 - smoothstep(0.45, 1.25, length(p)) * 0.75);
  let grain = fract(sin(dot(uv * 1000.0 + params.time, vec2f(12.9898, 78.233))) * 43758.5453) - 0.5;
  c = c + grain * 0.025;
  let bg = vec3f(0.055, 0.055, 0.063);     // #0e0e10, the app background
  return vec4f(mix(c, bg, params.fade), 1.0);
}
