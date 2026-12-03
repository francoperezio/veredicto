import copy
import json

import pytest
from fastapi.testclient import TestClient

from api.fakes import SERVER_WALLET, USER_WALLET, FakeChain  # noqa: F401
from api.main import create_app
from engine.config import FIXTURES_DIR, ROOT

EXAMPLE = json.loads((ROOT / "examples" / "volume_spike.json").read_text())


@pytest.fixture
def example():
    return copy.deepcopy(EXAMPLE)


@pytest.fixture
def chain():
    return FakeChain()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.sqlite"


@pytest.fixture
def client(db_path, chain):
    return TestClient(create_app(FIXTURES_DIR, db_path, chain, n_placebos=40, llm=None))


@pytest.fixture
def study(client, example):
    """A study with the example rule set."""
    sid = client.post("/api/studies", json={"title": "Volume spike"}).json()["id"]
    assert client.post(f"/api/studies/{sid}/messages", json={"kind": "rule", "rule": example}).status_code == 200
    return sid
