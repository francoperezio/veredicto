"""Accounts: a Privy sign-in links the browser's access key, so the studies follow the person and their wallet."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from api import auth
from engine import store

WALLET = "PrivyWa11et111111111111111111111111111111111"


@pytest.fixture(autouse=True)
def privy(monkeypatch):
    """Privy stands in as: the token "tok-ana" belongs to did:privy:ana, whose profile has a Solana wallet."""
    monkeypatch.setenv("PRIVY_APP_ID", "app-test")
    monkeypatch.setenv("PRIVY_APP_SECRET", "secret")
    monkeypatch.delenv("PRIVY_VERIFICATION_KEY", raising=False)

    def verify(token):
        if not token.startswith("tok-"):
            raise jwt.InvalidTokenError("bad token")
        return f"did:privy:{token[4:]}"

    monkeypatch.setattr(auth, "verify_token", verify)
    monkeypatch.setattr(auth, "fetch_profile", lambda did: {
        "email": f"{did[10:]}@example.com", "name": did[10:].title(), "avatar": None, "wallet": None if did.endswith("nowallet") else WALLET})


def h(key):
    return {"X-Veredicto-Key": key}


def sign_in(client, key, person):
    return client.post("/api/auth/privy", json={"token": f"tok-{person}"}, headers=h(key))


def titles(client, key):
    return sorted(s["title"] for s in client.get("/api/studies", headers=h(key)).json()["studies"])


def test_h11_accounts_status_names_the_privy_app_only_when_set_up(client, monkeypatch):
    assert client.get("/api/data/status").json()["privy_app_id"] == "app-test"
    assert client.get("/api/auth/providers").status_code == 404           # the old OAuth routes are gone
    monkeypatch.delenv("PRIVY_APP_SECRET")
    assert client.get("/api/data/status").json()["privy_app_id"] is None
    assert sign_in(client, "a", "ana").status_code == 404


def test_h11_accounts_bad_token_links_nothing(client):
    assert client.post("/api/auth/privy", json={"token": "garbage"}, headers=h("a")).status_code == 401
    assert client.get("/api/me", headers=h("a")).json() == {"user": None}
    assert sign_in(client, "", "ana").status_code == 400                  # no key to link


def test_h11_accounts_nothing_is_made_without_signing_in(client):
    r = client.post("/api/studies", json={"title": "Nobody"}, headers=h("laptop"))
    assert r.status_code == 401 and "sign in" in r.json()["detail"]
    assert titles(client, "laptop") == [], "reading stays open, and there is nothing to read"
    sign_in(client, "laptop", "ana")
    assert client.post("/api/studies", json={"title": "Mine"}, headers=h("laptop")).status_code == 200
    assert [u["email"] for u in store.users(client.app.state.db)] == ["ana@example.com"]
    assert store.users(client.app.state.db)[0]["studies"] == 1


def test_h11_accounts_studies_follow_the_person(client, monkeypatch):
    monkeypatch.delenv("PRIVY_APP_ID")                  # studies made before sign-in was set up, by anonymous keys
    client.post("/api/studies", json={"title": "Laptop"}, headers=h("laptop"))
    client.post("/api/studies", json={"title": "Stranger"}, headers=h("stranger"))
    monkeypatch.setenv("PRIVY_APP_ID", "app-test")
    assert client.get("/api/me", headers=h("laptop")).json() == {"user": None}

    r = sign_in(client, "laptop", "ana")
    assert r.status_code == 200 and r.json()["user"] == {
        "name": "Ana", "email": "ana@example.com", "avatar": None, "provider": "privy", "wallet": WALLET, "funded": False}
    assert client.get("/api/me", headers=h("laptop")).json() == r.json()
    assert titles(client, "laptop") == ["Laptop"]

    sign_in(client, "phone", "ana")                     # another device, same person
    client.post("/api/studies", json={"title": "Phone"}, headers=h("phone"))
    assert titles(client, "laptop") == titles(client, "phone") == ["Laptop", "Phone"]
    assert titles(client, "stranger") == ["Stranger"]

    sid = client.get("/api/studies", headers=h("phone")).json()["studies"][0]["id"]
    assert client.post(f"/api/studies/{sid}/archive", json={"archived": True}, headers=h("laptop")).status_code == 200

    client.post("/api/auth/logout", headers=h("phone"))
    assert titles(client, "phone") == []
    assert client.get("/api/me", headers=h("phone")).json() == {"user": None}
    assert len(titles(client, "laptop")) == 1           # the other device stays signed in


def test_h11_accounts_wallet_created_after_the_first_sign_in_is_kept(client, monkeypatch):
    profile = {"email": None, "name": None, "avatar": None, "wallet": None}
    monkeypatch.setattr(auth, "fetch_profile", lambda did: dict(profile))
    assert sign_in(client, "a", "ana").json()["user"]["wallet"] is None
    profile["wallet"] = WALLET
    assert sign_in(client, "a", "ana").json()["user"]["wallet"] == WALLET
    profile["wallet"] = None                            # a later read without it does not erase it
    assert sign_in(client, "a", "ana").json()["user"]["wallet"] == WALLET


def test_h11_accounts_fund_once_and_only_on_devnet(client, chain, monkeypatch):
    fund = lambda key: client.post("/api/wallet/fund", headers=h(key))
    assert fund("a").status_code == 401                                   # not signed in
    sign_in(client, "a", "ana")

    with monkeypatch.context() as m:
        m.setattr(chain, "cluster", "mainnet-beta")
        assert fund("a").status_code == 409
    with monkeypatch.context() as m:
        m.setattr(chain, "server_address", lambda: None)                  # no server keypair
        assert fund("a").status_code == 503
    with monkeypatch.context() as m:
        m.setattr(chain, "send_sol", lambda to, lamports: 1 / 0)          # a failed transfer does not use up the grant
        assert fund("a").status_code == 502
    assert chain.transfers == []

    r = fund("a")
    assert r.status_code == 200 and r.json()["lamports"] == auth.FUND_LAMPORTS == 2_000_000
    assert chain.transfers == [(WALLET, auth.FUND_LAMPORTS)]
    assert client.get("/api/me", headers=h("a")).json()["user"]["funded"] is True
    sign_in(client, "b", "ana")                                           # same person, another key: still once
    assert fund("a").status_code == fund("b").status_code == 409
    assert len(chain.transfers) == 1

    sign_in(client, "c", "nowallet")
    assert fund("c").status_code == 409 and len(chain.transfers) == 1


def test_h11_accounts_token_is_checked_as_privy_signs_it(monkeypatch):
    """The real check, on tokens signed here the way Privy signs them: ES256, issuer privy.io, audience the app id."""
    monkeypatch.undo()                                                    # the real verify_token
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    monkeypatch.setenv("PRIVY_APP_ID", "app-test")
    monkeypatch.setenv("PRIVY_APP_SECRET", "secret")
    monkeypatch.setenv("PRIVY_VERIFICATION_KEY", pem.replace("\n", "\\n"))  # as a one-line variable
    now = int(time.time())
    good = {"sub": "did:privy:ana", "iss": "privy.io", "aud": "app-test", "iat": now, "exp": now + 3600, "sid": "s"}
    token = lambda claims=good, k=key, alg="ES256": jwt.encode(claims, k, algorithm=alg)

    assert auth.verify_token(token()) == "did:privy:ana"
    other = ec.generate_private_key(ec.SECP256R1())
    no_sub = {k: v for k, v in good.items() if k != "sub"}
    for bad in (token({**good, "aud": "another-app"}), token({**good, "iss": "evil.io"}), token({**good, "exp": now - 10}),
                token(no_sub), token(k=other), token(k="a-shared-secret-of-enough-length-000", alg="HS256"),
                jwt.encode(good, None, algorithm="none"), "garbage"):
        with pytest.raises(jwt.PyJWTError):
            auth.verify_token(bad)


def test_h11_accounts_profile_from_privy_linked_accounts():
    accounts = [{"type": "wallet", "chain_type": "ethereum", "address": "0xabc", "wallet_client_type": "privy"},
                {"type": "wallet", "chain_type": "solana", "address": "Phantom1", "wallet_client_type": "phantom"},
                {"type": "wallet", "chain_type": "solana", "address": "Embedded1", "wallet_client_type": "privy", "connector_type": "embedded"},
                {"type": "github_oauth", "subject": "1", "username": "ana", "name": None, "email": "ana@gh.example"}]
    assert auth.profile_of(accounts) == {"email": "ana@gh.example", "name": "ana", "avatar": None, "wallet": "Embedded1"}
    assert auth.profile_of([{"type": "email", "address": "a@b.c"}]) == {"email": "a@b.c", "name": None, "avatar": None, "wallet": None}
