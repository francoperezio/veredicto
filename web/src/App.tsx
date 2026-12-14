import { FormEvent, ReactNode, Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { MotionChart } from "./Motion";
import { Arrow } from "./ui";
import { ApiError, DataStatus, Finding, FreezeCard, Message, Report, Rule, Study, StudyRow, User, Verification, accessKey, api } from "./api";
import { CountersLine, Diagnosis, ExplorationView, FreezeCardView, RuleCardView, short, usd } from "./cards";
import { ReportView } from "./Report";
import { useDictation } from "./voice";
import { Settings, SETTINGS_TABS, SettingsTab } from "./Settings";
import { RuleEditor, blankRule, setAt } from "./RuleEditor";

// Words that ask, with or without the mark: the server reads them the same way (QUESTION in api/main.py).
const asks = (t: string) => /\?|^\s*(why|where|what|how|which|who|did|does|is|are)\b/i.test(t);
import { Connected, connect, signMemo } from "./wallet";
import { Avatar, colorOf } from "./Avatar";
import { Runs } from "./Runs";
import type { Signer } from "./account/Privy";

// Sign-in is its own chunk, asked for only when the server names a Privy app.
const Account = lazy(() => import("./account/Privy"));

const EXAMPLES = [
  "Buy when the hourly volume is 3 times the average and the price rose more than 5%. Sell at +15% or -8%, or after 24 hours.",
  "Buy pools less than a week old when the price drops 15% in 4 hours. Sell at +10% or -10%.",
  "Buy when the price is above its 24-hour average and volume doubled. Exit after 12 hours.",
];
const EXAMPLE_TEXT = "Buy when the hourly volume is 3 times the average and the price rose more than 5%. Sell at +15% or -8%, or after 24 hours. USD 200 per trade, up to 5 positions.";

function exampleRule(status: DataStatus): Rule {
  const r = blankRule(status);
  return { ...r, name: "Volume spike with momentum", original_text: EXAMPLE_TEXT,
    entry: { logic: "all", conditions: [{ indicator: "volume_ratio", window: 24, operator: ">", value: 3 }, { indicator: "return", window: 4, operator: ">", value: 0.05 }] } };
}

export function App({ first }: { first?: string }) {
  const m = location.pathname.match(/^\/verify\/(.+)$/);
  return m ? <VerifyPage signature={m[1]} /> : <Workspace first={first} />;
}

function initialPage(): { page: "thread" | "settings"; tab: SettingsTab } {
  const p = location.pathname;
  if (p === "/analogs") return { page: "settings", tab: "analogies" };
  const m = p.match(/^\/settings(?:\/(\w+))?/);
  if (m) return { page: "settings", tab: (SETTINGS_TABS.find(([t]) => t === m[1])?.[0] ?? "analogies") as SettingsTab };
  return { page: "thread", tab: "analogies" };
}

const Plus = () => <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M10 4v12M4 10h12" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>;
const Gear = () => <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle cx="10" cy="10" r="2.6" stroke="currentColor" strokeWidth="1.6" fill="none" /><path d="M10 2.5v2.2M10 15.3v2.2M2.5 10h2.2M15.3 10h2.2M4.7 4.7l1.6 1.6M13.7 13.7l1.6 1.6M4.7 15.3l1.6-1.6M13.7 6.3l1.6-1.6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>;

function Workspace({ first }: { first?: string }) {
  const start = initialPage();
  const [page, setPage] = useState(start.page);
  const [tab, setTab] = useState<SettingsTab>(start.tab);
  const [status, setStatus] = useState<DataStatus | null>(null);
  const [rows, setRows] = useState<StudyRow[]>([]);
  const [archivedRows, setArchivedRows] = useState<StudyRow[]>([]);
  const [study, setStudy] = useState<Study | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [navOpen, setNavOpen] = useState(false);
  const [key, setKey] = useState(accessKey.get);
  const [user, setUser] = useState<User | null>(null);
  const [signer, setSigner] = useState<Signer | null>(null);
  const loadUser = useCallback(() => { api.me().then(setUser).catch(() => {}); }, []);
  useEffect(loadUser, [key]);

  const loadRows = useCallback(async () => {
    const [active, all] = await Promise.all([api.studies(), api.studies(true)]);
    setRows(active); setArchivedRows(all.filter((r) => r.archived));
  }, []);
  const open = useCallback(async (id: string | null) => {
    history.pushState(null, "", id ? `/s/${id}` : "/app");
    setPage("thread"); setNavOpen(false);
    setStudy(id ? await api.study(id) : null);
  }, []);
  const openSettings = (t: SettingsTab) => { history.pushState(null, "", `/settings/${t}`); setTab(t); setPage("settings"); setStudy(null); setNavOpen(false); };
  const refresh = useCallback(async (id: string) => { const [s] = await Promise.all([api.study(id), loadRows()]); setStudy(s); }, [loadRows]);
  const go = useCallback(async (id: string) => { await loadRows(); await open(id); }, [loadRows, open]);
  const [opening, setOpening] = useState<string | null>(null);
  const newStudy = async (first?: string) => { const s = await api.newStudy("New study"); setOpening(first ?? null); await go(s.id); };
  useEffect(() => { loadRows().catch(() => {}); }, [key, loadRows]);
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null);
  const rename = async () => {
    const r = renaming; setRenaming(null);   // first, so the blur that follows a submit finds nothing to save
    const t = r?.title.trim();
    if (!r || !t || t === rows.find((x) => x.id === r.id)?.title) return;
    try { await api.rename(r.id, t); } catch { /* the old name stays */ }
    await (study?.id === r.id ? refresh(r.id) : loadRows());
  };

  useEffect(() => {
    (async () => {
      try {
        const st = await api.status();
        setStatus(st);
        if (first && st.translator) return void newStudy(first);     // a rule typed on the landing opens as a chat
        const id = location.pathname.match(/^\/s\/(\w+)/)?.[1];
        if (id) setStudy(await api.study(id));
      } catch (e) { setError((e as Error).message); }
    })();
  }, []);

  if (error) return <main className="center"><p className="error">Could not reach the server: {error}</p></main>;
  if (!status) return <main className="center"><p>Loading…</p></main>;

  return (
    <div className="layout">
      <aside className={navOpen ? "open" : ""}>
        <header className="side-head">
          <span className="brand-row"><a className="to-landing" id="to-landing" href="/" aria-label="Back to the landing" title="Back to the landing">←</a><a className="brand" href="/app" onClick={(e) => { e.preventDefault(); open(null); }}><Avatar id="strategies1" size={26} />Strategies</a></span>
          <button className="round chats-toggle" aria-expanded={navOpen} aria-controls="chats" onClick={() => setNavOpen(!navOpen)}>{navOpen ? "Close" : "Chats"}</button>
          <button className="round" id="new-study" aria-label="New strategy" title="New strategy" onClick={() => newStudy()}><Plus /></button>
        </header>
        <nav id="chats" aria-label="Strategies">
          {rows.map((r) => renaming?.id === r.id ? (   // the open chat's row, clicked again, takes a new name: an empty chat too
            <form key={r.id} className="study current renaming" onSubmit={(e) => { e.preventDefault(); rename(); }}>
              <Avatar id={r.id} />
              <input id="side-rename" aria-label="Strategy name" value={renaming.title} maxLength={120} autoFocus onFocus={(e) => e.target.select()}
                onChange={(e) => setRenaming({ id: r.id, title: e.target.value })} onBlur={rename} onKeyDown={(e) => { if (e.key === "Escape") setRenaming(null); }} />
            </form>
          ) : (
            <a key={r.id} href={`/s/${r.id}`} className={page === "thread" && study?.id === r.id ? "study current" : "study"} title={page === "thread" && study?.id === r.id ? "Click to rename" : undefined}
              onClick={(e) => { e.preventDefault(); if (page === "thread" && study?.id === r.id) setRenaming({ id: r.id, title: r.title }); else open(r.id); }}>
              <Avatar id={r.id} />
              <span className="lines"><strong>{r.title}</strong><small>{r.preview}</small></span>
              {r.status === "frozen" && <i className="dot" title="Frozen: the verdict is waiting for you" />}
            </a>
          ))}
          {rows.length === 0 && <p className="hint side-empty">No strategies yet. Press + and say one.</p>}
        </nav>
        {status.privy_app_id && <Suspense fallback={null}>
          <Account appId={status.privy_app_id} cluster={status.cluster} user={user} onUser={() => { loadUser(); loadRows().catch(() => {}); }} onSigner={setSigner} />
        </Suspense>}
        <a id="open-settings" href="/settings/analogies" className={page === "settings" ? "study side-foot current" : "study side-foot"} onClick={(e) => { e.preventDefault(); openSettings(tab); }}>
          <span className="gear"><Gear /></span><span className="lines"><strong>Settings</strong><small>Analogies, data, access key</small></span>
        </a>
      </aside>
      <main key={page === "settings" ? `settings-${tab}` : study?.id ?? "home"}>
        {page === "settings"
          ? <Settings tab={tab} onTab={openSettings} status={status} accessKey={key} signedIn={user?.name ?? user?.email ?? null} onKey={(k) => { accessKey.set(k); setKey(k); }}
              archived={archivedRows} onOpen={(id) => open(id)} onUnarchive={async (id) => { await api.archive(id, false); await loadRows(); }} />
          : study ? <Thread key={study.id} study={study} status={status} refresh={() => refresh(study.id)} go={go} signer={signer} locked={!!status.privy_app_id && !user} first={opening} onFirst={() => setOpening(null)} />
          : status.privy_app_id && !user ? <div className="welcome"><h1>Sign in to start</h1><p className="hint">Every strategy, verdict and paper run is kept under your account. Use the Sign in button on the left: email, Google, GitHub or a Solana wallet.</p></div>
          : <Welcome status={status} onNew={newStudy} />}
      </main>
    </div>
  );
}

