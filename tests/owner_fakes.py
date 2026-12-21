"""A fake httpx client for the owner page tests: routes each request to a recorded answer. No network."""

import json
from pathlib import Path

import httpx

FIX = Path(__file__).parent / "fixtures" / "owner"


def load(name):
    return json.loads((FIX / name).read_text())


class Reply:
    def __init__(self, data, status=200, url="https://example.org"):
        self.data, self.status_code = data, status
        self.request = httpx.Request("GET", url)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(str(self.status_code), request=self.request,
                                        response=httpx.Response(self.status_code, request=self.request))

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


class FakeHttp:
    """routes: list of (substring of url, answer); the longest matching substring wins. An answer is data, a Reply, an Exception to raise,
    or a function (url, params, body) -> any of those. Unrouted requests answer an empty list."""

    def __init__(self, routes):
        self.routes = routes
        self.asked = []
        self.headers = []   # (url, headers) of each GET that sent its own headers

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def _answer(self, url, params, body):
        self.asked.append((url, dict(params or {}), body))
        # the longest matching key wins, so a specific route beats a general one
        for key, answer in sorted(self.routes, key=lambda r: -len(r[0])):
            if key in url:
                if callable(answer) and not isinstance(answer, type):
                    answer = answer(url, params or {}, body)
                if isinstance(answer, Reply):
                    return answer
                if isinstance(answer, httpx.HTTPError):
                    raise answer
                return Reply(answer, url=url)
        return Reply([], url=url)

    async def get(self, url, params=None, headers=None, timeout=None):
        if headers:
            self.headers.append((url, dict(headers)))
        return self._answer(url, params, None)

    async def post(self, url, json=None, timeout=None, headers=None):
        return self._answer(url, None, json)


def install(monkeypatch, routes, *modules):
    fake = FakeHttp(routes)
    for m in modules:
        monkeypatch.setattr(m, "client", lambda: fake)
    return fake
