"""Land it holds in this file: the other parcels the same owner holds in the parcel file that answered the click.

The file is asked by its owner column (owner_field in brief.OWNER_FIELDS). Rows whose name key equals the
clicked owner's are the holdings. Spellings that differ only by a company form or a note in parentheses are
"probably the same owner", counted apart and never added to the totals. Two guesses are listed apart as well:
other organisations at the same mailing address, and other organisations whose names start with the same
distinctive word (YP EIGHT LLC and YP PTARMIGAN LLC). Mailing addresses are read here and kept on the server:
public() drops them before anything goes to the browser."""

import re
from collections import Counter

from . import brief
from .owner_kind import is_org, loose_key, name_key, owner_kind
from .owner_net import BUSY_LINE, Busy, Failed, fetch

PAGE = 2000
PARCEL_TIMEOUT = 30
MAX_SAME = 10
MAX_SHARED_NAMES = 50
MAX_ADDRESSES = 3
MAX_SIMILAR_NAMES = 20
SERVER_ONLY = ("mail_state", "mail_address")

NO_FIELD_LINE = "This file cannot be searched by owner, so no list is shown."

# Street addresses of commercial registered agents and incorporation services. Thousands of unrelated companies
# give these as their mailing address, so a match there links nothing.
AGENT_STREETS = (
    "251 LITTLE FALLS DR", "1209 ORANGE ST", "80 STATE ST", "28 LIBERTY ST", "1900 W LITTLETON BLVD",
    "2710 GATEWAY OAKS DR", "211 E 7TH ST", "330 N BRAND BLVD", "1999 BRYAN ST", "818 W 7TH ST",
    "8040 EXCELSIOR DR", "112 N CURRY ST", "300 DESCHUTES WAY SW", "1127 BROADWAY ST NE", "3500 S DUPONT HWY",
    "8 THE GRN", "8 THE GREEN", "16192 COASTAL HWY", "2108 N ST", "30 N GOULD ST", "5830 GRANITE PKWY",
    "1505 CORPORATE AVE", "401 RYLAND ST", "1 COMMERCE CTR", "1201 HAYS ST", "7 ST PAUL ST",
)
AGENT_NAMES = re.compile(
    r"\b(CSC|CORPORATION SERVICE CO|C ?T CORP|CT CORPORATION|NATIONAL REGISTERED AGENTS|NRAI|"
    r"REGISTERED AGENTS INC|NORTHWEST REGISTERED AGENT|INCORP SERVICES|COGENCY GLOBAL|LEGALINC|"
    r"UNITED STATES CORPORATION AGENTS|HARBOR COMPLIANCE|REGISTERED AGENT SOLUTIONS)\b"
)
STREET_FOLD = {
    "STREET": "ST", "AVENUE": "AVE", "DRIVE": "DR", "ROAD": "RD", "BOULEVARD": "BLVD", "LANE": "LN",
    "PARKWAY": "PKWY", "HIGHWAY": "HWY", "SOUTH": "S", "NORTH": "N", "EAST": "E", "WEST": "W", "COURT": "CT",
    "PLACE": "PL", "CENTER": "CTR", "SUITE": "STE",
}


def sql_text(v):
    return "'" + str(v).replace("'", "''") + "'"


def like_prefix(value, words=1):
    """The first words of the name, for a LIKE query. THE in front is left out and asked for separately."""
    w = str(value or "").upper().split()
    if w and w[0] == "THE":
        w = w[1:]
    prefix = " ".join(w[:words])
    prefix = re.split(r"[^A-Z0-9 &.,'/-]", prefix)[0].strip()
    return prefix


def street_key(street):
    w = re.sub(r"[^A-Z0-9 ]", " ", str(street or "").upper()).split()
    w = [STREET_FOLD.get(x, x) for x in w]
    if "STE" in w:
        w = w[: w.index("STE")]
    w = [x for x in w if not x.startswith("#")]
    return " ".join(w)


DIRECTIONS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW"}


