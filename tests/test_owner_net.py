"""The shared fetch helper: one-day cache, per-source limits, and the busy line. No network."""

import asyncio

import httpx
import pytest

from app import owner_net
from app.owner_net import Busy, Failed, fetch


@pytest.fixture(autouse=True)
def fresh():
    owner_net.reset()
    yield
    owner_net.reset()


def run(coro):
    return asyncio.run(coro)


def test_same_key_is_asked_once():
    calls = []

    async def call():
        calls.append(1)
        return {"ok": True}

    async def both():
        return await fetch("gleif", "k", call), await fetch("gleif", "k", call)

    assert run(both()) == ({"ok": True}, {"ok": True})
    assert len(calls) == 1


def test_parallel_asks_share_one_call():
    calls = []

    async def call():
        calls.append(1)
        await asyncio.sleep(0.01)
        return 5

    async def many():
        return await asyncio.gather(*(fetch("gleif", "k", call) for _ in range(4)))

    assert run(many()) == [5, 5, 5, 5]
    assert len(calls) == 1


def test_a_failure_is_not_cached():
    state = {"n": 0}

    async def call():
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.ConnectError("down")
        return "up"

    with pytest.raises(Failed):
        run(fetch("gleif", "k", call))
    assert run(fetch("gleif", "k", call)) == "up"


def test_an_hourly_quota_says_busy(monkeypatch):
    monkeypatch.setitem(owner_net.LIMITS, "echo", [(2, 3600)])

    async def call():
        return 1

    run(fetch("echo", "a", call))
    run(fetch("echo", "b", call))
    with pytest.raises(Busy):
        run(fetch("echo", "c", call))
    # a cached answer still comes back while the quota is used up
    assert run(fetch("echo", "a", call)) == 1


def test_a_429_blocks_the_source_for_a_while():
    request = httpx.Request("GET", "https://example.org")
    calls = []

    async def too_many():
        calls.append(1)
        raise httpx.HTTPStatusError("429", request=request, response=httpx.Response(429, request=request))

    with pytest.raises(Busy):
        run(fetch("wikidata", "a", too_many))
    with pytest.raises(Busy):
        run(fetch("wikidata", "b", too_many))
    assert len(calls) == 1


def test_every_source_has_a_limit():
    for name in ("sec", "echo", "lda", "wikidata", "socrata", "gleif", "usaspending", "propublica", "fema", "icij",
                 "parcels"):
        assert owner_net.LIMITS[name]