// The wait, alive: the study's face twists, squashes into a ball, splits into three beating dots and comes back.
function Thinking({ label, id, color }: { label: string; id: string; color?: string }) {
  const c = color ?? colorOf(id);
  return <p className="busy" role="status"><span className="thinking" style={{ color: c }}><Avatar id={id} size={24} color={c} /><i /><i /><i /></span><span className="shimmer">{label}…</span></p>;
}

// Home and an empty chat look the same: a greeting, the text box, then things to try.
function Start({ status, children, onPick }: { status: DataStatus; children: ReactNode; onPick: (x: string) => void }) {
  return (
    <section className="start" id="empty-chat">
      <h1>Welcome. What rule do you want to test today?</h1>
      {children}
      {status.translator && (
        <ul className="suggestions">{EXAMPLES.map((x, i) => (
          <li key={x}><button type="button" id={i === 0 ? "start-example" : undefined} onClick={() => onPick(x)}><Arrow /><span>{x}</span></button></li>))}
        </ul>
      )}
      <p className="hint">{status.pools} Solana pools, {status.dead_pools} of them dead today and kept in. Try a rule on the older 70% as often as you want, freeze it on Solana, and only then it runs on the last 30%. <a href="https://www.coingecko.com/en/api" target="_blank" rel="noreferrer">Data provided by CoinGecko</a>.</p>
    </section>
  );
}

