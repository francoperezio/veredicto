export type Condition = { indicator: string; window: number; params?: Record<string, number | string> | null; operator: string; value: number };
export type Assumption = { field: string; value: unknown; reason: string };
export type Rule = {
  version?: string;
  name: string;
  timeframe: string;
  universe: {
    network?: string; dexes: string[]; min_volume_24h_usd: number; min_pool_age_hours: number;
    max_pool_age_hours?: number | null; include_dead_pools?: boolean; period: { from: string; to: string };
  };
  entry: { logic: string; conditions: Condition[] };
  exit: { max_bars: number; stop_loss_pct?: number | null; take_profit_pct?: number | null; trailing_stop_pct?: number | null };
  sizing: { notional_usd: number; max_open_positions: number; max_pct_bar_volume: number; cooldown_bars: number };
  assumptions?: Assumption[];
  original_text?: string;
};
export type FieldError = { field: string; message: string };
export type Scope = { pools: number; dead_pools: number; bars: number; timeframe: string; from: string; to: string;
  development: { from: string; to: string }; final: { from: string; to: string } };
export type RuleCard = { valid: boolean; rule: Rule; rule_sha256: string; plain_text: string; scope: Scope };
export type Counters = { runs: number; rules_tried: number; limit_per_hour: number };
export type Metrics = { trades: number; days: number; net_pnl_usd: number; period_return: number; annual_return: number;
  sharpe: number; max_drawdown: number; win_rate: number; trades_in_dead_pools: number; forced_liquidations: number;
  pools_in_scope: number; dead_pools_in_scope: number; costs_usd: { fees: number; impact: number; network: number } };
export type Finding = { kind: string; step: number; usd: number; title: string; detail: string; change: { field: string; value: number; label: string } | null };
// A pool the rule traded, with the stretch of candles that holds most of its trades.
export type Mark = { entry: number; exit: number; entry_price: number; exit_price: number; net_pnl_usd: number; reason: string };
export type Pool = { address: string; name: string; dex: string; dead: boolean; trades: number; net_pnl_usd: number;
  bar_seconds: number; t0: number; candles: number[][]; marks: Mark[] };
export type Exploration = { diagnosis?: Finding[]; pools?: Pool[]; label: string; period: { from: string; to: string }; metrics: Metrics;
  equity_curve: { ts: number; net_pnl_usd: number }[]; rule_sha256: string; counters: Counters };
export type FreezeCard = { study_id: string; commit: Record<string, unknown>; commit_sha256: string; memo: string;
  memo_program: string; signer: string; signed_by_server: boolean; cluster: string; estimated_fee_sol: number; signature: string | null };
export type Test = { id: string; name: string; passed: boolean; [k: string]: unknown };
export type Report = { verdict: "holds" | "does_not_hold" | "insufficient_data"; reasons: string[]; tests: Test[]; metrics: Metrics;
  final_period: { from: string; to: string }; note: string; rule: Rule; rule_sha256: string; plain_text: string;
  exploratory_runs: number; rules_tried: number; snapshot: string; engine: string;
  commitment: { commit_sha256: string; memo: string; signature: string; signer: string; signed_by_server: boolean; signed_by: string;
    slot: number; block_time: number; cluster: string; explorer_url: string; what_it_proves: string };
  study_id: string; seed: number; [k: string]: any };
export type Message = { id: number; role: string; kind: "text" | "rule" | "proposal" | "questions" | "manual" | "note" | "exploration" | "freeze" | "report" | "chart"; content: any; created_at: number };
export type Study = { id: string; title: string; status: "draft" | "frozen" | "done"; rule: Rule | null; counters: Counters;
  messages: Message[]; has_report: boolean; signature: string | null; explorer_url?: string; archived: boolean; parent_id: string | null };
export type StudyRow = { id: string; title: string; status: string; updated_at: number; archived: boolean; preview: string };
export type DataStatus = { snapshot: string; from: string; to: string; pools: number; dead_pools: number; candles: number;
  dexes: string[]; indicators: string[]; timeframes: string[]; engine: string; cluster: string; server_wallet: string | null; translator: boolean; voice: boolean; runs?: { feed: "coingecko" | "replay" | null; max_pools: number }; privy_app_id: string | null };
// Paper runs: real prices, simulated money. All timestamps are unix seconds.
let clockSkew = 0;   // server clock minus this browser's: an offline replay may run fast
export const serverNow = () => Date.now() / 1000 + clockSkew;
export type Run = { id: string; study_id: string; status: "running" | "finished" | "stopped"; feed: "coingecko" | "replay"; rule_sha256: string;
  started_at: number; ends_at: number; finished_at: number | null; capital_usd: number; balance_usd: number; pnl_usd: number; pnl_pct: number;
  trades: number; open_positions: number; pools: number; last_bar_ts: number | null; next_bar_ts: number; updated_at: number };
export type RunTrade = { pool: string; name: string; dex: string; entry_ts: number; exit_ts: number | null; entry_price: number; exit_price: number | null;
  notional_usd: number; net_pnl: number; reason: string; open: boolean;
  fees?: number; impact?: number; network?: number; size_capped?: boolean };   // costs already inside net_pnl; absent in runs stored before they were kept
