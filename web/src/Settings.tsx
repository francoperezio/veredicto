import { DataStatus, StudyRow } from "./api";
import { AnalogsPage } from "./Analogs";
import { Avatar } from "./Avatar";
import { day } from "./cards";
import { KV, Tabs, Topbar, Button, Input } from "./ui";

export const SETTINGS_TABS = [["analogies", "Analogies"], ["data", "Data"], ["key", "Access key"], ["archived", "Archived"]] as const;
export type SettingsTab = (typeof SETTINGS_TABS)[number][0];

type Props = {
  tab: SettingsTab; onTab: (t: SettingsTab) => void; status: DataStatus;
  accessKey: string; signedIn?: string | null; onKey: (k: string) => void;
  archived: StudyRow[]; onOpen: (id: string) => void; onUnarchive: (id: string) => void;
};

export function Settings({ tab, onTab, status, accessKey, signedIn, onKey, archived, onOpen, onUnarchive }: Props) {
  return (
    <div className="page settings">
      <Topbar crumbs={[{ label: "FinDojo", href: "/" }, { label: "Settings" }]} />
      <div className="mb-6"><Tabs variant="glass" size="lg" label="Settings" items={SETTINGS_TABS} value={tab} onChange={onTab} /></div>
      <div className="settings__body">
        {tab === "analogies" && <AnalogsPage />}

        {tab === "data" && (
          <section>
            <p className="lede">Every rule is judged on this frozen snapshot. Its hash goes into the commitment on Solana, so a verdict names the exact data it was computed on.</p>
            <KV id="data-status" rows={[
              ["Pools", <><b>{status.pools}</b> Solana pools, <b>{status.dead_pools}</b> dead today</>],
              ["Period", `${day(status.from)} to ${day(status.to)}`],
              ["Candles", `${status.candles.toLocaleString()} hourly bars`],
              ["DEXes", status.dexes.join(", ")],
              ["Snapshot", <span className="mono wrap">{status.snapshot}</span>],
              ["Engine", <span className="mono">{status.engine}</span>],
              ["Solana", status.cluster === "offline" ? "offline demo, commitments kept in a local file" : `${status.cluster}${status.server_wallet ? ", server wallet available" : ""}`],
              ["Language model", status.translator ? "on: words to rule, edit by order, explain" : "off: fill the fields"],
              ["Voice", status.voice ? "on" : "off"],
            ]} />
            <p id="attribution" className="attribution"><a href="https://www.coingecko.com/en/api" target="_blank" rel="noreferrer">Data provided by CoinGecko</a></p>
          </section>
        )}

        {tab === "key" && (
          <section>
            <p className="lede">Your strategies are listed under this key. Use the same key in another browser, or in an MCP client as the header <code>X-Veredicto-Key</code>, to see them there.</p>
            {signedIn && <p className="hint">This key is signed in as {signedIn}: in an MCP client it sees every strategy of the account.</p>}
            <form className="keyform" onSubmit={(e) => { e.preventDefault(); const v = new FormData(e.currentTarget).get("key") as string; if (v.trim()) onKey(v.trim()); }}>
              <Input id="access-key" name="key" className="flex-1" inputClassName="mono" defaultValue={accessKey} key={accessKey} aria-label="Access key" autoComplete="off" spellCheck={false} />
              <Button type="submit">Use this key</Button>
            </form>
          </section>
        )}

        {tab === "archived" && (
          <section className="rows">
            {archived.length === 0 && <p className="hint">Nothing archived. Archiving hides a strategy from the list; nothing is deleted.</p>}
            {archived.map((r) => (
              <div key={r.id} className="rowlink archived-row">
                <a href={`/s/${r.id}`} onClick={(e) => { e.preventDefault(); onOpen(r.id); }}><Avatar id={r.id} size={28} /><strong>{r.title}</strong></a>
                <span>{r.preview}</span>
                <Button type="button" size="sm" onClick={() => onUnarchive(r.id)}>Unarchive</Button>
              </div>
            ))}
          </section>
        )}
      </div>
    </div>
  );
}
