"""Shared test setup: owner-page sources run without waiting for their per-second limits."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture(autouse=True)
def quick_limits(monkeypatch):
    from app import owner_net
    for name, rules in list(owner_net.LIMITS.items()):
        monkeypatch.setitem(owner_net.LIMITS, name, [(n if s > 2 else 1000, s) for n, s in rules])


@pytest.fixture(autouse=True)
def no_local_settings(monkeypatch):
    """Keys and contacts from a local .env never reach the tests: they run offline on recorded answers."""
    import os
    for k in [k for k in os.environ if k.startswith("ALLODIUM_")]:
        monkeypatch.delenv(k, raising=False)
