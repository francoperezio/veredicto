// Shared pieces, shapes taken from the Starr kit; colours come only from the tokens in style.css.
import { ReactNode } from "react";
import { GlassButton, type GlassButtonProps } from "@/components/liquid-glass";

// The app's two button looks on tinted glass. The only place that knows their colours.
const LOOK = { primary: "bg-[var(--accent)] text-white", default: "bg-[var(--raised)] text-[var(--ink)]" } as const;
export function Button({ variant = "default", className = "", ...rest }: GlassButtonProps & { variant?: keyof typeof LOOK }) {
  return <GlassButton material="tinted" className={`${LOOK[variant]} ${className}`} {...rest} />;
}


export function Topbar({ crumbs, note, action }: { crumbs: { label: string; href?: string }[]; note?: string; action?: ReactNode }) {
  return (
    <header className="topbar">
      <nav className="crumbs" aria-label="Breadcrumbs">
        {crumbs.map((c, i) => <span key={c.label}>{i > 0 && <i aria-hidden="true">/</i>}{c.href ? <a href={c.href}>{c.label}</a> : <b>{c.label}</b>}</span>)}
      </nav>
      {note && <span className="topbar__note">{note}</span>}
      {action}
    </header>
  );
}

export function Stat({ label, value, unit, caption, size = "md", tone }: { label: string; value: ReactNode; unit?: string; caption?: ReactNode; size?: "xl" | "md" | "sm"; tone?: "up" | "down" }) {
  return (
    <div className={`stat stat--${size}`}>
      <span className="stat__label">{label}</span>
      <span className={`stat__value${tone ? " " + tone : ""}`}>{value}{unit && <small>{unit}</small>}</span>
      {caption && <span className="stat__caption">{caption}</span>}
    </div>
  );
}

export const StatRow = ({ children, id }: { children: ReactNode; id?: string }) => <div className="stat-row" id={id}>{children}</div>;

export function SectionHeader({ title, meta, as: H = "h3" }: { title: ReactNode; meta?: ReactNode; as?: "h2" | "h3" }) {
  return <header className="section-head"><H>{title}</H>{meta && <span>{meta}</span>}</header>;
}

export function Tabs<T extends string>({ items, value, onChange, variant = "underline", id, label }:
  { items: readonly (readonly [T, string])[]; value: T | null; onChange: (v: T) => void; variant?: "underline" | "pill"; id?: string; label: string }) {
  return (
    <nav className={`tabs tabs--${variant}`} id={id} aria-label={label}>
      {items.map(([v, name]) => (
        <button key={v} type="button" id={id ? `tab-${v}` : undefined} aria-pressed={value === v} className={value === v ? "is-active" : ""} onClick={() => onChange(v)}>{name}</button>
      ))}
    </nav>
  );
}

export function SearchField({ id, value, onChange, placeholder, label }: { id: string; value: string; onChange: (v: string) => void; placeholder: string; label: string }) {
  return (
    <label className="search" htmlFor={id}>
      <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" stroke="currentColor" strokeWidth="1.6" fill="none" /><path d="m13 13 4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
      <span className="sr">{label}</span>
      <input id={id} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} autoComplete="off" spellCheck={false} />
    </label>
  );
}

export const KV = ({ rows, id }: { rows: [ReactNode, ReactNode][]; id?: string }) => (
  <dl className="kv" id={id}>{rows.map(([k, v], i) => <div key={i}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
);

export const Arrow = () => <svg className="arrow" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M4 10h12M11 5l5 5-5 5" stroke="currentColor" strokeWidth="1.6" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>;
