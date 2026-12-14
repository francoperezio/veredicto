"""Studies, their thread, exploration counters and reports. One SQLite file, same as the pool registry,
or Postgres when DATABASE_URL is set (the hosted service, whose disk does not last between requests)."""
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

EXPLORATIONS_PER_HOUR = 30
LANDING_PER_HOUR = 8        # rules one visitor can try from the landing page in an hour
LANDING_PER_DAY = 400       # and all visitors together in a day: the ceiling on what the landing spends on the model

SCHEMA = """
CREATE TABLE IF NOT EXISTS studies (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft',      -- draft | frozen | done
  rule_json TEXT,
  commit_json TEXT,
  commit_sha256 TEXT,
  signature TEXT,
  signer TEXT,
  signed_by_server INTEGER NOT NULL DEFAULT 0,
  block_time INTEGER,
  slot INTEGER,
  cluster TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  study_id TEXT NOT NULL REFERENCES studies(id),
  role TEXT NOT NULL,                         -- user | system
  kind TEXT NOT NULL,                         -- text | rule | exploration | freeze | report
  content_json TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS explorations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  study_id TEXT NOT NULL REFERENCES studies(id),
  rule_sha256 TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
  commit_sha256 TEXT PRIMARY KEY,
  study_id TEXT NOT NULL REFERENCES studies(id),
  report_json TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  provider TEXT NOT NULL,                     -- privy (google | github in accounts made before it)
  subject TEXT NOT NULL,                      -- the provider's id for the person (Privy's DID)
  email TEXT, name TEXT, avatar TEXT,
  created_at INTEGER NOT NULL,
  UNIQUE (provider, subject)
);
CREATE TABLE IF NOT EXISTS key_links (       -- access keys signed in to an account (one per browser)
  key_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (            -- paper runs: a copy of the rule followed on live prices (engine/live.py)
  id TEXT PRIMARY KEY,
  study_id TEXT NOT NULL REFERENCES studies(id),   -- the run belongs to whoever owns the study
  rule_json TEXT NOT NULL,                    -- the run's own copy: later edits of the draft do not reach it
  rule_sha256 TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'running',     -- running | finished | stopped
  feed TEXT NOT NULL,
  pools_json TEXT NOT NULL,
  started_at INTEGER NOT NULL,
  ends_at INTEGER NOT NULL,
  finished_at INTEGER,
  capital_usd DOUBLE PRECISION NOT NULL,
  balance_usd DOUBLE PRECISION NOT NULL,
  n_trades INTEGER NOT NULL DEFAULT 0,
  open_positions INTEGER NOT NULL DEFAULT 0,
  last_bar_ts INTEGER,
  last_tick_at INTEGER,
  detail_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS landing_tries (   -- rules typed on the landing page: one row per call that reached the model
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  who TEXT NOT NULL,                          -- hash of the caller's address
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS landing_cache (   -- the answer to each text, so the same sentence is paid for once
  key TEXT PRIMARY KEY,
  result_json TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (          -- what callers do (api/events.py): one row per call that changes or opens something
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  who TEXT NOT NULL,                          -- hash of the access key, or 'ip:' + hash of the address without one
  method TEXT NOT NULL,
  route TEXT NOT NULL,                        -- the route's template: what to group by
  path TEXT NOT NULL,
  status INTEGER NOT NULL,
  detail TEXT NOT NULL DEFAULT ''             -- the JSON body, cut short: the words they typed
);
"""


COLUMNS = ("owner_key TEXT NOT NULL DEFAULT ''",      # hash of the access key that owns the study ('' = no key)
           "archived INTEGER NOT NULL DEFAULT 0",
           "parent_id TEXT",                           # the study this one was duplicated from
           "inherited_hashes_json TEXT")              # rules tried in its ancestors that have no exploration row
USER_COLUMNS = ("wallet TEXT",                         # the person's Solana wallet (Privy's embedded one)
                "funded_at INTEGER")                   # when the server sent it devnet SOL; once per account
