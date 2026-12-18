"""Court cases that name the organisation, from CourtListener's search (REST v4). It needs a token from a free
CourtListener account, set as ALLODIUM_COURTLISTENER_TOKEN; without one, the page says so in one line.

Federal dockets (RECAP) and court opinions are searched for the exact name in quotes. A case is kept only when
the organisation's name, normalised, is in the case name or among its parties. Every case is a possible match:
another company can carry the same name. A side of a case that reads as a person is shown as "a private party",
in the text and in the link.

Built from CourtListener's documented answer shape and tested on hand-made answers; not tried live."""

import os
import re

from .brief import slug
from .owner_kind import is_org, name_key, owner_kind
from .owner_net import client, fetch, get_json

SEARCH_URL = "https://www.courtlistener.com/api/rest/v4/search/"
SITE = "https://www.courtlistener.com"
TYPES = ("r", "o")   # RECAP dockets, opinions
MAX_CASES = 5
NO_TOKEN_LINE = "Court cases are not searched: this site has no CourtListener token. A free account gives one."
SIDES = re.compile(r"\s+(v\.?|vs\.?|versus)\s+", re.I)


def token():
    return (os.environ.get("ALLODIUM_COURTLISTENER_TOKEN") or "").strip()


async def search(name, kind):
    async def call():
        params = {"q": f'"{name}"', "type": kind, "order_by": "dateFiled desc"}
        async with client() as c:
            data = await get_json(c, "courtlistener", SEARCH_URL, params,
                                  headers={"Authorization": f"Token {token()}"})
        return [r for r in data.get("results") or [] if isinstance(r, dict)]
    return await fetch("courtlistener", f"{kind}|{name}", call)


def names_it(r, key):
    if f" {key} " in f" {name_key(r.get('caseName'))} ":
        return True
    return any(name_key(p) == key for p in r.get("party") or [] if isinstance(p, str))


def side_text(side, key):
    """A side of the case as shown: kept when it is the organisation or another organisation."""
    s = " ".join(side.split())
    if key in name_key(s) or is_org(owner_kind(s)):
        return s
    m = re.match(r"(in re|in the matter of)\s+(.*)", s, re.I)
    if m and (key in name_key(m.group(2)) or is_org(owner_kind(m.group(2)))):
        return s
    return "a private party"


def shown_name(case_name, key):
    parts = SIDES.split(case_name or "")
    sides, joins = parts[0::2], parts[1::2]
    out = side_text(sides[0], key)
    for j, side in zip(joins, sides[1:]):
        out += f" {j} {side_text(side, key)}"
    return out[:1].upper() + out[1:]


def case_url(r, shown):
    path = r.get("docket_absolute_url") or r.get("absolute_url") or ""
    m = re.match(r"/(docket|opinion)/(\d+)/", path)
    if not m:
        return None
    return f"{SITE}/{m.group(1)}/{m.group(2)}/{slug(shown) or 'case'}/"


def cases(results, name):
    key = name_key(name)
    seen, out = set(), []
    for r in sorted(results, key=lambda x: str(x.get("dateFiled") or ""), reverse=True):
        if not names_it(r, key):
            continue
        shown = shown_name(r.get("caseName"), key)
        url = case_url(r, shown)
        ident = url or shown
        if ident in seen:
            continue
        seen.add(ident)
        bits = [b for b in (r.get("court"), f"filed {str(r['dateFiled'])[:10]}" if r.get("dateFiled") else None) if b]
        out.append({"text": f"{shown}. {', '.join(bits)}." if bits else f"{shown}.", "url": url})
    return out[:MAX_CASES], len(out)


def court_lines(found, total):
    if not found:
        return []
    more = f" The {MAX_CASES} latest of {total} are listed." if total > MAX_CASES else ""
    return [f"CourtListener finds {total} court case{'s' if total != 1 else ''} or opinion{'s' if total != 1 else ''} "
            f"with this exact name. They are listed under possible matches, since another company can have the "
            f"same name.{more}"]
