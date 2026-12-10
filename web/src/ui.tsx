// Shared pieces, shapes taken from the Starr kit; colours come only from the tokens in style.css.
import { ReactNode, useState } from "react";
import { GlassAccordion, GlassAccordionContent, GlassAccordionItem, GlassAccordionList, GlassAccordionTrigger } from "@/components/liquid-glass/glass-accordion";
import { GlassButton, GlassTabs, type GlassButtonProps } from "@/components/liquid-glass";
import { GlassDateReel } from "@/components/liquid-glass/glass-date-reel";
import { GlassInput, type GlassInputProps } from "@/components/liquid-glass/glass-input";
import { GlassPopover, GlassPopoverContent, GlassPopoverTitle, GlassPopoverTrigger } from "@/components/liquid-glass/glass-popover";
import { GlassSelect, type GlassSelectProps } from "@/components/liquid-glass/glass-select";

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

// `underline`: views that can all be closed (the report). `glass`: one of N, the selection travels as a lens.
export function Tabs<T extends string>({ items, value, onChange, variant = "underline", size = "md", id, label }:
  { items: readonly (readonly [T, string])[]; value: T | null; onChange: (v: T) => void; variant?: "underline" | "glass"; size?: "sm" | "md" | "lg"; id?: string; label: string }) {
  if (variant === "glass")
    return <GlassTabs aria-label={label} size={size} value={value} onValueChange={onChange} options={items.map(([v, name]) => ({ value: v, label: name }))}
      className="bg-[var(--panel)] text-[var(--muted)]" highlightClassName="bg-[var(--raised)] text-[var(--ink)]" />;
  return (
    <nav className="tabs tabs--underline" id={id} aria-label={label}>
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


// A text or number field on tinted glass, the colour of the page behind the panels.
export const Input = ({ className = "", ...rest }: GlassInputProps) =>
  <GlassInput size="lg" material="tinted" clearable={false} className={`bg-[var(--bg)] ${className}`} {...rest} />;

// A number field. It keeps the text as typed ("0." on the way to "0.5") and reports the number, null when empty.
export function NumInput({ value, onChange, ...rest }: Omit<GlassInputProps, "value" | "onValueChange" | "onChange" | "type"> & { value: number | null | undefined; onChange: (v: number | null) => void }) {
  const [text, setText] = useState(value == null ? "" : String(value));
  const shown = (text === "" ? null : Number(text)) === (value ?? null) ? text : value == null ? "" : String(value);
  return <Input type="number" step="any" value={shown} onValueChange={(v) => { setText(v); onChange(v === "" ? null : Number(v)); }} {...rest} />;
}

// A select whose label is read out but not drawn: the form around it draws its own.
export const Select = ({ label, className = "", ...rest }: Omit<GlassSelectProps, "label"> & { label: string }) =>
  <GlassSelect label={<span className="sr">{label}</span>} className={`!gap-0 ${className}`} {...rest} />;

// A date as YYYY-MM-DD. The wheels are taller than a form row, so they open from a button.
export function DateField({ id, label, value, onChange, clearable }: { id: string; label: string; value: string; onChange: (v: string) => void; clearable?: boolean }) {
  return (
    <GlassPopover>
      <GlassPopoverTrigger id={id} aria-label={`${label}: ${value || "any"}`} className="w-full">{value || "Any"}</GlassPopoverTrigger>
      <GlassPopoverContent>
        <GlassPopoverTitle className="sr">{label}</GlassPopoverTitle>
        <GlassDateReel mode="date" aria-label={label} value={value || null} onValueChange={(v) => onChange(v ?? "")} />
        {clearable && value && <button type="button" className="ghost" onClick={() => onChange("")}>Clear</button>}
      </GlassPopoverContent>
    </GlassPopover>
  );
}

// One thing that opens: a title, and under it what it hides.
export const Disclosure = ({ title, children, className = "" }: { title: ReactNode; children: ReactNode; className?: string }) => (
  <GlassAccordion variant="tiles" collapsible className={className}>
    <GlassAccordionList>
      <GlassAccordionItem value="it">
        <GlassAccordionTrigger>{title}</GlassAccordionTrigger>
        <GlassAccordionContent>{children}</GlassAccordionContent>
      </GlassAccordionItem>
    </GlassAccordionList>
  </GlassAccordion>
);
