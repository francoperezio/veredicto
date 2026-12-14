"""HTTP API. One service: these routes plus the built web app.

    uv run uvicorn api.main:app --reload                 real snapshot (data/snapshots/main)
    VEREDICTO_SNAPSHOT=fixtures uv run uvicorn api.main:app     offline demo, no API key
"""
import contextlib
import hashlib
import os
import re
import time
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

import mcp_server
from api import auth, events, landing, runs, voice
from api.solana import Chain, LocalChain
from engine import commit as commitment
from engine import ask
from engine import report as full_report
from engine import analogs, charts, costs_validation, live, simulate, snapshot, store, translator, verdict
from engine.cg import Coingecko
from engine.config import DATA_DIR, DEXES, FIXTURES_DIR, ROOT, load_env
from engine.rule import INDICATORS, TIMEFRAMES, Rule, describe, parse
from engine.universe import Panel


class StudyIn(BaseModel):
    title: str = "New study"


class MessageIn(BaseModel):
    kind: str = "text"            # text | rule
    text: str | None = None
    rule: dict | None = None


class RuleIn(BaseModel):
    rule: dict


class StudyRef(BaseModel):
    study_id: str


class FreezeIn(BaseModel):
    study_id: str
    wallet: str | None = None     # the address that will sign; omit to use the server's fallback wallet


class AnalogsIn(BaseModel):
    pool: str
    ts: int | None = None
    window: int = analogs.WINDOW
    horizons: list[int] = list(analogs.HORIZONS)
    k: int = analogs.K
    min_neighbors: int = analogs.MIN_NEIGHBORS
    format: str = "json"


class ChartIn(BaseModel):
    chart: str
    pool: str | None = None
    by: str | None = None
    format: str = "json"


class ChartRequestIn(BaseModel):
    study_id: str
    text: str = Field(min_length=1, max_length=500)


class ExplainIn(BaseModel):
    question: str = ""


class VerdictIn(BaseModel):
    study_id: str
    signature: str | None = None  # omit when the server signs


QUESTION = re.compile(r"\?|^\s*(why|where|what|how|which|who|did|does|is|are)\b", re.I)   # words that ask, with or without the mark
QUESTIONS_PER_HOUR = 30      # charts asked for in one study in an hour: two model calls each

PROVES = ("This exact rule existed at that time, before the final period ran. "
          "It does not prove no other rules were tried: see the counters and test T4.")
PROVES_OFFLINE = ("Offline demo: the fingerprint is kept in a local file on this machine, not on Solana, so it proves nothing to anyone else. "
                  "Run the service with a Solana cluster to get a public, timestamped commitment.")


class ArchiveIn(BaseModel):
    archived: bool = True


def key_hash_of(x_veredicto_key: str = Header("")) -> str:
    """A hash of the access key the caller sends, '' without one. The key itself is never stored."""
    key = x_veredicto_key.strip()
    return hashlib.sha256(key.encode()).hexdigest()[:32] if key else ""


def owner_of(request: Request, key_hash: str = Depends(key_hash_of)) -> str:
    """The caller's identity: their account when this key is signed in, else the key's hash.
    Where sign-in is set up, a call that changes something needs an account: anonymous keys only read."""
    u = store.user_of_key(request.app.state.db, key_hash) if key_hash else None
    if u is None and auth.app_id() and request.method != "GET":
        raise HTTPException(401, "sign in first: this service keeps every strategy under an account")
    return f"user:{u['id']}" if u else key_hash


def rule_errors(e: ValidationError) -> list[dict]:
    out = []
    for err in e.errors():
        field = ".".join(str(x) for x in err["loc"]) or "rule"
        out.append({"field": field, "message": err["msg"].removeprefix("Value error, ")})
    return out