RUN_COLUMNS = ("pools_meta_json TEXT",)            # address, dex, name, fee of the pools watched; NULL in runs older than the column
ADDED = [("studies", c) for c in COLUMNS] + [("users", c) for c in USER_COLUMNS] + [("runs", c) for c in RUN_COLUMNS]

class LimitReached(Exception):
    """More than 30 explorations of one study in one hour."""


class Frozen(Exception):
    """The study is frozen: its rule cannot change."""


class _PerThread:
    """One SQLite connection per thread. The API answers requests on a thread pool, and a single shared
    connection mixes up the cursors of requests that run at the same time."""

    def __init__(self, path):
        self.path, self.local = str(path), threading.local()

    def __getattr__(self, name):
        db = getattr(self.local, "db", None)
        if db is None:
            db = self.local.db = sqlite3.connect(self.path, timeout=30)
            db.row_factory = sqlite3.Row
        return getattr(db, name)


class _Row(dict):
    """A Postgres row read like sqlite3.Row: by column name or by position."""

    def __getitem__(self, k):
        return list(self.values())[k] if isinstance(k, int) else super().__getitem__(k)


class _Cursor:
    def __init__(self, cur):
        self.cur = cur

    @property
    def lastrowid(self):
        return self.cur.fetchone()["id"] if self.cur.description else None

    @property
    def rowcount(self):
        return self.cur.rowcount

    def fetchone(self):
        return self.cur.fetchone()

    def fetchall(self):
        return self.cur.fetchall()

    def __iter__(self):
        return iter(self.cur.fetchall())


class _Postgres:
    """The few sqlite3 calls this module makes, on Postgres. One autocommit connection per thread."""

    def __init__(self, url: str):
        self.url, self.local = url, threading.local()

    def _conn(self):
        import psycopg

        c = getattr(self.local, "db", None)
        if c is None or c.closed:
            c = self.local.db = psycopg.connect(self.url, autocommit=True, row_factory=lambda cur: (
                lambda values: _Row(zip([d.name for d in cur.description], values))))
        return c

    def execute(self, sql: str, params=()):
        sql = sql.replace("?", "%s")
        if sql.lstrip().upper().startswith("INSERT INTO MESSAGES"):     # sqlite's lastrowid
            sql += " RETURNING id"
        return _Cursor(self._conn().execute(sql, params))

    def executescript(self, script: str):
        script = script.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        self._conn().execute(script)

    def commit(self):
        pass


def connect(path: Path | str):
    if os.environ.get("DATABASE_URL") and str(path) != ":memory:":
        db = _Postgres(os.environ["DATABASE_URL"])
        db.executescript(SCHEMA)
        for table, column in ADDED:
            db.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column}")
        return db
    if str(path) == ":memory:":         # a private database: one connection is the only way to share it
        db = sqlite3.connect(path, check_same_thread=False)
        db.row_factory = sqlite3.Row
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = _PerThread(path)
    db.executescript(SCHEMA)
    for table, column in ADDED:
        try:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
        except sqlite3.OperationalError:                       # the column is already there
            pass
    db.commit()
    return db


def _now(now=None) -> int:
    return int(now if now is not None else time.time())


def create_study(db, title: str, now=None, owner: str = "") -> str:
    sid = uuid.uuid4().hex[:12]
    db.execute("INSERT INTO studies (id, title, owner_key, created_at, updated_at) VALUES (?,?,?,?,?)", (sid, title, owner, _now(now), _now(now)))
    db.commit()
    return sid


def duplicate(db, sid: str, owner: str = "", now=None) -> str:
    """A new draft with the same rule. It inherits every exploration and every rule tried, so N keeps counting."""
    src = get_study(db, sid)
    new = create_study(db, f"Copy of {src['title']}"[:120], now, owner)
    tried = set(src["inherited_hashes"])
    if src["status"] != "draft" and src["commit"]:
        tried.add(src["commit"]["rule_sha256"])
    db.execute("UPDATE studies SET rule_json = ?, parent_id = ?, inherited_hashes_json = ? WHERE id = ?",
               (json.dumps(src["rule"]) if src["rule"] else None, sid, json.dumps(sorted(tried)), new))
    db.execute("INSERT INTO explorations (study_id, rule_sha256, created_at) SELECT CAST(? AS TEXT), rule_sha256, created_at FROM explorations WHERE study_id = ? ORDER BY id",
               (new, sid))
    db.commit()
    return new


