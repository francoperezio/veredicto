"""H11 · the MCP server through a real MCP client over HTTP, and duplicate / archive."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from api.fakes import USER_WALLET, FakeChain
from api.main import create_app
from engine import charts, verdict
from engine.config import FIXTURES_DIR
from mcp_server import PNG_CHARTS, TOOLS, check

pytestmark = pytest.mark.h11
run = asyncio.run


@pytest.fixture
def base(tmp_path):
    with check.serving(llm=None, db_path=tmp_path / "mcp.sqlite") as url:
        yield url


def web(base, key=""):
    import httpx

    return httpx.Client(base_url=base, headers={"X-Veredicto-Key": key} if key else {}, timeout=120)


def test_h11_1_walkthrough(base):
    out = run(check.walkthrough(base))
    assert out["translate"] == "manual"          # no language model here: the example rule carries the walk
    assert out["png_bytes"] > 5000 and out["counters"] == {"runs": 1, "rules_tried": 1, "limit_per_hour": 30} and out["scope_pools"] > 0


@pytest.mark.llm
def test_h11_1_walkthrough_with_the_real_translator(tmp_path):
    with check.serving(llm="env", db_path=tmp_path / "mcp.sqlite") as url:
        out = run(check.walkthrough(url))
    assert out["translate"] == "proposal" and out["png_bytes"] > 5000 and out["counters"]["runs"] == 1


def test_h11_2_verdict_needs_a_confirmed_signature(base):
    async def go():
        async with check.connect(base, "k") as c:
            said, _ = await check.tool(c, "translate_rule", text="anything")
            sid = said["study_id"]
            await check.tool(c, "explore_rule", study_id=sid, rule=check.EXAMPLE)
            card, _ = await check.tool(c, "freeze_rule", study_id=sid, wallet=USER_WALLET)
            assert card["signed_by_server"] is False and card["memo"].endswith(card["commit_sha256"]) and "sign" in card["next"]
            runs = verdict.RUNS["final"]
            for signature in (None, "made-up-signature"):
                with pytest.raises(RuntimeError) as e:
                    await check.tool(c, "request_verdict", study_id=sid, signature=signature)
                assert "signature" in str(e.value)
            assert verdict.RUNS["final"] == runs
            study, _ = await check.tool(c, "get_study", study_id=sid)
            assert study["status"] == "frozen" and study["has_report"] is False
    run(go())


def test_h11_2_the_31st_exploration_in_an_hour_is_refused(base):
    async def go():
        async with check.connect(base, "k") as c:
            sid = (await check.tool(c, "translate_rule", text="anything"))[0]["study_id"]
            await check.tool(c, "explore_rule", study_id=sid, rule=check.EXAMPLE)
            for _ in range(29):
                out, _ = await check.tool(c, "explore_rule", study_id=sid)
            assert out["counters"]["runs"] == 30
            with pytest.raises(RuntimeError) as e:
                await check.tool(c, "explore_rule", study_id=sid)
            assert "limit of 30 explorations" in str(e.value) and '"runs": 30' in str(e.value)
    run(go())


def test_h11_3_twelve_tools_answer(base):
    out = run(check.tools(base))
    assert set(out) == set(TOOLS) and len(TOOLS) == 12
    assert out["request_verdict"] in ("holds", "does_not_hold", "insufficient_data") and all(c in out["make_chart"] for c in PNG_CHARTS)


def test_h11_3_png_vs_web(base, monkeypatch):
    """The image an agent gets is drawn from the same data the web page draws: capture what reaches the renderer."""
    drawn, real = [], charts.png
    monkeypatch.setattr(charts, "png", lambda s, label=None: drawn.append(s) or real(s, label))

    async def go():
        async with check.connect(base, "k") as c:
            sid = (await check.tool(c, "translate_rule", text="anything"))[0]["study_id"]
            await check.tool(c, "explore_rule", study_id=sid, rule=check.EXAMPLE)
            await check.tool(c, "freeze_rule", study_id=sid)
            report, png = await check.tool(c, "request_verdict", study_id=sid)
            meta, a2 = await check.tool(c, "make_chart", study_id=sid, chart="A2", by="weekday")
            return sid, report, png, meta, a2
    sid, report, png, meta, a2 = run(go())
    drawn = list(drawn[-2:])                      # what the two MCP calls sent to the renderer: G1, then A2
    with web(base, "k") as http:
        g1 = http.get(f"/api/reports/{sid}/charts/G1").json()
        weekday = http.get(f"/api/reports/{sid}/charts/A2?by=weekday").json()
        assert http.get(f"/api/reports/{sid}/charts/G1?format=png").content == png
    assert drawn[0] == g1 and drawn[1] == weekday and png.startswith(check.PNG) and a2.startswith(check.PNG)
    assert g1["series"][0]["values"][-1] == pytest.approx(report["metrics"]["period_return"])
    assert meta["label"] == charts.EXPLORATORY and "by=weekday" in meta["csv_url"]


def test_h11_3_exploration_chart_is_the_runs_curve(base, monkeypatch):
    drawn, real = [], charts.png
    monkeypatch.setattr(charts, "png", lambda s, label=None: drawn.append(s) or real(s, label))

    async def go():
        async with check.connect(base, "k") as c:
            sid = (await check.tool(c, "translate_rule", text="anything"))[0]["study_id"]
            out, _ = await check.tool(c, "explore_rule", study_id=sid, rule=check.EXAMPLE)
            thread, _ = await check.tool(c, "get_study", study_id=sid)
            return out, thread
    out, thread = run(go())
    stored = [m["content"] for m in thread["messages"] if m["kind"] == "exploration"][-1]
    assert drawn[0]["series"][0]["values"] == [p["net_pnl_usd"] for p in stored["equity_curve"]]
    assert drawn[0]["series"][0]["values"][-1] == pytest.approx(out["metrics"]["net_pnl_usd"]) and "equity_curve" not in out


def test_h11_4_same_key_same_thread_on_the_web(base):
    async def go():
        async with check.connect(base, "alice") as c:
            sid = (await check.tool(c, "translate_rule", text="buy the dip"))[0]["study_id"]
            await check.tool(c, "explore_rule", study_id=sid, rule=check.EXAMPLE)
            return sid, (await check.tool(c, "get_study", study_id=sid))[0], (await check.tool(c, "list_studies"))[0]
    sid, thread, listed = run(go())
    with web(base, "alice") as alice, web(base, "bob") as bob, web(base) as nobody:
        assert [s["id"] for s in alice.get("/api/studies").json()["studies"]] == [sid] == [s["id"] for s in listed["studies"]]
        assert bob.get("/api/studies").json()["studies"] == [] == nobody.get("/api/studies").json()["studies"]
        seen = alice.get(f"/api/studies/{sid}").json()
        assert seen["messages"] == thread["messages"] and [m["kind"] for m in seen["messages"]] == ["text", "manual", "rule", "exploration"]
        assert bob.post("/api/rules/explore", json={"study_id": sid}).status_code == 403          # others can read, not change
        assert bob.get(f"/api/studies/{sid}").status_code == 200 and "owner_key" not in seen
        assert thread["web_url"] == f"{base}/s/{sid}"


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(FIXTURES_DIR, tmp_path / "t.sqlite", FakeChain(), n_placebos=40, llm=None))


def judged(client, rule):
    sid = client.post("/api/studies", json={}).json()["id"]
    client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": rule})
    for _ in range(3):
        client.post("/api/rules/explore", json={"study_id": sid})
    client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": {**rule, "name": "Variant", "exit": {**rule["exit"], "max_bars": 12}}})
    client.post("/api/rules/explore", json={"study_id": sid})
    client.post("/api/rules/freeze", json={"study_id": sid})
    return sid, client.post("/api/rules/verdict", json={"study_id": sid}).json()


def test_h11_5_duplicate_archive(client):
    sid, report = judged(client, check.EXAMPLE)
    before = client.get(f"/api/studies/{sid}").json()
    assert before["counters"]["runs"] == 4 and before["counters"]["rules_tried"] == 2 == report["rules_tried"]

    copy = client.post(f"/api/studies/{sid}/duplicate").json()
    assert copy["id"] != sid and copy["status"] == "draft" and copy["parent_id"] == sid and copy["rule"] == before["rule"]
    assert copy["counters"]["runs"] == 4 and copy["counters"]["rules_tried"] == 2
    assert [m["kind"] for m in copy["messages"]] == ["note", "rule"] and "already judged" in copy["messages"][0]["content"]["text"]
    third = {**check.EXAMPLE, "name": "Third", "exit": {**check.EXAMPLE["exit"], "max_bars": 6}}
    client.post(f"/api/studies/{copy['id']}/messages", json={"kind": "rule", "rule": third})
    assert client.post("/api/rules/explore", json={"study_id": copy["id"]}).json()["counters"] == {"runs": 5, "rules_tried": 3, "limit_per_hour": 30}
    client.post("/api/rules/freeze", json={"study_id": copy["id"]})
    second = client.post("/api/rules/verdict", json={"study_id": copy["id"]}).json()
    assert second["rules_tried"] == 3 and second["exploratory_runs"] == 5
    assert second["final_period_reuse"]["parent_study"] == sid and report["final_period_reuse"] is None
    t4 = {t["id"]: t for t in second["tests"]}["T4"]
    assert t4["n_rules"] == 3 and t4["percentile"] > {t["id"]: t for t in report["tests"]}["T4"]["percentile"]
    assert client.get(f"/api/studies/{sid}").json() == before                      # the original is untouched

    archived = client.post(f"/api/studies/{sid}/archive", json={}).json()
    assert archived["archived"] is True and archived["messages"] == before["messages"] and archived["counters"] == before["counters"]
    assert sid not in [s["id"] for s in client.get("/api/studies").json()["studies"]]
    assert sid in [s["id"] for s in client.get("/api/studies", params={"archived": True}).json()["studies"]]
    assert client.get(f"/api/reports/{sid}").json() == report
    assert client.delete(f"/api/studies/{sid}").status_code in (404, 405)          # there is no way to delete a study
    assert client.post(f"/api/studies/{sid}/archive", json={"archived": False}).json()["archived"] is False


def test_h11_5_duplicate_of_a_draft_does_not_claim_reuse(client):
    sid = client.post("/api/studies", json={}).json()["id"]
    client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": check.EXAMPLE})
    client.post("/api/rules/explore", json={"study_id": sid})
    copy = client.post(f"/api/studies/{sid}/duplicate").json()
    assert copy["counters"]["runs"] == 1 and "already judged" not in copy["messages"][0]["content"]["text"]
