"""OpenCorporates, only when ALLODIUM_OPENCORPORATES_TOKEN is set (free on request for public-benefit projects). Its data is
under the Open Database Licence: what is built from it is shared the same way, and the page names the source.

It is asked by the owner's exact name in the land's state, the tax-bill state and Delaware, and a company counts only
when the names are equal after punctuation and the company form are set aside. The page shows the registration, the
registered agent and the current managers and officers by name and title. Addresses are never shown."""

import os

from .owner_kind import is_org, name_key, owner_kind
from .owner_net import BUSY_LINE, Busy, Failed, client, fetch, get_json
from .owner_registry import STATES
from . import brief

API = "https://api.opencorporates.com/v0.4"
NO_KEY_LINE = ("OpenCorporates is not searched: this site has no OpenCorporates key. OpenCorporates gives one free to "
               "public-benefit projects on request; it goes after ALLODIUM_OPENCORPORATES_TOKEN= in the .env file.")
REFUSED_LINE = "OpenCorporates turned the key away. Check ALLODIUM_OPENCORPORATES_TOKEN in .env."
MAX_OFFICERS = 8


def token():
    return (os.environ.get("ALLODIUM_OPENCORPORATES_TOKEN") or "").strip()


async def ask(path, params, key):
    params = {**params, "api_token": token()}

    async def call():
        async with client() as c:
            return await get_json(c, "opencorporates", f"{API}/{path}", params)
    return await fetch("opencorporates", key, call)


def jurisdictions(land, mail):
    out = []
    for code in (land, mail, "DE"):
        if code and code in STATES and code not in out:
            out.append(code)
    return out


def refused(e):
    r = getattr(e.__cause__, "response", None)
    return r is not None and r.status_code in (401, 403)


def officer_name(n):
    return " ".join(w.upper() if len(w) == 1 else w for w in brief.title_case(n).split())


def company_lines(c):
    state = STATES.get(str(c.get("jurisdiction_code") or "")[3:].upper(), c.get("jurisdiction_code"))
    since = str(c.get("incorporation_date") or "")[:4]
    kind = c.get("company_type")
    line = f"OpenCorporates: registered in {state}" + (f" since {since}" if since else "")
    line += (f" as a {kind}" if kind else "") + f", number {c.get('company_number')}"
    line += f", status {c['current_status']}." if c.get("current_status") else "."
    lines = [line]
    if c.get("dissolution_date"):
        lines.append(f"Dissolved {c['dissolution_date']}.")
    if c.get("agent_name"):
        lines.append(f"Registered agent: {brief.title_case(c['agent_name'])}.")
    current = [o.get("officer") or {} for o in c.get("officers") or []]
    current = [o for o in current if o.get("name") and not o.get("end_date")][:MAX_OFFICERS]
    if current:
        people = ", ".join(f"{officer_name(o['name'])} ({o.get('position') or 'officer'})" for o in current)
        lines.append(f"Managers and officers on file: {people}.")
    registered = f"registered in {state}" + (f" · since {since}" if since else "")
    return lines, registered


def officer_people(c):
    """The current officers who are people, as company_lines writes their names (for search links)."""
    current = [o.get("officer") or {} for o in c.get("officers") or []]
    current = [o for o in current if o.get("name") and not o.get("end_date")][:MAX_OFFICERS]
    return [officer_name(o["name"]) for o in current if not is_org(owner_kind(str(o["name"]).upper()))]


async def oc_lines(name, land, mail):
    """{lines, links, registered} for the registration section."""
    if not token():
        return {"lines": [NO_KEY_LINE], "links": [], "registered": None}
    key = name_key(name)
    codes = jurisdictions(land, mail)
    hit = None
    try:
        for code in codes:
            data = await ask("companies/search", {"q": name, "jurisdiction_code": f"us_{code.lower()}",
                                                  "per_page": 30}, f"search|{code}|{name}")
            found = [x.get("company") or {} for x in ((data or {}).get("results") or {}).get("companies") or []]
            same = [c for c in found if name_key(c.get("name") or "") == key and c.get("company_number")]
            if same:
                hit = sorted(same, key=lambda c: bool(c.get("inactive")))[0]
                break
        if not hit:
            where = ", ".join(STATES[c] for c in codes[:-1]) + (" or " if len(codes) > 1 else "") + STATES[codes[-1]]
            return {"lines": [f"OpenCorporates has no company under this exact name in {where}."], "links": [],
                    "registered": None}
        jur, number = hit["jurisdiction_code"], hit["company_number"]
        try:
            detail = await ask(f"companies/{jur}/{number}", {}, f"company|{jur}|{number}")
            hit = ((detail or {}).get("results") or {}).get("company") or hit
        except Busy:
            raise
        except Failed:
            pass
    except Busy:
        return {"lines": ["OpenCorporates: " + BUSY_LINE], "links": [], "registered": None}
    except Failed as e:
        return {"lines": [REFUSED_LINE if refused(e) else "OpenCorporates did not answer."], "links": [],
                "registered": None}
    lines, registered = company_lines(hit)
    links = [{"label": "The OpenCorporates record", "url": hit["opencorporates_url"]}] \
        if str(hit.get("opencorporates_url") or "").startswith("https://") else []
    return {"lines": lines, "links": links, "registered": registered, "people": officer_people(hit)}
