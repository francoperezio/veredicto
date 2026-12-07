"""Sign in with Google or GitHub. Signing in links this browser's access key to an account, so every key
signed in to the same account sees the same studies (on any device, and in the MCP server with that key).

Plain OAuth 2 code flow with httpx. The state is HMAC-signed and carries the key's hash; a nonce cookie ties
it to the browser that started, so nobody can get their key linked to someone else's account.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from engine import store

PROVIDERS = {
    "google": {"authorize": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token",
               "scope": "openid email profile", "env": ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")},
    "github": {"authorize": "https://github.com/login/oauth/authorize", "token": "https://github.com/login/oauth/access_token",
               "scope": "read:user user:email", "env": ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET")},
}
STATE_SECONDS = 600


def _creds(provider: str) -> tuple[str, str] | None:
    cid, secret = (os.environ.get(name) for name in PROVIDERS[provider]["env"])
    return (cid, secret) if cid and secret and os.environ.get("AUTH_SECRET") else None


def _sign(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    mac = hmac.new(os.environ["AUTH_SECRET"].encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def _unsign(state: str) -> dict:
    body, _, mac = state.rpartition(".")
    good = hmac.new(os.environ["AUTH_SECRET"].encode(), body.encode(), hashlib.sha256).hexdigest()
    if not body or not hmac.compare_digest(mac, good):
        raise HTTPException(400, "bad sign-in state")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if payload["exp"] < time.time():
        raise HTTPException(400, "the sign-in took too long, try again")
    return payload


def _redirect_uri(request: Request, provider: str) -> str:
    base = os.environ.get("PUBLIC_URL") or str(request.base_url)
    return f"{base.rstrip('/')}/api/auth/{provider}/callback"


def fetch_profile(provider: str, code: str, redirect_uri: str) -> dict:
    """Trade the code for a token and read who signed in: {subject, email, name, avatar}."""
    cid, secret = _creds(provider)
    with httpx.Client(timeout=15) as http:
        tok = http.post(PROVIDERS[provider]["token"], headers={"Accept": "application/json"}, data={
            "client_id": cid, "client_secret": secret, "code": code, "redirect_uri": redirect_uri,
            "grant_type": "authorization_code"}).json()
        if "access_token" not in tok:
            raise HTTPException(400, "the provider did not accept the sign-in")
        auth = {"Authorization": f"Bearer {tok['access_token']}"}
        if provider == "google":
            u = http.get("https://openidconnect.googleapis.com/v1/userinfo", headers=auth).json()
            return {"subject": u["sub"], "email": u.get("email"), "name": u.get("name"), "avatar": u.get("picture")}
        u = http.get("https://api.github.com/user", headers=auth).json()
        email = u.get("email")
        if not email:
            emails = http.get("https://api.github.com/user/emails", headers=auth).json()
            email = next((e["email"] for e in emails if isinstance(e, dict) and e.get("primary")), None)
        return {"subject": str(u["id"]), "email": email, "name": u.get("name") or u.get("login"), "avatar": u.get("avatar_url")}


def router(key_hash_of) -> APIRouter:
    r = APIRouter()

    def provider_or_404(provider: str) -> str:
        if provider not in PROVIDERS or not _creds(provider):
            raise HTTPException(404, "sign-in with that provider is not set up")
        return provider

    @r.get("/api/auth/providers")
    def providers():
        return {"providers": [p for p in PROVIDERS if _creds(p)]}

    @r.post("/api/auth/{provider}/start")
    def start(provider: str, request: Request, key_hash: str = Depends(key_hash_of)):
        provider = provider_or_404(provider)
        if not key_hash:
            raise HTTPException(400, "send the access key of this browser")
        nonce = secrets.token_urlsafe(16)
        state = _sign({"k": key_hash, "n": nonce, "p": provider, "exp": int(time.time()) + STATE_SECONDS})
        url = PROVIDERS[provider]["authorize"] + "?" + urlencode({
            "client_id": _creds(provider)[0], "redirect_uri": _redirect_uri(request, provider), "response_type": "code",
            "scope": PROVIDERS[provider]["scope"], "state": state, "prompt": "select_account"})
        res = JSONResponse({"url": url})
        res.set_cookie("vd_nonce", nonce, max_age=STATE_SECONDS, httponly=True, samesite="lax",
                       secure=request.url.scheme == "https", path="/api/auth")
        return res

    @r.get("/api/auth/{provider}/callback")
    def callback(provider: str, request: Request, code: str = "", state: str = ""):
        provider = provider_or_404(provider)
        s = _unsign(state)
        if s["p"] != provider or not hmac.compare_digest(s["n"], request.cookies.get("vd_nonce", "")):
            raise HTTPException(400, "this sign-in was not started in this browser")
        if not code:
            return RedirectResponse("/app")                  # the person cancelled at the provider
        profile = fetch_profile(provider, code, _redirect_uri(request, provider))
        db = request.app.state.db
        uid = store.upsert_user(db, provider, profile["subject"], profile["email"], profile["name"], profile["avatar"])
        store.link_key(db, s["k"], uid)
        res = RedirectResponse("/app", status_code=303)
        res.delete_cookie("vd_nonce", path="/api/auth")
        return res

    @r.get("/api/me")
    def me(request: Request, key_hash: str = Depends(key_hash_of)):
        u = store.user_of_key(request.app.state.db, key_hash) if key_hash else None
        return {"user": u and {k: u[k] for k in ("name", "email", "avatar", "provider")}}

    @r.post("/api/auth/logout")
    def logout(request: Request, key_hash: str = Depends(key_hash_of)):
        if key_hash:
            store.unlink_key(request.app.state.db, key_hash)
        return {"ok": True}

    return r
