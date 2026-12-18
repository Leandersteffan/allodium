"""The owner page. It takes a map point, never a name: the point is asked of the parcel files exactly as the brief
asks them, and the owner of record there is the one the page is about. A person or a family trust gets no page
unless ALLODIUM_PERSON_PAGES=1, and then only the land they hold in the file that answered."""

import os
import re
from dataclasses import dataclass, field

import httpx

from . import brief, owner_land
from .owner_kind import is_org, owner_kind, page_owner
from .owner_net import BUSY_LINE, Busy, Failed, client, fetch, get_json

REFUSE = "No organisation holds this point."

SECTIONS = {
    "company": ["land", "registration", "behind", "money", "activity"],
    "nonprofit": ["land", "registration", "behind", "money", "activity"],
    "trust": ["land", "registration", "behind", "money", "activity"],
    "government": ["land", "registration", "money", "activity"],
    "person": ["trust", "land"],
}
TITLES = {
    "trust": "Who is behind it",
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
            sec, info = await brief.holding(c, lat, lon)
        name = brief.clean((info or {}).get("owner_value")) or brief.clean((info or {}).get("raw_owner"))
        s = brief.SERVICE_BY_ID.get((info or {}).get("service"))
        if not name or not s:
            raise ValueError("no owner here")   # not cached: a file that did not answer may answer next time
        name = " ".join(str(name).split())
        kind = owner_kind(name)
        raw = brief.clean((info or {}).get("raw_owner"))
        if raw and " ".join(str(raw).split()) != name and owner_kind(raw) == "person":
            kind = "person"   # the owner column reads as a company, the full owner line names a person
        extra = {"owner_texts": owner_texts((sec or {}).get("lines"))}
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


GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/address"


async def place_tax_bill(tb, kind):
    """The tax bill for the browser. An organisation's tax-bill address is a business address, so it is placed on
    the map (US Census geocoder, free). A person's never is: it gets a lot only when the bill goes to one of the
    owner's own lots, which the land list already shows."""
    out = owner_land.public_tax_bill(tb)
    if tb.get("lot") is not None or not is_org(kind) or not tb.get("street") or not tb.get("state"):
        return out
    params = {"street": tb["street"], "city": tb.get("city_raw") or tb.get("city") or "", "state": tb["state"],
              "benchmark": "Public_AR_Current", "format": "json"}

    async def call():
        async with client() as c:
            return await get_json(c, "census-geocoder", GEOCODER, params)
    try:
        data = await fetch("census-geocoder", "|".join(params.values()), call)
    except (Busy, Failed):
        return out
    matches = ((data or {}).get("result") or {}).get("addressMatches") or []
    if matches:
        xy = matches[0].get("coordinates") or {}
        if isinstance(xy.get("x"), (int, float)) and isinstance(xy.get("y"), (int, float)):
            out["point"] = [round(xy["x"], 6), round(xy["y"], 6)]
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
    tb = await place_tax_bill(h["tax_bill"], o.kind) if h.get("tax_bill") and is_org(o.kind) else None
    return make_section("land", owner_land.land_lines(pub, s["name"]), s["source"], status, holdings=pub,
                        tax_bill=tb)


TRUSTEE = re.compile(r"\b(CO[ -]?)?(TR|TRS|TTEE|TTEES|TRUSTEE|TRUSTEES)\b")
TRUST_WORD = re.compile(r"\bTRUST\b")


def person_name(raw):
    """LAST,FIRST M -> First M Last. A name with no comma stays in the record's order."""
    raw = " ".join(raw.replace(" ,", ",").split()).strip(" ,&")
    if "," in raw:
        last, first = [x.strip() for x in raw.split(",", 1)]
        raw = f"{first} {last}".strip()
    return " ".join(w.upper() if len(w) == 1 else w for w in brief.title_case(raw).split())


def trust_parts(name):
    """The trust and the trustees an owner line names, e.g. DOE,JOHN A CO TR J AND M DOE TRUST ->
    trust J and M Doe Trust, trustees [John A Doe], co-trustee."""
    text = " ".join(str(name or "").upper().split())
    m = TRUSTEE.search(text)
    trust, who, co = None, "", False
    if m:
        before, after = text[:m.start()].strip(), text[m.end():].strip()
        co = bool(m.group(1))
        if TRUST_WORD.search(after):
            trust, who = after, before
        elif TRUST_WORD.search(before):
            end = list(TRUST_WORD.finditer(before))[-1].end()
            trust, who = before[:end], before[end:]
        else:
            who = before
    elif TRUST_WORD.search(text):
        trust = text
    trustees = [person_name(x) for x in re.split(r"\s*&\s*|\s+AND\s+(?=\S+,)", who) if x.strip(" ,")]
    return {"trust": brief.title_case(trust) if trust else None, "trustees": trustees, "co": co}


NO_TRUSTEE_LINE = ("The record does not name a trustee, so the trustee is not public here. Trustees are usually "
                   "named in the deed, which the county recorder keeps and does not publish as open data.")
OWNER_LABELS = re.compile(r"^(Owner of record|Second owner|Other owners?|Co-owner|Taxpayer of record|Title owner|"
                          r"Deed holder of record|Grantee of record): (.+?)\.?$")


def owner_texts(lines):
    """The owner names the brief's holding section shows, first owner first."""
    return [m.group(2) for line in lines or [] for m in [OWNER_LABELS.match(str(line))] if m]


def merged_trust(texts):
    """The trust and every trustee named across the owner lines (a trustee is often on the second line)."""
    trust, trustees, co = None, [], False
    for text in texts:
        t = trust_parts(str(text).upper())
        trust = trust or t["trust"]
        trustees += [x for x in t["trustees"] if x not in trustees]
        co = co or t["co"]
    return {"trust": trust, "trustees": trustees, "co": co}


def trust_lines(t):
    lines = []
    if t["trust"]:
        lines.append(f"The trust: {t['trust']}.")
    if t["trustees"]:
        many = len(t["trustees"]) > 1
        names = ", ".join(t["trustees"])
        line = f"Trustee{'s' if many else ''} named in the record: {names}"
        if t["co"] and not many:
            line += (" (co-trustee). A co-trustee means there is at least one more trustee the record does not "
                     "name.")
        elif t["co"]:
            line += " (co-trustees)."
        else:
            line += "."
        lines.append(line)
    elif t["trust"]:
        lines.append(NO_TRUSTEE_LINE)
    if t["trust"]:
        lines.append("Who the trust is for is not public. A family trust's terms stay private.")
    return lines


async def trust_section(o):
    """For a person or a family trust: what the owner line itself says, and where the tax bill goes.
    Nothing is looked up about the people; the tax bill gives a city and state, or one of the owner's own lots."""
    lines = trust_lines(merged_trust(o.extra.get("owner_texts") or [o.name]))
    tb = None
    try:
        h = await land_data(o)
        tb = owner_land.public_tax_bill(h["tax_bill"]) if h.get("tax_bill") else None
    except (Busy, Failed):
        pass
    tb = {k: v for k, v in (tb or {}).items() if k != "point"} or None
    if not lines and not tb:
        lines = ["The record names a private owner and nothing more."]
    return make_section("trust", lines, o.service["source"], "ok", tax_bill=tb)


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
    if name == "trust":
        return await trust_section(o)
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