def no_directions(key):
    return " ".join(w for w in key.split() if w not in DIRECTIONS)


def is_agent_address(street, names=()):
    """A registered agent's office, or a care-of line: neither says anything about who is behind a company."""
    raw = str(street or "").upper()
    if re.match(r"\s*(C/O|C\\O|CO/|% |ATTN)", raw):
        return True
    key = street_key(street)
    if AGENT_NAMES.search(name_key(key)):
        return True
    bare = no_directions(key)
    if any(bare.startswith(no_directions(a)) for a in AGENT_STREETS):
        return True
    return any(AGENT_NAMES.search(name_key(n)) for n in names if n)


# Leading words that say nothing about who is behind a company: articles, places, common surnames and first
# names, and the generic words of land and business names. A name starting with one of these finds no "similar
# names". The cap on how many names share the word catches the rest (county names, local words).
COMMON_LEADS = set("""
THE A AN AND OF FOR AT ON IN TO BY NEW OLD BIG LITTLE GREAT GRAND FIRST SECOND THIRD ONE TWO THREE
AMERICAN AMERICA NATIONAL UNITED US USA UNION GENERAL STANDARD INTERNATIONAL GLOBAL WORLD CENTRAL
NORTH SOUTH EAST WEST NORTHERN SOUTHERN EASTERN WESTERN NORTHWEST NORTHEAST SOUTHWEST SOUTHEAST MIDWEST
PACIFIC ATLANTIC MOUNTAIN MOUNTAINS ROCKY VALLEY RIVER CREEK LAKE LAKES SPRING SPRINGS PARK HILL HILLS RIDGE
PEAK PRAIRIE MEADOW MEADOWS FOREST FORESTS PINE OAK CEDAR ELK BEAR EAGLE BLUE RED GREEN WHITE BLACK GOLD
GOLDEN SILVER SUN SUNNY STAR SKY HIGH LONE TWIN CROSS COUNTY CITY TOWN STATE COUNTRY HOME LAND LANDS
RANCH RANCHES FARM FARMS CATTLE LIVESTOCK TIMBER PROPERTY PROPERTIES REAL ESTATE HOLDINGS HOLDING
INVESTMENTS INVESTMENT CAPITAL DEVELOPMENT VENTURES PARTNERS GROUP ASSOCIATES ENTERPRISES MANAGEMENT
HERITAGE LEGACY PIONEER FRONTIER SUMMIT CHURCH SAINT ST ESTATE FAMILY TRUST BANK CO OP COOP
SMITH JOHNSON WILLIAMS BROWN JONES GARCIA MILLER DAVIS RODRIGUEZ MARTINEZ HERNANDEZ LOPEZ GONZALEZ WILSON
ANDERSON THOMAS TAYLOR MOORE JACKSON MARTIN LEE PEREZ THOMPSON WHITE HARRIS SANCHEZ CLARK RAMIREZ LEWIS
ROBINSON WALKER YOUNG ALLEN KING WRIGHT SCOTT TORRES NGUYEN HILL FLORES ADAMS NELSON BAKER HALL RIVERA
CAMPBELL MITCHELL CARTER ROBERTS PETERSON OLSON JOHNSTON HANSON LARSON
""".split())


def state_words():
    from .owner_registry import STATES
    words = set(STATES)
    for v in STATES.values():
        words |= set(v.upper().replace("THE ", "").split())
    return words


def lead_word(name):
    """The distinctive word a name starts with, or None. The name must say more than that word: ACME LLC has
    no lead, YP EIGHT LLC has YP."""
    from .owner_kind import FIRST_NAMES, FORM_WORDS
    words = name_key(name).split()
    core = [w for w in words if w not in FORM_WORDS]
    if len(core) < 2:
        return None
    w = core[0]
    if len(w) < 2 or not w.isalpha() or w in COMMON_LEADS or w in FIRST_NAMES or w in state_words():
        return None
    return w


