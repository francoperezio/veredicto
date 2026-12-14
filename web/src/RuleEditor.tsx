import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, DataStatus, FieldError, Rule, RuleCard, api } from "./api";
import { ScopeLine } from "./cards";
import { ConditionViz, SellViz, SizeViz, conditionText } from "./RuleViz";
import meteora from "./dex/meteora.svg";
import orca from "./dex/orca.png";
import pump from "./dex/pump.png";
import raydium from "./dex/raydium.png";

const OPERATORS: Record<string, string> = { ">": "is above", ">=": "is at least", "<": "is below", "<=": "is at most" };
// Labels only: the ids are what travels. An id missing here shows as it is.
const INDICATORS: Record<string, string> = {
  return: "Price change", volume_ratio: "Volume vs its average", range_pct: "Bar range", drawdown_from_high: "Drop from the high",
  volatility: "Volatility", volume_usd_window: "Volume in USD", age_bars: "Pool age in bars", rsi: "RSI", ma_cross: "Moving average cross",
  macd: "MACD", bollinger: "Bollinger band",
};
const FIELDS: Record<string, string> = {
  timeframe: "Bar size", "universe.dexes": "Pools from", "universe.period": "Period", "universe.min_volume_24h_usd": "Min 24h volume, USD",
  "universe.min_pool_age_hours": "Min pool age, hours", "universe.max_pool_age_hours": "Max pool age, hours", "entry.logic": "Buy when",
  "exit.max_bars": "Sell after bars", "exit.stop_loss_pct": "Stop loss, %", "exit.take_profit_pct": "Take profit, %", "exit.trailing_stop_pct": "Trailing stop, %",
  "sizing.notional_usd": "USD per trade", "sizing.max_open_positions": "Max open positions", "sizing.max_pct_bar_volume": "Max % of bar volume", "sizing.cooldown_bars": "Wait after a sell, bars",
};
const fieldLabel = (f: string) => FIELDS[f] ?? f.replace(/^entry\.conditions\.(\d+)\.(?:params\.)?(\w+)$/, (_, i, k) => `Condition ${Number(i) + 1}, ${k}`);
// The editor is a walk of five steps. Each one, once continued, stays as a one-line stamp that opens again on click.
const STEPS = ["Setup", "Buy when", "Sell", "Size", "Summary"];
const LAST = STEPS.length - 1;
const stepOf = (field: string) => (field.startsWith("entry") ? 1 : field.startsWith("exit") ? 2 : field.startsWith("sizing") ? 3 : field === "rule" ? LAST : 0);
// The translator lists every value it filled in. Two kinds of those are not choices and are not asked about:
// optional fields it left empty (no stop loss: nothing was filled), and the data's own scope (all the venues, the whole period).
const isChoice = (a: { field: string; value?: unknown }) => a.value !== null && a.value !== undefined && a.field !== "universe.period" && a.field !== "universe.dexes";
const usd = (n: number) => `$${n.toLocaleString("en-US")}`;
const LOGOS: Record<string, string> = { raydium, orca, meteora, pump };
const brand = (dex: string) => dex.split("-")[0].replace(/^pumpswap$/, "pump");
const TIPS = {
  minvol: "A pool counts at a bar only if it traded at least this much, in USD, over the 24 hours before it. Thinner pools are skipped at that bar.",
  minage: "A pool counts only once it has existed this many hours. 24 skips a pool's first day.",
  dexes: "Venues whose pools the rule looks at. Dead pools are always included.",
  trailing: "A stop that follows the price up. It sits this many percent under the highest price the trade has reached, and it never moves down. When the price falls that far from its peak, the trade closes. With 10, a trade that rose 30% closes if it falls back to about +17%.",
  maxpct: "A buy takes at most this share of what the pool traded in the bar before it, the last one known when the order goes out. After a thin bar the buy shrinks to fit.",
  cooldown: "After the rule sells a pool, it skips that same pool for this many bars, even if the buy conditions hold again. It keeps the rule from jumping back into a pool it just left. 0 allows a new buy on the next bar.",
};

const getAt = (o: any, path: string): unknown => path.split(".").reduce((n, k) => n?.[k], o);
export function setAt(o: any, path: string, v: unknown): any {
  const [k, ...rest] = path.split(".");
  const copy: any = Array.isArray(o) ? [...o] : { ...o };
  copy[k] = rest.length ? setAt(o?.[k], rest.join("."), v) : v;
  return copy;
}
const hint = (indicator: string, value: number) =>
  indicator === "return" ? `= ${+(value * 100).toFixed(4)}%` : indicator === "volume_ratio" ? "× avg" : "";

