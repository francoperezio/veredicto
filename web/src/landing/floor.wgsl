// The floor under the landscape (a faint grid that fades into the dark) and the light curtain that
// stands on the 70/30 cut. Both are one quad drawn from vertex_index, no geometry.

struct Scene {
  viewProjection: mat4x4f,
  time: f32,
  grow: f32,
  survive: f32,
  split: f32,
  cutX: f32,     // world x of the cut
  vanish: f32,
  pad0: f32,
  pad1: f32,
}
@group(0) @binding(0) var<uniform> scene: Scene;

struct VertexOut {
  @builtin(position) position: vec4f,
  @location(0) world: vec3f,
  @location(1) uv: vec2f,
}

fn corner(i: u32) -> vec2f {
  var quad = array<vec2f, 6>(vec2f(-1.0, -1.0), vec2f(1.0, -1.0), vec2f(-1.0, 1.0),
                             vec2f(-1.0, 1.0), vec2f(1.0, -1.0), vec2f(1.0, 1.0));
  return quad[i];
}

@vertex fn vs_floor(@builtin(vertex_index) i: u32) -> VertexOut {
  let c = corner(i);
  let world = vec3f(c.x * 30.0, -0.002 - scene.vanish * 2.5, c.y * 30.0);
  var out: VertexOut;
  out.position = scene.viewProjection * vec4f(world, 1.0);
  out.world = world;
  out.uv = c;
  return out;
}

@fragment fn fs_floor(in: VertexOut) -> @location(0) vec4f {
  let p = in.world.xz / 0.7;
  let g = abs(fract(p - 0.5) - 0.5) / fwidth(p);
  let line = 1.0 - min(min(g.x, g.y), 1.0);
  let fade = exp(-length(in.world.xz) * 0.11);
  let c = vec3f(0.08, 0.14, 0.32) * line * fade * 0.9 + vec3f(0.02, 0.04, 0.10) * fade;
  return vec4f(c, 1.0);
}

@vertex fn vs_curtain(@builtin(vertex_index) i: u32) -> VertexOut {
  let c = corner(i);
  let world = vec3f(scene.cutX, (c.y * 0.5 + 0.5) * 5.0 * scene.split, c.x * 10.6);
  var out: VertexOut;
  out.position = scene.viewProjection * vec4f(world, 1.0);
  out.world = world;
  out.uv = c * 0.5 + 0.5;
  return out;
}

@fragment fn fs_curtain(in: VertexOut) -> @location(0) vec4f {
  let up = 1.0 - in.uv.y;
  let streak = 0.6 + 0.4 * sin(in.uv.x * 140.0 + scene.time * 2.0) * sin(in.uv.x * 37.0 - scene.time);
  let edge = smoothstep(0.0, 0.08, in.uv.x) * smoothstep(1.0, 0.92, in.uv.x);
  let a = pow(up, 2.2) * streak * edge * scene.split * (1.0 - scene.vanish);
  return vec4f(vec3f(0.45, 0.75, 1.0) * a * 1.1, a);
}
