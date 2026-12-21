"""Land it holds in this file: the other parcels the same owner holds in the parcel file that answered the click.

The file is asked by its owner column (owner_field in brief.OWNER_FIELDS). Rows whose name key equals the
clicked owner's are the holdings. Spellings that differ only by a company form or a note in parentheses are
"probably the same owner", counted apart and never added to the totals. Two guesses are listed apart as well:
other organisations at the same mailing address, and other organisations whose names start with the same
distinctive word (YP EIGHT LLC and YP PTARMIGAN LLC). Mailing addresses are read here and kept on the server:
public() drops them before anything goes to the browser."""

import re
from collections import Counter

import httpx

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
SLOW_ADDRESS_LINE = ("This file is too slow to search by mailing address, so other organisations at the same "
                     "address are not looked for.")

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


LONG_WHERE = 1500


def host_of(s):
    return httpx.URL(s["url"]).host or s["id"]


async def ask(c, s, params):
    """One query on the parcel layer. An error answer counts as a failure. Each server keeps its own quota, so
    one that turns a query away with a 429 does not hold up the others. A long where clause (a list of many
    names) goes as a POST, since some servers refuse a long URL."""
    async def call():
        body = {"f": "json", **params}
        if len(params.get("where") or "") > LONG_WHERE:
            r = await c.post(s["url"] + "/query", data=body, timeout=PARCEL_TIMEOUT)
        else:
            r = await c.get(s["url"] + "/query", params=body, timeout=PARCEL_TIMEOUT)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError("service error")
        return data
    key = s["id"] + "|" + "&".join(f"{k}={params[k]}" for k in sorted(params))
    return await fetch("parcels:" + host_of(s), key, call)


NO_PAGE_SIZE = set()   # service ids whose server refuses returnDistinctValues together with resultRecordCount


async def distinct(c, s, params):
    """A returnDistinctValues query. Many map servers refuse it together with resultRecordCount: those are asked
    again without the page size (the server's own page limit then applies), and remembered."""
    params = {**params, "returnDistinctValues": "true", "returnGeometry": "false"}
    if s.get("limit", True) and s["id"] not in NO_PAGE_SIZE:
        try:
            return await ask(c, s, {**params, "resultRecordCount": PAGE})
        except Failed:
            NO_PAGE_SIZE.add(s["id"])
    return await ask(c, s, params)


async def spellings(c, s, value):
    """Every spelling in the file that starts like this owner's name, with THE in front or not. A file that
    answers none of the ways of asking gives no spellings: the land list then uses the name exactly as written."""
    f = s["owner_field"]
    names = []
    for words in (1, 2):
        p = like_prefix(value, words)
        if not p:
            break
        try:
            names = await _spellings(c, s, f, p)
        except Failed:
            return names
        if len(names) < PAGE:
            break
    return names


WAY = {}   # service id -> the index of the first way of asking it took, so a refused way is not asked again


def next_text(p):
    """The smallest text after every text that starts with p, for a range query: ACME -> ACMF."""
    return p[:-1] + chr(ord(p[-1]) + 1)


def prefix_wheres(s, f, p):
    """Ways to ask for names that start with p, in the order tried. UPPER() first, for files that mix case; some
    servers refuse it, others refuse LIKE with an OR, and a few refuse LIKE altogether (one answers a LIKE with
    a 429), so the last way is a plain range, which every server takes but which matches the case as written."""
    out = []
    if s.get("like", True):
        for col in (f"UPPER({f})", f):
            out.append(f"{col} LIKE {sql_text(p + '%')} OR {col} LIKE {sql_text('THE ' + p + '%')}")
        out.append(f"{f} LIKE {sql_text(p + '%')}")
    for q in dict.fromkeys((p, p.title())):
        out.append(f"({f} >= {sql_text(q)} AND {f} < {sql_text(next_text(q))}) OR "
                   f"({f} >= {sql_text('THE ' + q)} AND {f} < {sql_text('THE ' + next_text(q))})")
    return out


