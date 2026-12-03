"""H12 · the repository is ready to hand in: offline run with no keys, README, attribution, no secrets."""
import importlib.util
import re
import subprocess

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.solana import LocalChain
from engine.config import FIXTURES_DIR, ROOT

pytestmark = pytest.mark.h12


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_h12_1_offline_flow_without_any_key(tmp_path, monkeypatch):
    """What `make demo-offline` serves: fixtures, no language model, no wallet, no network. Start to verdict."""
    for key in ("COINGECKO_API_KEY", "ANTHROPIC_API_KEY", "XAI_API_KEY", "SERVER_KEYPAIR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("httpx.post", lambda *a, **k: pytest.fail("the offline flow reached for the network"))
    client = TestClient(create_app(FIXTURES_DIR, tmp_path / "demo.sqlite", LocalChain(tmp_path), llm=None))   # the full 500 placebos
    out = load("offline_flow").flow(client)
    print(f"\n[h12 offline flow] verdict reached in {out['seconds']} s, steps {out['steps']}")
    assert out["seconds"] < 600 and out["cluster"] == "offline" and out["verdict"] in ("holds", "does_not_hold", "insufficient_data")
    assert out["attribution"] == "Data provided by CoinGecko"
    sid = client.get("/api/studies").json()["studies"][0]["id"]
    commitment = client.get(f"/api/reports/{sid}").json()["commitment"]
    assert commitment["cluster"] == "offline" and "not written to Solana" in commitment["signed_by"] and "proves nothing" in commitment["what_it_proves"]


def test_h12_1_make_demo_offline_is_the_offline_mode():
    line = next(ln for ln in (ROOT / "Makefile").read_text().splitlines() if "uvicorn" in ln and "fixtures" in ln)
    assert "SOLANA_CLUSTER=offline" in line and "VEREDICTO_SNAPSHOT=fixtures" in line
    assert "make demo-offline" in (ROOT / "README.md").read_text()
    docker = (ROOT / "Dockerfile").read_text()
    assert "SOLANA_CLUSTER=offline" in docker and "uvicorn" in docker


SECRET = r"CG-[A-Za-z0-9]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|xai-[A-Za-z0-9]{20,}|x-cg-pro-api-key: [A-Za-z0-9]|BEGIN [A-Z ]*PRIVATE KEY"


def test_h12_1_no_secrets_in_the_tree_or_its_history():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout
    assert git("grep", "-n", "-I", "-E", SECRET, "--", ".", ":!api/tests/test_h12_repo.py") == ""
    added = [ln for ln in git("log", "--all", "-p", "--no-color").splitlines() if ln.startswith("+") and "SECRET = " not in ln]
    assert [ln[:80] for ln in added if re.search(SECRET, ln)] == []
    names = set(git("log", "--all", "--name-only", "--pretty=format:").split())
    assert not [n for n in names if re.search(r"(^|/)\.env(\.|$)(?!example)|(^|/)\.keys/|server-signer", n) and n != ".env.example"]
    example = (ROOT / ".env.example").read_text()
    assert all(ln.split("=", 1)[1].strip() == "" for ln in example.splitlines() if re.match(r"^[A-Z_]*API_KEY=", ln))


def test_h12_2_readme_has_every_section():
    check = load("check_readme")
    text = (ROOT / "README.md").read_text()
    assert check.problems(text) == []
    assert any("missing section: Credits" in p for p in check.problems(text.replace("## Credits", "## Thanks")))
    for var in re.findall(r"^#? ?([A-Z][A-Z_]+)=", (ROOT / ".env.example").read_text(), re.M):
        used = subprocess.run(["grep", "-rlq", var, "api", "engine", "mcp_server", "conftest.py"], cwd=ROOT).returncode == 0
        assert used, f"{var} is in .env.example but nothing reads it"


def test_h12_3_attribution_where_the_data_is_shown(client):
    for name in ("App.tsx", "Report.tsx", "Analogs.tsx"):
        source = (ROOT / "web" / "src" / name).read_text()
        assert "CoinGecko" in source or "data_attribution" in source, name
    assert "Data provided by CoinGecko" in (ROOT / "web" / "src" / "App.tsx").read_text()
    pool = client.get("/api/pools", params={"limit": 1}).json()[0]["address"]
    assert client.post("/api/analogs/query", json={"pool": pool}).json()["data_attribution"]["url"].startswith("https://www.coingecko.com")
