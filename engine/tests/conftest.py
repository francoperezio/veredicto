import os

import pytest

from engine.config import load_env


def pytest_collection_modifyitems(config, items):
    load_env()
    if os.environ.get("COINGECKO_API_KEY") and not os.environ.get("VEREDICTO_OFFLINE"):
        return
    skip = pytest.mark.skip(reason="live API check: needs COINGECKO_API_KEY and network")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
