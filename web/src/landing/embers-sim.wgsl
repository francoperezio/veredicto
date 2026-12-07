// Embers, simulation half (the draw is embers.wgsl). A compute pass moves the particles on the GPU; a draw expands each into a camera-facing quad
// with additive light. Red embers rise from where each dead pool stopped trading. When the 70/30 cut
// lights up, more and more of them are born on the cut instead and rise as blue light.

struct Particle {
  pos: vec3f,
  life: f32,
  vel: vec3f,
  kind: f32,   // 0 = from a dead pool (red), 1 = from the cut (blue)
}

struct Sim {
  time: f32,
  dt: f32,
  split: f32,
  survive: f32,
  vanish: f32,
  cutX: f32,
  count: f32,
  graves: f32,  // how many entries of `graves` are valid
}

@group(0) @binding(0) var<storage, read_write> particles: array<Particle>;
@group(0) @binding(1) var<storage, read> graves: array<vec4f>;   // x, z of the last trade of each dead pool
@group(0) @binding(2) var<uniform> sim: Sim;

fn hash(n: f32) -> f32 {
  return fract(sin(n * 12.9898 + 78.233) * 43758.5453);
}

@compute @workgroup_size(64) fn cs_main(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x;
  if (f32(i) >= sim.count) {
    return;
  }
  var p = particles[i];
  p.life = p.life - sim.dt;
  if (p.life <= 0.0) {
    let s = f32(i) * 1.618 + sim.time * 7.31;
    if (hash(s) < sim.split * 0.6) {
      p.kind = 1.0;
      p.pos = vec3f(sim.cutX + (hash(s + 1.0) - 0.5) * 0.12, hash(s + 2.0) * 0.4, (hash(s + 3.0) - 0.5) * 21.0);
      p.vel = vec3f(0.0, 0.6 + hash(s + 4.0) * 1.4, 0.0);
    } else {
      p.kind = 0.0;
      let g = graves[u32(hash(s + 5.0) * sim.graves) % u32(max(sim.graves, 1.0))];
      p.pos = vec3f(g.x + (hash(s + 6.0) - 0.5) * 0.12, 0.05, g.y + (hash(s + 7.0) - 0.5) * 0.05);
      p.vel = vec3f((hash(s + 8.0) - 0.5) * 0.2, 0.35 + hash(s + 9.0) * 0.9, (hash(s + 10.0) - 0.5) * 0.2);
    }
    p.life = 1.5 + hash(s + 11.0) * 3.5;
  }
  let swirl = vec3f(sin(p.pos.y * 2.1 + sim.time + f32(i)), 0.0, cos(p.pos.y * 1.7 - sim.time * 0.8 + f32(i) * 0.3));
  p.vel = p.vel + swirl * 0.25 * sim.dt;
  p.pos = p.pos + p.vel * sim.dt;
  particles[i] = p;
}

