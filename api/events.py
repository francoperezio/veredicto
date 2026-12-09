"""What people do with the service: one row per call that changes something or opens a result.

The words they type are in the `detail` column (the JSON body, cut short). Read it with `make events`.
"""
import hashlib
import time

from starlette.concurrency import run_in_threadpool

BODY_MAX = 2000
READS = ("/api/reports/", "/api/analogs/", "/api/verify/")      # the reads worth a row: opening a result
SKIP = ("/api/auth/",)                                           # sign-in tokens never reach this table


def wanted(method: str, path: str) -> bool:
    if not (path.startswith("/api/") or path == "/mcp") or path.startswith(SKIP) or path.endswith("/tick"):
        return False
    return method not in ("GET", "HEAD", "OPTIONS") or path.startswith(READS)


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:32]


class Events:
    """ASGI middleware: plain, not BaseHTTPMiddleware, so the MCP endpoint's responses pass through untouched."""

    def __init__(self, app, db):
        self.app, self.db = app, db

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not wanted(scope["method"], scope["path"]):
            return await self.app(scope, receive, send)
        chunks: list[bytes] = []

        async def recv():
            m = await receive()
            if m["type"] == "http.request" and sum(map(len, chunks)) < BODY_MAX:
                chunks.append(m.get("body", b""))
            return m

        async def snd(m):
            if m["type"] == "http.response.start":      # before the answer leaves: a hosted function may freeze after it
                await run_in_threadpool(self.record, scope, m["status"], b"".join(chunks))
            await send(m)

        await self.app(scope, recv, snd)

    def record(self, scope, status: int, body: bytes) -> None:
        try:
            h = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
            key = h.get("x-veredicto-key", "").strip()      # same hash as studies.owner_key and key_links.key_hash
            who = _hash(key) if key else "ip:" + _hash(h.get("x-forwarded-for", "").split(",")[0].strip())
            is_json = h.get("content-type", "").startswith("application/json")
            detail = body.decode(errors="replace") if is_json else scope.get("query_string", b"").decode()
            route = getattr(scope.get("route"), "path", scope["path"])
            self.db.execute("INSERT INTO events (at, who, method, route, path, status, detail) VALUES (?,?,?,?,?,?,?)",
                            (int(time.time()), who, scope["method"], route, scope["path"], status, detail[:BODY_MAX]))
            self.db.commit()
        except Exception:       # ponytail: a lost row is fine, a failed request because of analytics is not
            pass