export type RunDetail = Omit<Run, "trades"> & { plain_text: string; trades: RunTrade[]; equity: [number, number][]; skipped: Record<string, unknown> };
export type Verification = { result: "match" | "no match"; match: boolean; signature: string; memo_on_chain: string | null;
  recomputed_sha256: string | null; block_time: number | null; slot: number | null; signer: string; signed_by: string; cluster: string;
  explorer_url: string; study_id: string; plain_text: string; verdict: string };

export class ApiError extends Error {
  constructor(public status: number, public detail: any) {
    super(typeof detail === "string" ? detail : detail?.message ?? "Request failed");
  }
  get errors(): FieldError[] {
    return this.detail?.errors ?? [];
  }
}

// The access key groups a person's studies, here and in the MCP server. It is made on the first visit and kept in this browser.
export const accessKey = {
  get: (): string => {
    let k = localStorage.getItem("veredicto:key");
    if (!k) { k = crypto.randomUUID().replace(/-/g, ""); localStorage.setItem("veredicto:key", k); }
    return k;
  },
  set: (k: string) => localStorage.setItem("veredicto:key", k.trim()),
};

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(`/api${path}`, {
    method,
    headers: { "X-Veredicto-Key": accessKey.get(), ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(r.status, data?.detail ?? r.statusText);
  return data as T;
}

export type User = { name: string | null; email: string | null; avatar: string | null; provider: string; wallet: string | null; funded: boolean };

export const api = {
  me: () => call<{ user: User | null }>("GET", "/me").then((r) => r.user),
  privySignIn: (token: string) => call<{ user: User }>("POST", "/auth/privy", { token }).then((r) => r.user),
  fundWallet: () => call<{ signature: string }>("POST", "/wallet/fund"),
  signOut: async () => { await call("POST", "/auth/logout"); localStorage.removeItem("veredicto:key"); location.assign("/app"); },
  status: () => call<DataStatus>("GET", "/data/status"),
  studies: (archived = false) => call<{ studies: StudyRow[] }>("GET", `/studies${archived ? "?archived=true" : ""}`).then((r) => r.studies),
  duplicate: (id: string) => call<Study>("POST", `/studies/${id}/duplicate`),
  archive: (id: string, archived: boolean) => call<Study>("POST", `/studies/${id}/archive`, { archived }),
  rename: (id: string, title: string) => call<Study>("POST", `/studies/${id}/title`, { title }),
  newStudy: (title: string) => call<Study>("POST", "/studies", { title }),
  study: (id: string) => call<Study>("GET", `/studies/${id}`),
  sendText: (id: string, text: string, rule?: Rule) => call<Study>("POST", `/studies/${id}/messages`, { kind: "text", text, rule }),
  setRule: (id: string, rule: Rule) => call<Study>("POST", `/studies/${id}/messages`, { kind: "rule", rule }),
  validate: (rule: Rule) => call<RuleCard>("POST", "/rules/validate", { rule }),
  explore: (study_id: string) => call<Exploration>("POST", "/rules/explore", { study_id }),
  freeze: (study_id: string, wallet?: string) => call<FreezeCard>("POST", "/rules/freeze", { study_id, wallet }),
  verdict: (study_id: string, signature?: string) => call<Report>("POST", "/rules/verdict", { study_id, signature }),
  report: (study_id: string) => call<Report>("GET", `/reports/${study_id}`),
  explain: (study_id: string, question: string) => call<{ text: string; source: "model" | "template" }>("POST", `/reports/${study_id}/explain`, { question }),
  transcribe: async (audio: Blob, lang: string) => {
    const form = new FormData();
    form.append("lang", lang);
    form.append("file", audio, audio.type.includes("mp4") ? "voice.m4a" : "voice.webm");   // Safari records MP4, the rest WebM
    const r = await fetch("/api/voice/transcribe", { method: "POST", body: form });
    const data = await r.json().catch(() => null);
    if (!r.ok) throw new ApiError(r.status, data?.detail ?? r.statusText);
    return data.text as string;
  },
  chart: (study_id: string, id: string, query = "") => call<any>("GET", `/reports/${study_id}/charts/${id}${query}`),
  catalog: () => call<{ gallery: { id: string; title: string; look_for: string }[]; label: string }>("GET", "/charts/catalog"),
  requestChart: (study_id: string, text: string) => call<{ status: "chart" | "nearest"; chart?: any; note?: string; templates?: { id: string; title: string; look_for: string }[] }>("POST", "/charts/request", { study_id, text }),
  runs: (study_id: string) => call<{ runs: Run[]; now: number }>("GET", `/studies/${study_id}/runs`).then((r) => { clockSkew = r.now - Date.now() / 1000; return r.runs; }),
  run: (id: string) => call<RunDetail>("GET", `/runs/${id}`),
  startRun: (study_id: string, duration_hours: number) => call<Run>("POST", `/studies/${study_id}/runs`, { duration_hours }),
  stopRun: (id: string) => call<Run>("POST", `/runs/${id}/stop`),
  verify: (signature: string) => call<Verification>("GET", `/verify/${signature}`),
};
