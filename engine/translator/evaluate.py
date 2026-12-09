"""Score the translator on the test sentences.

    python -m engine.translator.evaluate [--model claude-haiku-5-5] [--repeats 5]

A sentence counts when every field it mentions comes back with the expected value and every field it does
not mention is listed as an assumption. Pass mark: 18 of 20.

--repeats K also translates each sentence K times and counts the sentences that gave the same rule every time
(the name aside: it is a free-text title). The model is not deterministic; this says how much that shows.
"""
import argparse
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import engine.translator as tr
from engine.config import load_env

PHRASES = Path(__file__).resolve().parent.parent / "tests" / "phrases.json"
PERIOD = {"from": "2026-06-07", "to": "2026-12-03"}
PASS_MARK = 18


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)
    return sorted(a) == sorted(b) if isinstance(a, list) else a == b


def problems(case: dict, out: dict) -> list[str]:
    if out["status"] != "rule":
        return [f"status {out['status']}"]
    rule, bad = out["rule"], []
    flat = tr.flatten({k: v for k, v in rule.items() if k != "assumptions"})
    flat["universe.dexes"] = rule["universe"]["dexes"]
    assumed = {a["field"] for a in rule["assumptions"]}
    for path, want in case.get("expect", {}).items():
        if not _same(flat.get(path), want):
            bad.append(f"{path}: got {flat.get(path)!r}, expected {want!r}")
    conds = rule["entry"]["conditions"]
    if len(conds) != len(case["conditions"]):
        bad.append(f"{len(conds)} conditions, expected {len(case['conditions'])}")
    for want in case["conditions"]:
        hit = next((i for i, c in enumerate(conds) if c["indicator"] == want["indicator"] and c["operator"][0] == want["operator"][0]
                    and _same(c["value"], want["value"]) and ("window" not in want or c["window"] == want["window"])
                    and all(_same((c["params"] or {}).get(k), v) for k, v in want.get("params", {}).items())), None)
        if hit is None:
            bad.append(f"missing condition {want}")
        elif ("window" in want or want["indicator"] in ("ma_cross", "macd")) == (f"entry.conditions.{hit}.window" in assumed):
            bad.append(f"condition {hit}: window {'stated but listed as' if 'window' in want else 'not stated and not listed as'} assumption")
    free = set(case.get("free", []))
    for path in tr.REASONS:                    # every field with a default: either the sentence states it or it is an assumption
        if path not in free and (path in case.get("expect", {})) == (path in assumed):
            bad.append(f"{path}: {'stated but listed as assumption' if path in assumed else 'not stated and not listed as assumption'}")
    return bad


def fingerprint(out: dict) -> str:
    """What a translation came to, the rule's name left out: two outputs with the same fingerprint test the same rule."""
    if out["status"] != "rule":
        return json.dumps({k: v for k, v in out.items() if k != "original_text"}, sort_keys=True)
    return json.dumps({k: v for k, v in out["rule"].items() if k != "name"}, sort_keys=True)


def repeatability(client, repeats: int, verbose=True) -> tuple[int, int]:
    """-> (sentences that gave one and the same rule in every one of `repeats` translations, sentences)."""
    cases = json.loads(PHRASES.read_text())
    with ThreadPoolExecutor(5) as pool:
        prints = list(pool.map(lambda c: {fingerprint(tr.translate(client, c["text"], PERIOD)) for _ in range(repeats)}, cases))
    if verbose:
        for i, (case, seen) in enumerate(zip(cases, prints), 1):
            if len(seen) > 1:
                print(f"{i:2d} {len(seen)} different rules in {repeats} runs: {case['text'][:70]}")
    return sum(len(seen) == 1 for seen in prints), len(cases)


def run(client=None, verbose=True) -> tuple[int, int]:
    client = client or tr.client_from_env()
    cases = json.loads(PHRASES.read_text())
    ok = 0
    with ThreadPoolExecutor(5) as pool:
        outs = list(pool.map(lambda c: tr.translate(client, c["text"], PERIOD), cases))
    for i, (case, out) in enumerate(zip(cases, outs), 1):
        bad = problems(case, out)
        ok += not bad
        if verbose:
            print(f"{i:2d} {'ok  ' if not bad else 'FAIL'} {case['text'][:70]}")
            for b in bad:
                print(f"        {b}")
    return ok, len(cases)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model")
    ap.add_argument("--repeats", type=int, default=0)
    a = ap.parse_args()
    load_env()
    if a.model:
        tr.MODEL = a.model
    ok, n = run()
    print(f"{ok} of {n} sentences correct · model {tr.MODEL} · prompt {tr.PROMPT_VERSION} · pass mark {PASS_MARK}")
    if a.repeats > 1:
        same, n = repeatability(tr.client_from_env(), a.repeats)
        print(f"{same} of {n} sentences gave the same rule in all {a.repeats} runs")
    sys.exit(0 if ok >= PASS_MARK else 1)
