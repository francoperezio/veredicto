// One colour per study, picked from its id, so the same study looks the same everywhere.
const PALETTE = ["#f2367a", "#2f7bf5", "#f26b2a", "#8b5cf6", "#22c55e", "#a0623a", "#14b8a6", "#ef4444"];

export function colorOf(id: string): string {
  let h = 2166136261;   // FNV-1a: spreads short ids across the palette better than a plain sum
  for (const ch of id) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return PALETTE[h % PALETTE.length];
}

export function Avatar({ id, size = 36, color }: { id: string; size?: number; color?: string }) {
  const c = color ?? colorOf(id);
  const look = (id.charCodeAt(id.length - 1) % 3) - 1;   // eyes looking left, ahead or right
  return (
    <svg className="avatar" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true">
      <circle cx="20" cy="20" r="19" fill={c} />
      {[14, 26].map((x) => (
        <g key={x}>
          <ellipse cx={x} cy="18" rx="5" ry="6" fill="#fff" />
          <circle cx={x + look * 1.6} cy="19" r="2.6" fill="#111" />
        </g>
      ))}
    </svg>
  );
}