def similar_names(value, names, exclude_keys):
    """Organisations in the file whose name starts with the same distinctive word as this one, as (names, note).
    More than MAX_SIMILAR_NAMES names with that word means the word is common here, and nothing is listed."""
    lead = lead_word(value)
    if not lead:
        return [], None
    keys, out = set(), []
    for n in names:
        k = name_key(n)
        if not k.split() or k.split()[0] != lead or k in keys:
            continue
        keys.add(k)
        if k in exclude_keys or loose_key(n) in exclude_keys:
            continue
        if is_org(owner_kind(n)):
            out.append(" ".join(n.split()))
    if len(keys) > MAX_SIMILAR_NAMES:
        return [], (f"Many names in this file start with {lead}, too many to mean anything, so no similar names "
                    "are listed.")
    return out, None


def short_money(v):
    if v is None:
        return None
    if v >= 1e9:
        return f"${v / 1e9:.1f}B"
    if v >= 1e6:
        return f"${v / 1e6:.1f}M"
    if v >= 1e4:
        return f"${v / 1e3:.0f}k"
    return f"${v:,.0f}"


def value_of(a, field):
    if not field:
        return None
    fields = field if isinstance(field, (tuple, list)) else (field,)
    total, seen = 0.0, False
    for f in fields:
        v = a.get(f)
        if isinstance(v, str):
            v = brief.positive(v.replace(",", "").replace("$", ""))
        v = brief.num(v)
        if v and v > 0:
            total += v
            seen = True
    return total if seen else None


def inside_point(shape):
    """A point inside the largest polygon of a GeoJSON MultiPolygon, as [lon, lat]: its centroid when that is
    inside, else the middle of the widest span of a horizontal line through the centroid."""
    if not shape or not shape.get("coordinates"):
        return None
    polys = shape["coordinates"]
    poly = max(polys, key=lambda p: abs(brief.ring_area(p[0])))
    ring = poly[0]
    a = brief.ring_area(ring)
    if a == 0:
        x, y = ring[0]
        return [x, y]
    cx = cy = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i - 1]
        x1, y1 = ring[i]
        cross = x0 * y1 - x1 * y0
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    cx, cy = cx / (6 * a), cy / (6 * a)
    if brief.polygon_contains(poly, cy, cx):
        return [round(cx, 6), round(cy, 6)]
    xs = []
    for r in poly:
        for i in range(len(r)):
            (x0, y0), (x1, y1) = r[i - 1], r[i]
            if (y0 > cy) != (y1 > cy):
                xs.append(x0 + (cy - y0) * (x1 - x0) / (y1 - y0))
    xs.sort()
    spans = [(xs[i + 1] - xs[i], (xs[i] + xs[i + 1]) / 2) for i in range(0, len(xs) - 1, 2)]
    if not spans:
        return [round(ring[0][0], 6), round(ring[0][1], 6)]
    return [round(max(spans)[1], 6), round(cy, 6)]


async def ask(c, s, params):
    """One query on the parcel layer. An error answer counts as a failure."""
    async def call():
        r = await c.get(s["url"] + "/query", params={"f": "json", **params}, timeout=PARCEL_TIMEOUT)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError("service error")
        return data
    key = s["id"] + "|" + "&".join(f"{k}={params[k]}" for k in sorted(params))
    return await fetch("parcels", key, call)


async def spellings(c, s, value):
    """Every spelling in the file that starts like this owner's name, with THE in front or not."""
    f = s["owner_field"]
    names = []
    for words in (1, 2):
        p = like_prefix(value, words)
        if not p:
            break
        names = await _spellings(c, s, f, p)
        if len(names) < PAGE:
            break
    return names


async def _spellings(c, s, f, p):
    """UPPER() first, for files that mix case. A server that refuses it is asked again without."""
    for upper in (True, False):
        col = f"UPPER({f})" if upper else f
        where = f"{col} LIKE {sql_text(p + '%')} OR {col} LIKE {sql_text('THE ' + p + '%')}"
        params = {"where": where, "outFields": f, "returnDistinctValues": "true", "returnGeometry": "false"}
        if s.get("limit", True):
            params["resultRecordCount"] = PAGE
        try:
            data = await ask(c, s, params)
        except Failed:
            if upper:
                continue
            raise
        out = [ft.get("attributes", {}).get(f) for ft in data.get("features") or []]
        return list(dict.fromkeys(n for n in out if isinstance(n, str) and n.strip()))
    return []


