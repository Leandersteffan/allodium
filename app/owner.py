"""The owner page. It takes a map point, never a name: the point is asked of the parcel files exactly as the brief
asks them, and the owner of record there is the one the page is about. A person or a family trust gets a page
with only the land they hold in the file that answered; ALLODIUM_PERSON_PAGES=0 turns those pages off."""

import os
import re
from dataclasses import dataclass, field

import httpx

from . import brief, owner_land
from . import owner_kind as kinds
from . import names as namelists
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
    """On unless the local setting turns it off with ALLODIUM_PERSON_PAGES=0."""
    return os.environ.get("ALLODIUM_PERSON_PAGES", "").strip() != "0"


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


def tidy(name):
    return " ".join(w.upper() if len(w) == 1 else w for w in brief.title_case(name).split())


def person_name(raw, habit=None):
    """LAST,FIRST M or LAST FIRST M -> First M Last. habit: how often the file writes the family name first."""
    raw = " ".join(raw.replace(" ,", ",").split()).strip(" ,&")
    if "," in raw:
        last, first = [x.strip() for x in raw.split(",", 1)]
        return tidy(f"{first} {last}".strip())
    return tidy(" ".join(namelists.order(raw.upper().split(), habit)[0]))


def names_in(parts, habit=None):
    """People from the parts of an owner line split at &. A part that is one first name shares the family
    name before it (HINDEMITH JESSE & DEBRA). Gives the names and whether every order was clear."""
    people, family, sure = [], None, True
    for part in parts:
        part = " ".join(part.replace(" ,", ",").split()).strip(" ,&").upper()
        if "," in part:
            family = family or part.split(",")[0].strip()
            people.append(person_name(part))
            continue
        words = part.split()
        if len(words) == 1 and family:
            words = words + [family]
        else:
            words, ok = namelists.order(words, habit)
            sure = sure and ok
            if len(words) > 1:
                family = family or words[-1]
        people.append(tidy(" ".join(words)))
    return people, sure


def trust_parts(name, habit=None):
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
    trustees = names_in([x for x in re.split(r"\s*&\s*|\s+AND\s+(?=\S+,)", who) if x.strip(" ,")], habit)[0]
    return {"trust": brief.title_case(trust) if trust else None, "trustees": trustees, "co": co}


NO_TRUSTEE_LINE = ("The record does not name a trustee, so the trustee is not public here. Trustees are usually "
                   "named in the deed, which the county recorder keeps and does not publish as open data.")
OWNER_LABELS = re.compile(r"^(Owner of record|Second owner|Other owners?|Co-owner|Taxpayer of record|Title owner|"
                          r"Deed holder of record|Grantee of record|In care of|Buyer in the sale of [^:]+|Buyer in the latest sale): "
                          r"(.+?)\.?$")


def owner_texts(lines):
    """The owner names the brief's holding section shows, first owner first."""
    return [m.group(2) for line in lines or [] for m in [OWNER_LABELS.match(str(line))] if m]


def merged_trust(texts, habit=None):
    """The trust and every trustee named across the owner lines (a trustee is often on the second line)."""
    trust, trustees, co = None, [], False
    for text in texts:
        t = trust_parts(str(text).upper(), habit)
        trust = trust or t["trust"]
        trustees += [x for x in t["trustees"] if x not in trustees]
        co = co or t["co"]
    return {"trust": trust, "trustees": trustees, "co": co}


NAME_FILLER = {"THE", "OF", "DTD", "DATED", "UA", "UAD", "UTD", "AGREEMENT", "DECLARATION", "SEPARATE",
               "TRUST", "TRUSTS"} | (kinds.PERSON_TRUST_CUES - {"FAMILY"})
NOT_A_NAME = (kinds.COMPANY_WORDS | kinds.NONPROFIT_WORDS | kinds.TRUST_ORG_WORDS
              | {"FAMILY", "ESTATE", "CHARITABLE", "BLIND", "EDUCATION", "CHILDREN", "CHILDRENS", "GRANDCHILDREN"})