async def _spellings(c, s, f, p):
    """The first way of asking the server takes. Raises Failed when it takes none."""
    names, answered = [], False
    ways = prefix_wheres(s, f, p)
    start = min(WAY.get(s["id"], 0), len(ways) - 1)
    for i, where in enumerate(ways[start:], start):
        try:
            data = await distinct(c, s, {"where": where, "outFields": f})
        except Failed:
            continue
        if not answered:
            first_range = next(j for j, w in enumerate(ways) if " >= " in w)
            WAY[s["id"]] = min(i, first_range)
        answered = True
        out = [ft.get("attributes", {}).get(f) for ft in data.get("features") or []]
        names += [n for n in out if isinstance(n, str) and n.strip()]
        if " >= " not in where or len(names) >= PAGE:
            break
    if not answered:
        raise Failed("spellings")
    return list(dict.fromkeys(names))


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
    names += mail_columns(s)
    return ",".join(dict.fromkeys(names))


def columns(f):
    """A mail entry is one column, a tuple of columns, or None."""
    if not f:
        return []
    return [x for x in f if x] if isinstance(f, (tuple, list)) else [f]


def has_mail(s):
    m = s.get("mail") or ()
    return bool(m and columns(m[0]))


def mail_columns(s):
    return [c for f in (s.get("mail") or ()) for c in columns(f)]


def date_of(s, a):
    """The purchase date of a row: one date column, or (year column, month column) for a file that splits it."""
    f = s.get("date_field")
    if not f:
        return None
    if isinstance(f, (tuple, list)):
        yr, mo = brief.positive(a.get(f[0])), brief.positive(a.get(f[1]))
        if yr and mo and 1800 < yr < 2200 and 1 <= mo <= 12:
            return brief.date(int(yr), int(mo), 1).strftime("%B %Y")
        return None
    return brief.day(a.get(f))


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
        "date": date_of(s, a),
        "shape": shape,
        "point": inside_point(shape),
        "clicked": bool(parcel is not None and clicked_parcel is not None and str(parcel) == str(clicked_parcel)),
        "site": brief.one_line(info.get("address")),   # for the server only: public() leaves it out
    }


def same_street(mail, site):
    """True when a tax-bill street and a site address start with the same house number and street name."""
    a, b = street_key(mail).split(), street_key(site).split()
    return len(a) >= 2 and len(b) >= 2 and a[0].isdigit() and a[:2] == b[:2]


# Short forms county mail files use in city names (RCHO SANTA FE is Rancho Santa Fe).
CITY_WORDS = {"RCHO": "RANCHO", "SPGS": "SPRINGS", "HTS": "HEIGHTS", "BCH": "BEACH", "VLY": "VALLEY",
              "MTN": "MOUNTAIN", "JCT": "JUNCTION"}


def city_only(city):
    c = re.sub(r"[\s,]+[A-Z]{2}(\s+\d{5}(-?\d{4})?)?$", "", str(city or "").upper().strip())
    c = " ".join(CITY_WORDS.get(w, w) for w in c.split())
    return brief.title_case(c) if c else None


def tax_bill(s, rows, lots):
    """Where the owner's tax bill goes: the city and state, and which of its own lots it goes to, if one.
    The street stays on the server (it is used only to match a lot or, for an organisation, to place it)."""
    if not has_mail(s):
        return None
    seen = Counter()
    for ft in rows:
        street, city, state = mail_of(s, ft.get("attributes") or {})
        if street or city:
            seen[(street, city, state)] += 1
    if not seen:
        return None
    street, city, state = seen.most_common(1)[0][0]
    lot = next((i for i, x in enumerate(lots) if street and x.get("site") and same_street(street, x["site"])), None)
    return {"city": city_only(city), "state": state, "lot": lot, "street": street, "city_raw": city}