function Welcome({ status, onNew }: { status: DataStatus; onNew: (first?: string) => Promise<void> }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (!status.translator) return (
    <div className="thread"><Start status={status} onPick={() => {}}>
      <button className="primary" id="welcome-new" onClick={() => onNew()}>New strategy</button>
    </Start></div>
  );
  return (
    <div className="thread">
      <Start status={status} onPick={(x) => { if (busy) return; setBusy("Opening a chat"); onNew(x); }}>
        <Composer text={text} setText={setText} busy={busy} setBusy={setBusy} setNotice={setNotice} voice={status.voice} autoFocus
          placeholder="Describe your rule: when to buy, when to sell" onSubmit={() => { setBusy("Opening a chat"); return onNew(text.trim()); }} />
        {busy && busy !== "Transcribing" && <Thinking label={busy} id="veredicto" color="var(--accent)" />}
        {notice && <p className="error" role="alert">{notice}</p>}
      </Start>
    </div>
  );
}

function Composer({ text, setText, busy, setBusy, setNotice, voice, placeholder, onSubmit, autoFocus, color, onFields, fieldsLabel, arriving }: {
  text: string; setText: (f: (cur: string) => string) => void; busy: string | null; setBusy: (b: string | null) => void; setNotice: (n: string | null) => void;
  voice: boolean; placeholder: string; onSubmit: () => unknown; autoFocus?: boolean; color?: string; onFields?: () => void; fieldsLabel?: string; arriving?: boolean }) {
  const mic = useDictation((said) => setText((cur) => (cur ? cur + " " : "") + said), setNotice, (b) => setBusy(b ? "Transcribing" : null));
  return (
    <form className={arriving ? "composer arriving" : "composer"} onSubmit={(e: FormEvent) => { e.preventDefault(); if (text.trim()) onSubmit(); }}>
      {onFields && <button type="button" className="icon" id="fields" disabled={!!busy} aria-label={fieldsLabel} title={fieldsLabel} onClick={onFields}>
        <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M10 4v12M4 10h12" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
      </button>}
      <label htmlFor="note" className="sr">{placeholder}</label>
      <textarea id="note" rows={1} value={text} autoFocus={autoFocus} onChange={(e) => setText(() => e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} placeholder={placeholder} />
      {voice && typeof MediaRecorder !== "undefined" && (
        <button type="button" id="mic" className={mic.recording ? "icon recording" : "icon"} aria-pressed={mic.recording} aria-label={mic.recording ? "Stop" : "Speak"} title={mic.recording ? "Stop" : "Speak"} disabled={!!busy && !mic.recording} onClick={() => { setNotice(null); return mic.toggle(); }}>
          <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><rect x="7" y="2.5" width="6" height="10" rx="3" fill="currentColor" /><path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5" stroke="currentColor" strokeWidth="1.6" fill="none" strokeLinecap="round" /></svg>
        </button>
      )}
      <button id="send" className="send" style={color ? { background: color } : undefined} disabled={!text.trim() || !!busy} aria-label="Send" title="Send">
        <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M10 16V4M5 9l5-5 5 5" stroke="#fff" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </button>
    </form>
  );
}

// The translator's questions: each option is a switch, and one button sends what was picked as the answer.
function Questions({ questions, live, busy, onConfirm }: { questions: { question: string; options: string[] }[]; live: boolean; busy: boolean; onConfirm: (text: string) => void }) {
  const [picked, setPicked] = useState<string[]>([]);   // "question index:option", so the same words under two questions stay apart
  const toggle = (k: string) => setPicked((cur) => (cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k]));
  const answer = questions.flatMap((q, i) => q.options.filter((o) => picked.includes(`${i}:${o}`))).join(". ");
  return (
    <section className="card questions">
      <h3>A few things to pin down</h3>
      {questions.map((q, i) => (
        <fieldset key={i} disabled={!live || busy}>
          <legend>{q.question}</legend>
          <div className="options">{q.options.map((o) => {
            const on = picked.includes(`${i}:${o}`);
            return <button key={o} type="button" className={on ? "option on" : "option"} aria-pressed={on} onClick={() => toggle(`${i}:${o}`)}>
              <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M4.5 10.5l3.5 3.5 7.5-8" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>{o}
            </button>;
          })}</div>
        </fieldset>
      ))}
      {live && <div className="actions"><button type="button" id="confirm-answers" className="primary" disabled={!answer || busy} onClick={() => onConfirm(answer)}>Confirm</button></div>}
    </section>
  );
}