def set_title(db, sid: str, title: str) -> None:
    db.execute("UPDATE studies SET title = ? WHERE id = ?", (title, sid))
    db.commit()


def set_archived(db, sid: str, archived: bool) -> None:
    """Archiving hides a study from the list. Its thread, counters and report stay as they are."""
    db.execute("UPDATE studies SET archived = ? WHERE id = ?", (int(archived), sid))
    db.commit()


def get_study(db, sid: str) -> dict | None:
    row = db.execute("SELECT * FROM studies WHERE id = ?", (sid,)).fetchone()
    if row is None:
        return None
    s = dict(row)
    s["rule"] = json.loads(s.pop("rule_json")) if s["rule_json"] else None
    s["commit"] = json.loads(s.pop("commit_json")) if s["commit_json"] else None
    s["signed_by_server"], s["archived"] = bool(s["signed_by_server"]), bool(s["archived"])
    s["inherited_hashes"] = json.loads(s.pop("inherited_hashes_json") or "[]")
    s["counters"] = counters(db, sid)
    return s


VERDICT_WORDS = {"holds": "holds", "does_not_hold": "does not hold", "insufficient_data": "not enough data"}


def preview(kind: str | None, c: dict) -> str:
    """The last message of a study in one line, for the list."""
    if kind is None:
        return "No rule yet"
    if kind == "exploration":
        return f"Tested on development: {c['metrics']['trades']} trades"
    if kind == "freeze":
        return "Frozen, waiting for the verdict"
    if kind == "report":
        return f"Verdict: {VERDICT_WORDS.get(c['verdict'], c['verdict'])}"
    if kind == "questions":
        return c["questions"][0]["question"] if c.get("questions") else "A few questions"
    return c.get("text") or c.get("headline") or c.get("plain_text") or c.get("reason") or c.get("original_text") or kind


def list_studies(db, owner: str = "", archived: bool = False) -> list[dict]:
    """The studies of one access key, each with its last message as a preview. Archived ones only when asked for."""
    rows = db.execute("""SELECT s.id, s.title, s.status, s.archived, s.parent_id, s.created_at, s.updated_at, m.kind, m.content_json
                         FROM studies s LEFT JOIN messages m ON m.id = (SELECT MAX(id) FROM messages WHERE study_id = s.id)
                         WHERE s.owner_key = ? AND (s.archived = 0 OR ? = 1) ORDER BY s.updated_at DESC, s.id""", (owner, int(archived))).fetchall()
    out = []
    for r in rows:
        row = {k: r[k] for k in ("id", "title", "status", "parent_id", "created_at", "updated_at")}
        out.append({**row, "archived": bool(r["archived"]), "preview": preview(r["kind"], json.loads(r["content_json"] or "{}"))})
    return out


def set_rule(db, sid: str, rule: dict, now=None) -> None:
    if db.execute("SELECT status FROM studies WHERE id = ?", (sid,)).fetchone()["status"] != "draft":
        raise Frozen(sid)
    db.execute("UPDATE studies SET rule_json = ?, updated_at = ? WHERE id = ?", (json.dumps(rule), _now(now), sid))
    db.commit()


def add_message(db, sid: str, role: str, kind: str, content: dict, now=None) -> int:
    cur = db.execute("INSERT INTO messages (study_id, role, kind, content_json, created_at) VALUES (?,?,?,?,?)",
                     (sid, role, kind, json.dumps(content), _now(now)))
    db.execute("UPDATE studies SET updated_at = ? WHERE id = ?", (_now(now), sid))
    db.commit()
    return cur.lastrowid


def messages(db, sid: str) -> list[dict]:
    rows = db.execute("SELECT id, role, kind, content_json, created_at FROM messages WHERE study_id = ? ORDER BY id", (sid,)).fetchall()
    return [{"id": r["id"], "role": r["role"], "kind": r["kind"], "content": json.loads(r["content_json"]),
             "created_at": r["created_at"]} for r in rows]


