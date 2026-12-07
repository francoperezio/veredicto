"""MCP server: the same walk as the web app, for an agent. A thin layer over the HTTP API.

Every tool calls a route of the API in this same process and returns what the route returned. No tool
computes a number, keeps state or skips a rule of the server: the exploration counters, the hourly limit
and the confirmed signature before the verdict are enforced by the routes themselves.

The access key travels in the `X-Veredicto-Key` header (or as a Bearer token) of the MCP connection and
is passed on to the API, so studies made here show up on the web under the same key.
"""
import json
import os
from typing import Any

import httpx
from mcp.server.mcpserver import Context, Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import Response
from starlette.routing import Route

from engine import charts

PNG_CHARTS = ["G1", "G2", "G3", "A1", "A2", "A3", "A4", "A5"]      # the rest is shown on the web (spec 17.4)
TOOLS = ["translate_rule", "validate_rule", "explore_rule", "freeze_rule", "request_verdict", "make_chart",
         "query_analogs", "list_studies", "get_study", "start_run", "list_runs", "stop_run"]
INSTRUCTIONS = """Veredicto tests a trading rule for Solana DEX pools against history and says whether it holds.
The walk: translate_rule (words to a candidate rule) -> validate_rule -> explore_rule (development period, as often as
needed; every call counts) -> freeze_rule (a person signs the rule's fingerprint on Solana) -> request_verdict (the final
period runs once). Report the numbers exactly as returned. You cannot sign for the person and you cannot get a verdict
without a confirmed signature.
Apart from the verdict, start_run follows a study's rule on live prices with simulated money (a paper run); list_runs and
stop_run read and end it. A paper run is not a verdict and sends no orders."""


def exploration_chart(out: dict) -> dict:
    """G1 of an exploratory run: the net result over the development period, from the run's own curve."""
    curve = out["equity_curve"]
    return {"id": "G1", "title": "Net equity curve · development period", "kind": "lines", "unit": "net result, USD", "format": "usd",
            "look_for": "Whether the rule made or lost money over the development period, and how steadily.",
            "label": out["label"], "x": [p["ts"] for p in curve], "series": [{"name": "rule, net of costs", "values": [p["net_pnl_usd"] for p in curve]}]}


