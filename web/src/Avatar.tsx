// One colour per study, picked from its id, so the same study looks the same everywhere.
const PALETTE = ["#f2367a", "#2f7bf5", "#f26b2a", "#8b5cf6", "#22c55e", "#a0623a", "#14b8a6", "#ef4444"];

export function colorOf(id: string): string {
  let h = 2166136261;   // FNV-1a: spreads short ids across the palette better than a plain sum
  for (const ch of id) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return PALETTE[h % PALETTE.length];
}

// A bull or a bear per study, picked from its id. It flips like a coin now and then and drifts through the colours.
export function Avatar({ id, size = 36, color }: { id: string; size?: number; color?: string }) {
  const c = color ?? colorOf(id);
  const n = id.charCodeAt(id.length - 1) || 0, ink = "#111";
  return (
    <svg className="avatar" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" style={{ animationDelay: `-${n % 7}s, -${n % 12}s` }}>
      <circle cx="20" cy="20" r="19" fill={c} />
      {n % 2 ? (
        <g fill="#fff">{/* bull */}
          <path d="M13 15C7 14 5 9 7 5c1 4 4 6 8 6zM27 15c6-1 8-6 6-10-1 4-4 6-8 6z" />
          <path d="M12 13h16l-2 14c-1 5-11 5-12 0z" />
          <ellipse cx="20" cy="27.5" rx="5.5" ry="3.6" fill={c} opacity=".35" />
          <circle cx="15.5" cy="18.5" r="1.6" fill={ink} /><circle cx="24.5" cy="18.5" r="1.6" fill={ink} />
          <circle cx="18" cy="27.5" r="1" fill={ink} /><circle cx="22" cy="27.5" r="1" fill={ink} />
        </g>
      ) : (
        <g fill="#fff">{/* bear */}
          <circle cx="10.5" cy="12" r="5" /><circle cx="29.5" cy="12" r="5" />
          <circle cx="20" cy="22" r="12.5" />
          <ellipse cx="20" cy="26" rx="5.5" ry="4.2" fill={c} opacity=".35" />
          <circle cx="15" cy="19.5" r="1.6" fill={ink} /><circle cx="25" cy="19.5" r="1.6" fill={ink} />
          <ellipse cx="20" cy="24.5" rx="2.2" ry="1.6" fill={ink} />
        </g>
      )}
    </svg>
  );
}