const Tip = ({ text }: { text: string }) => <i className="tip" tabIndex={0} role="note" aria-label={text} data-tip={text}>i</i>;
const DexIcon = ({ dex }: { dex: string }) => LOGOS[brand(dex)]
  ? <img className="dex-icon" src={LOGOS[brand(dex)]} alt="" width={20} height={20} />
  : <span className="dex-icon" aria-hidden="true">{dex[0].toUpperCase()}</span>;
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
  v === null ? "none" : Array.isArray(v) ? `${v.length} venues` : typeof v === "object" ? Object.values(v as object).join(" to ") : String(v);

function Num({ label, value, onChange, error, optional, id, tip }: { label: string; value: number | null | undefined; onChange: (v: number | null) => void; error?: string; optional?: boolean; id: string; tip?: string }) {
  return (
    <label className={error ? "field invalid" : "field"}>
      <span>{label}{optional && <em> optional</em>}{tip && <Tip text={tip} />}</span>
      <input id={id} type="number" step="any" value={value ?? ""} aria-invalid={!!error}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />
      {error && <small role="alert">{error}</small>}
    </label>
  );
}

/** `review` opens an already confirmed rule on its summary, every step stamped; a new rule starts at the first step. */
export function RuleEditor({ initial, status, onConfirm, onCancel, onChange, changed = [], review = false, openAt }: { initial: Rule; status: DataStatus; onConfirm: (r: Rule) => Promise<void>; onCancel?: () => void; onChange?: (r: Rule) => void; changed?: string[]; review?: boolean; openAt?: number | null }) {
  const [rule, setRule] = useState<Rule>(initial);
  const [card, setCard] = useState<RuleCard | null>(null);
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [pending, setPending] = useState(true);
  const first = openAt ?? (changed.length ? Math.min(...changed.map(stepOf)) : review ? LAST : 0);   // an order that changed a field opens on that field's step
  const [open, setOpen] = useState(first);
  const [reached, setReached] = useState(review ? LAST : first);
  const here = useRef<HTMLElement>(null), moved = useRef(false);
  useEffect(() => {   // a step that opens is read from its first line
    if (moved.current) here.current?.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    moved.current = true;
  }, [open]);
  const dexes = useRef<HTMLDetailsElement>(null);

  useEffect(() => {   // the venue list closes on a click outside it and on Escape
    const close = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !dexes.current?.contains(e.target as Node)) dexes.current?.removeAttribute("open"); };
    document.addEventListener("pointerdown", close); document.addEventListener("keydown", close);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", close); };
  }, []);
  const [json, setJson] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    const mine = ++seq.current;
    onChange?.(rule);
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
  const choices = (rule.assumptions ?? []).filter(isChoice);
  const picked = rule.universe.dexes;
  const setDexes = (d: string[]) => set({ universe: { ...rule.universe, dexes: d } });
  const mine = (i: number) => choices.filter((a) => stepOf(a.field) === i);
  const wrong = (i: number) => errors.filter((e) => stepOf(e.field) === i);
  const next = (i: number) => { setReached(Math.max(reached, i + 1)); setOpen(reached === LAST ? LAST : i + 1); };
  const x = rule.exit, z = rule.sizing, unset = [x.stop_loss_pct == null && "stop loss", x.take_profit_pct == null && "take profit", x.trailing_stop_pct == null && "trailing stop"].filter(Boolean);
  const stamps = [
    `${rule.name} · ${rule.timeframe} bars · ${rule.universe.period.from} to ${rule.universe.period.to} · ${picked.length} venue${picked.length === 1 ? "" : "s"} · min ${usd(rule.universe.min_volume_24h_usd)} a day`,
    rule.entry.conditions.map(conditionText).join(rule.entry.logic === "all" ? " AND " : " OR "),
    [`after ${x.max_bars} bars`, x.take_profit_pct != null && `at +${x.take_profit_pct}%`, x.stop_loss_pct != null && `at −${x.stop_loss_pct}%`, x.trailing_stop_pct != null && `${x.trailing_stop_pct}% under the high`].filter(Boolean).join(", "),
    `${usd(z.notional_usd)} per trade · up to ${z.max_open_positions} positions · ${z.max_pct_bar_volume}% of the bar · wait ${z.cooldown_bars} bars`,
  ];

  // One step: hidden until reached, a stamp once passed, the open card while it is the one being filled.
  const step = (i: number, body: ReactNode) => i > reached ? null : open !== i ? (
    <button type="button" key={i} className={wrong(i).length ? "stamp bad" : "stamp"} id={`stamp-${i}`} onClick={() => setOpen(i)} aria-label={`${STEPS[i]}: ${stamps[i]}. ${wrong(i).length ? "Needs a fix. " : ""}Open to edit.`}>
      <span className="tick" aria-hidden="true">{wrong(i).length ? "!" : "✓"}</span><strong>{STEPS[i]}</strong><span className="what">{stamps[i]}</span><em>Edit</em>
    </button>
  ) : (
    <section key={i} className="card step" ref={here} aria-label={STEPS[i]}>
      <header><h3><span className="num" aria-hidden="true">{i + 1}</span>{STEPS[i]}</h3><small>Step {i + 1} of {STEPS.length}</small></header>
      {body}
      {mine(i).length > 0 && (
        <div className="filled" id={`filled-${i}`}>
          <p><strong>You did not say {mine(i).length === 1 ? "this one" : `these ${mine(i).length}`}.</strong> The tool filled {mine(i).length === 1 ? "it" : "them"} in. Change {mine(i).length === 1 ? "it" : "any"} above, or continue to keep {mine(i).length === 1 ? "it" : "them"}.</p>
          {mine(i).map((a) => {
            const now = getAt(rule, a.field);
            return (
              <div key={a.field} title={a.field}>
                <span>{fieldLabel(a.field)}</span>
                {a.field.includes(".params.") && typeof now === "number"   /* the only filled-in numbers with no field of their own above */
                  ? <input type="number" step="any" aria-label={fieldLabel(a.field)} value={now} onChange={(e) => setRule(setAt(rule, a.field, Number(e.target.value)))} />
                  : <strong>{shown(now)}</strong>}
                <small>{a.reason}</small>
              </div>
            );
          })}
        </div>
      )}
      <footer>
        <div className="summary" aria-live="polite">{wrong(i).map((e, k) => <p key={k} className="error">{e.message}</p>)}</div>
        <button type="button" className="primary" id={`continue-${i}`} disabled={wrong(i).length > 0} onClick={() => next(i)}>Continue</button>
      </footer>
    </section>
  );

  return (
    <section className="editor" aria-label="Rule editor">
      <header className="editor-head">
        <h2>Rule</h2>
        <div className="row">
          <button type="button" className="ghost" onClick={() => setJson(json === null ? JSON.stringify(rule, null, 2) : null)}>{json === null ? "Paste JSON" : "Back to the steps"}</button>
          {onCancel && <button type="button" className="ghost" onClick={onCancel}>Cancel</button>}
        </div>
      </header>

      {rule.original_text && <figure className="said"><figcaption>You wrote</figcaption><blockquote id="original-text">{rule.original_text}</blockquote></figure>}
      {changed.length > 0 && <p className="changed" id="changed-fields">Changed from the rule you tested: {changed.map((c) => <code key={c}>{c}</code>)}</p>}

      {json !== null ? (
        <div className="card step">
          <textarea className="json" rows={16} value={json} onChange={(e) => setJson(e.target.value)} aria-label="Rule as JSON" />
          <button type="button" onClick={() => { try { setRule(JSON.parse(json)); setReached(LAST); setOpen(LAST); setJson(null); } catch { setErrors([{ field: "rule", message: "That is not valid JSON" }]); } }}>Load this JSON</button>
          {err("rule") && <p className="error" role="alert">{err("rule")}</p>}
        </div>
      ) : (
        <>
          {step(0, <>
            <label className="field wide"><span>Name</span><input id="f-name" value={rule.name} onChange={(e) => set({ name: e.target.value })} />{err("name") && <small role="alert">{err("name")}</small>}</label>
            <div className="rows two">
              <label className={err("timeframe") ? "field invalid" : "field"}><span>Bar size</span>
                <select id="f-timeframe" value={rule.timeframe} onChange={(e) => set({ timeframe: e.target.value })}>
                  {status.timeframes.map((t) => <option key={t}>{t}</option>)}
                </select>{err("timeframe") && <small role="alert">{err("timeframe")}</small>}
              </label>
              <label className="field"><span>From</span><input id="f-from" type="date" value={rule.universe.period.from} onChange={(e) => set({ universe: { ...rule.universe, period: { ...rule.universe.period, from: e.target.value } } })} /></label>
              <label className="field"><span>To</span><input id="f-to" type="date" value={rule.universe.period.to} onChange={(e) => set({ universe: { ...rule.universe, period: { ...rule.universe.period, to: e.target.value } } })} /></label>
              <Num id="f-minvol" label="Min 24h volume, USD" tip={TIPS.minvol} value={rule.universe.min_volume_24h_usd} error={err("universe.min_volume_24h_usd")} onChange={(v) => set({ universe: { ...rule.universe, min_volume_24h_usd: v ?? 0 } })} />
              <Num id="f-minage" label="Min pool age, hours" tip={TIPS.minage} value={rule.universe.min_pool_age_hours} error={err("universe.min_pool_age_hours")} onChange={(v) => set({ universe: { ...rule.universe, min_pool_age_hours: v ?? 0 } })} />
              <div className={err("universe.dexes") ? "field invalid" : "field"}>
                <span>Pools from<Tip text={TIPS.dexes} /></span>
                <details className="dex-picker" ref={dexes}>
                  <summary id="f-dexes" aria-label={`Pools from: ${picked.length} of ${status.dexes.length} venues`}>
                    <span className="dex-stack">{[...new Set(picked.map(brand))].map((b) => <DexIcon key={b} dex={b} />)}</span>
                    <span>{picked.length === status.dexes.length ? `All ${picked.length}` : picked.length === 0 ? "None" : `${picked.length} of ${status.dexes.length}`}</span>
                  </summary>
                  <div className="dex-list">
                    <div className="row"><button type="button" className="ghost" onClick={() => setDexes(status.dexes)}>All</button><button type="button" className="ghost" onClick={() => setDexes([])}>None</button></div>
                    {status.dexes.map((d) => (
                      <label key={d}><input type="checkbox" checked={picked.includes(d)}
                        onChange={(e) => setDexes(e.target.checked ? status.dexes.filter((x) => x === d || picked.includes(x)) : picked.filter((x) => x !== d))} /><DexIcon dex={d} />{d}</label>
                    ))}
                  </div>
                </details>
                {err("universe.dexes") && <small role="alert">{err("universe.dexes")}</small>}
              </div>
            </div>
          </>)}

          {step(1, <fieldset>
            <legend className="sr">Buy when</legend>
            {rule.entry.conditions.map((c, i) => (
              <div key={i}>
                {i > 0 && <button type="button" className="joiner" title={rule.entry.logic === "all" ? "Every condition must hold. Click for OR: any one is enough." : "Any one condition is enough. Click for AND: every one must hold."}
                  aria-label={`Logic: ${rule.entry.logic === "all" ? "and" : "or"}. Click to switch.`} onClick={() => set({ entry: { ...rule.entry, logic: rule.entry.logic === "all" ? "any" : "all" } })}>{rule.entry.logic === "all" ? "AND" : "OR"}</button>}
                <div className="cond">
                  <select aria-label="Indicator" value={c.indicator} onChange={(e) => setCond(i, { indicator: e.target.value, params: PARAM_DEFAULTS[e.target.value] ?? null })}>
                    {status.indicators.map((x) => <option key={x} value={x}>{INDICATORS[x] ?? x}</option>)}
                  </select>
                  <label>over<input id={`c${i}-window`} aria-label="Window" type="number" min={1} value={c.window} onChange={(e) => setCond(i, { window: Number(e.target.value) })} />bars</label>
                  <select aria-label="Operator" value={c.operator} onChange={(e) => setCond(i, { operator: e.target.value })}>{Object.entries(OPERATORS).map(([o, name]) => <option key={o} value={o}>{name}</option>)}</select>
                  <input id={`c${i}-value`} aria-label="Value" type="number" step="any" value={c.value} onChange={(e) => setCond(i, { value: Number(e.target.value) })} />
                  <span className="hint">{hint(c.indicator, c.value)}</span>
                  {rule.entry.conditions.length > 1 && <button type="button" className="ghost x" aria-label="Remove condition" title="Remove condition" onClick={() => set({ entry: { ...rule.entry, conditions: rule.entry.conditions.filter((_, k) => k !== i) } })}>×</button>}
                </div>
                <ConditionViz c={c} id={`c${i}`} onChange={(p) => setCond(i, p)} />
              </div>
            ))}
            <p className="hint">Each picture is an invented pool. On the scale, the blue stretch is where the condition holds. Drag a dot to change the window or the threshold.</p>
            <button type="button" className="ghost" onClick={() => set({ entry: { ...rule.entry, conditions: [...rule.entry.conditions, { indicator: "return", window: 4, operator: ">", value: 0.05 }] } })}>Add condition</button>
          </fieldset>)}

          {step(2, <fieldset>
            <legend className="sr">Sell</legend>
            <SellViz exit={rule.exit} onChange={(p) => set({ exit: { ...rule.exit, ...p } })} />
            <div className="rows two by2">
              <Num id="f-maxbars" label="After bars" value={rule.exit.max_bars} error={err("exit.max_bars")} onChange={(v) => set({ exit: { ...rule.exit, max_bars: v ?? 0 } })} />
              <Num id="f-stop" label="Stop loss, %" optional value={rule.exit.stop_loss_pct} error={err("exit.stop_loss_pct")} onChange={(v) => set({ exit: { ...rule.exit, stop_loss_pct: v } })} />
              <Num id="f-take" label="Take profit, %" optional value={rule.exit.take_profit_pct} error={err("exit.take_profit_pct")} onChange={(v) => set({ exit: { ...rule.exit, take_profit_pct: v } })} />
              <Num id="f-trail" label="Trailing stop, %" optional tip={TIPS.trailing} value={rule.exit.trailing_stop_pct} error={err("exit.trailing_stop_pct")} onChange={(v) => set({ exit: { ...rule.exit, trailing_stop_pct: v } })} />
            </div>
            {unset.length > 0 && <p className="hint">Not set: {unset.join(", ")}. {unset.length === 3 ? `A trade closes only after ${x.max_bars} bars.` : "Fill a field to add it."}</p>}
          </fieldset>)}

          {step(3, <fieldset>
            <legend className="sr">Size</legend>
            <SizeViz sizing={rule.sizing} onChange={(p) => set({ sizing: { ...rule.sizing, ...p } })} />
            <div className="rows">
              <Num id="f-notional" label="USD per trade" value={rule.sizing.notional_usd} error={err("sizing.notional_usd")} onChange={(v) => set({ sizing: { ...rule.sizing, notional_usd: v ?? 0 } })} />
              <Num id="f-maxpos" label="Max open positions" value={rule.sizing.max_open_positions} error={err("sizing.max_open_positions")} onChange={(v) => set({ sizing: { ...rule.sizing, max_open_positions: v ?? 0 } })} />
              <Num id="f-maxpct" label="Max % of bar volume" tip={TIPS.maxpct} value={rule.sizing.max_pct_bar_volume} error={err("sizing.max_pct_bar_volume")} onChange={(v) => set({ sizing: { ...rule.sizing, max_pct_bar_volume: v ?? 0 } })} />
              <Num id="f-cooldown" label="Wait after a sell, bars" tip={TIPS.cooldown} value={rule.sizing.cooldown_bars} error={err("sizing.cooldown_bars")} onChange={(v) => set({ sizing: { ...rule.sizing, cooldown_bars: v ?? 0 } })} />
            </div>
          </fieldset>)}

          {open === LAST && (
            <section className="card step" ref={here} aria-label="Summary">
              <header><h3><span className="num" aria-hidden="true">{STEPS.length}</span>Summary</h3><small>Step {STEPS.length} of {STEPS.length}</small></header>
              <div className="summary" aria-live="polite">
                {card && <><p className="plain">{card.plain_text}</p><ScopeLine scope={card.scope} /></>}
                {unset.length > 0 && <p className="hint">Not set: {unset.join(", ")}.</p>}
                {choices.length > 0 && <p className="hint">{choices.length} value{choices.length === 1 ? "" : "s"} you did not state {choices.length === 1 ? "was" : "were"} filled in by the tool. Each one is listed in its step above.</p>}
                {errors.map((e, i) => <p key={i} className="error">{e.field}: {e.message}</p>)}
              </div>
              <footer>
                <p className="hint">Confirming saves the rule and tests it on the development period, the older 70% of the data. Nothing is frozen: you can change it and test again.</p>
                <button type="button" className="primary" id="confirm-rule" disabled={pending || errors.length > 0 || saving}
                  onClick={async () => { setSaving(true); try { await onConfirm(rule); } catch (e) { setErrors(e instanceof ApiError && e.errors.length ? e.errors : [{ field: "rule", message: (e as Error).message }]); } finally { setSaving(false); } }}>
                  Confirm and test
                </button>
              </footer>
            </section>
          )}
        </>
      )}
    </section>
  );
}
