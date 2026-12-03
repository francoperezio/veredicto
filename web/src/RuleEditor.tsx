import { useEffect, useRef, useState } from "react";
import { ApiError, DataStatus, FieldError, Rule, RuleCard, api } from "./api";
import { ScopeLine } from "./cards";

const OPERATORS = [">", ">=", "<", "<="];
const PARAM_DEFAULTS: Record<string, Record<string, number>> = {
  ma_cross: { fast: 7, slow: 25 },
  macd: { fast: 12, slow: 26, signal: 9 },
  bollinger: { deviations: 2 },
};

export function blankRule(status: DataStatus): Rule {
  return {
    name: "My rule",
    timeframe: "1h",
    universe: { dexes: status.dexes, min_volume_24h_usd: 5000, min_pool_age_hours: 24, period: { from: status.from.slice(0, 10), to: status.to.slice(0, 10) } },
    entry: { logic: "all", conditions: [{ indicator: "volume_ratio", window: 24, operator: ">", value: 3 }] },
    exit: { max_bars: 24, stop_loss_pct: 8, take_profit_pct: 15 },
    sizing: { notional_usd: 200, max_open_positions: 5, max_pct_bar_volume: 5, cooldown_bars: 6 },
    assumptions: [],
    original_text: "",
  };
}

const shown = (v: unknown): string =>
  v === null ? "none" : Array.isArray(v) ? `all ${v.length}` : typeof v === "object" ? Object.values(v as object).join(" to ") : String(v);

function Num({ label, value, onChange, error, optional, id }: { label: string; value: number | null | undefined; onChange: (v: number | null) => void; error?: string; optional?: boolean; id: string }) {
  return (
    <label className={error ? "field invalid" : "field"}>
      <span>{label}{optional && <em> optional</em>}</span>
      <input id={id} type="number" step="any" value={value ?? ""} aria-invalid={!!error}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />
      {error && <small role="alert">{error}</small>}
    </label>
  );
}