def record_exploration(db, sid: str, rule_sha256: str, now=None) -> dict:
    """Count one exploratory run. Raises LimitReached, without counting, on the 31st within an hour."""
    now = _now(now)
    recent = db.execute("SELECT COUNT(*) FROM explorations WHERE study_id = ? AND created_at > ?", (sid, now - 3600)).fetchone()[0]
    if recent >= EXPLORATIONS_PER_HOUR:
        raise LimitReached(f"limit of {EXPLORATIONS_PER_HOUR} explorations per study per hour reached")
    db.execute("INSERT INTO explorations (study_id, rule_sha256, created_at) VALUES (?,?,?)", (sid, rule_sha256, now))
    db.commit()
    return counters(db, sid)


def explored_hashes(db, sid: str) -> list[str]:
    """Every rule tried in this study and, for a duplicate, in the studies it comes from."""
    own = {r[0] for r in db.execute("SELECT DISTINCT rule_sha256 FROM explorations WHERE study_id = ?", (sid,))}
    row = db.execute("SELECT inherited_hashes_json FROM studies WHERE id = ?", (sid,)).fetchone()
    return sorted(own | set(json.loads(row[0] or "[]") if row else []))


def counters(db, sid: str, frozen_rule_sha256: str | None = None) -> dict:
    """runs: every exploratory call. rules_tried (N): distinct rule hashes, plus the frozen rule if new."""
    runs = db.execute("SELECT COUNT(*) FROM explorations WHERE study_id = ?", (sid,)).fetchone()[0]
    hashes = set(explored_hashes(db, sid))
    if frozen_rule_sha256:
        hashes.add(frozen_rule_sha256)
    return {"runs": runs, "rules_tried": len(hashes), "limit_per_hour": EXPLORATIONS_PER_HOUR}


def judged_before(db, sid: str, snapshot: str) -> list[str]:
    """Rules the owner of this study already froze on this snapshot in other studies, minus the ones this
    study counts itself. Each one had its look at the same final period, so T4 counts them too."""
    owner = db.execute("SELECT owner_key FROM studies WHERE id = ?", (sid,)).fetchone()[0]
    if not owner:      # ponytail: no key, no identity; a fresh anonymous key also starts at zero, only an account closes that
        return []
    rows = db.execute("SELECT commit_json FROM studies WHERE owner_key = ? AND id != ? AND commit_json IS NOT NULL", (owner, sid)).fetchall()
    commits = [json.loads(r[0]) for r in rows]
    return sorted({c["rule_sha256"] for c in commits if c["snapshot"] == snapshot} - set(explored_hashes(db, sid)))


def freeze(db, sid: str, commit: dict, commit_sha256: str, signer: str | None, signed_by_server: bool, cluster: str,
           now=None) -> None:
    """Lock the rule and store what is about to be signed. From here on the rule cannot change."""
    db.execute("""UPDATE studies SET status = 'frozen', commit_json = ?, commit_sha256 = ?, signer = ?,
                  signed_by_server = ?, cluster = ?, updated_at = ? WHERE id = ? AND status = 'draft'""",
               (json.dumps(commit), commit_sha256, signer, int(signed_by_server), cluster, _now(now), sid))
    db.commit()


def confirm_signature(db, sid: str, signature: str, signer: str, block_time: int, slot: int, now=None) -> None:
    db.execute("UPDATE studies SET signature = ?, signer = ?, block_time = ?, slot = ?, updated_at = ? WHERE id = ?",
               (signature, signer, block_time, slot, _now(now), sid))
    db.commit()


def get_report(db, commit_sha256: str) -> dict | None:
    row = db.execute("SELECT report_json FROM reports WHERE commit_sha256 = ?", (commit_sha256,)).fetchone()
    return json.loads(row[0]) if row else None


def report_of_study(db, sid: str) -> dict | None:
    row = db.execute("SELECT report_json FROM reports WHERE study_id = ?", (sid,)).fetchone()
    return json.loads(row[0]) if row else None


