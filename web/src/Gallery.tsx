import { SectionHeader, Button, Tabs, Input } from "./ui";
import { FormEvent, useEffect, useState } from "react";
import { api } from "./api";
import { Chart, ChartView } from "./Chart";
import { useDictation } from "./voice";
import { toast } from "@/components/liquid-glass/glass-toast";

type Template = { id: string; title: string; look_for: string };
type Open = { id: string; by?: string; spec?: any };

// ponytail: pinned charts live in this browser only; move them to the study row when reports are shared between people
const pinsOf = (study: string): string[] => JSON.parse(localStorage.getItem(`pins:${study}`) ?? "[]");

// A failed action says so in a toast; null (the old "clear the notice") does nothing.
const setNotice = (m: string | null) => { if (m) toast.error(m); };

export function Gallery({ study, voice }: { study: string; voice: boolean }) {
  const [catalog, setCatalog] = useState<{ gallery: Template[]; label: string } | null>(null);
  const [open, setOpen] = useState<Open | null>(null);
  const [pins, setPins] = useState<string[]>(() => pinsOf(study));
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<{ note: string; templates: Template[] } | null>(null);
  const mic = useDictation((said) => setText((cur) => (cur ? cur + " " : "") + said), setNotice, setBusy);
  useEffect(() => { api.catalog().then(setCatalog).catch(() => setCatalog(null)); }, []);
  useEffect(() => { localStorage.setItem(`pins:${study}`, JSON.stringify(pins)); }, [study, pins]);
  if (!catalog) return null;

  const show = (o: Open) => { setOpen(o); setTimeout(() => document.getElementById("gallery-open")?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 50); };
  const ask = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true); setAnswer(null);
    try {
      const r = await api.requestChart(study, text.trim());
      if (r.status === "chart") show({ id: r.chart.id, by: r.chart.by, spec: r.chart });
      else setAnswer({ note: r.note!, templates: r.templates! });
    } catch (err) { toast.error((err as Error).message); } finally { setBusy(false); }
  };
  const key = (o: Open) => (o.by && o.by !== "hour" ? `${o.id}:${o.by}` : o.id);
  const togglePin = (k: string) => setPins((cur) => (cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k]));

  return (
    <section id="gallery">
      <SectionHeader title="More charts" meta="drawn from the stored report" />
      <p className="badge warn">{catalog.label}</p>
      <p className="hint">Drawn from the data this report already stores. They do not change the verdict or the counters, and they cannot be the basis of a new rule without a fresh development period.</p>
      {pins.length > 0 && <div id="pinned">{pins.map((k) => { const [id, by] = k.split(":"); return (
        <div key={k}><Chart study={study} id={id} by={by} /><button className="link" onClick={() => togglePin(k)}>Unpin</button></div>); })}</div>}
      <form className="ask" onSubmit={ask}>
        <label htmlFor="chart-request">Ask for another chart</label>
        <div className="row">
          <Input id="chart-request" className="flex-1" value={text} onValueChange={setText} placeholder="e.g. profit by day of the week" maxLength={500} />
          {voice && mic.supported && <button type="button" id="chart-mic" aria-pressed={mic.recording} className={mic.recording ? "recording" : ""} onClick={mic.toggle}>{mic.recording ? "Stop" : "Speak"}</button>}
          <Button type="submit" id="chart-ask" disabled={busy || !text.trim()}>{busy ? "Looking…" : "Show"}</Button>
        </div>
      </form>
      {answer && (
        <div id="nearest" className="card">
          <p>{answer.note}</p>
          <ul>{answer.templates.map((t) => <li key={t.id}><button className="link" onClick={() => show({ id: t.id })}>{t.id} · {t.title}</button>: {t.look_for}</li>)}</ul>
        </div>
      )}
      <div className="thumbs">
        {catalog.gallery.map((t) => (
          <button key={t.id} id={`thumb-${t.id}`} className={open?.id === t.id ? "thumb current" : "thumb"} onClick={() => show({ id: t.id })}>
            <Chart study={study} id={t.id} thumb />
            <strong>{t.id} · {t.title}</strong>
            <span>{t.look_for}</span>
          </button>
        ))}
      </div>
      {open && (
        <div id="gallery-open">
          {open.id === "A2" && (
            <p className="row">Group by: <Tabs variant="glass" size="sm" label="Group by" items={[["hour", "hour of day"], ["weekday", "day of week"]] as const} value={(open.by ?? "hour") as "hour" | "weekday"} onChange={(b) => setOpen({ id: "A2", by: b })} /></p>
          )}
          {open.spec ? <ChartView s={open.spec} base={`/api/reports/${study}/charts/${open.id}${open.by ? `?by=${open.by}` : ""}`} /> : <Chart study={study} id={open.id} by={open.by} />}
          <p className="row"><Button id="pin" onClick={() => togglePin(key(open))}>{pins.includes(key(open)) ? "Unpin from the report" : "Pin to the report"}</Button> <Button onClick={() => setOpen(null)}>Close</Button></p>
        </div>
      )}
    </section>
  );
}
