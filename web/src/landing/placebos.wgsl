// Test T4 in 3D: the 500 placebos of a real report (the same rule fired at random times), stacked by
// Sharpe ratio into a mound. The real rule is a red needle; the bar it had to clear is a white slab.
// The rule lands on the wrong side of the slab: "does not hold". Cubes fall in, staggered, with `appear`.

struct Scene {
  viewProjection: mat4x4f,
  time: f32,
  appear: f32,
  pad0: f32,
  pad1: f32,
}
@group(0) @binding(0) var<uniform> scene: Scene;

struct VertexIn {
  @location(0) local_position: vec3f,
  @location(1) local_normal: vec3f,
  @location(2) i_pos: vec4f,    // x, y, z of the box's base, kind (0 placebo, 1 the rule, 2 the bar to clear)
  @location(3) i_size: vec4f,   // x, y, z size, seed 0..1
}

struct VertexOut {
  @builtin(position) position: vec4f,
  @location(0) normal: vec3f,
  @location(1) color: vec3f,
  @location(2) top: f32,
}

@vertex fn vs_main(input: VertexIn) -> VertexOut {
  var out: VertexOut;
  let kind = input.i_pos.w;
  let seed = input.i_size.w;
  let t = clamp(scene.appear * 1.8 - seed * 0.8, 0.0, 1.0);
  let land = 1.0 - pow(1.0 - t, 3.0);
  if (t <= 0.0) {
    out.position = vec4f(2.0, 2.0, 2.0, 1.0);
    return out;
  }
  var size = input.i_size.xyz;
  if (kind > 0.5) {
    size.y = size.y * land;          // the needle and the slab grow instead of falling
  }
  let drop = select((1.0 - land) * 6.0, 0.0, kind > 0.5);
  let bob = sin(scene.time * 1.4 + seed * 40.0) * 0.015 * step(kind, 0.5);
  let world = input.i_pos.xyz + vec3f(0.0, drop + bob, 0.0) + input.local_position * size;
  out.position = scene.viewProjection * vec4f(world, 1.0);
  out.normal = input.local_normal;
  let placebo = mix(vec3f(0.12, 0.30, 0.95), vec3f(0.55, 0.80, 1.0), clamp(input.i_pos.y / 2.5, 0.0, 1.0));
  out.color = select(select(placebo, vec3f(4.0, 0.5, 0.35), kind > 0.5), vec3f(2.2, 2.3, 2.6), kind > 1.5);
  out.top = input.local_position.y;
  return out;
}

@fragment fn fs_main(in: VertexOut) -> @location(0) vec4f {
  let n = normalize(in.normal);
  let light = max(dot(n, normalize(vec3f(0.4, 0.9, 0.3))), 0.0) * 0.6 + 0.25;
  let rim = select(0.0, 1.0, n.y > 0.5);
  return vec4f(in.color * (light + rim * 0.9), 1.0);
}
