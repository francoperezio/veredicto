import copy
import json

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from engine.config import FIXTURES_DIR, ROOT

EXAMPLE = json.loads((ROOT / "examples" / "volume_spike.json").read_text())
USER_WALLET = "UserWa11et1111111111111111111111111111111111"
SERVER_WALLET = "ServerWa11et11111111111111111111111111111111"


class FakeChain:
    """Stands in for the Solana RPC: transactions are whatever the test puts in `txs`."""
    cluster = "devnet"

    def __init__(self):
        self.txs, self.sent = {}, 0

    def get_memo(self, signature):
        return self.txs.get(signature)

    def put(self, signature, memo, signer=USER_WALLET, block_time=1_796_000_000, slot=123):
        self.txs[signature] = {"memo": memo, "signers": [signer], "block_time": block_time, "slot": slot}

    def server_address(self):
        return SERVER_WALLET

    def send_memo(self, text):
        self.sent += 1
        self.put(f"server-sig-{self.sent}", text, SERVER_WALLET)
        return f"server-sig-{self.sent}"

    def explorer_url(self, signature):
        return f"https://explorer.solana.com/tx/{signature}?cluster=devnet"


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