export function RuleEditor({ initial, status, onConfirm, onCancel, changed = [] }: { initial: Rule; status: DataStatus; onConfirm: (r: Rule) => Promise<void>; onCancel?: () => void; changed?: string[] }) {
  const [rule, setRule] = useState<Rule>(initial);
  const [card, setCard] = useState<RuleCard | null>(null);
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [pending, setPending] = useState(true);
  const [accepted, setAccepted] = useState<Set<number>>(new Set());
  const [json, setJson] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    const mine = ++seq.current;
    setPending(true);
    const t = setTimeout(async () => {
      try {
        const c = await api.validate(rule);
        if (mine === seq.current) { setCard(c); setErrors([]); }
      } catch (e) {
        if (mine === seq.current) { setCard(null); setErrors(e instanceof ApiError && e.errors.length ? e.errors : [{ field: "rule", message: String((e as Error).message) }]); }
      } finally {
        if (mine === seq.current) setPending(false);
      }
    }, 120);
    return () => clearTimeout(t);
  }, [rule]);

  const err = (field: string) => errors.find((e) => e.field === field || e.field.startsWith(field + "."))?.message;
  const set = (patch: Partial<Rule>) => setRule({ ...rule, ...patch });
  const setCond = (i: number, patch: object) =>
    set({ entry: { ...rule.entry, conditions: rule.entry.conditions.map((c, k) => (k === i ? { ...c, ...patch } : c)) } });
  const assumptions = rule.assumptions ?? [];
  const waiting = assumptions.length - accepted.size;
  const canConfirm = !pending && errors.length === 0 && waiting === 0 && !saving;

  return (
    <section className="card editor" aria-label="Rule editor">
      <header>
        <h2>Rule</h2>
        <div className="row">
          <button type="button" className="ghost" onClick={() => setJson(json === null ? JSON.stringify(rule, null, 2) : null)}>{json === null ? "Paste JSON" : "Back to fields"}</button>
          {onCancel && <button type="button" className="ghost" onClick={onCancel}>Cancel</button>}
        </div>
      </header>

      {rule.original_text && <blockquote id="original-text">{rule.original_text}</blockquote>}
      {changed.length > 0 && <p className="changed" id="changed-fields">Changed by your order: {changed.map((c) => <code key={c}>{c}</code>)}</p>}

      {json !== null ? (
        <div>
          <textarea className="json" rows={16} value={json} onChange={(e) => setJson(e.target.value)} aria-label="Rule as JSON" />
          <button type="button" onClick={() => { try { setRule(JSON.parse(json)); setAccepted(new Set()); setJson(null); } catch { setErrors([{ field: "rule", message: "That is not valid JSON" }]); } }}>Load this JSON</button>
        </div>
      ) : (
        <>
          <div className="grid">
            <label className="field wide"><span>Name</span><input id="f-name" value={rule.name} onChange={(e) => set({ name: e.target.value })} />{err("name") && <small role="alert">{err("name")}</small>}</label>
            <label className={err("timeframe") ? "field invalid" : "field"}><span>Bar size</span>
              <select id="f-timeframe" value={rule.timeframe} onChange={(e) => set({ timeframe: e.target.value })}>
                {status.timeframes.map((t) => <option key={t}>{t}</option>)}
              </select>{err("timeframe") && <small role="alert">{err("timeframe")}</small>}
            </label>
            <label className="field"><span>From</span><input id="f-from" type="date" value={rule.universe.period.from} onChange={(e) => set({ universe: { ...rule.universe, period: { ...rule.universe.period, from: e.target.value } } })} /></label>
            <label className="field"><span>To</span><input id="f-to" type="date" value={rule.universe.period.to} onChange={(e) => set({ universe: { ...rule.universe, period: { ...rule.universe.period, to: e.target.value } } })} /></label>
            <Num id="f-minvol" label="Min 24h volume, USD" value={rule.universe.min_volume_24h_usd} error={err("universe.min_volume_24h_usd")} onChange={(v) => set({ universe: { ...rule.universe, min_volume_24h_usd: v ?? 0 } })} />
            <Num id="f-minage" label="Min pool age, hours" value={rule.universe.min_pool_age_hours} error={err("universe.min_pool_age_hours")} onChange={(v) => set({ universe: { ...rule.universe, min_pool_age_hours: v ?? 0 } })} />
          </div>
          {err("universe.period") && <p className="error" role="alert">{err("universe.period")}</p>}

          <fieldset>
            <legend>Pools from</legend>
            <div className="chips">
              {status.dexes.map((d) => (
                <label key={d} className="chip"><input type="checkbox" checked={rule.universe.dexes.includes(d)}
                  onChange={(e) => set({ universe: { ...rule.universe, dexes: e.target.checked ? [...rule.universe.dexes, d] : rule.universe.dexes.filter((x) => x !== d) } })} />{d}</label>
              ))}
            </div>
            {err("universe.dexes") && <p className="error" role="alert">{err("universe.dexes")}</p>}
            <p className="hint">Dead pools are always included.</p>
          </fieldset>

          <fieldset>
            <legend>Buy when
              <select aria-label="Logic" value={rule.entry.logic} onChange={(e) => set({ entry: { ...rule.entry, logic: e.target.value } })}>
                <option value="all">all of these hold</option><option value="any">any of these holds</option>
              </select>
            </legend>
            {rule.entry.conditions.map((c, i) => (
              <div className="cond" key={i}>
                <select aria-label="Indicator" value={c.indicator} onChange={(e) => setCond(i, { indicator: e.target.value, params: PARAM_DEFAULTS[e.target.value] ?? null })}>
                  {status.indicators.map((x) => <option key={x}>{x}</option>)}
                </select>
                <label>over<input aria-label="Window" type="number" min={1} value={c.window} onChange={(e) => setCond(i, { window: Number(e.target.value) })} />bars</label>
                <select aria-label="Operator" value={c.operator} onChange={(e) => setCond(i, { operator: e.target.value })}>{OPERATORS.map((o) => <option key={o}>{o}</option>)}</select>
                <input aria-label="Value" type="number" step="any" value={c.value} onChange={(e) => setCond(i, { value: Number(e.target.value) })} />
                {rule.entry.conditions.length > 1 && <button type="button" className="ghost" aria-label="Remove condition" onClick={() => set({ entry: { ...rule.entry, conditions: rule.entry.conditions.filter((_, k) => k !== i) } })}>Remove</button>}
              </div>
            ))}
            {err("entry") && <p className="error" role="alert">{err("entry")}</p>}
            <button type="button" className="ghost" onClick={() => set({ entry: { ...rule.entry, conditions: [...rule.entry.conditions, { indicator: "return", window: 4, operator: ">", value: 0.05 }] } })}>Add condition</button>
          </fieldset>

          <fieldset>
            <legend>Sell</legend>
            <div className="grid">
              <Num id="f-maxbars" label="After bars" value={rule.exit.max_bars} error={err("exit.max_bars")} onChange={(v) => set({ exit: { ...rule.exit, max_bars: v ?? 0 } })} />
              <Num id="f-stop" label="Stop loss, %" optional value={rule.exit.stop_loss_pct} error={err("exit.stop_loss_pct")} onChange={(v) => set({ exit: { ...rule.exit, stop_loss_pct: v } })} />
              <Num id="f-take" label="Take profit, %" optional value={rule.exit.take_profit_pct} error={err("exit.take_profit_pct")} onChange={(v) => set({ exit: { ...rule.exit, take_profit_pct: v } })} />
              <Num id="f-trail" label="Trailing stop, %" optional value={rule.exit.trailing_stop_pct} error={err("exit.trailing_stop_pct")} onChange={(v) => set({ exit: { ...rule.exit, trailing_stop_pct: v } })} />
            </div>
          </fieldset>

          <fieldset>
            <legend>Size</legend>
            <div className="grid">
              <Num id="f-notional" label="USD per trade" value={rule.sizing.notional_usd} error={err("sizing.notional_usd")} onChange={(v) => set({ sizing: { ...rule.sizing, notional_usd: v ?? 0 } })} />
              <Num id="f-maxpos" label="Max open positions" value={rule.sizing.max_open_positions} error={err("sizing.max_open_positions")} onChange={(v) => set({ sizing: { ...rule.sizing, max_open_positions: v ?? 0 } })} />
              <Num id="f-maxpct" label="Max % of bar volume" value={rule.sizing.max_pct_bar_volume} error={err("sizing.max_pct_bar_volume")} onChange={(v) => set({ sizing: { ...rule.sizing, max_pct_bar_volume: v ?? 0 } })} />
              <Num id="f-cooldown" label="Cooldown, bars" value={rule.sizing.cooldown_bars} error={err("sizing.cooldown_bars")} onChange={(v) => set({ sizing: { ...rule.sizing, cooldown_bars: v ?? 0 } })} />
            </div>
          </fieldset>
        </>
      )}

      {assumptions.length > 0 && (
        <fieldset className="assumptions">
          <legend>Assumptions to accept</legend>
          <p className="hint">You did not state these. Each one is a default the tool filled in; change the field above if it is not what you meant.</p>
          {waiting > 0 && <button type="button" id="accept-all" onClick={() => setAccepted(new Set(assumptions.map((_, i) => i)))}>Accept all {assumptions.length}</button>}
          {assumptions.map((a, i) => (
            <label key={i} className="assumption">
              <input type="checkbox" checked={accepted.has(i)} onChange={(e) => { const n = new Set(accepted); e.target.checked ? n.add(i) : n.delete(i); setAccepted(n); }} />
              <span><code>{a.field}</code> = <strong>{shown(a.value)}</strong>. {a.reason}</span>
            </label>
          ))}
        </fieldset>
      )}

      <footer>
        <div className="summary" aria-live="polite">
          {errors.map((e, i) => <p key={i} className="error">{e.field}: {e.message}</p>)}
          {card && <><p className="plain">{card.plain_text}</p><ScopeLine scope={card.scope} /></>}
          {errors.length === 0 && waiting > 0 && <p className="hint">Accept {waiting} assumption{waiting > 1 ? "s" : ""} to confirm.</p>}
        </div>
        <button type="button" className="primary" id="confirm-rule" disabled={!canConfirm}
          onClick={async () => { setSaving(true); try { await onConfirm(rule); } catch (e) { setErrors(e instanceof ApiError && e.errors.length ? e.errors : [{ field: "rule", message: (e as Error).message }]); } finally { setSaving(false); } }}>
          Confirm rule
        </button>
      </footer>
    </section>
  );
}