function Thread({ study, status, refresh, go, signer, first, onFirst, locked }: { locked?: boolean; study: Study; status: DataStatus; refresh: () => Promise<void>; go: (id: string) => Promise<void>; signer?: Signer | null; first?: string | null; onFirst?: () => void }) {
  const [editing, setEditing] = useState<Rule | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const fromStart = useRef(!!first);
  const [choosing, setChoosing] = useState(false);
  const [wallet, setWallet] = useState<Connected | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [changed, setChanged] = useState<string[]>([]);
  const [openAt, setOpenAt] = useState<number | null>(null);   // the step of the editor a finding or a step button asked for
  const open = useRef<Rule | null>(null);   // the rule as it stands in the editor, hand edits included
  const blank = useRef(false);              // the editor holds blank fields: words still describe a rule from scratch
  const [explained, setExplained] = useState<{ text: string; source: string } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const [title, setTitle] = useState<string | null>(null);   // the name while it is being retyped
  const rename = async () => {
    const t = title?.trim();
    if (t && t !== study.title) { try { await api.rename(study.id, t); } catch (e) { setNotice((e as Error).message); } await refresh(); }
    setTitle(null);   // after the reload, so the old name never flashes back
  };
  const last = study.messages[study.messages.length - 1];

  // A proposal from the translator opens in the editor: it becomes the rule only when confirmed there.
  useEffect(() => {
    if (study.status !== "draft" || !last) return;
    if (last.kind === "proposal") { blank.current = false; setOpenAt(null); setEditing(last.content.rule); setChanged(last.content.changed ?? []); }
    if (last.kind === "manual" && !study.rule && (!open.current || blank.current)) { blank.current = true; setEditing({ ...blankRule(status), original_text: last.content.original_text }); setChanged([]); }
  }, [last?.id]);

  useEffect(() => { if (study.has_report) api.report(study.id).then(setReport); }, [study.id, study.has_report]);
  // A new entry puts the start of the last message at the top, so it reads from its first line.
  useEffect(() => { (Array.from(end.current?.parentElement?.querySelectorAll(":scope > .msg") ?? []).at(-1) ?? end.current)?.scrollIntoView({ block: "start" }); }, [study.messages.length, pending, report, editing]);

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setNotice(null);
    try { await fn(); } catch (e) { setNotice(e instanceof ApiError && e.status === 429 ? `${e.message}. Try again later.` : (e as Error).message); }
    finally { await refresh(); setBusy(null); setPending(null); }
  };

  // A finding or a step button opens the editor on that step, with the finding's one change already in its field.
  const openStep = (step: number, change?: Finding["change"]) => {
    if (!study.rule) return;
    const r = change ? setAt(study.rule, change.field, change.value) : study.rule;
    blank.current = false; open.current = r;
    setOpenAt(step); setChanged(change ? [change.field] : []); setEditing(r);
  };
  const closeEditor = () => { open.current = null; setEditing(null); setChanged([]); setOpenAt(null); };
  const lastRule = [...study.messages].reverse().find((x) => x.kind === "rule");
  const shown = study.messages.filter((x) => x.role !== "user").at(-1);
  const announce = shown?.kind === "exploration" ? `Result on the development period: net ${usd(shown.content.metrics.net_pnl_usd)}, ${shown.content.metrics.trades} trades.` : shown?.kind === "note" ? shown.content.text : "";
  // The chat is a record: every card keeps its buttons. Only the newest rule or run of a draft has live ones.
  const anchor = [...study.messages].reverse().find((x) => x.kind === "rule" || x.kind === "exploration");
  const live = (msg: Message) => draft && msg.id === anchor?.id && !showEditor;
  const freezeButton = (live: boolean, primary = true) => <button id={live ? "freeze" : undefined} className={live && primary ? "primary" : undefined} disabled={!live || !!busy || choosing} onClick={() => setChoosing(true)}>Freeze and request verdict</button>;
  const draft = study.status === "draft";
  const showEditor = draft && (editing !== null || !study.rule);

  const send = (t: string) => run(status.translator && study.rule && (!draft || asks(t)) ? "Finding the chart that shows it" : status.translator ? (study.rule ? "Reading your order" : "Turning your words into a rule") : "Saving",
    async () => {
      // With the editor open, the words are an order on the rule in it: the editor stays and reopens on the answer.
      const base = status.translator && editing !== null && !blank.current ? open.current : null;
      setEditing(base); if (!base) open.current = null;
      setText(""); setPending(t); await api.sendText(study.id, t, base ?? undefined);
    });
  // A chat opened from the home text box arrives with its first message.
  useEffect(() => { if (first) { onFirst?.(); send(first); } }, []);
  const freezeWith = (useWallet: boolean, own?: Signer) => run("Freezing", async () => {
    let c: Connected | null = null;
    if (useWallet && !own) { c = await connect(); setWallet(c); }
    await api.freeze(study.id, own?.address ?? c?.address);
    setChoosing(false);
  });
  const signAndRun = (card: FreezeCard) => run(card.signed_by_server ? "Signing with the server wallet and running the final period" : "Waiting for your signature", async () => {
    let signature: string | undefined;
    if (!card.signed_by_server && signer?.address === card.signer) {      // frozen with the wallet that came with the account
      signature = await signer.signMemo(card.memo, card.memo_program, card.cluster);
      setBusy("Running the final period");
    } else if (!card.signed_by_server) {
      const c = wallet ?? (await connect());
      if (c.address !== card.signer) throw new Error(`Connect the wallet that froze this rule: ${short(card.signer)}`);
      signature = await signMemo(c, card.memo, card.memo_program, card.cluster);
      setBusy("Running the final period");
    }
    setReport(await api.verdict(study.id, signature));
  });

  const render = (msg: Message) => {
    switch (msg.kind) {
      case "text": return <p className="bubble">{msg.content.text}</p>;
      case "proposal": return <p className="hint">{msg.content.changed?.length ? "Your order as a change to the rule" : "Your words as a rule"}: {msg.content.plain_text} {msg.id === last?.id && draft ? "Review it below and confirm." : ""}</p>;
      case "chart": return <MotionChart a={msg.content} />;
      case "note": return <p className="card note">{msg.content.text}</p>;
      case "manual": return <p className="card note">{msg.content.reason}</p>;
      case "questions": return <Questions questions={msg.content.questions} live={draft && msg.id === last?.id} busy={!!busy} onConfirm={send} />;
      case "rule": return (
        <RuleCardView card={msg.content}>
          {draft && msg.id === lastRule?.id && !showEditor && (
            <button id="edit-rule" className="corner" aria-label="Edit the rule" title="Edit the rule" disabled={!!busy} onClick={() => { setOpenAt(null); setEditing(study.rule); }}>
              <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M3 17l1-4L14 3l3 3L7 16l-4 1zM12 5l3 3" stroke="currentColor" strokeWidth="1.6" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </button>
          )}
          {live(msg) && !busy && (   // only when the test did not follow the confirmation (it failed, or the study is older): freezing is offered on a result
            <div className="actions">
              <button id="explore" className="primary" disabled={choosing} onClick={() => run("Running on the development period", async () => { await api.explore(study.id); })}>Test on development</button>
            </div>
          )}
        </RuleCardView>
      );
      case "exploration": {
        // The rule tested before this one, if any: its curve and numbers stay behind the new ones.
        const prev = [...study.messages].reverse().find((x) => x.kind === "exploration" && x.id < msg.id && x.content.rule_sha256 !== msg.content.rule_sha256);
        const prevRule = prev && study.messages.find((x) => x.kind === "rule" && x.content.rule_sha256 === prev.content.rule_sha256)?.content.rule;
        const findings: Finding[] = msg.content.diagnosis ?? [];
        const lost = msg.content.metrics.net_pnl_usd < 0;
        return <>
          <ExplorationView e={msg.content} prev={prev?.content}>
          {(findings.length > 0 || live(msg)) && <Diagnosis findings={findings} lost={lost} nextRule={study.counters.rules_tried + 1} live={live(msg)} busy={!!busy || choosing} canAsk={status.translator}
            onFinding={(f) => openStep(f.step, f.change)} onStep={(i) => openStep(i)} />}
          </ExplorationView>
          <div className="actions">
            {freezeButton(live(msg), !(lost && findings.length > 0))}
            {live(msg) && prevRule && <button id="previous-rule" disabled={!!busy || choosing} onClick={() => { blank.current = false; open.current = prevRule; setOpenAt(null); setChanged([]); setEditing(prevRule); }}>Back to the previous rule</button>}
          </div>
        </>;
      }
      case "freeze": return (
        <FreezeCardView card={msg.content}>
          {(
            <div className="actions">
              <button id={study.status === "frozen" ? "sign" : undefined} className="primary" disabled={study.status !== "frozen" || !!busy} onClick={() => signAndRun(msg.content)}>
                {msg.content.cluster === "offline" ? "Run the verdict (offline demo)" : msg.content.signed_by_server ? "Sign with the server wallet and run the verdict" : "Sign in your wallet and run the verdict"}
              </button>
            </div>
          )}
        </FreezeCardView>
      );
      case "report": return report ? (
        <ReportView r={report} voice={status.voice}>
          <div className="explain">
            <button id="explain" disabled={!!busy} onClick={async () => { setBusy("Writing the explanation"); try { setExplained(await api.explain(study.id, "")); } finally { setBusy(null); } }}>Explain this verdict in plain words</button>
            {explained && <><p id="explanation" className="plain pre">{explained.text}</p>
              <p className="hint">{explained.source === "model" ? "Written by a language model from the numbers above. It adds no numbers and gives no advice." : "Fixed text built from the numbers above."}</p></>}
          </div>
        </ReportView>
      ) : <p className="hint loading">Loading the report…</p>;
    }
  };

  const empty = draft && !study.rule && editing === null && study.messages.length === 0 && !busy;
  if (empty) fromStart.current = true;   // ponytail: once shown empty, the bar drops on the first send; old chats open still
  const composer = (
    <Composer text={text} setText={setText} busy={busy} setBusy={setBusy} setNotice={setNotice} voice={status.voice} autoFocus={study.messages.length === 0} color={colorOf(study.id)} arriving={!empty && fromStart.current}
      onSubmit={() => send(text.trim())} onFields={() => { blank.current = !study.rule; setOpenAt(null); setEditing(study.rule ?? blankRule(status)); }} fieldsLabel={study.rule ? "Edit the fields" : "Fill the fields"}
      placeholder={!status.translator ? `Add a note to ${study.title}` : editing !== null && !blank.current ? "Change this rule in words or by voice: set the stop to 5" : study.rule ? "Change it in words, or ask why it lost" : "Describe your rule: when to buy, when to sell"} />
  );

  return (
    <div className="thread">
      {empty && (
        <Start status={status} onPick={send}>
          {status.translator ? composer : <div className="actions">
            <button id="start-fields" className="primary" onClick={() => setEditing(exampleRule(status))}>Start from an example</button>
            <button id="start-blank" onClick={() => { blank.current = true; setEditing(blankRule(status)); }}>Start from blank fields</button></div>}
        </Start>
      )}
      {!empty && <h1 className="sr">{study.title}</h1>}
      {!empty && <header className="thread-head">
        {title === null
          ? <button type="button" className="chip" id="rename" title="Rename" onClick={() => setTitle(study.title)}><Avatar id={study.id} size={22} /><strong>{study.title}</strong></button>
          : <form className="chip renaming" onSubmit={(e) => { e.preventDefault(); rename(); }}>
              <Avatar id={study.id} size={22} />
              <input id="rename-input" aria-label="Strategy name" value={title} maxLength={120} autoFocus onFocus={(e) => e.target.select()}
                onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setTitle(null); }} />
              <button id="rename-save" className="check" aria-label="Save name" title="Save name">
                <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M4.5 10.5l3.5 3.5 7.5-8" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
              </button>
            </form>}
        {study.messages.length > 0 && <span className="tools">
          <Runs study={study} status={status} verdict={report?.verdict} />
          <button id="duplicate" className="sm" title="A new study with this rule. It inherits the runs and the rules tried." onClick={async () => go((await api.duplicate(study.id)).id)}>Duplicate</button>
          <button id="archive" className="sm" title="Hides the study from the list. Nothing is deleted." onClick={async () => { await api.archive(study.id, !study.archived); await refresh(); }}>{study.archived ? "Unarchive" : "Archive"}</button>
        </span>}
      </header>}
      {study.messages.length > 0 && <p className="state">
        <span className={`badge ${study.status}`}>{study.status === "done" ? "verdict" : study.status}</span>
        {study.archived && <span className="badge">archived</span>}
        {study.counters.runs > 0 && <CountersLine c={study.counters} />}
      </p>}

      {study.messages.map((msg) => <div key={msg.id} className={`msg ${msg.role}`}>{render(msg)}</div>)}

      {showEditor && editing !== null && (
        <RuleEditor key={`${last?.id}-${changed.join()}-${openAt}`} initial={editing} status={status} changed={changed} review={!!study.rule} openAt={openAt} onChange={(r) => { open.current = r; }}
          onCancel={closeEditor}
          onConfirm={async (r) => {   // confirming goes straight to the test on the development period: one button, no card to press in between
            await api.setRule(study.id, r); closeEditor(); await refresh();
            run("Running on the development period", async () => { await api.explore(study.id); });
          }} />
      )}

      {choosing && draft && (
        <section className="card" role="dialog" aria-label="Freeze the rule">
          <h2>Freeze this rule</h2>
          <p>Freezing locks the rule. Its fingerprint goes into a Solana transaction, and after that the rule runs once on the final period. You cannot edit or explore this study again.</p>
          <div className="actions">
            {signer && <button id="freeze-account" className="primary" disabled={!!busy} onClick={() => freezeWith(true, signer)}>Freeze, sign with your FinDojo wallet</button>}
            {status.cluster !== "offline" && <button id="freeze-wallet" className={signer ? "" : "primary"} disabled={!!busy} onClick={() => freezeWith(true)}>Freeze, I sign with my wallet</button>}
            {status.server_wallet && <button id="freeze-server" className={status.cluster === "offline" ? "primary" : ""} disabled={!!busy} onClick={() => freezeWith(false)}>{status.cluster === "offline" ? "Freeze (offline demo)" : "Freeze, let the server sign"}</button>}
            <button className="ghost" disabled={!!busy} onClick={() => setChoosing(false)}>Not yet</button>
          </div>
          <p className="hint">{status.cluster === "offline" ? "Offline demo: the fingerprint is kept in a local file on this machine, not on Solana. The report says so."
            : `Network: Solana ${status.cluster}. Cost: about 0.000005 SOL. A report signed by the server says so.`}</p>
        </section>
      )}

      {pending && !study.messages.some((m) => m.role === "user" && m.content?.text === pending) && <div className="msg user"><p className="bubble">{pending}</p></div>}
      {busy && <Thinking label={busy} id={study.id} />}
      {notice && <p className="error" role="alert">{notice}</p>}

      <p className="sr" role="status">{announce}</p>
      {locked && !empty && <p className="hint locked">Sign in, at the bottom of the list on the left, to change or test this strategy.</p>}
      {draft && !empty && !locked && composer}
      {!draft && !locked && status.translator && (
        <Composer text={text} setText={setText} busy={busy} setBusy={setBusy} setNotice={setNotice} voice={status.voice} color={colorOf(study.id)}
          onSubmit={() => send(text.trim())} placeholder={report ? "Ask about this result: where do the losses come from?" : "Ask about this rule on the development period"} />
      )}
      <div ref={end} />
    </div>
  );
}

