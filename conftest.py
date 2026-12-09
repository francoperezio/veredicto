"""Shared test setup: load .env.local and skip the checks whose key is missing."""
import os
from types import SimpleNamespace

import pytest

from engine.config import load_env

NEEDS = {"live": "COINGECKO_API_KEY", "llm": "ANTHROPIC_API_KEY", "voice": "XAI_API_KEY"}


def pytest_collection_modifyitems(config, items):
    load_env()
    os.environ["PRIVY_APP_ID"] = ""           # empty, so a later load_env() keeps it off: tests run as the anonymous app whatever .env.local holds; the account tests set their own
    offline = bool(os.environ.get("VEREDICTO_OFFLINE"))
    for item in items:
        for marker, key in NEEDS.items():
            if marker in item.keywords and (offline or not os.environ.get(key)):
                item.add_marker(pytest.mark.skip(reason=f"needs {key} and network"))


class FakeLLM:
    """Stands in for the Anthropic client: returns the queued outputs in order and records each request."""

    def __init__(self, *outputs):
        self.outputs, self.calls, self.messages = list(outputs), [], self

    def parse(self, **kw):
        self.calls.append(kw)
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return SimpleNamespace(parsed_output=out, stop_reason="end_turn")


@pytest.fixture
def fake_llm():
    return FakeLLM