def final_report(db, sid: str, commit_sha256: str, compute, now=None) -> dict:
    """The final period runs once per fingerprint: a second request returns the stored report."""
    saved = get_report(db, commit_sha256)
    if saved is not None:
        return saved
    report = compute()
    text = report if isinstance(report, str) else json.dumps(report)
    db.execute("INSERT INTO reports (commit_sha256, study_id, report_json, created_at) VALUES (?,?,?,?)",
               (commit_sha256, sid, text, _now(now)))
    db.execute("UPDATE studies SET status = 'done', updated_at = ? WHERE id = ?", (_now(now), sid))
    db.commit()
    return json.loads(text)


def study_by_signature(db, signature: str) -> dict | None:
    row = db.execute("SELECT id FROM studies WHERE signature = ?", (signature,)).fetchone()
    return get_study(db, row[0]) if row else None


# --- accounts: a social login links the browser's access key to a person -------------------------

def upsert_user(db, provider: str, subject: str, email: str | None, name: str | None, avatar: str | None, now=None,
                wallet: str | None = None) -> str:
    row = db.execute("SELECT id FROM users WHERE provider = ? AND subject = ?", (provider, subject)).fetchone()
    if row:                                             # a sign-in before the wallet exists keeps the one on record
        db.execute("UPDATE users SET email = ?, name = ?, avatar = ?, wallet = COALESCE(?, wallet) WHERE id = ?",
                   (email, name, avatar, wallet, row["id"]))
        db.commit()
        return row["id"]
    uid = uuid.uuid4().hex[:16]
    db.execute("INSERT INTO users (id, provider, subject, email, name, avatar, wallet, created_at) VALUES (?,?,?,?,?,?,?,?)",
               (uid, provider, subject, email, name, avatar, wallet, _now(now)))
    db.commit()
    return uid


def users(db) -> list[dict]:
    """Everyone who signed in, newest first, with how much they made."""
    return [dict(r) for r in db.execute("""SELECT u.id, u.email, u.name, u.wallet, u.created_at,
        (SELECT COUNT(*) FROM studies s WHERE s.owner_key = 'user:' || u.id) AS studies,
        (SELECT COUNT(*) FROM studies s WHERE s.owner_key = 'user:' || u.id AND s.status = 'done') AS verdicts,
        (SELECT MAX(s.updated_at) FROM studies s WHERE s.owner_key = 'user:' || u.id) AS last_active
        FROM users u ORDER BY u.created_at DESC""")]


def link_key(db, key_hash: str, user_id: str, now=None) -> None:
    """Sign this key in to the account; the studies it made while anonymous move to the account."""
    db.execute("DELETE FROM key_links WHERE key_hash = ?", (key_hash,))
    db.execute("INSERT INTO key_links (key_hash, user_id, created_at) VALUES (?,?,?)", (key_hash, user_id, _now(now)))
    db.execute("UPDATE studies SET owner_key = ? WHERE owner_key = ?", (f"user:{user_id}", key_hash))
    db.commit()


def unlink_key(db, key_hash: str) -> None:
    db.execute("DELETE FROM key_links WHERE key_hash = ?", (key_hash,))
    db.commit()


def user_of_key(db, key_hash: str) -> dict | None:
    row = db.execute("""SELECT u.id, u.provider, u.email, u.name, u.avatar, u.wallet, u.funded_at FROM key_links k JOIN users u ON u.id = k.user_id
                        WHERE k.key_hash = ?""", (key_hash,)).fetchone()
    return dict(row) if row else None


# --- paper runs: the last computed state of each; engine/live.py recomputes it from scratch on every tick ---

