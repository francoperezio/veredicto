"""Accounts: a Google or GitHub sign-in links the browser's access key, so the studies follow the person."""
from urllib.parse import parse_qs, urlparse

import pytest

from api import auth


@pytest.fixture(autouse=True)
def oauth_env(monkeypatch):
    for k, v in {"AUTH_SECRET": "test-secret", "GITHUB_CLIENT_ID": "id", "GITHUB_CLIENT_SECRET": "s"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.setattr(auth, "fetch_profile", lambda provider, code, uri: {
        "subject": code, "email": f"{code}@example.com", "name": code.title(), "avatar": None})


def h(key):
    return {"X-Veredicto-Key": key}


def sign_in(client, key, person):
    r = client.post("/api/auth/github/start", headers=h(key))
    assert r.status_code == 200
    state = parse_qs(urlparse(r.json()["url"]).query)["state"][0]
    return client.get(f"/api/auth/github/callback?code={person}&state={state}", follow_redirects=False)


def titles(client, key):
    return sorted(s["title"] for s in client.get("/api/studies", headers=h(key)).json()["studies"])


def test_h11_accounts_only_configured_providers(client):
    assert client.get("/api/auth/providers").json() == {"providers": ["github"]}
    assert client.post("/api/auth/google/start", headers=h("a")).status_code == 404


def test_h11_accounts_studies_follow_the_person(client):
    client.post("/api/studies", json={"title": "Laptop"}, headers=h("laptop"))
    client.post("/api/studies", json={"title": "Stranger"}, headers=h("stranger"))
    assert client.get("/api/me", headers=h("laptop")).json() == {"user": None}

    assert sign_in(client, "laptop", "ana").status_code == 303
    assert client.get("/api/me", headers=h("laptop")).json()["user"]["name"] == "Ana"
    assert titles(client, "laptop") == ["Laptop"]

    client.cookies.clear()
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


def test_h11_accounts_state_is_tied_to_the_browser(client):
    r = client.post("/api/auth/github/start", headers=h("attacker"))
    state = parse_qs(urlparse(r.json()["url"]).query)["state"][0]
    client.cookies.clear()                              # the victim's browser has no nonce cookie
    assert client.get(f"/api/auth/github/callback?code=victim&state={state}").status_code == 400
    forged = state[:-1] + ("0" if state[-1] != "0" else "1")
    assert client.get(f"/api/auth/github/callback?code=victim&state={forged}").status_code == 400
    assert client.get("/api/me", headers=h("attacker")).json() == {"user": None}