function VerifyPage({ signature }: { signature: string }) {
  const [v, setV] = useState<Verification | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.verify(signature).then(setV).catch((e) => setError(e.message)); }, [signature]);
  return (
    <main className="verify">
      <a className="brand" href="/">FinDojo</a>
      <h1>Public verification</h1>
      {error && <p className="error" role="alert">{error}</p>}
      {!v && !error && <p>Reading the transaction…</p>}
      {v && (
        <section className={`card report ${v.match ? "holds" : "does_not_hold"}`}>
          <h2 id="verify-result">{v.match ? "Match" : "No match"}</h2>
          <p>{v.match
            ? "The fingerprint recomputed from the published rule is the one written on Solana before the final period ran."
            : "The published rule does not produce the fingerprint written on Solana."}</p>
          <p className="plain">{v.plain_text}</p>
          <dl className="pairs">
            <dt>On chain</dt><dd className="mono wrap">{v.memo_on_chain ?? "transaction not found"}</dd>
            <dt>Recomputed</dt><dd className="mono wrap">{v.recomputed_sha256 ?? "the published rule is not valid"}</dd>
            <dt>Chain time</dt><dd>{v.block_time ? new Date(v.block_time * 1000).toISOString().replace("T", " ").slice(0, 19) + " UTC" : "unknown"} · slot {v.slot} · {v.cluster}</dd>
            <dt>Signed</dt><dd>{v.signed_by} · <span className="mono">{v.signer}</span></dd>
            <dt>Transaction</dt><dd><a href={v.explorer_url} target="_blank" rel="noreferrer">Open in the Solana explorer</a></dd>
            <dt>Report</dt><dd><a href={`/s/${v.study_id}`}>Open the study</a></dd>
          </dl>
        </section>
      )}
    </main>
  );
}