async def count(c, s, where):
    data = await ask(c, s, {"where": where, "returnCountOnly": "true"})
    n = data.get("count")
    return n if isinstance(n, int) else None


def in_list(field, names):
    return f"{field} IN ({', '.join(sql_text(n) for n in names)})"


def out_fields(s):
    names = [x for x in s["fields"].split(",") if x]
    names.append(s["owner_field"])
    for f in (s.get("value_field"), s.get("date_field")):
        if f:
            names += list(f) if isinstance(f, (tuple, list)) else [f]
    names += [f for f in (s.get("mail") or ()) if f]
    return ",".join(dict.fromkeys(names))


def lot_from(s, feature, clicked_parcel):
    a = feature.get("attributes") or {}
    try:
        _, info = s["build"](a)
    except Exception:
        info = {}
    parcel = brief.clean(info.get("parcel"))
    acres = info.get("acres") if isinstance(info.get("acres"), (int, float)) and info.get("acres") > 0 else None
    shape = brief.parcel_shape(feature.get("geometry"))
    return {
        "parcel": str(parcel) if parcel is not None else None,
        "acres": round(acres, 2) if acres else None,
        "value": value_of(a, s.get("value_field")),
        "date": brief.day(a.get(s["date_field"])) if s.get("date_field") else None,
        "shape": shape,
        "point": inside_point(shape),
        "clicked": bool(parcel is not None and clicked_parcel is not None and str(parcel) == str(clicked_parcel)),
    }


def mail_of(s, a):
    m = s.get("mail") or ()
    street = brief.one_line(a.get(m[0])) if len(m) > 0 and m[0] else None
    city = brief.one_line(a.get(m[1])) if len(m) > 1 and m[1] else None
    state = brief.one_line(a.get(m[2])) if len(m) > 2 and m[2] else None
    return street, city, state


async def shared_address(c, s, rows, exclude_keys):
    """Other organisations in this file at the same mailing address. People are not counted or named."""
    m = s["mail"]
    addrs = Counter()
    raw = {}
    for ft in rows:
        a = ft.get("attributes") or {}
        street, city, _ = mail_of(s, a)
        if not street:
            continue
        k = (street_key(street), (city or "").upper())
        addrs[k] += 1
        raw.setdefault(k, (a.get(m[0]), a.get(m[1]) if m[1] else None))
    names, note = [], None
    for k, _ in addrs.most_common(MAX_ADDRESSES):
        street, city = raw[k]
        if is_agent_address(street):
            note = "Its mailing address is a registered agent's office that many unrelated companies use, so it links nothing."
            continue
        where = f"{m[0]} = {sql_text(street)}"
        if m[1] and city:
            where += f" AND {m[1]} = {sql_text(city)}"
        params = {"where": where, "outFields": s["owner_field"], "returnDistinctValues": "true",
                  "returnGeometry": "false"}
        if s.get("limit", True):
            params["resultRecordCount"] = PAGE
        data = await ask(c, s, params)
        found = list(dict.fromkeys(
            n.strip() for n in (ft.get("attributes", {}).get(s["owner_field"]) for ft in data.get("features") or [])
            if isinstance(n, str) and n.strip()))
        if len(found) > MAX_SHARED_NAMES:
            note = "Its mailing address is shared by more than 50 names in this file, so it links nothing."
            continue
        if any(AGENT_NAMES.search(name_key(n)) for n in found):
            note = "Its mailing address is a registered agent's office that many unrelated companies use, so it links nothing."
            continue
        for n in found:
            if name_key(n) in exclude_keys or loose_key(n) in exclude_keys:
                continue
            if is_org(owner_kind(n)) and n not in names:
                names.append(n)
    return names, note


