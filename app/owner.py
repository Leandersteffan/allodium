"""The owner page. It takes a map point, never a name: the point is asked of the parcel files exactly as the brief
asks them, and the owner of record there is the one the page is about. A person or a family trust gets no page
unless ALLODIUM_PERSON_PAGES=1, and then only the land they hold in the file that answered."""

import os
from dataclasses import dataclass, field

import httpx

from . import brief, owner_land
from .owner_kind import is_org, owner_kind, page_owner
from .owner_net import BUSY_LINE, Busy, Failed, client, fetch

REFUSE = "No organisation holds this point."

SECTIONS = {
    "company": ["land", "registration", "behind", "money", "activity"],
    "nonprofit": ["land", "registration", "behind", "money", "activity"],
    "trust": ["land", "registration", "behind", "money", "activity"],
    "government": ["land", "registration", "money", "activity"],
    "person": ["land"],
}
TITLES = {
    "land": "Land it holds in this file",
    "registration": "Registration",
    "behind": "Who is behind it",
    "money": "Money",
    "activity": "What it does",
}
KIND_TEXT = {
    "company": "Company",
    "nonprofit": "Nonprofit",
    "trust": "Trust that names no person",
    "government": "Public body",
    "person": "Person or family trust",
}


def person_pages():
    return os.environ.get("ALLODIUM_PERSON_PAGES", "").strip() == "1"


@dataclass
class Owner:
    name: str          # as the roll writes it
    kind: str
    service: dict
    value: str | None  # the owner column's value, for the land query
    parcel: str | None
    lat: float
    lon: float
    extra: dict = field(default_factory=dict)

    @property
    def title(self):
        return brief.title_case(self.name)


def allowed(o):
    return o is not None and (is_org(o.kind) or person_pages())


async def resolve(lat, lon):
    """The owner of record at the point, from the file that answers the brief there, or None."""
    async def call():
        async with httpx.AsyncClient(headers=brief.HEADERS, follow_redirects=True) as c:
            _, info = await brief.holding(c, lat, lon)
        name = brief.clean((info or {}).get("owner_value")) or brief.clean((info or {}).get("raw_owner"))
        s = brief.SERVICE_BY_ID.get((info or {}).get("service"))
        if not name or not s:
            raise ValueError("no owner here")   # not cached: a file that did not answer may answer next time
        name = " ".join(str(name).split())
        kind = owner_kind(name)
        raw = brief.clean((info or {}).get("raw_owner"))
        if raw and " ".join(str(raw).split()) != name and owner_kind(raw) == "person":
            kind = "person"   # the owner column reads as a company, the full owner line names a person
        extra = {}
        part_kind, part = page_owner(name)
        if part != name:
            # trusts and a company together: the page is about the company, the land search keeps the whole name
            extra["written"] = name
            kind, name = part_kind, part
        return Owner(name=name, kind=kind, service=s, value=brief.clean(info.get("owner_value")),
                     parcel=brief.clean(info.get("parcel")), lat=lat, lon=lon, extra=extra)
    try:
        return await fetch("resolve", f"{lat:.6f},{lon:.6f}", call)
    except (Busy, Failed):
        return None


async def land_data(o):
    """The holdings, shared by the land and money sections (the parcel queries are cached)."""
    async with client() as c:
        return await owner_land.holdings(c, o.service, o.value, o.kind, o.parcel)


def make_section(id_, lines, source, status="ok", **extra):
    out = {"id": id_, "title": TITLES[id_], "lines": lines, "source": source, "status": status}
    out.update({k: v for k, v in extra.items() if v})
    return out


async def land_section(o):
    s = o.service
    try:
        h = await land_data(o)
    except Busy:
        return make_section("land", [BUSY_LINE], s["source"], "busy")
    except Failed:
        return make_section("land", [f"The {s['name']} file did not answer."], s["source"], "error")
    pub = owner_land.public(h)
    status = "ok" if h["searchable"] else "empty"
    return make_section("land", owner_land.land_lines(pub, s["name"]), s["source"], status, holdings=pub)


async def header(lat, lon):
    o = await resolve(lat, lon)
    if not allowed(o):
        return None
    return {
        "lat": lat, "lon": lon,
        "name": o.name,
        "written": o.extra.get("written"),
        "kind": o.kind,
        "kind_text": KIND_TEXT[o.kind],
        "file": o.service["name"],
        "source": o.service["source"],
        "sections": [{"id": x, "title": TITLES[x]} for x in SECTIONS[o.kind]],
    }


async def section(name, lat, lon):
    """One section's answer, or None when the point has no page or the section is not part of it."""
    o = await resolve(lat, lon)
    if not allowed(o) or name not in SECTIONS[o.kind]:
        return None
    if name == "land":
        return await land_section(o)
    try:
        if name == "registration":
            from .owner_registry import registration_section
            return await registration_section(o)
        if name == "behind":
            from .owner_behind import behind_section
            return await behind_section(o)
        if name == "money":
            from .owner_money import money_section
            return await money_section(o)
        if name == "activity":
            from .owner_activity import activity_section
            return await activity_section(o)
    except Exception:
        return make_section(name, ["This part of the page failed."], "", "error")
    return None