CARE_OF = re.compile(r"\s*(C/O|C\\O|CO/|% |ATTN)")
ZIP = r"\d{5}(?:-?\d{4})?"
STATE_AT_END = re.compile(r"(?:^|[\s,])([A-Z]{2})\s*,?\s*(" + ZIP + r")?\s*$")
# street, then CITY, ST ZIP, written in one column: "1 MAIN ST   SPRINGFIELD, IL 62701",
# "1 MAIN ST, SPRINGFIELD, IL 62701", "1 Main St - Springfield, IL 62701". The ZIP must be there.
ONE_LINE = re.compile(r"^(.*?\S)(?:\s{2,}|\s*,\s*|\s+-\s+)([A-Z][A-Z .'-]*?)\s*,?\s+([A-Z]{2})\s*,?\s*"
                      + ZIP + r"\s*$")


def _line(a, f):
    return brief.one_line(a.get(f)) if f else None


def _pick_street(a, f):
    """The street line and its column. Several columns (care-of, co-owner and street lines, as PACS files write
    them): the last one that is filled in, since the street comes after any care-of or name line."""
    cols = columns(f)
    if len(cols) <= 1:
        return (cols[0] if cols else None), _line(a, cols[0]) if cols else None
    filled = [(c, _line(a, c)) for c in cols if _line(a, c)]
    return filled[-1] if filled else (None, None)


def _pick_city(a, f):
    """The city line and its column. Several columns: the first filled in."""
    for c in columns(f):
        v = _line(a, c)
        if v:
            return c, v
    return None, None


def state_in(text, need_zip=False):
    """The two-letter state at the end of an address line ("SPRINGFIELD, IL 62701", "LOS ANGELES CA"), or None.
    need_zip for a street line, where a last word like NE or CT is a direction or a street type."""
    from .owner_registry import STATES
    if not text:
        return None
    t = str(text).split(";")[0].upper().strip()
    m = STATE_AT_END.search(t)
    if not m or m.group(1) not in STATES or (need_zip and not m.group(2)):
        return None
    return m.group(1)


def mail_parts(s, a):
    """The tax-bill address of a row as a dict: street, city, state, and the columns the street and city came
    from (for the same-address query). A file that writes the whole address in one column is split when it can be.
    A state column that is blank falls back to the state written at the end of the city or street line."""
    m = list(s.get("mail") or ()) + [None, None, None]
    street_col, street = _pick_street(a, m[0])
    city_col, city = _pick_city(a, m[1])
    state = _line(a, m[2]) if m[2] and not isinstance(m[2], (tuple, list)) else None
    whole = None
    raw_street = a.get(street_col) if street_col else None
    if street and not city and isinstance(raw_street, str):
        text = raw_street.split(";")[0].strip()
        parts = ONE_LINE.match(text.upper())
        if parts and not CARE_OF.match(street.upper()) and len(text) == len(text.upper()):
            whole = street
            street = " ".join(text[parts.start(1):parts.end(1)].strip(" ,-").split())
            city = " ".join(text[parts.start(2):parts.end(2)].split())
            state = state or parts.group(3)
    if not state:
        cities = [v for c in columns(m[1]) for v in [_line(a, c)] if v]
        state = next((x for x in map(state_in, cities) if x), None) or state_in(whole or street, need_zip=True)
    return {"street": street, "city": city, "state": state, "street_col": street_col,
            "street_raw": a.get(street_col) if street_col else None,
            "city_col": city_col if whole is None else None,
            "city_raw": a.get(city_col) if city_col and whole is None else None}


def mail_of(s, a):
    p = mail_parts(s, a)
    return p["street"], p["city"], p["state"]


