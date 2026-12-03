"""H10 · the analogies query through the API, on the offline snapshot."""
import csv
import io

import pytest

pytestmark = pytest.mark.h10


def test_h10_1_query_shows_counts_and_the_comparison(client):
    pools = client.get("/api/pools", params={"limit": 5}).json()
    assert len(pools) == 5 and pools[0]["name"]
    assert client.get("/api/pools", params={"q": pools[0]["name"][:4]}).json()[0]["address"] == pools[0]["address"]
    out = client.post("/api/analogs/query", json={"pool": pools[0]["address"]}).json()
    assert out["counts"]["candidates"] > out["counts"]["neighbors"] > 0 and out["status"] in ("ok", "no_basis") and out["conclusion"]
    assert out["data_attribution"]["text"] == "Data provided by CoinGecko"
    if out["status"] == "ok":
        assert len(out["cases"]) == 12 and len(out["all_neighbors"]) == 50 and out["random"]["n"] > 0
        assert set(out["against_chance"]["horizons"]) == {"24", "72"}


def test_h10_2_see_all_as_csv(client):
    address = client.get("/api/pools", params={"limit": 1}).json()[0]["address"]
    r = client.get("/api/analogs/query", params={"pool": address, "format": "csv"})
    rows = list(csv.reader(io.StringIO(r.text)))
    assert r.headers["content-type"].startswith("text/csv") and rows[0][0] == "rank"
    assert len(rows) - 1 == client.get("/api/analogs/query", params={"pool": address}).json()["counts"]["neighbors"]


def test_h10_1_bad_query_is_a_422(client):
    assert client.post("/api/analogs/query", json={"pool": "nope"}).status_code == 422
    address = client.get("/api/pools", params={"limit": 1}).json()[0]["address"]
    assert client.post("/api/analogs/query", json={"pool": address, "ts": 1}).status_code == 422
    assert client.post("/api/analogs/query", json={"pool": address, "k": 5}).status_code == 422
