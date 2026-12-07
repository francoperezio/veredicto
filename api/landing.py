"""The landing page's live hero: a sentence in, the rule's exploratory result and one traded pool out.

No study is created and nothing is stored but the answer. The run covers the development period only (the
older 70%), the same run the app calls an exploration: the final period stays for a frozen rule.
"""
import dataclasses
import hashlib

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from engine import preview, simulate, store, translator, verdict
from engine.rule import describe, parse


class TryIn(BaseModel):
    text: str = Field(min_length=12, max_length=400)


def router(db, llm, snap, costs, panel, names, engine_id: str, clock) -> APIRouter:
    r = APIRouter()
    period = {"from": verdict._iso(snap.start_ts)[:10], "to": verdict._iso(snap.end_ts)[:10]}

    def answer(text: str) -> dict:
        out = translator.translate(llm, text, period)
        if out["status"] == "questions":
            return {"status": "questions", "questions": out["questions"]}
        if out["status"] != "rule":
            return {"status": "manual", "reason": "That did not read as a trading rule. Say when to buy and when to sell."}
        try:
            rule = parse(out["rule"])
        except ValidationError as e:
            return {"status": "manual", "reason": e.errors()[0]["msg"].removeprefix("Value error, ")}
        p = panel(rule.bar_seconds)
        lo, cut, hi = verdict.split(*simulate.period_bars(p, rule), p.bars_per_day)
        if hi - lo < 10 * p.bars_per_day:
            return {"status": "manual", "reason": "The period has fewer than 10 days of data in this snapshot."}
        res = simulate.run(simulate.prepare(p, rule), lo, cut, costs)
        span = {"from": verdict._iso(p.ts(lo)), "to": verdict._iso(p.ts(cut))}
        return {"status": "rule", "name": rule.name, "plain_text": describe(rule), "assumptions": len(rule.assumptions or []),
                "card": preview.card(p, [dataclasses.asdict(t) for t in res.trades], verdict.metrics(res), res.capital, span, names, "exploratory")}

    @r.post("/api/landing/try")
    def try_rule(body: TryIn, request: Request):
        text = " ".join(body.text.split())
        key = hashlib.sha256("|".join([text.lower(), snap.id, engine_id, translator.MODEL, translator.PROMPT_VERSION]).encode()).hexdigest()
        hit = store.landing_cached(db, key)
        if hit:
            return hit
        if llm is None:
            raise HTTPException(503, "No language model is configured on this server: open the app and fill the rule by hand.")
        address = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
        try:
            store.record_landing_try(db, hashlib.sha256(address.encode()).hexdigest()[:32], clock())
        except store.LimitReached as e:
            raise HTTPException(429, str(e))
        out = {**answer(text), "text": text}
        store.landing_remember(db, key, out, clock())
        return out

    return r