def name_in_trust(trust):
    """The person a trust seems to be named after, e.g. Doe Jane Revocable Living Trust -> Jane Doe. Only when
    what is left after the trust words is a plain person's name with a common first name in it; a family name
    alone, or any business or place word, gives nothing. The name lists decide what reads as a person."""
    text = re.sub(r"\bU/A\b|\bSEPARATE PROPERTY\b", " ", str(trust or "").upper())
    words = [w for w in re.sub(r"[^A-Z& ]", " ", text).replace("&", " AND ").split()
             if w not in NAME_FILLER]
    if not words or words[0] == "AND" or words[-1] == "AND" or any(a == b == "AND" for a, b in zip(words, words[1:])):
        return None
    if set(words) & NOT_A_NAME:
        return None
    groups, cur = [], []
    for w in words + ["AND"]:
        if w == "AND":
            groups.append(cur)
            cur = []
        else:
            cur.append(w)
    multi = [g for g in groups if len(g) > 1]
    if len(groups) == 1 or len(multi) == len(groups):
        # each group a full name; a trust's name has no habit of its own, so the name lists alone decide
        if not all(namelists.looks_like_person(g) for g in groups):
            return None
        words = [x for i, g in enumerate(groups) for x in (["AND"] if i else []) + namelists.order(g, 0.5)[0]]
    elif len(multi) == 1:
        # JOHN AND MARY DOE, DOE JOHN AND MARY: the lone first names share the one family name
        lead = namelists.order(multi[0], 0.5)[0]
        family, firsts = lead[-1], [lead[:-1] if g is multi[0] else g for g in groups]
        if not all(namelists.looks_like_person(f + [family]) for f in firsts):
            return None
        words = [x for i, f in enumerate(firsts) for x in (["AND"] if i else []) + f] + [family]
    else:
        return None
    name = " ".join(w if w == "AND" else (w if len(w) == 1 else w.title()) for w in words)
    return name.replace(" AND ", " and ")


def guess_line(guess):
    many = " and " in guess
    return (f"Maybe the owner{'s' if many else ''}, a guess from the trust's name: {guess}. A trust is often named "
            f"after the person who set it up, but the name alone does not prove who owns it or who it is for.")


def people_named(text, habit=None):
    """The people a plain owner line names, e.g. HINDEMITH JESSE&DEBRA -> Jesse Hindemith, Debra Hindemith.
    Gives [] for anything that is not plainly people. sure is False when the name order could not be told."""
    text = " ".join(str(text or "").upper().split())
    if not text or kinds.owner_kind(text) != "person" or TRUSTEE.search(text) or TRUST_WORD.search(text):
        return [], True
    if re.search(r"\b(ESTATE|ET ?AL|ET ?UX|ET ?VIR|C/O)\b|[0-9]", text):
        return [], True
    parts = [x.strip(" ,") for x in re.split(r"\s*&\s*|\s+AND\s+", text) if x.strip(" ,")]
    people, sure = names_in(parts, habit)
    if any(len(x.split()) < 2 for x in people):
        return [], True
    return people, sure


def people_line(texts, habit=None):
    people, sure = [], True
    for text in texts:
        found, ok = people_named(text, habit)
        people += [x for x in found if x not in people]
        sure = sure and ok
    if not people:
        return None
    many = len(people) > 1
    names = " and ".join([", ".join(people[:-1]), people[-1]]) if many else people[0]
    line = f"Owner{'s' if many else ''} named in the record: {names}."
    if not sure:
        line += (" The record does not say which word is the first name. It is read family name first, as county "
                 "files mostly write it.")
    return line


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
    guess = name_in_trust(t["trust"])
    named = {frozenset(x.upper().split()) for x in t["trustees"]}
    if guess and frozenset(guess.upper().split()) not in named:
        lines.append(guess_line(guess))
    if t["trust"]:
        lines.append("Who the trust is for is not public. A family trust's terms stay private.")
    return lines


async def trust_section(o):
    """For a person or a family trust: what the owner line itself says, and where the tax bill goes.
    Nothing is looked up about the people; the tax bill gives a city and state, or one of the owner's own lots."""
    texts = o.extra.get("owner_texts") or [o.name]
    async with client() as c:
        habit = await owner_land.name_habit(c, o.service)
    t = merged_trust(texts, habit)
    lines = trust_lines(t)
    people = list(t["trustees"])
    if not t["trust"] and not t["trustees"]:
        lines = [x for x in [people_line(texts, habit)] if x] + lines
        people = [p for text in texts for p in people_named(text, habit)[0]]
    guess = name_in_trust(t["trust"])
    if guess and any(guess in x for x in lines):
        people.append(guess)
    tb = None
    try:
        h = await land_data(o)
        tb = owner_land.public_tax_bill(h["tax_bill"]) if h.get("tax_bill") else None
    except (Busy, Failed):
        pass
    tb = {k: v for k, v in (tb or {}).items() if k != "point"} or None
    if not lines and not tb:
        lines = ["The record names a private owner and nothing more."]
    return make_section("trust", lines, o.service["source"], "ok", tax_bill=tb,
                        people=list(dict.fromkeys(people)))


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
