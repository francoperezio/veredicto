"""Self-check of the MCP server with a real MCP client over HTTP.

    python -m mcp_server.check walkthrough    a sentence through translate_rule, validate_rule and explore_rule (H11.1)
    python -m mcp_server.check tools          the twelve tools, each called once (H11.3)

It starts the service on a free local port with the offline snapshot, a temporary database and a stand-in
for Solana, so it needs no network. With ANTHROPIC_API_KEY set the sentence goes through the real
translator; without it translate_rule answers "manual" and the walkthrough continues with the example rule.
"""
import asyncio
import base64
import contextlib
import json
import logging
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from api.fakes import FakeChain
from api.main import create_app
from engine import live, snapshot
from engine.config import FIXTURES_DIR, ROOT
from mcp_server import PNG_CHARTS, TOOLS

SENTENCE = ("Buy when the hourly volume is 3 times the average of the last 24 bars and the price rose more than 5% in 4 bars. "
            "Sell at +15% or -8%, or after 24 hours. USD 200 per trade, up to 5 positions.")
EXAMPLE = json.loads((ROOT / "examples" / "volume_spike.json").read_text())
PNG = b"\x89PNG\r\n\x1a\n"


@contextlib.contextmanager
def serving(llm="env", n_placebos=40, **kw):
    """The whole service on 127.0.0.1, in a thread. Yields its base URL."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    tmp = tempfile.TemporaryDirectory()
    feed = live.ReplayFeed(snapshot.load(FIXTURES_DIR), int(time.time()))      # paper runs on replayed prices: no network
    app = create_app(kw.pop("snapshot_path", FIXTURES_DIR), kw.pop("db_path", Path(tmp.name) / "check.sqlite"), kw.pop("chain", FakeChain()),
                     n_placebos=n_placebos, llm=llm, feed=feed)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(5)
        tmp.cleanup()


@contextlib.asynccontextmanager
async def connect(base: str, key: str = ""):
    async with httpx2.AsyncClient(headers={"X-Veredicto-Key": key} if key else {}, timeout=600) as http:
        async with Client(streamable_http_client(f"{base}/mcp", http_client=http)) as client:
            yield client


def parts(result) -> tuple[dict, bytes | None]:
    """A tool result as (the JSON it carries, the PNG bytes if it has an image)."""
    data, image = {}, None
    for c in result.content:
        if c.type == "text":
            data = json.loads(c.text)
        elif c.type == "image":
            image = base64.b64decode(c.data)
    return data, image


async def tool(client, name: str, **args) -> tuple[dict, bytes | None]:
    result = await client.call_tool(name, args)
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        raise RuntimeError(" ".join(c.text for c in result.content if c.type == "text"))
    return parts(result)


async def walkthrough(base: str, key: str = "check") -> dict:
    async with connect(base, key) as client:
        said, _ = await tool(client, "translate_rule", text=SENTENCE)
        rule = said["rule"] if said["status"] == "proposal" else EXAMPLE
        card, _ = await tool(client, "validate_rule", rule=rule)
        run, png = await tool(client, "explore_rule", study_id=said["study_id"], rule=rule)
        assert card["valid"] and png and png.startswith(PNG) and run["counters"]["runs"] == 1, run
        return {"translate": said["status"], "scope_pools": card["scope"]["pools"], "counters": run["counters"], "png_bytes": len(png),
                "study_id": said["study_id"], "trades": run["metrics"]["trades"]}


async def tools(base: str, key: str = "check") -> dict:
    out = {}
    async with connect(base, key) as client:
        listed = sorted(t.name for t in (await client.list_tools()).tools)
        assert listed == sorted(TOOLS), listed
        said, _ = await tool(client, "translate_rule", text=SENTENCE)
        sid = said["study_id"]
        out["translate_rule"] = said["status"]
        out["validate_rule"] = (await tool(client, "validate_rule", rule=EXAMPLE))[0]["valid"]
        run, png = await tool(client, "explore_rule", study_id=sid, rule=EXAMPLE)
        out["explore_rule"] = f"{run['metrics']['trades']} trades, png {len(png)} bytes"
        card, _ = await tool(client, "freeze_rule", study_id=sid)
        out["freeze_rule"] = card["commit_sha256"][:12]
        report, png = await tool(client, "request_verdict", study_id=sid)
        assert png.startswith(PNG)
        out["request_verdict"] = report["verdict"]
        images = {}
        for chart in PNG_CHARTS:
            meta, png = await tool(client, "make_chart", study_id=sid, chart=chart)
            assert png and png.startswith(PNG), chart
            images[chart] = len(png)
        meta, png = await tool(client, "make_chart", study_id=sid, chart="A9")
        assert png is None and meta["web_url"].endswith(sid)
        out["make_chart"] = f"png for {', '.join(images)}; A9 as a link"
        async with httpx2.AsyncClient() as http:
            pool = (await http.get(f"{base}/api/pools?limit=1")).json()[0]["address"]
        out["query_analogs"] = (await tool(client, "query_analogs", pool=pool))[0]["status"]
        out["list_studies"] = len((await tool(client, "list_studies"))[0]["studies"])
        out["get_study"] = [m["kind"] for m in (await tool(client, "get_study", study_id=sid))[0]["messages"]][-3:]
        run = (await tool(client, "start_run", study_id=sid))[0]
        out["start_run"] = run["status"]
        out["list_runs"] = len((await tool(client, "list_runs", study_id=sid))[0]["runs"])
        out["stop_run"] = (await tool(client, "stop_run", run_id=run["id"]))[0]["status"]
    assert len(out) == 12
    return out


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "walkthrough"
    for noisy in ("httpx", "httpx2", "mcp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    with serving() as url:
        result = asyncio.run({"walkthrough": walkthrough, "tools": tools}[what](url))
    print(json.dumps(result, indent=1))
    print(f"[h11 mcp {what}] ok")