def create_app(snapshot_path: Path | None = None, db_path: Path | str | None = None, chain=None,
               n_placebos: int = verdict.PLACEBOS, llm="env", feed="env", now=None) -> FastAPI:
    """`feed` is where paper runs get their prices (None: no runs) and `now` their clock, both injectable for tests."""
    load_env()
    llm = translator.client_from_env() if llm == "env" else llm
    snapshot_path = Path(snapshot_path or os.environ.get("VEREDICTO_SNAPSHOT") or DATA_DIR / "snapshots" / "main")
    if not (snapshot_path / "manifest.json").exists():
        snapshot_path = FIXTURES_DIR
    snap = snapshot.load(snapshot_path)
    quality = costs_validation.load(snapshot_path)          # measured once per snapshot, the same for every rule
    costs = simulate.Costs(impact_y=quality["y_used"])
    engine_id = f"{verdict.engine_version()}/y={costs.impact_y:g}"
    names = dict(zip(snap.pools.address, snap.pools.name))
    db = store.connect(db_path or DATA_DIR / "veredicto.sqlite")
    chain = chain or (LocalChain(DATA_DIR) if os.environ.get("SOLANA_CLUSTER") == "offline" else Chain())
    panels: dict[int, Panel] = {}
    if feed == "env":       # offline never reaches for the network, even with a key around
        if os.environ.get("SOLANA_CLUSTER") == "offline":
            feed = live.ReplayFeed(snap, int(time.time()), float(os.environ.get("VEREDICTO_REPLAY_SPEED") or 1))
        else:
            feed = live.CoingeckoFeed(Coingecko()) if os.environ.get("COINGECKO_API_KEY") else None
    clock = now or (lambda: feed.clock(time.time()) if hasattr(feed, "clock") else int(time.time()))

    @contextlib.asynccontextmanager
    async def lifespan(_):
        async with mcp.session_manager.run():       # the MCP endpoint needs its session manager running
            yield

    app = FastAPI(title="FinDojo", lifespan=lifespan)
    app.state.db, app.state.chain, app.state.snapshot = db, chain, snap
    app.add_middleware(events.Events, db=db)
    mcp = mcp_server.build(app)
    app.router.routes.extend(mcp_server.http_routes(mcp))
    app.include_router(auth.router(key_hash_of))

    def panel(bar_seconds: int) -> Panel:
        if bar_seconds not in panels:
            panels[bar_seconds] = Panel.from_snapshot(snap, bar_seconds=bar_seconds)
        return panels[bar_seconds]

    def parse_or_422(data: dict) -> Rule:
        try:
            return parse(data)
        except ValidationError as e:
            raise HTTPException(422, {"errors": rule_errors(e)})

    def study_or_404(sid: str) -> dict:
        s = store.get_study(db, sid)
        if s is None:
            raise HTTPException(404, "study not found")
        return s

    def own(sid: str, owner: str) -> dict:
        """The study, for a call that changes it: only the access key that created it may."""
        s = study_or_404(sid)
        if s["owner_key"] != owner:
            raise HTTPException(403, "this study belongs to another access key: you can read it, or duplicate it into yours")
        return s

    def scope(rule: Rule) -> dict:
        p = panel(rule.bar_seconds)
        lo, cut, hi = verdict.split(*simulate.period_bars(p, rule), p.bars_per_day)
        if hi - lo < 10 * p.bars_per_day:
            raise HTTPException(422, {"errors": [{"field": "universe.period", "message": "the period has fewer than 10 days of data in this snapshot"}]})
        dead = p.dead_at_end()
        inside = [i for i, x in enumerate(p.pools) if x.dex in rule.universe.dexes and x.start < hi and x.start + len(x) > lo]
        iso = verdict._iso
        return {"pools": len(inside), "dead_pools": int(sum(dead[i] for i in inside)), "bars": int(hi - lo),
                "timeframe": rule.timeframe, "from": iso(p.ts(lo)), "to": iso(p.ts(hi)),
                "development": {"from": iso(p.ts(lo)), "to": iso(p.ts(cut))},
                "final": {"from": iso(p.ts(cut)), "to": iso(p.ts(hi))}, "_bars": (lo, cut, hi)}

    def rule_card(rule: Rule) -> dict:
        sc = scope(rule)
        sc.pop("_bars")
        return {"valid": True, "rule": rule.model_dump(by_alias=True), "rule_sha256": rule.sha256(),
                "plain_text": describe(rule), "scope": sc}

    def study_view(sid: str) -> dict:
        s = study_or_404(sid)
        s["messages"] = store.messages(db, sid)
        s["has_report"] = store.report_of_study(db, sid) is not None
        s.pop("owner_key")
        if s["signature"]:
            s["explorer_url"] = chain.explorer_url(s["signature"])
        return s

    # --- data ---------------------------------------------------------------------------------

    @app.get("/api/data/status")
    def data_status():
        p = panel(3600)
        iso = verdict._iso
        return {"snapshot": snap.id, "from": iso(snap.start_ts), "to": iso(snap.end_ts), "pools": len(p.pools),
                "dead_pools": int(p.dead_at_end().sum()), "candles": int(len(snap.candles)),
                "dexes": DEXES, "indicators": INDICATORS, "timeframes": list(TIMEFRAMES),
                "engine": engine_id, "selection": snap.selection, "cluster": chain.cluster, "server_wallet": chain.server_address(),
                "translator": llm is not None, "voice": voice.available(),
                "runs": {"feed": feed.name if feed else None, "max_pools": live.MAX_POOLS},
                "privy_app_id": auth.app_id()}

    # --- studies and their thread ---------------------------------------------------------------

    @app.get("/api/studies")
    def studies(archived: bool = False, owner: str = Depends(owner_of)):
        return {"studies": store.list_studies(db, owner, archived)}

    @app.post("/api/studies")
    def new_study(body: StudyIn, owner: str = Depends(owner_of)):
        return study_view(store.create_study(db, body.title.strip() or "New study", owner=owner))

    @app.post("/api/studies/{sid}/duplicate")
    def duplicate(sid: str, owner: str = Depends(owner_of)):
        """A variant starts as a new study: same rule, the counters of the original, a thread of its own."""
        src = study_or_404(sid)
        new = store.duplicate(db, sid, owner)
        judged = store.report_of_study(db, sid) is not None
        store.add_message(db, new, "system", "note", {"text": f"Duplicated from the study \"{src['title']}\". It inherits its {src['counters']['runs']} exploratory runs and "
                          f"{len(store.explored_hashes(db, new))} rules tried." + (" The final period of this data was already judged there: a verdict here reuses it, and the report will say so." if judged else "")})
        if src["rule"]:
            store.add_message(db, new, "system", "rule", rule_card(parse(src["rule"])))
        return study_view(new)

    @app.post("/api/studies/{sid}/archive")
    def archive(sid: str, body: ArchiveIn, owner: str = Depends(owner_of)):
        store.set_archived(db, own(sid, owner)["id"], body.archived)
        return study_view(sid)

    @app.post("/api/studies/{sid}/title")
    def rename(sid: str, body: StudyIn, owner: str = Depends(owner_of)):
        title = body.title.strip()[:120]
        if not title:
            raise HTTPException(422, "A name cannot be empty")
        store.set_title(db, own(sid, owner)["id"], title)
        return study_view(sid)

    @app.get("/api/studies/{sid}")
    def study(sid: str):
        return study_view(sid)

    def accept_rule(s: dict, rule: Rule, extra: dict | None = None) -> None:
        card = rule_card(rule)
        store.set_rule(db, s["id"], card["rule"])
        if s["title"] == "New study":
            db.execute("UPDATE studies SET title = ? WHERE id = ?", (rule.name, s["id"]))
        store.add_message(db, s["id"], "system", "rule", {**card, **(extra or {})})

    def answer_text(s: dict, text: str, open_rule: dict | None = None) -> None:
        """Text in a draft study: the first sentences become a rule, later ones are orders to change it.
        The model gets the person's words (and, for an order, the rule). Never data or results.
        The answer is a proposal: nothing becomes the study's rule until the person confirms it."""
        sid = s["id"]
        if llm is None:
            if not s["rule"]:
                store.add_message(db, sid, "system", "manual", {"original_text": text, "reason": "No language model is configured on this server. Fill the fields."})
            return
        base = open_rule or s["rule"]     # the rule open in the editor, hand edits included, wins over the confirmed one
        if base:
            out = translator.edit(llm, base, text)
        else:
            said = "\n".join(m["content"]["text"] for m in store.messages(db, sid) if m["kind"] == "text")
            out = translator.translate(llm, said, {"from": verdict._iso(snap.start_ts)[:10], "to": verdict._iso(snap.end_ts)[:10]})
        if out["status"] == "rule":
            try:
                store.add_message(db, sid, "system", "proposal", {**rule_card(parse(out["rule"])), "changed": out.get("changed", []),
                                                               "translator": {"model": translator.MODEL, "prompt": translator.PROMPT_VERSION}})
                return
            except HTTPException as e:
                out = {"status": "manual", "original_text": text, "reason": e.detail["errors"][0]["message"]}
        if out["status"] == "questions":
            store.add_message(db, sid, "system", "questions", {"questions": out["questions"]})
        elif out["status"] == "unchanged" and s["rule"] and answer_question(s, text):
            pass                                      # it was a question about the result, not an order
        elif out["status"] == "unchanged":
            store.add_message(db, sid, "system", "note", {"text": out["note"]})
        else:
            store.add_message(db, sid, "system", "manual", {"original_text": out["original_text"],
                              "reason": out.get("reason", "That could not be turned into a rule. Fill the fields.")})

    def answer_question(s: dict, text: str) -> bool:
        """A question about the study's result, answered with one chart and its captions (engine/ask.py).
        The model fills a form and writes the captions; every number is the engine's. With a verdict the chart
        comes from the stored report; before it, from the development run of a rule that was already explored,
        so asking never is a free look. False when there is no model to ask."""
        sid = s["id"]
        if llm is None:
            return False
        note = lambda t: store.add_message(db, sid, "system", "note", {"text": t}) and True
        hour_ago = int(time.time()) - 3600
        asked = sum(m["kind"] == "chart" and m["created_at"] > hour_ago for m in store.messages(db, sid))
        if asked >= QUESTIONS_PER_HOUR:
            return note(f"Limit of {QUESTIONS_PER_HOUR} questions per study per hour reached. Try again later.")
        saved = store.report_of_study(db, sid)
        if saved is not None:
            tables, sheet = ask.tables_of_report(saved), translator.fact_sheet(saved)
        else:
            rule = parse(s["rule"])
            if rule.sha256() not in store.explored_hashes(db, sid):
                return note("Test this rule on the development period first. A question is answered from a run that was already counted, never from a new one.")
            lo, cut, _ = scope(rule)["_bars"]
            prep = simulate.prepare(panel(rule.bar_seconds), rule)
            run = simulate.run(prep, lo, cut, costs)
            m = verdict.metrics(run)
            tables = ask.tables_of_run(prep, lo, cut, run, names)
            sheet = (f"Rule: {describe(rule)}\nDevelopment period only, exploratory: there is no verdict yet.\n"
                     f"Trades: {m['trades']}. Winning trades: {translator._pct(m['win_rate'])}. Net return on capital: {translator._pct(m['period_return'])} "
                     f"(USD {m['net_pnl_usd']:.0f}). Max drawdown: {translator._pct(m['max_drawdown'])}. Trades in dead pools: {m['trades_in_dead_pools']}.")
        spec = None
        form = translator.pick_view(llm, text, sheet, ask.menu(saved is not None), ask.Form)
        try:
            spec = ask.build(form, tables, saved) if form else None
        except ask.Invalid:
            pass
        if spec is None:        # the form did not hold: the equity curve always can be drawn
            spec = ask.build(ask.Form(catalog="G1") if saved else ask.Form(dataset="days", mark="line", x="day", y="equity_return"), tables, saved)
        told = translator.tell(llm, text, sheet, spec, ask.facts(spec))
        told_story = ask.story(told["headline"] if told else "", told["beats"] if told else [], spec)
        spec.pop("values", None)                      # the raw sample of a histogram: its bins are enough to draw it
        store.add_message(db, sid, "system", "chart", {"question": text, "chart": spec, **told_story, "source": "model" if told else "template"})
        return True

    @app.post("/api/studies/{sid}/messages")
    def post_message(sid: str, body: MessageIn, owner: str = Depends(owner_of)):
        """A rule message validates the rule, makes it the study's rule and answers with its card.
        A text message goes through the translator while the study is a draft."""
        s = own(sid, owner)
        if body.kind == "rule":
            if s["status"] != "draft":
                raise HTTPException(409, "the study is frozen: its rule cannot change")
            if body.rule is None:
                raise HTTPException(422, {"errors": [{"field": "rule", "message": "missing"}]})
            accept_rule(s, parse_or_422(body.rule))
        elif body.kind == "text" and body.text and body.text.strip():
            open_rule = parse_or_422(body.rule).model_dump(by_alias=True) if body.rule else None   # before anything is stored
            store.add_message(db, sid, "user", "text", {"text": body.text.strip()})
            asked = s["rule"] and (s["status"] != "draft" or QUESTION.search(body.text))     # a draft takes words as orders unless they ask
            if not (asked and answer_question(s, body.text.strip())) and s["status"] == "draft":
                answer_text(s, body.text.strip(), open_rule)
        else:
            raise HTTPException(422, {"errors": [{"field": "kind", "message": "send a text or a rule"}]})
        return study_view(sid)

    @app.post("/api/voice/transcribe")
    def transcribe(file: UploadFile = File(...), lang: str = Form("")):
        """Speech to text. The text goes back to the browser, editable; nothing is sent on the person's behalf."""
        if not voice.available():
            raise HTTPException(503, "voice is not configured on this server: type the rule instead")
        try:
            return {"text": voice.transcribe(file.file.read(), file.filename or "audio", file.content_type or "application/octet-stream", lang)}
        except Exception as e:
            raise HTTPException(502, f"the transcription service failed: {e}")

    app.include_router(runs.router(db, snap, costs, feed, clock, own, owner_of))
    app.include_router(landing.router(db, llm, snap, costs, panel, names, engine_id, time.time))

    # --- rules --------------------------------------------------------------------------------

    @app.post("/api/rules/validate")
    def validate(body: RuleIn):
        return rule_card(parse_or_422(body.rule))

    @app.post("/api/rules/explore")
    def explore(body: StudyRef, owner: str = Depends(owner_of)):
        s = own(body.study_id, owner)
        if s["status"] != "draft":
            raise HTTPException(409, "the study is frozen: exploration is over")
        if not s["rule"]:
            raise HTTPException(422, {"errors": [{"field": "rule", "message": "the study has no rule yet"}]})
        rule = parse(s["rule"])
        lo, cut, hi = scope(rule)["_bars"]
        try:
            counters = store.record_exploration(db, s["id"], rule.sha256())
        except store.LimitReached as e:
            raise HTTPException(429, {"message": str(e), "counters": store.counters(db, s["id"])})
        out = verdict.explore(simulate.prepare(panel(rule.bar_seconds), rule), lo, cut, costs, names)
        out.update(rule_sha256=rule.sha256(), counters=counters)
        store.add_message(db, s["id"], "system", "exploration", out)
        return out

    @app.post("/api/rules/freeze")
    def freeze(body: FreezeIn, owner: str = Depends(owner_of)):
        """Lock the rule and return what has to be signed on Solana. Nothing runs here."""
        s = own(body.study_id, owner)
        if s["status"] != "draft":
            if s["status"] == "frozen":
                return freeze_card(s)
            raise HTTPException(409, "the study already has a verdict")
        if not s["rule"]:
            raise HTTPException(422, {"errors": [{"field": "rule", "message": "the study has no rule yet"}]})
        rule = parse(s["rule"])
        sc = scope(rule)
        by_server = body.wallet is None
        signer = chain.server_address() if by_server else body.wallet
        if signer is None:
            raise HTTPException(503, "no wallet given and the server has no fallback wallet configured")
        # N: the rules tried in this study, plus the ones this owner already had judged on the same final period
        n = store.counters(db, s["id"], rule.sha256())["rules_tried"] + len(set(store.judged_before(db, s["id"], snap.id)) - {rule.sha256()})
        c = commitment.build(rule.sha256(), snap.id, engine_id, sc["final"]["from"], sc["final"]["to"],
                             seed=int(rule.sha256()[:8], 16), attempt_n=n, explored=store.explored_hashes(db, s["id"]))
        store.freeze(db, s["id"], c, commitment.sha256(c), signer, by_server, chain.cluster)
        card = freeze_card(store.get_study(db, s["id"]))
        store.add_message(db, s["id"], "system", "freeze", card)
        return card

    def freeze_card(s: dict) -> dict:
        return {"study_id": s["id"], "commit": s["commit"], "commit_sha256": s["commit_sha256"],
                "memo": commitment.MEMO_PREFIX + s["commit_sha256"], "memo_program": "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr",
                "signer": s["signer"], "signed_by_server": s["signed_by_server"], "cluster": s["cluster"],
                "estimated_fee_sol": 0.000005, "signature": s["signature"]}

    @app.post("/api/rules/verdict")
    def run_verdict(body: VerdictIn, owner: str = Depends(owner_of)):
        """Runs the final period once, and only with a confirmed Memo that carries this rule's fingerprint."""
        s = study_or_404(body.study_id)
        saved = store.report_of_study(db, s["id"])
        if saved is not None:
            return saved
        own(s["id"], owner)
        if s["status"] != "frozen":
            raise HTTPException(409, "freeze the rule first")
        signature = body.signature or s["signature"]
        if signature is None:
            if not s["signed_by_server"]:
                raise HTTPException(422, {"errors": [{"field": "signature", "message": "missing"}]})
            try:
                signature = chain.send_memo(commitment.MEMO_PREFIX + s["commit_sha256"])
            except Exception as e:
                raise HTTPException(502, f"the server wallet could not send the memo: {e}")
        tx = chain.get_memo(signature)
        expected = commitment.MEMO_PREFIX + s["commit_sha256"]
        if tx is None:
            raise HTTPException(400, "no confirmed transaction with that signature")
        if tx["memo"] != expected:
            raise HTTPException(400, "the memo of that transaction does not carry this rule's fingerprint")
        if s["signer"] not in tx["signers"]:
            raise HTTPException(400, "that transaction was not signed by the wallet that froze this rule")
        if not tx["block_time"] or tx["block_time"] > time.time() + 60:
            raise HTTPException(400, "the transaction has no valid block time yet")
        store.confirm_signature(db, s["id"], signature, s["signer"], tx["block_time"], tx["slot"])

        rule, c = parse(s["rule"]), s["commit"]
        counters = store.counters(db, s["id"], rule.sha256())

        parent = store.get_study(db, s["parent_id"]) if s["parent_id"] else None
        judged_before = max(c["attempt_n"] - counters["rules_tried"], 0)    # fixed at the freeze, it is inside the commitment
        reuse = None
        if judged_before:
            reuse = {"note": f"This account had already frozen {judged_before} other rule{'s' if judged_before > 1 else ''} on this same final period. "
                             "They count in N, so test T4 asks more of this one."}
        if parent and store.report_of_study(db, parent["id"]) is not None:
            reuse = {"parent_study": parent["id"], "parent_title": parent["title"],
                     "note": "The final period of this data was already judged in the study this one was duplicated from. This verdict is not independent of that one."}

        def compute() -> str:
            p = panel(rule.bar_seconds)
            _, cut, hi = scope(rule)["_bars"]
            out = verdict.evaluate(simulate.prepare(p, rule), cut, hi, seed=c["seed"], n_rules=c["attempt_n"], n_placebos=n_placebos,
                                   costs=costs, names=names, sol=snap.sol, cost_quality=quality)
            if snap.selection and "data_limits" in out:       # a snapshot picked by hand says so next to its numbers
                f, dl = snap.selection.get("fees", {}), out["data_limits"]
                dl["approximations"] = [*dl["approximations"][:-1], f"pool fee measured per pool on {snap.selection['selected_at'][:10]} "
                                        f"({f.get('measured', 0)} pools; {f.get('default', 0)} by the per-DEX table)"]
                dl["limitations"] = [snap.selection["bias"], *dl["limitations"]]
            report = {"version": "report.v2", "study_id": s["id"], "rule": s["rule"], "rule_sha256": rule.sha256(),
                      "plain_text": describe(rule), "snapshot": snap.id, "engine": c["engine"], "seed": c["seed"],
                      "exploratory_runs": counters["runs"], "rules_tried": c["attempt_n"], "rules_judged_before": judged_before, "final_period_reuse": reuse,
                      "commitment": {"commit": c, "commit_sha256": s["commit_sha256"], "memo": expected,
                                     "signature": signature, "signer": s["signer"], "signed_by_server": s["signed_by_server"],
                                     "signed_by": ("offline demo, not written to Solana" if s["cluster"] == "offline" else
                                                   "signed by the server, not by the user" if s["signed_by_server"] else "signed by the user's wallet"),
                                     "slot": tx["slot"], "block_time": tx["block_time"], "cluster": s["cluster"],
                                     "explorer_url": chain.explorer_url(signature),
                                     "what_it_proves": PROVES_OFFLINE if s["cluster"] == "offline" else PROVES},
                      **out}
            return verdict.dumps(report)

        report = store.final_report(db, s["id"], s["commit_sha256"], compute)
        store.add_message(db, s["id"], "system", "report", {"verdict": report["verdict"], "study_id": s["id"]})
        return report

    @app.get("/api/reports/{sid}")
    def report(sid: str):
        saved = store.report_of_study(db, sid)       # stored once; opening it never recomputes
        if saved is None:
            raise HTTPException(404, "no report for that study")
        return saved

    def chart_spec(sid: str, chart_id: str, pool: str | None = None, by: str | None = None) -> dict:
        saved = report(sid)
        if chart_id not in charts.CATALOG:
            raise HTTPException(404, {"message": "no such chart", "catalog": list(charts.CATALOG)})
        if chart_id == "A2":
            return charts.spec(saved, chart_id, by="weekday" if by == "weekday" else "hour")
        if chart_id != "G7":
            return charts.spec(saved, chart_id)
        rule = parse(saved["rule"])
        p = panel(rule.bar_seconds)
        series = next((x for x in p.pools if x.address == pool), None)
        if series is None:
            raise HTTPException(404, "pool not in this snapshot")
        _, cut, hi = scope(rule)["_bars"]
        a, b = max(cut - series.start, 0), min(hi - series.start, len(series))
        ts = [p.ts(series.start + i) for i in range(a, b)]
        return {**charts.spec(saved, "G7", pool=pool, candles=(ts, series.close[a:b])), "pool_name": names.get(pool, "")}

    @app.get("/api/reports/{sid}/charts/{chart_id}")
    def chart(sid: str, chart_id: str, pool: str | None = None, by: str | None = None, format: str = "json"):
        """One chart of a stored report, as data (json), table (csv) or image (png). Never recomputes the run."""
        s = chart_spec(sid, chart_id, pool, by)
        name = f"findojo-{sid}-{chart_id}"
        if format == "csv":
            return Response(charts.to_csv(charts.csv_rows(s)), media_type="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
        if format == "png":
            return Response(charts.png(s), media_type="image/png", headers={"Content-Disposition": f'inline; filename="{name}.png"'})
        return s

    @app.post("/api/reports/{sid}/charts")
    def chart_post(sid: str, body: ChartIn):
        """Same as the GET, with the template and its fields in the body (the form the MCP tool uses)."""
        return chart(sid, body.chart, body.pool, body.by, body.format)

    @app.get("/api/charts/catalog")
    def chart_catalog():
        return {"report": charts.REPORT_CHARTS, "gallery": [{"id": k, **charts.CATALOG[k]} for k in charts.GALLERY], "label": charts.EXPLORATORY}

    @app.post("/api/charts/request")
    def chart_request(body: ChartRequestIn):
        """A chart asked for in words. The model only picks a template of the catalog; the numbers come from the
        stored report. Outside the catalog the answer is the closest templates, never a made-up chart."""
        report(body.study_id)
        choice = translator.pick_chart(llm, body.text, {k: charts.CATALOG[k] for k in charts.CATALOG if k != "G7"})
        if choice["chart"] is None:
            return {"status": "nearest", "note": "That chart is not in the catalog. These are the closest ones.",
                    "templates": [{"id": k, "title": charts.CATALOG[k]["title"], "look_for": charts.CATALOG[k]["look_for"]} for k in choice["nearest"]]}
        return {"status": "chart", "chart": {**chart_spec(body.study_id, choice["chart"], by=choice["by"]), "label": charts.EXPLORATORY}}

    analog_index = {}
    volume_rank = sorted(((float(x.volume.sum()), x.address) for x in panel(3600).pools), reverse=True)
    dex_of = dict(zip(snap.pools.address, snap.pools.dex))

    @app.get("/api/pools")
    def pools(q: str = "", limit: int = 20):
        """Pools of the snapshot by name or address, the most traded first (for pickers)."""
        q = q.strip().lower()
        hits = [a for _, a in volume_rank if q in (names.get(a) or "").lower() or a.lower().startswith(q)]
        return [{"address": a, "name": names.get(a, ""), "dex": dex_of.get(a, "")} for a in hits[:max(1, min(limit, 100))]]

    def analog_query(pool: str, ts: int | None, window: int, horizons: list[int], k: int, min_neighbors: int, format: str):
        if not (8 <= window <= 240 and 1 <= len(horizons) <= 4 and all(1 <= h <= 720 for h in horizons) and 12 <= k <= 500 and min_neighbors >= 1):
            raise HTTPException(422, "window 8 to 240 bars, up to 4 horizons of 1 to 720 bars, k 12 to 500")
        p = panel(3600)
        if window not in analog_index:
            analog_index[window] = analogs.build(p, window)
        try:
            out = analogs.query(p, analog_index[window], pool, ts, horizons, k, min_neighbors, names)
        except ValueError as e:
            raise HTTPException(422, str(e))
        if format == "csv":
            return Response(charts.to_csv(analogs.csv_rows(out)), media_type="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="findojo-analogs-{pool[:8]}.csv"'})
        return {**out, "label": "descriptive: what followed similar stretches in the past, not a forecast",
                "data_attribution": full_report.ATTRIBUTION}

    @app.post("/api/analogs/query")
    def analogs_post(body: AnalogsIn):
        """Mode 2: what followed the stretches that look like this pool's last W bars, against random stretches."""
        return analog_query(body.pool, body.ts, body.window, body.horizons, body.k, body.min_neighbors, body.format)

    @app.get("/api/analogs/query")
    def analogs_get(pool: str, ts: int | None = None, window: int = analogs.WINDOW, horizons: str = "24,72", k: int = analogs.K,
                    min_neighbors: int = analogs.MIN_NEIGHBORS, format: str = "json"):
        try:
            hs = [int(h) for h in horizons.split(",")]
        except ValueError:
            raise HTTPException(422, "horizons is a comma-separated list of bars")
        return analog_query(pool, ts, window, hs, k, min_neighbors, format)

    @app.get("/api/reports/{sid}/export")
    def export(sid: str, what: str = "report"):
        """The whole report as JSON, or its trades as CSV."""
        saved = report(sid)
        if what == "trades":
            cols = list(saved["trades"][0]) if saved["trades"] else ["pool"]
            body = charts.to_csv([cols] + [[t[c] for c in cols] for t in saved["trades"]])
            return Response(body, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="findojo-{sid}-trades.csv"'})
        return Response(verdict.dumps(saved), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="findojo-{sid}-report.json"'})

    @app.post("/api/reports/{sid}/explain")
    def explain(sid: str, body: ExplainIn):
        """Words for numbers that already exist. It cannot change the verdict and it proposes nothing."""
        return translator.explain(llm, report(sid), body.question)

    @app.get("/api/verify/{signature}")
    def verify(signature: str):
        """Recompute the fingerprint from the published rule and compare it with the memo on chain."""
        s = store.study_by_signature(db, signature)
        saved = store.report_of_study(db, s["id"]) if s else None
        if saved is None:
            raise HTTPException(404, "no published report for that signature")
        tx = chain.get_memo(signature)
        try:
            recomputed = commitment.sha256({**saved["commitment"]["commit"], "rule_sha256": parse(saved["rule"]).sha256()})
        except ValidationError:
            recomputed = None
        on_chain = tx["memo"] if tx else None
        match = recomputed is not None and on_chain == commitment.MEMO_PREFIX + recomputed
        return {"result": "match" if match else "no match", "match": match, "signature": signature,
                "memo_on_chain": on_chain, "recomputed_sha256": recomputed,
                "block_time": tx["block_time"] if tx else None, "slot": tx["slot"] if tx else None,
                "signer": s["signer"], "signed_by_server": s["signed_by_server"],
                "signed_by": saved["commitment"]["signed_by"], "cluster": s["cluster"],
                "explorer_url": chain.explorer_url(signature), "study_id": s["id"], "rule": saved["rule"],
                "plain_text": saved.get("plain_text"), "verdict": saved["verdict"]}

    # --- the web app ----------------------------------------------------------------------------

    dist = ROOT / "web" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404)
            f = (dist / path).resolve()
            if path and f.is_file() and f.parent == dist.resolve():     # favicon, share image: files at the root of the build
                return FileResponse(f)
            return FileResponse(dist / "index.html")

    return app


def __getattr__(name):      # `uvicorn api.main:app` builds the app on first use, importing this module stays cheap
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
