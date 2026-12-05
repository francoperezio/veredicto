import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, DataStatus, FreezeCard, Message, Report, Rule, Study, StudyRow, Verification, accessKey, api } from "./api";
import { CountersLine, ExplorationView, FreezeCardView, RuleCardView, day, short } from "./cards";
import { ReportView } from "./Report";
import { useDictation } from "./voice";
import { AnalogsPage } from "./Analogs";
import { RuleEditor, blankRule } from "./RuleEditor";
import { Connected, connect, signMemo } from "./wallet";
import { Avatar, colorOf } from "./Avatar";

const EXAMPLE_TEXT = "Buy when the hourly volume is 3 times the average and the price rose more than 5%. Sell at +15% or -8%, or after 24 hours. USD 200 per trade, up to 5 positions.";

function exampleRule(status: DataStatus): Rule {
  const r = blankRule(status);
  return { ...r, name: "Volume spike with momentum", original_text: EXAMPLE_TEXT,
    entry: { logic: "all", conditions: [{ indicator: "volume_ratio", window: 24, operator: ">", value: 3 }, { indicator: "return", window: 4, operator: ">", value: 0.05 }] } };
}

export function App() {
  const m = location.pathname.match(/^\/verify\/(.+)$/);
  if (location.pathname === "/analogs") return <AnalogsPage />;
  return m ? <VerifyPage signature={m[1]} /> : <Workspace />;
}

function Workspace() {
  const [status, setStatus] = useState<DataStatus | null>(null);
  const [rows, setRows] = useState<StudyRow[]>([]);
  const [study, setStudy] = useState<Study | null>(null);
  const [error, setError] = useState<string | null>(null);

  const open = useCallback(async (id: string | null) => {
    history.pushState(null, "", id ? `/s/${id}` : "/");
    setStudy(id ? await api.study(id) : null);
  }, []);
  const [archived, setArchived] = useState(false);
  const [key, setKey] = useState(accessKey.get);
  const refresh = useCallback(async (id: string) => {
    const [s, list] = await Promise.all([api.study(id), api.studies(archived)]);
    setStudy(s); setRows(list);
  }, [archived]);
  const go = useCallback(async (id: string) => { setRows(await api.studies(archived)); await open(id); }, [archived, open]);
  useEffect(() => { api.studies(archived).then(setRows).catch(() => {}); }, [archived, key]);

  useEffect(() => {
    (async () => {
      try {
        setStatus(await api.status());
        setRows(await api.studies());
        const id = location.pathname.match(/^\/s\/(\w+)/)?.[1];
        if (id) setStudy(await api.study(id));
      } catch (e) { setError((e as Error).message); }
    })();
  }, []);

  if (error) return <main className="center"><p className="error">Could not reach the server: {error}</p></main>;
  if (!status) return <main className="center"><p>Loading…</p></main>;

  return (
    <div className="layout">
      <aside>
        <header className="side-head">
          <a className="brand" href="/" onClick={(e) => { e.preventDefault(); open(null); }}>Veredicto</a>
          <button className="round" id="new-study" aria-label="New study" title="New study" onClick={async () => { const s = await api.newStudy("New study"); setRows(await api.studies()); open(s.id); }}>
            <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M10 4v12M4 10h12" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
          </button>
        </header>
        <nav aria-label="Studies">
          <a id="open-analogs" className="study" href="/analogs">
            <Avatar id="analogs" color="#e7e7ea" />
            <span className="lines"><strong>Analogies</strong><small>What does this pool look like today?</small></span>
          </a>
          {rows.map((r) => (
            <a key={r.id} href={`/s/${r.id}`} className={study?.id === r.id ? "study current" : "study"} onClick={(e) => { e.preventDefault(); open(r.id); }}>
              <Avatar id={r.id} />
              <span className="lines"><strong>{r.title}</strong><small>{r.archived ? "Archived · " : ""}{r.preview}</small></span>
              {r.status === "frozen" && <i className="dot" title="Frozen: the verdict is waiting for you" />}
            </a>
          ))}
          {rows.length === 0 && <p className="hint">No studies yet. Press + to start one.</p>}
        </nav>
        <label className="check"><input id="show-archived" type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived</label>
        <details className="key">
          <summary>Access key</summary>
          <p className="hint">Your studies are listed under this key. Use the same key in another browser or in the MCP server (header X-Veredicto-Key) to see them there.</p>
          <form onSubmit={(e) => { e.preventDefault(); const v = new FormData(e.currentTarget).get("key") as string; if (v.trim()) { accessKey.set(v); setKey(v.trim()); open(null); } }}>
            <input id="access-key" name="key" className="mono" defaultValue={key} key={key} aria-label="Access key" autoComplete="off" spellCheck={false} />
            <button>Use this key</button>
          </form>
        </details>
        <footer className="data">
          <p><strong>{status.pools}</strong> Solana pools, <strong>{status.dead_pools}</strong> dead</p>
          <p>{day(status.from)} to {day(status.to)}</p>
          <p className="mono">snapshot {short(status.snapshot, 6)}</p>
          <p id="attribution"><a href="https://www.coingecko.com/en/api" target="_blank" rel="noreferrer">Data provided by CoinGecko</a></p>
        </footer>
      </aside>
      <main>
        {study ? <Thread key={study.id} study={study} status={status} refresh={() => refresh(study.id)} go={go} /> : <Welcome status={status} />}
      </main>
    </div>
  );
}

