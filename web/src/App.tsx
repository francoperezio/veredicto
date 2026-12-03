import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, DataStatus, FreezeCard, Message, Report, Rule, Study, StudyRow, Verification, api } from "./api";
import { CountersLine, ExplorationView, FreezeCardView, ReportView, RuleCardView, day, short } from "./cards";
import { RuleEditor, blankRule } from "./RuleEditor";
import { Connected, connect, signMemo } from "./wallet";

const EXAMPLE_TEXT = "Buy when the hourly volume is 3 times the average and the price rose more than 5%. Sell at +15% or -8%, or after 24 hours. USD 200 per trade, up to 5 positions.";

function exampleRule(status: DataStatus): Rule {
  const r = blankRule(status);
  return { ...r, name: "Volume spike with momentum", original_text: EXAMPLE_TEXT,
    entry: { logic: "all", conditions: [{ indicator: "volume_ratio", window: 24, operator: ">", value: 3 }, { indicator: "return", window: 4, operator: ">", value: 0.05 }] } };
}

export function App() {
  const m = location.pathname.match(/^\/verify\/(.+)$/);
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
  const refresh = useCallback(async (id: string) => {
    const [s, list] = await Promise.all([api.study(id), api.studies()]);
    setStudy(s); setRows(list);
  }, []);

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
        <a className="brand" href="/" onClick={(e) => { e.preventDefault(); open(null); }}>Veredicto</a>
        <button className="primary" id="new-study" onClick={async () => { const s = await api.newStudy("New study"); setRows(await api.studies()); open(s.id); }}>New study</button>
        <nav aria-label="Studies">
          {rows.map((r) => (
            <a key={r.id} href={`/s/${r.id}`} className={study?.id === r.id ? "study current" : "study"} onClick={(e) => { e.preventDefault(); open(r.id); }}>
              <span>{r.title}</span><small>{r.status === "done" ? "verdict" : r.status}</small>
            </a>
          ))}
          {rows.length === 0 && <p className="hint">No studies yet.</p>}
        </nav>
        <footer className="data">
          <p><strong>{status.pools}</strong> Solana pools, <strong>{status.dead_pools}</strong> dead</p>
          <p>{day(status.from)} to {day(status.to)}</p>
          <p className="mono">snapshot {short(status.snapshot, 6)}</p>
        </footer>
      </aside>
      <main>
        {study ? <Thread key={study.id} study={study} status={status} refresh={() => refresh(study.id)} /> : <Welcome status={status} />}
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

function Thread({ study, status, refresh }: { study: Study; status: DataStatus; refresh: () => Promise<void> }) {
  const [editing, setEditing] = useState<Rule | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [wallet, setWallet] = useState<Connected | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const end = useRef<HTMLDivElement>(null);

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

  const sendText = async (e: FormEvent) => { e.preventDefault(); if (!text.trim()) return; await api.sendText(study.id, text); setText(""); await refresh(); };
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
                {msg.content.signed_by_server ? "Sign with the server wallet and run the verdict" : "Sign in your wallet and run the verdict"}
              </button>
            </div>
          )}
        </FreezeCardView>
      );
      case "report": return report ? <ReportView r={report} /> : <p className="hint">Loading the report…</p>;
    }
  };

  return (
    <div className="thread">
      <header className="thread-head">
        <h1>{study.title}</h1>
        <span className={`badge ${study.status}`}>{study.status === "done" ? "verdict" : study.status}</span>
        {study.counters.runs > 0 && <CountersLine c={study.counters} />}
      </header>

      {study.messages.map((msg) => <div key={msg.id} className={`msg ${msg.role}`}>{render(msg)}</div>)}

      {draft && !study.rule && editing === null && (
        <section className="card starters">
          <h2>Start with a rule</h2>
          <p className="hint">The text-to-rule translator arrives in a later milestone. For now, fill the fields or start from an example.</p>
          <button id="start-example" className="example" onClick={() => setEditing(exampleRule(status))}>{EXAMPLE_TEXT}</button>
          <button id="start-blank" onClick={() => setEditing(blankRule(status))}>Start from blank fields</button>
        </section>
      )}

      {showEditor && editing !== null && (
        <RuleEditor initial={editing} status={status} onCancel={study.rule ? () => setEditing(null) : undefined}
          onConfirm={async (r) => { await api.setRule(study.id, r); setEditing(null); await refresh(); }} />
      )}

      {choosing && draft && (
        <section className="card" role="dialog" aria-label="Freeze the rule">
          <h2>Freeze this rule</h2>
          <p>Freezing locks the rule. Its fingerprint goes into a Solana transaction, and after that the rule runs once on the final period. You cannot edit or explore this study again.</p>
          <div className="actions">
            <button id="freeze-wallet" className="primary" disabled={!!busy} onClick={() => freezeWith(true)}>Freeze, I sign with my wallet</button>
            {status.server_wallet && <button id="freeze-server" disabled={!!busy} onClick={() => freezeWith(false)}>Freeze, let the server sign</button>}
            <button className="ghost" disabled={!!busy} onClick={() => setChoosing(false)}>Not yet</button>
          </div>
          <p className="hint">Network: Solana {status.cluster}. Cost: about 0.000005 SOL. A report signed by the server says so.</p>
        </section>
      )}

      {busy && <p className="busy" role="status">{busy}…</p>}
      {notice && <p className="error" role="alert">{notice}</p>}

      {draft && (
        <form className="composer" onSubmit={sendText}>
          <label htmlFor="note" className="sr">Note</label>
          <input id="note" value={text} onChange={(e) => setText(e.target.value)} placeholder="Add a note to this study" />
          <button disabled={!text.trim()}>Send</button>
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