async def shared_address(c, s, rows, exclude_keys):
    """Other organisations in this file at the same mailing address. People are not counted or named."""
    addrs = Counter()
    raw = {}
    for ft in rows:
        p = mail_parts(s, ft.get("attributes") or {})
        if not p["street"] or not p["street_col"] or not isinstance(p["street_raw"], str):
            continue
        k = (street_key(p["street"]), (p["city"] or "").upper())
        addrs[k] += 1
        raw.setdefault(k, p)
    names, note = [], None
    for k, _ in addrs.most_common(MAX_ADDRESSES):
        p = raw[k]
        if is_agent_address(p["street"]) or is_agent_address(p["street_raw"]):
            note = "Its mailing address is a registered agent's office that many unrelated companies use, so it links nothing."
            continue
        where = f"{p['street_col']} = {sql_text(p['street_raw'])}"
        if p["city_col"] and isinstance(p["city_raw"], str) and p["city_raw"].strip():
            where += f" AND {p['city_col']} = {sql_text(p['city_raw'])}"
        data = await distinct(c, s, {"where": where, "outFields": s["owner_field"]})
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
                "shared_land": None, "mail_state": None, "mail_address": None, "tax_bill": None}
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
    if org and has_mail(s) and not s.get("by_address", True):
        note = SLOW_ADDRESS_LINE
    elif org and has_mail(s):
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
        "tax_bill": tax_bill(s, rows, lots),
    }


def main_address(s, rows):
    """The commonest (street, city) the tax bills of these rows go to. For the server only."""
    if not has_mail(s):
        return None
    seen = Counter()
    for ft in rows:
        street, city, _ = mail_of(s, ft.get("attributes") or {})
        if street:
            seen[(street, city)] += 1
    return seen.most_common(1)[0][0] if seen else None


def public_tax_bill(tb):
    """City, state and the lot index; a map point only when the server placed one (organisations)."""
    out = {k: tb.get(k) for k in ("city", "state", "lot")}
    if tb.get("point"):
        out["point"] = tb["point"]
    return out


def public(h):
    """What the browser gets: no mailing state, and lots that carry only parcel, acres, value, date and outline."""
    out = {k: v for k, v in h.items() if k not in SERVER_ONLY}
    if h.get("tax_bill"):
        out["tax_bill"] = public_tax_bill(h["tax_bill"])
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


HABIT_SAMPLE = 1000
MIN_EVIDENCE = 20


def habit_evidence(raw):
    """+1 when an owner line clearly writes the family name first, -1 when it clearly writes the first name
    first, 0 when it does not say. DOE,JOHN A and JURY DOYLE A are family-name first; JOHN A DOE is not; a two
    word name counts when the name lists make the order plain (HINDEMITH JESSE)."""
    from . import names
    from .owner_kind import owner_kind
    text = " ".join(str(raw or "").upper().split())
    if not text or owner_kind(text) != "person" or re.search(r"\b(TR|TRS|TRUST|TTEE|ESTATE|ET|AL|C/O)\b|[0-9&]",
                                                               text):
        return 0
    if "," in text:
        return 1
    words = text.split()
    if len(words) == 3 and len(words[2]) == 1 and len(words[0]) > 1 and len(words[1]) > 1:
        return 1
    if len(words) == 3 and len(words[1]) == 1 and len(words[0]) > 1 and len(words[2]) > 1:
        return -1
    if len(words) == 2 and all(w.isalpha() and len(w) > 1 for w in words):
        lean = names.firstness(words[1]) - names.firstness(words[0])
        return 1 if lean > 3 else -1 if lean < -3 else 0
    return 0


async def name_habit(c, s):
    """How often this file writes a person's family name first, from a sample of its owner lines (0 to 1), or
    None when the sample says too little. Asked once per file and cached."""
    try:
        data = await ask(c, s, {"where": "1=1", "outFields": s["owner_field"], "returnGeometry": "false",
                                "resultRecordCount": HABIT_SAMPLE})
    except (Busy, Failed):
        return None
    votes = [habit_evidence((ft.get("attributes") or {}).get(s["owner_field"])) for ft in data.get("features") or []]
    family, first = votes.count(1), votes.count(-1)
    if family + first < MIN_EVIDENCE:
        return None
    return (family + 1) / (family + first + 2)
