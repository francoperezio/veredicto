"""Paper runs over HTTP: start one from a study's rule, read it, stop it, and the tick that moves them all.

Three things advance a run, and each recomputes it from scratch, so they cannot disagree: the daily Vercel
cron and the 15-minute GitHub workflow (both call the tick), and any read of a study's runs.
"""
import hmac
import logging
import os
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from engine import live, store
from engine.rule import describe, parse

MAX_RUNNING = 3             # per owner
log = logging.getLogger("veredicto.runs")


class RunIn(BaseModel):
    duration_hours: Literal[24, 72, 168] = 24


def router(db, snap, costs, feed, clock, own, owner_of) -> APIRouter:
    r = APIRouter()

    def need_feed():
        if feed is None:
            raise HTTPException(503, "paper runs are not available on this server: it has no live price feed")

    def run_or_404(rid: str) -> dict:
        run = store.get_run(db, rid)
        if run is None:
            raise HTTPException(404, "run not found")
        return run

    def advance(run: dict, now: int, stop: bool = False) -> dict:
        """Bring a running run up to `now` (never past its end) and close it when it is over or stopped.
        The feed is only called when a bar has closed since the last one evaluated."""
        rule, upto = parse(run["rule"]), min(now, run["ends_at"])
        first, end = live.window(rule, run["started_at"], upto)
        if end > first and end - rule.bar_seconds != run["last_bar_ts"]:
            candles = feed.candles(run["pools"], run["started_at"] - live.WARMUP, end)
            # runs older than the stored metadata watch snapshot pools
            pools = pd.DataFrame(run["pools_meta"]) if run["pools_meta"] else snap.pools[snap.pools.address.isin(run["pools"])]
            store.save_tick(db, run["id"], live.evaluate(rule, pools, candles, run["started_at"], upto, costs), now)
        if stop or now >= run["ends_at"]:
            store.finish_run(db, run["id"], "finished" if now >= run["ends_at"] else "stopped", upto)
        return store.get_run(db, run["id"])

    def view(run: dict, detail: bool = False) -> dict:
        running, bs = run["status"] == "running", parse(run["rule"]).bar_seconds
        pnl = run["balance_usd"] - run["capital_usd"]
        last = run["last_bar_ts"]
        out = {**{k: run[k] for k in ("id", "study_id", "status", "feed", "rule_sha256", "started_at", "ends_at", "finished_at",
                                      "capital_usd", "balance_usd", "last_bar_ts")},
               "pnl_usd": pnl, "pnl_pct": 100 * pnl / run["capital_usd"], "trades": run["n_trades"],
               "open_positions": run["open_positions"] if running else 0,      # once over, what was open is closed at the last bar
               "pools": len(run["pools"]),
               "next_bar_ts": (last + 2 * bs) if last is not None else -(-run["started_at"] // bs) * bs + bs,
               "updated_at": run["last_tick_at"] or run["started_at"]}
        if detail:
            d = run["detail"]
            trades = [{**t, "open": t["open"] and running, "exit_ts": None if t["open"] and running else t["exit_ts"]} for t in d.get("trades", [])]
            out.update(plain_text=describe(parse(run["rule"])), trades=trades, equity=d.get("equity", []), skipped=d.get("skipped", {}))
        return out

    @r.post("/api/studies/{sid}/runs")
    def start(sid: str, body: RunIn, owner: str = Depends(owner_of)):
        """Start following the study's rule on live prices with simulated money. No order is ever sent."""
        s = own(sid, owner)
        need_feed()
        if not s["rule"]:
            raise HTTPException(422, {"errors": [{"field": "rule", "message": "the study has no rule yet"}]})
        if len(store.running_runs(db, owner)) >= MAX_RUNNING:
            raise HTTPException(429, f"limit of {MAX_RUNNING} running runs reached: stop one first")
        rule, now = parse(s["rule"]), clock()
        pools = None
        problem = live.warmup_problem(rule)
        if not problem and not (pools := live.pick(feed, snap, rule, body.duration_hours)):
            problem = "no pool in this rule's universe is trading right now"
        if problem:
            raise HTTPException(422, {"message": problem, "errors": [{"field": "rule", "message": problem}]})
        rid = store.create_run(db, sid, s["rule"], rule.sha256(), feed.name, [p["address"] for p in pools], now,
                               now + body.duration_hours * 3600, rule.sizing.notional_usd * rule.sizing.max_open_positions, pools)
        return view(store.get_run(db, rid))

    @r.get("/api/studies/{sid}/runs")
    def runs(sid: str):
        """A study's runs, newest first. Reading catches the running ones up, so nobody sees a stale balance."""
        if store.get_study(db, sid) is None:
            raise HTTPException(404, "study not found")
        out = []
        for run in store.runs_of_study(db, sid):
            if run["status"] == "running" and feed is not None:
                try:
                    run = advance(run, clock())
                except Exception as e:      # the feed is down: answer with the last state computed, the next tick recomputes
                    log.warning("run %s could not be caught up: %s", run["id"], type(e).__name__)
            out.append(view(run))
        return {"runs": out, "now": clock()}      # the server's clock: a replay may run ahead of the browser's

    @r.api_route("/api/runs/tick", methods=["GET", "POST"])
    def tick(authorization: str = Header("")):
        """Advance every running run. Called by the scheduler with `Authorization: Bearer $CRON_SECRET`."""
        secret = os.environ.get("CRON_SECRET")
        if not secret:
            raise HTTPException(503, "CRON_SECRET is not set on this server")
        if not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
            raise HTTPException(401, "wrong or missing bearer")
        need_feed()
        # ponytail: runs are ticked one after another inside one request (40 calls each at most, shared per
        # pool); past a few dozen running runs this outgrows a function's time limit: page the tick or queue it
        ticked = finished = failed = 0
        for run in store.running_runs(db):
            try:
                finished += advance(run, clock())["status"] != "running"
                ticked += 1
            except Exception as e:
                failed += 1
                log.warning("run %s could not be ticked: %s", run["id"], type(e).__name__)
        return {"ticked": ticked, "finished": finished, "failed": failed}

    @r.get("/api/runs/{rid}")
    def run_detail(rid: str):
        return view(run_or_404(rid), detail=True)

    @r.post("/api/runs/{rid}/stop")
    def stop(rid: str, owner: str = Depends(owner_of)):
        """A last tick, then the run is over: what is open is closed at the last bar."""
        run = run_or_404(rid)
        own(run["study_id"], owner)
        if run["status"] == "running":
            try:
                run = advance(run, clock(), stop=True)
            except Exception as e:          # the feed is down: stop anyway, on the last state computed
                log.warning("run %s stopped without a last tick: %s", rid, type(e).__name__)
                store.finish_run(db, rid, "stopped", min(clock(), run["ends_at"]))
                run = store.get_run(db, rid)
        return view(run, detail=True)

    return r