async def land_of(c, s, names, why=None):
    """The parcels of the organisations guessed to be connected, each with its owner's name and, when why maps a
    name key to a reason ("same address", "similar name"), that reason. Counted apart."""
    f = s["owner_field"]
    params = {"where": in_list(f, names), "outFields": out_fields(s), **brief.SHAPE_PARAMS}
    if s.get("limit", True):
        params["resultRecordCount"] = PAGE
    rows = (await ask(c, s, params)).get("features") or []
    lots = []
    for ft in rows:
        lot = lot_from(s, ft, None)
        lot["owner"] = brief.one_line((ft.get("attributes") or {}).get(f))
        if why:
            lot["why"] = why.get(name_key(lot["owner"]))
        lots.append(lot)
    lots.sort(key=lambda x: -(x["acres"] or 0))
    acres = [x["acres"] for x in lots if x["acres"]]
    values = [x["value"] for x in lots if x["value"]]
    return {"lots": lots, "count": len(lots), "acres": round(sum(acres), 1) if acres else None,
            "value": sum(values) if values else None}


async def holdings(c, s, value, kind, clicked_parcel=None):
    """The holdings answer. mail_state is for the server only and is removed by public()."""
    f = s.get("owner_field")
    if not f or not value:
        return {"searchable": False, "lots": [], "count": 0, "shown": 0, "acres": None, "value": None,
                "same": [], "shared": [], "shared_note": None, "similar": [], "similar_note": None,
                "shared_land": None, "mail_state": None, "mail_address": None}
    org = is_org(kind)
    names = await spellings(c, s, value)
    key = name_key(value)
    main = [n for n in names if name_key(n) == key]
    if value not in main:
        main.insert(0, value)
    same_names = []
    if org:
        lk = loose_key(value)
        same_names = [n for n in names if n not in main and loose_key(n) == lk and is_org(owner_kind(n))]
    params = {"where": in_list(f, main), "outFields": out_fields(s), **brief.SHAPE_PARAMS}
    if s.get("limit", True):
        params["resultRecordCount"] = PAGE
    data = await ask(c, s, params)
    rows = data.get("features") or []
    total = await count(c, s, in_list(f, main))
    lots = [lot_from(s, ft, clicked_parcel) for ft in rows]
    lots.sort(key=lambda x: (not x["clicked"], -(x["acres"] or 0)))
    same = []
    for n in same_names[:MAX_SAME]:
        try:
            k = await count(c, s, f"{f} = {sql_text(n)}")
        except (Busy, Failed):
            k = None
        same.append({"name": n, "count": k})
    shared, note = [], None
    if org and s.get("mail") and s["mail"][0]:
        exclude = {key, loose_key(value)} | {name_key(n) for n in same_names}
        try:
            shared, note = await shared_address(c, s, rows, exclude)
        except Busy:
            note = "The same-address search: " + BUSY_LINE
        except Failed:
            note = "The same-address search did not answer."
    similar, similar_note = [], None
    if org:
        exclude = {key, loose_key(value)} | {name_key(n) for n in same_names + shared}
        similar, similar_note = similar_names(value, names, exclude)
    shared_land = None
    if shared or similar:
        why = {name_key(n): "similar name" for n in similar}
        why.update({name_key(n): "same address" for n in shared})
        raw = [n for n in names if name_key(n) in why and n not in shared]
        try:
            shared_land = await land_of(c, s, list(dict.fromkeys(shared[:MAX_SHARED_NAMES] + raw)), why)
        except (Busy, Failed):
            note = (note + " " if note else "") + "Their land could not be listed: the file was busy."
    from .owner_registry import state_code
    states = Counter(state_code(st) for st in (mail_of(s, ft.get("attributes") or {})[2] for ft in rows) if st)
    states.pop(None, None)
    acres = [x["acres"] for x in lots if x["acres"]]
    values = [x["value"] for x in lots if x["value"]]
    return {
        "searchable": True,
        "lots": lots,
        "count": total if total is not None else len(lots),
        "shown": len(lots),
        "acres": round(sum(acres), 1) if acres else None,
        "value": sum(values) if values else None,
        "same": same,
        "shared": shared,
        "shared_note": note,
        "similar": similar,
        "similar_note": similar_note,
        "shared_land": shared_land,
        "mail_state": states.most_common(1)[0][0] if states else None,
        "mail_address": main_address(s, rows) if org else None,
    }


