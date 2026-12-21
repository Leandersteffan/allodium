"""One way to ask an outside source for the owner page: a process-wide limit per source, a timeout,
a one-day in-memory cache, and a plain line when a quota is used up. The browser never calls these sources."""

import asyncio
import os
import time
from collections import deque

import httpx

HEADERS = {"User-Agent": "allodium/0.1 (land briefing, owner page)"}
TIMEOUT = 8.0
DAY = 86400.0
CACHE_LIMIT = 5000
BLOCK_SECONDS = 600.0
MAX_WAIT = 2.0

BUSY_LINE = "This source is busy. Try again in an hour."

# (requests, seconds) windows per source. Built as if the site were public.
LIMITS = {
    "sec": [(10, 1)],
    "echo": [(300, 3600), (1500, 86400)],
    "lda": [(1, 1)],
    "wikidata": [(1, 1)],
    "socrata": [(5, 1)],
    "gleif": [(1, 1)],
    "usaspending": [(5, 1)],
    "propublica": [(2, 1)],
    "fema": [(2, 1)],
    "icij": [(1, 1)],
    "parcels": [(5, 1)],
    "fec": [(1, 1)],
    "courtlistener": [(1, 1)],
    "opencorporates": [(1, 1), (300, 86400)],
}


class Busy(Exception):
    """The source's quota is used up, or it answered 429."""


class Failed(Exception):
    """The source did not answer, or answered with something unreadable."""


_cache: dict = {}
_inflight: dict = {}
_hits: dict = {}
_blocked: dict = {}


def reset():
    _cache.clear()
    _inflight.clear()
    _hits.clear()
    _blocked.clear()


def client():
    return httpx.AsyncClient(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)


def sec_contact():
    return (os.environ.get("ALLODIUM_SEC_CONTACT") or "").strip()


def block(source, seconds=3600.0):
    """For a source that says its quota is used up in its answer rather than with a 429."""
    _blocked[source] = time.monotonic() + seconds


def limits(source):
    """socrata:data.ny.gov keeps its own count under the socrata limits, so one busy host leaves the others."""
    return LIMITS.get(source) or LIMITS.get(source.split(":")[0], [])


async def _take_slot(source):
    now = time.monotonic()
    if _blocked.get(source, 0) > now:
        raise Busy(source)
    for count, seconds in limits(source):
        q = _hits.setdefault((source, seconds), deque())
        while q and q[0] <= now - seconds:
            q.popleft()
        if len(q) >= count:
            wait = q[0] + seconds - now
            if wait > MAX_WAIT:
                raise Busy(source)
            await asyncio.sleep(wait)
            return await _take_slot(source)
    for count, seconds in limits(source):
        _hits[(source, seconds)].append(time.monotonic())


async def _run(source, call):
    await _take_slot(source)
    try:
        return await call()
    except httpx.HTTPStatusError as e:
        if e.response is not None and e.response.status_code == 429:
            try:
                wait = float(e.response.headers.get("retry-after") or BLOCK_SECONDS)
            except ValueError:
                wait = BLOCK_SECONDS
            _blocked[source] = time.monotonic() + min(max(wait, 60.0), 3600.0)
            raise Busy(source) from e
        raise Failed(source) from e
    except Busy:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, AttributeError) as e:
        raise Failed(source) from e


async def fetch(source, key, call):
    """call() is an async function that asks the source. Its answer is kept for a day under (source, key)."""
    k = (source, key)
    hit = _cache.get(k)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    loop = asyncio.get_running_loop()
    pending = _inflight.get(k)
    if pending and pending[0] is loop:
        return await asyncio.shield(pending[1])
    task = loop.create_task(_run(source, call))
    _inflight[k] = (loop, task)
    try:
        value = await asyncio.shield(task)   # a cancelled asker must not cancel the others sharing the call
    finally:
        _inflight.pop(k, None)
    if len(_cache) >= CACHE_LIMIT:
        now = time.monotonic()
        for old in [x for x, v in _cache.items() if v[0] <= now] or list(_cache)[: CACHE_LIMIT // 10]:
            _cache.pop(old, None)
    _cache[k] = (time.monotonic() + DAY, value)
    return value


async def get_json(c, source, url, params=None, headers=None):
    """A GET that raises for a bad status and returns parsed JSON. Use inside a fetch call."""
    r = await c.get(url, params=params, headers=headers)
    r.raise_for_status()
    return r.json()


async def post_json(c, source, url, body):
    r = await c.post(url, json=body)
    r.raise_for_status()
    return r.json()
