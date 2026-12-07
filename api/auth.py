"""Sign in with Privy. Signing in links this browser's access key to an account, so every key signed in to
the same account sees the same studies (on any device, and in the MCP server with that key).

The web gets an access token from Privy (ES256 JWT) and posts it here with its key. The token proves who is
asking, so the key that comes with it is theirs to link. Privy also gives each person a Solana wallet; on
devnet the server sends it a little SOL once, so it can pay for the freeze memo.
"""
import functools
import os

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from engine import store

ISSUER = "privy.io"
USERS_API = "https://api.privy.io/v1/users"
FUND_LAMPORTS = 2_000_000          # 0.002 SOL: hundreds of memo fees


def app_id() -> str | None:
    """The Privy app the web signs in with, or None when sign-in is not set up (the app stays anonymous)."""
    return os.environ.get("PRIVY_APP_ID") if os.environ.get("PRIVY_APP_ID") and os.environ.get("PRIVY_APP_SECRET") else None


@functools.lru_cache(maxsize=2)
def _jwks(app: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"https://auth.privy.io/api/v1/apps/{app}/jwks.json", cache_keys=True, lifespan=3600)


def verify_token(token: str) -> str:
    """The Privy DID the access token was issued to. Raises jwt.PyJWTError when the token is not good."""
    pem = os.environ.get("PRIVY_VERIFICATION_KEY")       # the dashboard's key; without it, the app's JWKS
    key = pem.replace("\\n", "\n") if pem else _jwks(app_id()).get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["ES256"], issuer=ISSUER, audience=app_id(),
                        options={"require": ["exp", "sub", "iss", "aud"]})
    return claims["sub"]


def profile_of(accounts: list[dict]) -> dict:
    """{email, name, avatar, wallet} out of Privy's linked accounts. The wallet is the embedded Solana one if any."""
    pick = lambda *fields: next((a[f] for a in accounts for f in fields if a.get(f)), None)
    solana = [a for a in accounts if a.get("type") == "wallet" and a.get("chain_type") == "solana"]
    solana.sort(key=lambda a: a.get("wallet_client_type") != "privy")
    social = [a for a in accounts if str(a.get("type", "")).endswith("_oauth")]
    return {"email": pick("email") or next((a["address"] for a in accounts if a.get("type") == "email"), None),
            "name": next((a.get("name") or a.get("username") for a in social if a.get("name") or a.get("username")), None),
            "avatar": pick("profile_picture_url"),       # ponytail: Privy has no picture for Google or GitHub; the web draws an initial
            "wallet": solana[0]["address"] if solana else None}


def fetch_profile(did: str) -> dict:
    """Read who signed in from Privy's API: {email, name, avatar, wallet}."""
    r = httpx.get(f"{USERS_API}/{did}", auth=(os.environ["PRIVY_APP_ID"], os.environ["PRIVY_APP_SECRET"]),
                  headers={"privy-app-id": os.environ["PRIVY_APP_ID"]}, timeout=15)
    r.raise_for_status()
    return profile_of(r.json().get("linked_accounts", []))


class TokenIn(BaseModel):
    token: str


def _public(u: dict | None) -> dict | None:
    return u and {**{k: u[k] for k in ("name", "email", "avatar", "provider", "wallet")}, "funded": bool(u["funded_at"])}


def router(key_hash_of) -> APIRouter:
    r = APIRouter()

    def user_of(request: Request, key_hash: str = Depends(key_hash_of)) -> dict | None:
        return store.user_of_key(request.app.state.db, key_hash) if key_hash else None

    @r.post("/api/auth/privy")
    def sign_in(body: TokenIn, request: Request, key_hash: str = Depends(key_hash_of)):
        if not app_id():
            raise HTTPException(404, "sign-in is not set up")
        if not key_hash:
            raise HTTPException(400, "send the access key of this browser")
        try:
            did = verify_token(body.token)
        except jwt.PyJWKClientConnectionError:
            raise HTTPException(502, "could not reach Privy to check the sign-in")
        except jwt.PyJWTError:
            raise HTTPException(401, "that sign-in token is not valid")
        try:
            p = fetch_profile(did)
        except httpx.HTTPError:
            raise HTTPException(502, "could not read the profile from Privy")
        db = request.app.state.db
        uid = store.upsert_user(db, "privy", did, p["email"], p["name"], p["avatar"], wallet=p["wallet"])
        store.link_key(db, key_hash, uid)
        return {"user": _public(store.user_of_key(db, key_hash))}

    @r.get("/api/me")
    def me(u: dict | None = Depends(user_of)):
        return {"user": _public(u)}

    @r.post("/api/auth/logout")
    def logout(request: Request, key_hash: str = Depends(key_hash_of)):
        if key_hash:
            store.unlink_key(request.app.state.db, key_hash)
        return {"ok": True}

    @r.post("/api/wallet/fund")
    def fund(request: Request, u: dict | None = Depends(user_of)):
        """Devnet only, once per account: gas for the freeze memo, from the server wallet to the person's wallet."""
        db, chain = request.app.state.db, request.app.state.chain
        if u is None:
            raise HTTPException(401, "sign in first")
        if chain.cluster != "devnet":
            raise HTTPException(409, "wallets are funded on devnet only")
        if not u["wallet"]:
            raise HTTPException(409, "this account has no wallet yet")
        if chain.server_address() is None:
            raise HTTPException(503, "the server has no wallet to fund from")
        # ponytail: one grant per Privy account, and accounts are free to make. Fine for devnet SOL; add a daily cap before this pays anything real.
        if not store.claim_funding(db, u["id"]):
            raise HTTPException(409, "this account was already funded")
        try:
            signature = chain.send_sol(u["wallet"], FUND_LAMPORTS)
        except Exception as e:
            store.release_funding(db, u["id"])
            raise HTTPException(502, f"the server wallet could not send the SOL: {e}")
        return {"signature": signature, "lamports": FUND_LAMPORTS, "wallet": u["wallet"], "explorer_url": chain.explorer_url(signature)}

    return r