def build(app) -> MCPServer:
    server = MCPServer("veredicto", instructions=INSTRUCTIONS, log_level="WARNING")

    def identity(ctx: Context) -> tuple[dict, str]:
        h = ctx.headers or {}
        key = h.get("x-veredicto-key") or (h.get("authorization", "")[7:] if h.get("authorization", "").lower().startswith("bearer ") else "")
        base = os.environ.get("VEREDICTO_PUBLIC_URL") or f"{h.get('x-forwarded-proto', 'http')}://{h.get('host', 'localhost:8000')}"
        return ({"X-Veredicto-Key": key} if key else {}), base.rstrip("/")

    async def call(ctx: Context, method: str, path: str, body: dict | None = None, raw: bool = False) -> Any:
        headers, _ = identity(ctx)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api", timeout=600) as http:
            r = await http.request(method, f"/api{path}", json=body, headers=headers)
        if r.status_code >= 400:
            detail = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text
            raise ToolError(json.dumps({"status": r.status_code, "error": detail}))
        return r.content if raw else r.json()

    def links(ctx: Context, sid: str) -> dict:
        return {"study_id": sid, "web_url": f"{identity(ctx)[1]}/s/{sid}"}

    @server.tool(structured_output=False)
    async def translate_rule(text: str, ctx: Context, study_id: str | None = None) -> dict:
        """Turn a trader's sentence (English or Spanish) into a candidate rule. Creates a study when study_id is omitted.
        Returns status "proposal" with the rule, its plain-text reading and the assumptions the server filled in; or
        "questions" when the sentence is ambiguous; or "manual" when it could not be translated. In an existing study that
        already has a rule, the text is read as an order to change it. A proposal is not yet the study's rule: pass the
        rule (edited or not) to explore_rule to adopt it."""
        sid = study_id or (await call(ctx, "POST", "/studies", {}))["id"]
        study = await call(ctx, "POST", f"/studies/{sid}/messages", {"kind": "text", "text": text})
        last = next((m for m in reversed(study["messages"]) if m["role"] == "system"), None)
        answered = last is not None and last["id"] > max(m["id"] for m in study["messages"] if m["kind"] == "text")
        return {**links(ctx, sid), "status": last["kind"] if answered else "manual", **(last["content"] if answered else {"reason": "no answer"})}

    @server.tool(structured_output=False)
    async def validate_rule(rule: dict, ctx: Context) -> dict:
        """Check a rule (schema rule.v1) and return its scope: pools, dead pools, bars, development and final periods."""
        return await call(ctx, "POST", "/rules/validate", {"rule": rule})

    @server.tool(structured_output=False)
    async def explore_rule(study_id: str, ctx: Context, rule: dict | None = None) -> list:
        """Run the study's rule on the development period. Pass `rule` to adopt it as the study's rule first.
        Returns metrics, the counters (every call counts; 30 per study per hour) and chart G1 as a PNG image."""
        if rule is not None:
            await call(ctx, "POST", f"/studies/{study_id}/messages", {"kind": "rule", "rule": rule})
        out = await call(ctx, "POST", "/rules/explore", {"study_id": study_id})
        png = charts.png(exploration_chart(out))
        out.pop("equity_curve")
        return [json.dumps({**links(ctx, study_id), **out}), Image(data=png, format="png")]

    @server.tool(structured_output=False)
    async def freeze_rule(study_id: str, ctx: Context, wallet: str | None = None) -> dict:
        """Lock the study's rule and return its fingerprint and the memo a person has to sign on Solana, in their own
        wallet, at web_url. Pass the person's wallet address. Without a wallet the server's fallback wallet signs, and
        the report says "signed by the server, not by the user". This tool never receives or uses a private key."""
        card = await call(ctx, "POST", "/rules/freeze", {"study_id": study_id, "wallet": wallet})
        how = ("The server wallet signs when request_verdict is called." if card["signed_by_server"]
               else "A person opens web_url, signs the memo in their wallet, and the verdict runs there; or pass the transaction signature to request_verdict.")
        return {**links(ctx, study_id), **card, "next": how}

    @server.tool(structured_output=False)
    async def request_verdict(study_id: str, ctx: Context, signature: str | None = None) -> list:
        """Run the final period once and return the verdict. Refused unless a confirmed Solana transaction carries this
        rule's fingerprint in its memo. Returns the verdict, tests T1 to T6, metrics, counters and chart G1 as PNG."""
        r = await call(ctx, "POST", "/rules/verdict", {"study_id": study_id, "signature": signature})
        png = await call(ctx, "GET", f"/reports/{study_id}/charts/G1?format=png", raw=True)
        keep = ("verdict", "reasons", "tests", "metrics", "final_period", "exploratory_runs", "rules_tried", "final_period_reuse",
                "plain_text", "survivorship", "cost_quality", "note", "data_attribution")
        summary = {**links(ctx, study_id), **{k: r[k] for k in keep if k in r},
                   "commitment": {k: r["commitment"][k] for k in ("commit_sha256", "signature", "signed_by", "explorer_url")},
                   "verify_url": f"{identity(ctx)[1]}/verify/{r['commitment']['signature']}"}
        return [json.dumps(summary), Image(data=png, format="png")]

    @server.tool(structured_output=False)
    async def make_chart(study_id: str, chart: str, ctx: Context, by: str | None = None) -> list:
        """Draw one chart of a study's report. Catalog: G1 to G7 (report) and A1 to A11 (gallery). G1 to G3 and A1 to A5
        come back as PNG; the others as a link to the web. `by` is "hour" or "weekday", for A2 only. Gallery charts are
        labelled exploratory: they are drawn after the verdict and cannot change it."""
        _, base = identity(ctx)
        if chart not in charts.CATALOG:
            raise ToolError(json.dumps({"error": "no such chart", "catalog": {k: v["title"] for k, v in charts.CATALOG.items()}}))
        query = f"?by={by}" if by and chart == "A2" else ""
        meta = {**links(ctx, study_id), "chart": chart, "title": charts.CATALOG[chart]["title"], "look_for": charts.CATALOG[chart]["look_for"],
                "csv_url": f"{base}/api/reports/{study_id}/charts/{chart}{query}{'&' if query else '?'}format=csv"}
        if chart not in PNG_CHARTS:
            await call(ctx, "GET", f"/reports/{study_id}")
            return [json.dumps({**meta, "note": "This chart is shown on the web, in the study's report."})]
        spec = await call(ctx, "GET", f"/reports/{study_id}/charts/{chart}{query}")
        png = await call(ctx, "GET", f"/reports/{study_id}/charts/{chart}{query}{'&' if query else '?'}format=png", raw=True)
        return [json.dumps({**meta, "unit": spec["unit"], **({"label": spec["label"]} if "label" in spec else {})}), Image(data=png, format="png")]

    @server.tool(structured_output=False)
    async def query_analogs(pool: str, ctx: Context, ts: int | None = None) -> dict:
        """What followed the past stretches that look like this pool's last 48 hourly bars (ending at `ts`, default its
        last bar), all of them, against random stretches. `pool` is a pool address. It may answer "no basis for an opinion"."""
        out = await call(ctx, "POST", "/analogs/query", {"pool": pool, "ts": ts})
        out["query"].pop("prices", None)
        for case in out.get("cases", []):
            case.pop("prices", None)
        out.pop("all_neighbors", None)
        return {**out, "web_url": f"{identity(ctx)[1]}/analogs?pool={pool}"}

    @server.tool(structured_output=False)
    async def list_studies(ctx: Context) -> dict:
        """The studies of this access key, newest first."""
        return await call(ctx, "GET", "/studies")

    @server.tool(structured_output=False)
    async def get_study(study_id: str, ctx: Context) -> dict:
        """A study's thread: what was said, each rule card, each exploratory run, the freeze and the verdict."""
        return {**await call(ctx, "GET", f"/studies/{study_id}"), **links(ctx, study_id)}

    @server.tool(structured_output=False)
    async def start_run(study_id: str, ctx: Context, duration_hours: int = 24) -> dict:
        """Start a paper run of the study's rule: real prices from now on, simulated money, no order is ever sent.
        duration_hours is 24, 72 or 168. The run keeps its own copy of the rule and goes on in the background; at most
        3 running per access key. Read it later with list_runs."""
        return {**await call(ctx, "POST", f"/studies/{study_id}/runs", {"duration_hours": duration_hours}), **links(ctx, study_id)}

    @server.tool(structured_output=False)
    async def list_runs(study_id: str, ctx: Context) -> dict:
        """A study's paper runs, newest first: status (running, finished, stopped), balance, PnL, trades and open positions."""
        return {**await call(ctx, "GET", f"/studies/{study_id}/runs"), **links(ctx, study_id)}

    @server.tool(structured_output=False)
    async def stop_run(run_id: str, ctx: Context) -> dict:
        """Stop a running paper run now. Returns its final state with every trade; what was open is closed at the last bar."""
        out = await call(ctx, "POST", f"/runs/{run_id}/stop")
        out.pop("equity", None)
        return out

    return server


def http_routes(server: MCPServer) -> list:
    """The Streamable HTTP endpoint at /mcp, as routes to add to the main app. Stateless, JSON answers."""
    # ponytail: host check off because the public hostname is not known here; the access key is the gate
    # GET would open a standing event stream; on a hosted function that bills by the second for nothing
    no_stream = Route("/mcp", lambda _: Response(status_code=405, headers={"Allow": "POST"}), methods=["GET", "DELETE"])
    return [no_stream] + server.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, json_response=True,
                                      transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False)).routes