def main_address(s, rows):
    """The commonest (street, city) the tax bills of these rows go to. For the server only."""
    if not s.get("mail") or not s["mail"][0]:
        return None
    seen = Counter()
    for ft in rows:
        street, city, _ = mail_of(s, ft.get("attributes") or {})
        if street:
            seen[(street, city)] += 1
    return seen.most_common(1)[0][0] if seen else None


def public(h):
    """What the browser gets: no mailing state, and lots that carry only parcel, acres, value, date and outline."""
    out = {k: v for k, v in h.items() if k not in SERVER_ONLY}
    keys = ("parcel", "acres", "value", "date", "shape", "point", "clicked")
    out["lots"] = [{k: lot.get(k) for k in keys} for lot in h.get("lots") or []]
    if h.get("shared_land"):
        g = h["shared_land"]
        out["shared_land"] = {**g, "lots": [{k: lot.get(k) for k in ("owner", "why") + keys} for lot in g["lots"]]}
    return out


def summary_line(h):
    parts = [f"{h['count']} parcel" + ("" if h["count"] == 1 else "s")]
    if h.get("acres"):
        parts.append(f"{h['acres']:,.0f} acres" if h["acres"] >= 10 else f"{h['acres']:.1f} acres")
    if h.get("value"):
        parts.append(f"{short_money(h['value'])} on the roll")
    return " · ".join(parts)


def land_lines(h, file_name):
    if not h["searchable"]:
        return [NO_FIELD_LINE]
    lines = [summary_line(h) + "."]
    if h["count"] > h["shown"]:
        lines.append(f"The file sends {h['shown']} of them in one page. The totals count the ones listed.")
    for s in h["same"]:
        n = s["count"]
        many = f"{n} parcel{'' if n == 1 else 's'}" if n is not None else "not counted, the file was busy"
        lines.append(f"Probably the same owner, spelled differently: {s['name']} ({many}). Not added to the totals.")
    if h["shared"]:
        n = len(h["shared"])
        names = ", ".join(h["shared"][:12]) + (" and others" if n > 12 else "")
        lines.append(f"Maybe connected, a guess: {n} other organisation{'s' if n != 1 else ''} in this file "
                     f"get{'s' if n == 1 else ''} their tax bill at the same mailing address: {names}.")
    if h.get("shared_note"):
        lines.append(h["shared_note"])
    similar = h.get("similar") or []
    if similar:
        n = len(similar)
        lead = name_key(similar[0]).split()[0]
        names = ", ".join(similar[:12]) + (" and others" if n > 12 else "")
        lines.append(f"Maybe connected, a guess by name only: {n} other organisation{'s' if n != 1 else ''} in this "
                     f"file ha{'ve' if n != 1 else 's'} names that start with {lead}, like this one: {names}. "
                     "Names can match by chance.")
    if h.get("similar_note"):
        lines.append(h["similar_note"])
    g = h.get("shared_land")
    if g and g["count"]:
        if h["shared"]:
            lines.append(f"Their land, {summary_line(g)}, is listed below and drawn dashed on the map, "
                         "not added to the totals. A shared address often means the same people or the same "
                         "manager, but it can also be an accountant or a law office."
                         + (" A similar name can be chance." if similar else ""))
        else:
            lines.append(f"Their land, {summary_line(g)}, is listed below and drawn dashed on the map, "
                         "not added to the totals.")
    lines.append(f"Only the {file_name} file is searched, by the owner's name exactly as it writes it. "
                 "Street addresses are left out.")
    return lines
