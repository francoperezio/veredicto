// Embers, drawing half (the simulation is embers-sim.wgsl). A compute pass moves the particles on the GPU; a draw expands each into a camera-facing quad
// with additive light. Red embers rise from where each dead pool stopped trading. When the 70/30 cut
// lights up, more and more of them are born on the cut instead and rise as blue light.

struct Particle {
  pos: vec3f,
  life: f32,
  vel: vec3f,
  kind: f32,   // 0 = from a dead pool (red), 1 = from the cut (blue)
}

struct View {
  viewProjection: mat4x4f,
  right: vec3f,
  size: f32,
  up: vec3f,
  fade: f32,
  survive: f32,
  vanish: f32,
  pad0: f32,
  pad1: f32,
}

@group(0) @binding(0) var<uniform> view: View;
@group(0) @binding(1) var<storage, read> drawn: array<Particle>;


struct VertexOut {
  @builtin(position) position: vec4f,
  @location(0) local: vec2f,
  @location(1) color: vec3f,
}

@vertex fn vs_main(@builtin(vertex_index) v: u32, @builtin(instance_index) n: u32) -> VertexOut {
  var quad = array<vec2f, 6>(vec2f(-1.0, -1.0), vec2f(1.0, -1.0), vec2f(-1.0, 1.0),
                             vec2f(-1.0, 1.0), vec2f(1.0, -1.0), vec2f(1.0, 1.0));
  let c = quad[v];
  let p = drawn[n];
  let fadeIn = smoothstep(0.0, 0.6, p.life) * smoothstep(5.5, 3.5, p.pos.y);
  // Red embers belong to the dead pools: they go out when the dead pools are sunk.
  let on = select(view.fade * (1.0 - smoothstep(0.0, 0.5, 1.0 - view.survive)), view.fade, p.kind > 0.5) * (1.0 - view.vanish);
  let s = view.size * (0.6 + 0.4 * fadeIn);
  let world = p.pos + (view.right * c.x + view.up * c.y) * s;
  var out: VertexOut;
  out.position = view.viewProjection * vec4f(world, 1.0);
  out.local = c;
  out.color = mix(vec3f(1.0, 0.28, 0.12), vec3f(0.4, 0.75, 1.0), p.kind) * fadeIn * on * 1.6;
  return out;
}

@fragment fn fs_main(in: VertexOut) -> @location(0) vec4f {
  let d = length(in.local);
  let a = pow(max(1.0 - d, 0.0), 2.5);
  if (a <= 0.001) {
    discard;
  }
  return vec4f(in.color * a, a);
}