function Welcome({ status }: { status: DataStatus }) {
  return (
    <div className="welcome">
      <h1>Does your trading rule hold up?</h1>
      <p>State a rule for Solana pools. Try it on the older 70% of the period as many times as you want. When you are ready, freeze it: its fingerprint is written to Solana, and only then the rule runs once on the last 30%, the part nobody looked at.</p>
      <p>The data covers {status.pools} pools from Raydium, Orca, Meteora, pump.fun and PumpSwap. {status.dead_pools} of them are dead today, and they stay in.</p>
      <p className="hint">Create a study to start.</p>
    </div>
  );
}

function Thread({ study, status, refresh, go }: { study: Study; status: DataStatus; refresh: () => Promise<void>; go: (id: string) => Promise<void> }) {
  const [editing, setEditing] = useState<Rule | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [wallet, setWallet] = useState<Connected | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [changed, setChanged] = useState<string[]>([]);
  const [explained, setExplained] = useState<{ text: string; source: string } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const last = study.messages[study.messages.length - 1];

  // A proposal from the translator opens in the editor: it becomes the rule only when confirmed there.
  useEffect(() => {
    if (study.status !== "draft" || !last) return;
    if (last.kind === "proposal") { setEditing(last.content.rule); setChanged(last.content.changed ?? []); }
    if (last.kind === "manual" && !study.rule) { setEditing({ ...blankRule(status), original_text: last.content.original_text }); setChanged([]); }
  }, [last?.id]);

  useEffect(() => { if (study.has_report) api.report(study.id).then(setReport); }, [study.id, study.has_report]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [study.messages.length, report, editing]);

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setNotice(null);
    try { await fn(); } catch (e) { setNotice(e instanceof ApiError && e.status === 429 ? `${e.message}. Try again later.` : (e as Error).message); }
    finally { setBusy(null); await refresh(); }
  };

  const lastRule = [...study.messages].reverse().find((x) => x.kind === "rule");
  const draft = study.status === "draft";
  const showEditor = draft && (editing !== null || !study.rule);

  const sendText = (e: FormEvent) => { e.preventDefault(); const t = text.trim(); if (!t) return;
    return run(status.translator ? (study.rule ? "Reading your order" : "Turning your words into a rule") : "Saving", async () => { setEditing(null); await api.sendText(study.id, t); setText(""); }); };
  const mic = useDictation((said) => setText((cur) => (cur ? cur + " " : "") + said), setNotice, (b) => setBusy(b ? "Transcribing" : null));
  const recording = mic.recording, toggleMic = () => { setNotice(null); return mic.toggle(); };
  const freezeWith = (useWallet: boolean) => run("Freezing", async () => {
    let c: Connected | null = null;
    if (useWallet) { c = await connect(); setWallet(c); }
    await api.freeze(study.id, c?.address);
    setChoosing(false);
  });
  const signAndRun = (card: FreezeCard) => run(card.signed_by_server ? "Signing with the server wallet and running the final period" : "Waiting for your signature", async () => {
    let signature: string | undefined;
    if (!card.signed_by_server) {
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
      case "note": return <p className="card note">{msg.content.text}</p>;
      case "manual": return <p className="card note">{msg.content.reason}</p>;
      case "questions": return (
        <section className="card questions">
          <h3>A few things to pin down</h3>
          {msg.content.questions.map((q: { question: string; options: string[] }, i: number) => (
            <div key={i}><p>{q.question}</p>
              <div className="actions">{q.options.map((o) => <button key={o} type="button" disabled={!draft} onClick={() => setText((cur) => (cur ? cur + ". " : "") + o)}>{o}</button>)}</div>
            </div>
          ))}
          <p className="hint">Picking an option adds it to the text box. Send it when it says what you mean.</p>
        </section>
      );
      case "rule": return (
        <RuleCardView card={msg.content}>
          {draft && msg.id === lastRule?.id && !showEditor && (
            <div className="actions">
              <button id="explore" className="primary" disabled={!!busy} onClick={() => run("Running on the development period", async () => { await api.explore(study.id); })}>Test on development</button>
              <button id="edit-rule" disabled={!!busy} onClick={() => setEditing(study.rule)}>Edit fields</button>
              <button id="freeze" disabled={!!busy} onClick={() => setChoosing(true)}>Freeze and request verdict</button>
            </div>
          )}
        </RuleCardView>
      );
      case "exploration": return <ExplorationView e={msg.content} />;
      case "freeze": return (
        <FreezeCardView card={msg.content}>
          {study.status === "frozen" && (
            <div className="actions">
              <button id="sign" className="primary" disabled={!!busy} onClick={() => signAndRun(msg.content)}>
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
      ) : <p className="hint">Loading the report…</p>;
    }
  };

  return (
    <div className="thread">
      <header className="thread-head">
        <span className="chip"><Avatar id={study.id} size={22} /><strong>{study.title}</strong></span>
        <span className="tools">
          <button id="duplicate" title="A new study with this rule. It inherits the runs and the rules tried." onClick={async () => go((await api.duplicate(study.id)).id)}>Duplicate</button>
          <button id="archive" title="Hides the study from the list. Nothing is deleted." onClick={async () => { await api.archive(study.id, !study.archived); await refresh(); }}>{study.archived ? "Unarchive" : "Archive"}</button>
        </span>
      </header>
      <p className="state">
        <span className={`badge ${study.status}`}>{study.status === "done" ? "verdict" : study.status}</span>
        {study.archived && <span className="badge">archived</span>}
        {study.counters.runs > 0 && <CountersLine c={study.counters} />}
      </p>

      {study.messages.map((msg) => <div key={msg.id} className={`msg ${msg.role}`}>{render(msg)}</div>)}

      {draft && !study.rule && editing === null && (
        <section className="card starters">
          <h2>Start with a rule</h2>
          <p className="hint">{status.translator ? "Say it in your own words in the box below, in English or Spanish" + (status.voice ? ", typed or spoken" : "") + ". Or fill the fields." : "Fill the fields or start from an example."}</p>
          <button id="start-example" className="example" onClick={() => (status.translator ? setText(EXAMPLE_TEXT) : setEditing(exampleRule(status)))}>{EXAMPLE_TEXT}</button>
          <button id="start-blank" onClick={() => setEditing(blankRule(status))}>Start from blank fields</button>
        </section>
      )}

      {showEditor && editing !== null && (
        <RuleEditor key={`${last?.id}-${changed.join()}`} initial={editing} status={status} changed={changed} onCancel={study.rule ? () => { setEditing(null); setChanged([]); } : undefined}
          onConfirm={async (r) => { await api.setRule(study.id, r); setEditing(null); setChanged([]); await refresh(); }} />
      )}

      {choosing && draft && (
        <section className="card" role="dialog" aria-label="Freeze the rule">
          <h2>Freeze this rule</h2>
          <p>Freezing locks the rule. Its fingerprint goes into a Solana transaction, and after that the rule runs once on the final period. You cannot edit or explore this study again.</p>
          <div className="actions">
            {status.cluster !== "offline" && <button id="freeze-wallet" className="primary" disabled={!!busy} onClick={() => freezeWith(true)}>Freeze, I sign with my wallet</button>}
            {status.server_wallet && <button id="freeze-server" className={status.cluster === "offline" ? "primary" : ""} disabled={!!busy} onClick={() => freezeWith(false)}>{status.cluster === "offline" ? "Freeze (offline demo)" : "Freeze, let the server sign"}</button>}
            <button className="ghost" disabled={!!busy} onClick={() => setChoosing(false)}>Not yet</button>
          </div>
          <p className="hint">{status.cluster === "offline" ? "Offline demo: the fingerprint is kept in a local file on this machine, not on Solana. The report says so."
            : `Network: Solana ${status.cluster}. Cost: about 0.000005 SOL. A report signed by the server says so.`}</p>
        </section>
      )}

      {busy && <p className="busy" role="status">{busy}…</p>}
      {notice && <p className="error" role="alert">{notice}</p>}

      {draft && (
        <form className="composer" onSubmit={sendText}>
          <button type="button" className="icon" id="fields" disabled={!!busy} aria-label={study.rule ? "Edit the fields" : "Fill the fields"} title={study.rule ? "Edit the fields" : "Fill the fields"}
            onClick={() => setEditing(study.rule ?? blankRule(status))}>
            <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M10 4v12M4 10h12" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
          </button>
          <label htmlFor="note" className="sr">{study.rule ? "Order to change the rule" : "Your rule in words"}</label>
          <textarea id="note" rows={1} value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
            placeholder={!status.translator ? `Add a note to ${study.title}` : study.rule ? "Change it in words: set the stop to 5" : "Describe your rule: when to buy, when to sell"} />
          {status.voice && typeof MediaRecorder !== "undefined" && (
            <button type="button" id="mic" className={recording ? "icon recording" : "icon"} aria-pressed={recording} aria-label={recording ? "Stop" : "Speak"} title={recording ? "Stop" : "Speak"} disabled={!!busy && !recording} onClick={toggleMic}>
              <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><rect x="7" y="2.5" width="6" height="10" rx="3" fill="currentColor" /><path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5" stroke="currentColor" strokeWidth="1.6" fill="none" strokeLinecap="round" /></svg>
            </button>
          )}
          <button id="send" className="send" style={{ background: colorOf(study.id) }} disabled={!text.trim() || !!busy} aria-label="Send" title="Send">
            <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M10 16V4M5 9l5-5 5 5" stroke="#fff" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
        </form>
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
      <a className="brand" href="/">Veredicto</a>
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