def create_run(db, study_id: str, rule: dict, rule_sha256: str, feed: str, pools: list[str], started_at: int, ends_at: int,
               capital_usd: float, pools_meta: list[dict] | None = None) -> str:
    rid = uuid.uuid4().hex[:12]
    db.execute("""INSERT INTO runs (id, study_id, rule_json, rule_sha256, feed, pools_json, started_at, ends_at, capital_usd, balance_usd, pools_meta_json)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
               (rid, study_id, json.dumps(rule), rule_sha256, feed, json.dumps(pools), started_at, ends_at, capital_usd, capital_usd,
                json.dumps(pools_meta) if pools_meta else None))
    db.commit()
    return rid


def _run(row) -> dict:
    r = dict(row)
    r["rule"], r["pools"], r["detail"] = json.loads(r.pop("rule_json")), json.loads(r.pop("pools_json")), json.loads(r.pop("detail_json"))
    r["pools_meta"] = json.loads(r.pop("pools_meta_json", None) or "null")
    return r


def get_run(db, rid: str) -> dict | None:
    row = db.execute("SELECT * FROM runs WHERE id = ?", (rid,)).fetchone()
    return _run(row) if row else None


def runs_of_study(db, sid: str) -> list[dict]:
    """Newest first."""
    return [_run(r) for r in db.execute("SELECT * FROM runs WHERE study_id = ? ORDER BY started_at DESC, id", (sid,)).fetchall()]


def running_runs(db, owner: str | None = None) -> list[dict]:
    """Every run still going, or those of one owner (through the study, so they follow it when the key signs in)."""
    if owner is None:
        return [_run(r) for r in db.execute("SELECT * FROM runs WHERE status = 'running' ORDER BY started_at, id").fetchall()]
    return [_run(r) for r in db.execute("""SELECT r.* FROM runs r JOIN studies s ON s.id = r.study_id
                                           WHERE r.status = 'running' AND s.owner_key = ? ORDER BY r.started_at, r.id""", (owner,)).fetchall()]


def save_tick(db, rid: str, state: dict, now=None) -> None:
    """Store what live.evaluate returned. A run that is no longer running is frozen: the write is a no-op."""
    detail = {k: state[k] for k in ("trades", "equity", "skipped")}
    db.execute("""UPDATE runs SET balance_usd = ?, n_trades = ?, open_positions = ?, last_bar_ts = ?, last_tick_at = ?, detail_json = ?
                  WHERE id = ? AND status = 'running'""",
               (state["balance_usd"], len(state["trades"]), state["open_positions"], state["last_bar_ts"], _now(now), json.dumps(detail), rid))
    db.commit()


def finish_run(db, rid: str, status: str, finished_at: int) -> None:
    db.execute("UPDATE runs SET status = ?, finished_at = ? WHERE id = ? AND status = 'running'", (status, finished_at, rid))
    db.commit()


def claim_funding(db, user_id: str, now=None) -> bool:
    """Mark the account as funded. True only for the one caller that gets to send the SOL."""
    cur = db.execute("UPDATE users SET funded_at = ? WHERE id = ? AND funded_at IS NULL AND wallet IS NOT NULL", (_now(now), user_id))
    db.commit()
    return cur.rowcount == 1


def release_funding(db, user_id: str) -> None:
    """The transfer failed: the account may ask again."""
    db.execute("UPDATE users SET funded_at = NULL WHERE id = ?", (user_id,))
    db.commit()


def landing_cached(db, key: str) -> dict | None:
    row = db.execute("SELECT result_json FROM landing_cache WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def landing_remember(db, key: str, result: dict, now=None) -> None:
    db.execute("INSERT INTO landing_cache (key, result_json, created_at) VALUES (?,?,?) ON CONFLICT (key) DO NOTHING",
               (key, json.dumps(result), _now(now)))
    db.commit()


def record_landing_try(db, who: str, now=None) -> None:
    """Count one landing try. Raises LimitReached, without counting, past the visitor's hour or the day's total."""
    now = _now(now)
    mine = db.execute("SELECT COUNT(*) FROM landing_tries WHERE who = ? AND created_at > ?", (who, now - 3600)).fetchone()[0]
    if mine >= LANDING_PER_HOUR:
        raise LimitReached(f"limit of {LANDING_PER_HOUR} rules per hour from this page reached: open the app to keep going")
    today = db.execute("SELECT COUNT(*) FROM landing_tries WHERE created_at > ?", (now - 86400,)).fetchone()[0]
    if today >= LANDING_PER_DAY:
        raise LimitReached("this page has tried all the rules it can today: open the app to test yours")
    db.execute("INSERT INTO landing_tries (who, created_at) VALUES (?,?)", (who, now))
    db.commit()
