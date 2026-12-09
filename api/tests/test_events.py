from engine import store


def test_calls_are_recorded_with_what_was_sent(client, db_path):
    sid = client.post("/api/studies", json={"title": "Buy the dip"}, headers={"X-Veredicto-Key": "k1"}).json()["id"]
    client.get("/api/studies")                                  # a plain read: no row
    client.post("/api/auth/logout")                             # sign-in routes: no row
    client.get(f"/api/reports/{sid}")                           # opening a result: a row, even when it fails
    rows = [dict(r) for r in store.connect(db_path).execute("SELECT * FROM events ORDER BY id")]
    assert [(r["method"], r["route"], r["status"]) for r in rows] == [("POST", "/api/studies", 200), ("GET", "/api/reports/{sid}", 404)]
    assert "Buy the dip" in rows[0]["detail"] and rows[0]["who"] != rows[1]["who"] and rows[1]["who"].startswith("ip:")
