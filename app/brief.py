"""Builds the land brief for one point. Each provider fails on its own."""

import asyncio
import json
import math
import re
from datetime import date, datetime, timezone

import httpx

HEADERS = {"User-Agent": "allodium/0.1 (land briefing, personal project)"}

PROJECT_URL = "https://utility.arcgisonline.com/arcgis/rest/services/Geometry/GeometryServer/project"
PAD_URL = "https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
EPQS_URL = "https://epqs.nationalmap.gov/v1/json"
OM_ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
COVER_URL = "https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/identify"
FLOOD_URL = "https://services.arcgis.com/P3ePLMYs2RVChkJx/ArcGIS/rest/services/USA_Flood_Hazard_Reduced_Set_gdb/FeatureServer/0/query"
SOIL_URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"
BIA_URL = "https://services3.arcgis.com/OYP7N6mAJJCyH6hd/ArcGIS/rest/services/BIA_AIAN_LAR_Layers/FeatureServer/0/query"
CLSS_URL = "https://proxyinternet.nrcan.gc.ca/arcgis/rest/services/CLSS-SATC/CLSS_Administrative_Boundaries/MapServer/0/query"
OVERPASS_URLS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.fr/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]

SLOPE_STEP_M = 90.0

DESIGNATIONS = {
    "NF": "National Forest",
    "NP": "National Park",
    "NWR": "National Wildlife Refuge",
    "SP": "State Park",
    "SF": "State Forest",
    "WA": "Wilderness Area",
    "BLM": "Bureau of Land Management",
    "PCON": "Private conservation",
}
ACCESS_CODES = {"OA": "open", "RA": "restricted", "XA": "closed", "UK": "unknown"}
US_STATE = "(" + "|".join([
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
    "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
    "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
    "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
]) + ")"
PUBLIC_OWNER = re.compile("|".join([
    # federal
    r"\bunited states\b", r"\bu ?s ?a\b", r"\busda\b", r"\bforest service\b", r"\bblm\b",
    r"\bbureau of (land|reclamation|indian)", r"\bnational park", r"\bfish (and |& )?wildlife",
    r"\bfederal government\b", r"\bgeneral services administration\b", r"\bcorps of engineers\b",
    # a state, a commonwealth, and their boards and departments
    r"^(the )?(state|commonwealth|province) of\b", r"^[a-z ]+ state of$", r"^(the )?state$", r"\bstate capitol\b",
    r"\bstate (board|department|dept|commission|agency|land|lands|highway|parks?|forest|university)\b",
    r"\bdep(ar)?t(ment)? of\b", r"\binternal improvement (trust )?fund\b", r"\btiitf\b",
    r"\bboard of regents\b", r"\bgeneral land office\b", r"\bparks (and|&) wildlife\b",
    r"\bmontana (state|dnrc|fish)\b", r"\bdnrc\b",
    # counties, cities, towns, school districts, and public authorities
    r"^(the )?(city|town|village|township|borough|county|parish) of\b", r"^(the )?city and county of\b",
    r"^[a-z .'-]+ (county|parish|township|borough)$", r"\bcounty (board|commission|commissioners)\b",
    r"^[a-z .'-]+ (city|town|village|county) of$", r"^[a-z .'-]+ county " + US_STATE + "$",
    # Washington rolls put the place first and a department after: SEATTLE CITY OF FAS, KING COUNTY-FMD FACILITIES
    r"^[a-z .']+ (city|town|county) of\b", r"^[a-z .']+ county ?- ?(?!wide)[a-z]",
    r"^[a-z .']+ county (& )?(internal services|facilities|courthouse|public works)\b",
    # Los Angeles writes the place and then CITY: L A CITY, LONG BEACH CITY
    r"^[a-z .'-]+ city$",
    r"\bboard of county commissioners\b", r"\bboard of (county )?supervisors\b", r"\bcity corp(oration)?$",
    r"\bschool district\b", r"\b(jr |junior |community )?college dist(rict)?\b", r"\bisd\b", r"\bboard of education\b", r"\bschool board\b", r"\bpublic schools\b",
    r"\b(housing|port|transit|airport|turnpike|water|sewer|building) auth(ority)?\b", r"\bwater management district\b",
]))
PRIVATE_FORM = re.compile(
    r"\b(llc|l l c|inc|incorporated|corp|corporation|company|lp|llp|lllp|pllc|ltd|limited|bank|partners|partnership|"
    r"holdings|associates|properties|investments|realty|enterprises|ventures)\b"
)


def is_public_owner(name):
    """True when an owner of record reads as a government holder.
    A business form such as LLC or Inc wins, so STATE STREET LLC stays private, unless the name ends in City Corp."""
    n = re.sub(r"[.,]", " ", (name or "").lower())
    n = " ".join(n.replace("&", " & ").split())
    if not n:
        return False
    if PRIVATE_FORM.search(n) and not re.search(r"\bcity corp(oration)?$", n):
        return False
    return bool(PUBLIC_OWNER.search(n))
ROAD_CLASSES = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
    "residential", "motorway_link", "trunk_link", "primary_link",
    "secondary_link", "tertiary_link", "living_street", "service",
}
AT_ROAD_CLASSES = {"primary", "secondary", "tertiary", "unclassified", "residential"}
ROUGH_CLASSES = {"track", "path", "footway", "bridleway", "cycleway", "steps"}

_winter_cache: dict[tuple[float, float], dict] = {}
_CACHE_LIMIT = 5000


# ---------- small helpers ----------

def section(id_, title, lines, source, status, links=None):
    """links is a list of {"label", "url"} for a record page the file points to. It is left out when empty."""
    out = {"id": id_, "title": title, "lines": lines, "source": source, "status": status}
    if links:
        out["links"] = links
    return out


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def near_dist(m):
    """A short distance for a nearest parcel. Under 10 m, rounding to tens would read as zero."""
    return "less than 10 m" if m < 10 else fmt_dist(m)


def fmt_dist(m):
    if m < 1000:
        return f"about {round(m, -1):.0f} m"
    return f"about {m / 1000:.1f} km ({m / 1609.344:.1f} mi)"


def c_to_f(c):
    return c * 9 / 5 + 32


def temp(c):
    return f"{c:.1f} °C ({c_to_f(c):.0f} °F)"


def title_case(name):
    keep = {"LLC", "LP", "LLP", "USA", "US", "USDA", "BLM", "II", "III", "IV", "DNRC", "INC", "TIITF"}
    small = {"of", "and", "the", "a", "for"}
    words = []
    for i, w in enumerate(name.strip().split()):
        token = w.upper().strip(".,")
        if token in keep:
            words.append(w.upper())
        elif i and w.lower() in small:
            words.append(w.lower())
        else:
            words.append(w.capitalize())
    return " ".join(words)


def point_params(lat, lon, out_fields, wkid=4326, shape=False):
    """shape=True also asks for the feature's outline in longitude and latitude, thinned to about a meter."""
    geometry = {"x": lon, "y": lat, "spatialReference": {"wkid": wkid}}
    params = {
        "f": "json",
        "geometry": json.dumps(geometry),
        "geometryType": "esriGeometryPoint",
        "inSR": wkid,
        "spatialRel": "esriSpatialRelIntersects",
        "returnGeometry": "false",
        "outFields": out_fields,
    }
    if shape:
        params.update(SHAPE_PARAMS)
    return params


# The outline asked of a parcel file: longitude and latitude, six decimals, thinned to about a meter.
SHAPE_PARAMS = {"returnGeometry": "true", "outSR": 4326, "geometryPrecision": 6, "maxAllowableOffset": 0.00001}
SHAPE_MAX_POINTS = 20000
SHAPE_MAX_KM = 60.0


def ring_area(ring):
    """Signed shoelace area in degrees. Esri draws outer rings clockwise, so they come out negative."""
    return sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring))) / 2.0


def clean_ring(ring):
    pts = [[round(float(p[0]), 6), round(float(p[1]), 6)] for p in ring if isinstance(p, (list, tuple)) and len(p) >= 2]
    if len(pts) < 3:
        return None
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts if len(pts) >= 4 else None


def parcel_shape(geom, lat=None, lon=None):
    """A GeoJSON MultiPolygon for the map, from Esri rings or from GeoJSON (Socrata).
    None when there is no outline, when it is too large to send, or when its coordinates are not
    longitude and latitude near the click (a server that ignored outSR)."""
    if not isinstance(geom, dict):
        return None
    try:
        if geom.get("rings"):
            outers, holes = [], []
            for ring in geom["rings"]:
                r = clean_ring(ring)
                if r:
                    (holes if ring_area(r) > 0 else outers).append(r)
            if not outers:
                outers, holes = holes, []
            polys = [[o] for o in outers]
            for h in holes:
                home = next((p for p in polys if ring_contains(p[0], h[0][0], h[0][1])), None)
                if home:
                    home.append(h)
        elif geom.get("type") == "Polygon":
            polys = [[clean_ring(r) for r in geom.get("coordinates") or []]]
        elif geom.get("type") == "MultiPolygon":
            polys = [[clean_ring(r) for r in poly] for poly in geom.get("coordinates") or []]
        else:
            return None
    except (TypeError, ValueError, IndexError):
        return None
    polys = [p for p in polys if p and all(p)]
    points = [pt for p in polys for r in p for pt in r]
    if not points or len(points) > SHAPE_MAX_POINTS:
        return None
    if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in points):
        return None
    if lat is not None and lon is not None:
        near = min(haversine_m(lat, lon, y, x) for x, y in points)
        if near > SHAPE_MAX_KM * 1000:
            return None
    return {"type": "MultiPolygon", "coordinates": polys}


def element_point(el):
    if "lat" in el:
        return el["lat"], el["lon"]
    c = el.get("center")
    return (c["lat"], c["lon"]) if c else (None, None)


def segment_distance_m(lat, lon, lat1, lon1, lat2, lon2):
    """Distance from the click to the nearest point on a short line, in meters."""
    scale_lon = 111320.0 * max(math.cos(math.radians(lat)), 0.01)
    ax = (lon1 - lon) * scale_lon
    ay = (lat1 - lat) * 111320.0
    bx = (lon2 - lon) * scale_lon
    by = (lat2 - lat) * 111320.0
    abx, aby = bx - ax, by - ay
    ab2 = abx * abx + aby * aby
    if ab2 == 0:
        return math.hypot(ax, ay)
    t = max(0.0, min(1.0, (-ax * abx + -ay * aby) / ab2))
    return math.hypot(ax + t * abx, ay + t * aby)


def element_distance_m(el, lat, lon):
    """Distance to a node, or to the nearest point along a way. Not to its middle."""
    geom = el.get("geometry") or []
    if len(geom) >= 2:
        best = None
        for i in range(len(geom) - 1):
            d = segment_distance_m(
                lat, lon,
                geom[i]["lat"], geom[i]["lon"],
                geom[i + 1]["lat"], geom[i + 1]["lon"],
            )
            if best is None or d < best:
                best = d
        return best
    if len(geom) == 1:
        return haversine_m(lat, lon, geom[0]["lat"], geom[0]["lon"])
    plat, plon = element_point(el)
    if plat is None:
        return None
    return haversine_m(lat, lon, plat, plon)


async def overpass(client, query):
    """Try each Overpass server in turn. Raises if all fail."""
    last = None
    for url in OVERPASS_URLS:
        try:
            r = await client.post(url, data={"data": query}, timeout=25)
            r.raise_for_status()
            return r.json().get("elements") or []
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
    raise last


def nearest(elements, lat, lon, keep=lambda tags: True, kind=None):
    best = None
    for el in elements:
        tags = el.get("tags") or {}
        if kind and el.get("type") != kind:
            continue
        if not keep(tags):
            continue
        d = element_distance_m(el, lat, lon)
        if d is None:
            continue
        if best is None or d < best[0]:
            best = (d, tags)
    return best


# ---------- holding ----------

def clean(v):
    """A value worth showing: not null, not blank, not zero."""
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        if not v or v.strip("0.") == "":
            return None
        return v
    if isinstance(v, (int, float)):
        return v if v != 0 else None
    return None


def num(v):
    v = clean(v)
    return v if isinstance(v, (int, float)) else None


def tc(v):
    v = clean(v)
    return title_case(str(v)) if v is not None else None


def county_name(v):
    v = tc(v)
    if v and v.lower().endswith(" county"):
        v = v[:-7]
    return v


def money(v):
    """Dollars from a number or a numeric string such as "35,000", else None."""
    v = positive(v.replace(",", "")) if isinstance(v, str) else num(v)
    return f"${v:,.0f}" if v and v > 0 else None


ROLL_NOTE = "A value on the roll is the assessor's figure. It is not a sale price."


def value_lines(rows, year=None):
    """Dollar values, each labelled as the file names it. The first one shown carries the roll year."""
    lines = []
    year = positive(year)
    for label, v in rows:
        m = money(v)
        if not m:
            continue
        if year and not lines:
            label = f"{label} on the {year:.0f} roll"
        lines.append(f"{label}: {m}.")
    if lines:
        lines.append(ROLL_NOTE)
    return lines


def day(v):
    """A plain date from epoch milliseconds, YYYYMMDD, YYMMDD, or M/D/YYYY, else None."""
    d = None
    if isinstance(v, (int, float)) and 18000101 <= v <= 22001231 and v == int(v):
        v = str(int(v))   # a YYYYMMDD number, not epoch milliseconds (those would all fall on 1 January 1970)
    if isinstance(v, (int, float)) and v > 0:
        d = datetime.fromtimestamp(v / 1000, timezone.utc).date()
    elif isinstance(v, str):
        v = v.strip()
        try:
            if re.fullmatch(r"\d{8}", v):
                d = date(int(v[:4]), int(v[4:6]), int(v[6:]))
            elif re.fullmatch(r"\d{6}", v):
                yy = int(v[:2])
                year = 2000 + yy if 2000 + yy <= date.today().year else 1900 + yy
                d = date(year, int(v[2:4]), int(v[4:]))
            elif re.fullmatch(r"\d{1,2}[/-]\d{1,2}[/-]\d{4}", v):
                mo, dd, yr = (int(x) for x in re.split(r"[/-]", v))
                d = date(yr, mo, dd)
        except ValueError:
            d = None
    return f"{d.day} {d:%B %Y}" if d else None


def sale_lines(price, when=None):
    """The last sale in the file. A nominal price is said to be nominal."""
    m = money(price)
    if not m:
        return [f"Last sale date in the file: {when}."] if when else []
    lines = [f"Last sale price in the file: {m}" + (f", {when}." if when else ".")]
    if positive(str(price).replace(",", "")) < 100:
        lines.append("A price this low is a nominal figure, not a market price.")
    return lines


def join_nonblank(*parts):
    parts = [str(p) for p in parts if p]
    return ", ".join(parts) if parts else None


def owner_lines(owner, label="Owner of record"):
    """Some files name the taxpayer, the deed holder, or the last grantee. The label keeps the file's word."""
    return [f"{label}: {owner}."] if owner else []


def build_montana(a):
    raw = a.get("OwnerName") or ""
    owner = title_case(raw) or "Owner not recorded"
    lines = [f"Owner of record: {owner}."]
    if a.get("CountyName"):
        lines.append(f"County: {a['CountyName']}.")
    if isinstance(a.get("GISAcres"), (int, float)):
        lines.append(f"Parcel size: {a['GISAcres']:.1f} acres.")
    if a.get("PropType"):
        lines.append(f"Property type: {a['PropType']}.")
    if a.get("LegalDescriptionShort"):
        lines.append(f"Legal description: {a['LegalDescriptionShort']}.")
    lines += value_lines([("Total value", a.get("TotalValue")), ("Total land value", a.get("TotalLandValue")),
                          ("Total building value", a.get("TotalBuildingValue"))], a.get("TaxYear"))
    info = {"owner": title_case(raw) or None, "raw_owner": raw, "county": a.get("CountyName"),
            "acres": a.get("GISAcres"), "type": a.get("PropType"), "parcel": a.get("PARCELID")}
    return lines, info


def build_california(a):
    parcel, county, addr = clean(a.get("PARCEL_APN")), county_name(a.get("COUNTYNAME")), clean(a.get("FullStreetAddress"))
    lines = []
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    if county:
        lines.append(f"County: {county}.")
    city = tc(a.get("SITE_CITY"))
    if addr and city and city.lower() not in addr.lower():
        addr = join_nonblank(addr, city)
    if addr:
        lines.append(f"Site address: {addr}.")
    return lines, {"parcel": parcel, "county": county, "address": addr, "city": tc(a.get("SITE_CITY"))}


def build_idaho(a):
    parcel, county, acres = clean(a.get("PARCEL_ID")), tc(a.get("County")), num(a.get("ASR_ACRES"))
    lines = []
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    lines += value_lines([("Total value", a.get("VAL_TOTAL")), ("Value of land", a.get("VAL_LAND")),
                          ("Value of all improvements", a.get("VAL_IMPVTS"))])
    return lines, {"parcel": parcel, "county": county, "acres": acres}


# The statewide file links each parcel to a county page. These labels say what that page was seen to show
# at a government parcel. A county not listed gets a plain label, because its page was not seen to name anyone:
# it timed out, refused the request, asked for a click-through, or drew the record with a script.
WA_PAGE_LABELS = {
    "029": "The county's page for this parcel names the owner of record",              # Island
    "031": "The county assessor's page for this parcel names the owner of record",     # Jefferson
    "033": "The county assessor's page for this parcel names the taxpayer",            # King
    "035": "The county assessor's page for this parcel names the taxpayer",            # Kitsap
    "039": "The county treasurer's page for this parcel names the taxpayer",           # Klickitat
    "055": "The county assessor's page for this parcel names the owner of record",     # San Juan
    "057": "The county assessor's page for this parcel names the owner of record",     # Skagit
    "067": "The county assessor's page for this parcel names the owner of record",     # Thurston
    "069": "The county assessor's page for this parcel names the owner of record",     # Wahkiakum
    "071": "The county assessor's page for this parcel names the owner of record",     # Walla Walla
    "073": "The county assessor's page for this parcel names the owner of record",     # Whatcom
}


def build_washington(a):
    parcel, addr, city = clean(a.get("PARCEL_ID_NR")), clean(a.get("SITUS_ADDRESS")), tc(a.get("SITUS_CITY_NM"))
    lines = []
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    lines += value_lines([("Market land value", a.get("VALUE_LAND")),
                          ("Market building value", a.get("VALUE_BLDG"))])
    info = {"parcel": parcel, "address": addr, "city": city}
    link = clean(a.get("DATA_LINK"))
    if link and re.match(r"https?://", link):
        fips = parcel.split("-")[0] if parcel and "-" in parcel else None
        info["links"] = [{"label": WA_PAGE_LABELS.get(fips, "County assessor's page"), "url": link}]
    return lines, info


def build_wyoming(a):
    parcel, juris = clean(a.get("parcelnb")), tc(a.get("jurisdicti"))
    lines = []
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    if juris:
        lines.append(f"Jurisdiction: {juris}.")
    lines += value_lines([("Actual value", a.get("actualvalu")), ("Assessed value", a.get("assessedva"))],
                         a.get("taxyear"))
    return lines, {"parcel": parcel, "county": county_name(a.get("jurisdicti"))}


def build_north_carolina(a):
    raw = clean(a.get("ownname")) or ""
    owner, addr, city = tc(raw), clean(a.get("siteadd")), tc(a.get("scity"))
    acres, county = num(a.get("gisacres")), county_name(a.get("cntyname"))
    lines = owner_lines(owner)
    if addr or city:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if county:
        lines.append(f"County: {county}.")
    kind = tc(a.get("parvaltype"))
    lines += value_lines([(f"{kind} parcel value" if kind else "Parcel value", a.get("parval")),
                          ("Land value", a.get("landval")), ("Improved value", a.get("improvval"))])
    lines += sale_lines(None, day(a.get("saledate")))
    return lines, {"owner": owner, "raw_owner": raw, "address": addr, "city": city, "acres": acres, "county": county}


def build_virginia(a):
    parcel = clean(a.get("PARCELID"))
    return ([f"Parcel id: {parcel}."] if parcel else []), {"parcel": parcel}


def build_maryland(a):
    parcel, acres, city = clean(a.get("PARCEL")), num(a.get("ACRES")), tc(a.get("CITY"))
    lines = []
    if parcel:
        lines.append(f"Parcel: {parcel}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if city:
        lines.append(f"City: {city}.")
    lines += value_lines([("New appraised full value", a.get("NFMTTLVL")),
                          ("New appraised land value", a.get("NFMLNDVL")),
                          ("New appraised improvement value", a.get("NFMIMPVL"))])
    sdat_month = re.fullmatch(r"(\d{4})([A-Z]{3})", clean(a.get("SDATDATE")) or "")
    if sdat_month and lines and lines[-1] == ROLL_NOTE:
        try:
            when = datetime.strptime(sdat_month.group(1) + sdat_month.group(2).title(), "%Y%b").strftime("%B %Y")
            lines.insert(-1, f"The SDAT figures in this file are from {when}.")
        except ValueError:
            pass
    lines += sale_lines(a.get("CONSIDR1"), day(a.get("TRADATE")))
    info = {"parcel": parcel, "acres": acres, "city": city}
    link = clean(a.get("SDATWEBADR"))
    if link and link.startswith("https://sdat.dat.maryland.gov/"):
        info["links"] = [{"label": "The SDAT real property record for this account", "url": link}]
    return lines, info


def build_new_york(a):
    raw = clean(a.get("PRIMARY_OWNER")) or ""
    owner, addr = tc(raw), clean(a.get("PARCEL_ADDR"))
    muni, county, acres = tc(a.get("MUNI_NAME")), county_name(a.get("COUNTY_NAME")), num(a.get("ACRES"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if muni:
        lines.append(f"Municipality: {muni}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    lines += value_lines([("Total assessed value", a.get("TOTAL_AV")), ("Land assessed value", a.get("LAND_AV")),
                          ("Full market value", a.get("FULL_MARKET_VAL"))], a.get("ROLL_YR"))
    return lines, {"owner": owner, "raw_owner": raw, "address": addr, "city": muni, "county": county, "acres": acres}


def build_connecticut(a):
    raw = clean(a.get("Owner")) or ""
    owner, town, city = tc(raw), tc(a.get("Town_Name")), tc(a.get("Property_City"))
    acres, parcel = num(a.get("Land_Acres")), clean(a.get("Parcel_ID"))
    lines = owner_lines(owner)
    if town:
        lines.append(f"Town: {town}.")
    if city:
        lines.append(f"City: {city}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Assessed total", a.get("Assessed_Total")), ("Assessed land", a.get("Assessed_Land")),
                          ("Assessed building", a.get("Assessed_Building")),
                          ("Appraised land", a.get("Appraised_Land")),
                          ("Appraised building", a.get("Appraised_Building"))])
    if lines and lines[-1] == ROLL_NOTE and positive(a.get("Valuation_Year")):
        lines.insert(-1, f"Valuation year: {positive(a.get('Valuation_Year')):.0f}.")
    lines += sale_lines(a.get("Sale_Price"), day(a.get("Sale_Date")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "city": city or town, "acres": acres}


def build_massachusetts(a):
    raw = clean(a.get("OWNER1")) or ""
    owner, addr, city = tc(raw), clean(a.get("SITE_ADDR")), tc(a.get("CITY"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if city:
        lines.append(f"City: {city}.")
    lines += value_lines([("Total value", a.get("TOTAL_VAL")), ("Land value", a.get("LAND_VAL")),
                          ("Building value", a.get("BLDG_VAL"))], a.get("FY"))
    lines += sale_lines(a.get("LS_PRICE"), day(a.get("LS_DATE")))
    return lines, {"owner": owner, "raw_owner": raw, "address": addr, "city": city}


def build_wisconsin(a):
    raw = clean(a.get("OWNERNME1")) or ""
    withheld = not raw or raw.upper().strip(". ") in ("NOT AVAILABLE", "N/A")
    owner = None if withheld else tc(raw)
    addr, place, county = clean(a.get("SITEADRESS")), tc(a.get("PLACENAME")), county_name(a.get("CONAME"))
    acres, parcel = num(a.get("DEEDACRES")), clean(a.get("PARCELID"))
    lines = owner_lines(owner) if owner else ["The owner name was withheld in this county's record."]
    if addr:
        lines.append(f"Site address: {addr}.")
    if place:
        lines.append(f"Place: {place}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Total assessed value", a.get("CNTASSDVALUE")), ("Assessed value of land", a.get("LNDVALUE")),
                          ("Assessed value of improvements", a.get("IMPVALUE")),
                          ("Estimated fair market value", a.get("ESTFMKVALUE"))], a.get("TAXROLLYEAR"))
    return lines, {"owner": owner, "raw_owner": owner or "", "address": addr, "city": place,
                   "county": county, "acres": acres, "parcel": parcel}


def build_anchorage(a):
    raw = clean(a.get("Owner_Name")) or ""
    owner, parcel = tc(raw), clean(a.get("Parcel_ID"))
    addr, ptype = clean(a.get("Parcel_Address")), tc(a.get("Property_Type"))
    lines = owner_lines(owner)
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if addr:
        lines.append(f"Site address: {addr}.")
    if ptype:
        lines.append(f"Property type: {ptype}.")
    lines += value_lines([("Appraised total value", a.get("Appraised_Total_Value")),
                          ("Appraised land value", a.get("Appraised_Land_Value")),
                          ("Appraised building value", a.get("Appraised_Building_Value")),
                          ("Taxable value", a.get("Taxable_Value"))], a.get("Appraisal_Year"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "type": ptype}


def build_fairbanks(a):
    raw = " ".join(p for p in (clean(a.get("OWNER_FIRS")), clean(a.get("OWNER_LAST"))) if p)
    owner, parcel = tc(raw), clean(a.get("PAN"))
    acres, use = num(a.get("ACRES")), tc(a.get("PRIMARY_US"))
    parcel = str(parcel) if parcel is not None else None
    lines = owner_lines(owner)
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if use:
        lines.append(f"Use: {use}.")
    lines += value_lines([("Total value", a.get("TOTAL")), ("Land value", a.get("LAND")),
                          ("Improvement value", a.get("IMPROVEMEN"))], a.get("TAX_YEAR"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "acres": acres}


def build_juneau(a):
    raw = clean(a.get("OWNERS")) or ""
    owner, parcel, addr = tc(raw), clean(a.get("TAX_ID")), clean(a.get("SITE_ADDRS"))
    acres = num(a.get("PRC_ACRES"))
    if acres is None:
        try:
            acres = float(str(a.get("PRC_ACRES")).strip()) or None
        except ValueError:
            acres = None
    lines = owner_lines(owner)
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    lines += value_lines([("CAMA value", a.get("AE_CAMAVAL")), ("Land value", a.get("AE_LANDVAL")),
                          ("Building value", a.get("AE_BLDGVAL"))], a.get("AE_TAXYR"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "acres": acres}


def build_british_columbia(a):
    otype, muni, pid = clean(a.get("OWNER_TYPE")), clean(a.get("MUNICIPALITY")), clean(a.get("PID"))
    pclass, area = clean(a.get("PARCEL_CLASS")), num(a.get("FEATURE_AREA_SQM"))
    lines = []
    if otype:
        lines.append(f"Owner type: {otype}.")
    if muni:
        lines.append(f"Municipality: {muni}.")
    if pid:
        lines.append(f"PID: {pid}.")
    if area and area > 0:
        lines.append(f"Parcel size: {area / 10000:.1f} hectares.")
    if pclass:
        lines.append(f"Parcel class: {pclass}.")
    return lines, {"owner": None, "parcel": pid, "city": muni}


def positive(v):
    """A positive number from a number or a numeric string, else None."""
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def build_north_slope(a):
    otype, parcel = clean(a.get("OWNER_TYPE")), clean(a.get("PARCEL_NO"))
    acres, plan, legal = positive(a.get("ACRES")), clean(a.get("PLANNAME")), clean(a.get("LEGAL_DESC"))
    parcel = str(parcel) if parcel is not None else None
    lines = []
    if otype:
        lines.append(f"Owner type: {otype}.")
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if plan:
        lines.append(f"Plan name: {plan}.")
    if legal:
        lines.append(f"Legal description: {legal}.")
    return lines, {"owner": None, "parcel": parcel, "acres": acres}


def build_skagway(a):
    raw, kind, parcel = clean(a.get("OWNER")) or "", clean(a.get("OWNERSHIP")), clean(a.get("PARCEL_NUM"))
    owner = tc(raw)
    parcel = str(parcel) if parcel is not None else None
    lines = owner_lines(owner)
    if kind:
        lines.append(f"Ownership: {kind}.")
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel}


def build_sitka(a):
    parcel, acres = clean(a.get("MSPARCELID")), positive(a.get("MSAREACAC"))
    parcel = str(parcel) if parcel is not None else None
    lines = []
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    return lines, {"owner": None, "parcel": parcel, "acres": acres}


def build_saskatchewan(a):
    ppid, lld, ownp = clean(a.get("PPID")), clean(a.get("LLD")), clean(a.get("OWNPRCLNO"))
    lines = []
    if ppid:
        lines.append(f"PPID: {ppid}.")
    if lld:
        lines.append(f"Legal land description: {lld}.")
    if ownp:
        lines.append(f"Owner-parcel number: {ownp}. It is a number, not a name.")
    return lines, {"owner": None, "parcel": ppid}


def as_of(ms):
    """A month and year from a date in epoch milliseconds, else None."""
    if not isinstance(ms, (int, float)) or ms <= 0:
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%B %Y")


def build_utah(a):
    otype, parcel = clean(a.get("OWN_TYPE")), clean(a.get("PARCEL_ID"))
    addr, city = clean(a.get("PARCEL_ADD")), clean(a.get("PARCEL_CITY"))
    county = clean(a.get("County"))
    if county:
        county = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", county)
    current = as_of(a.get("ParcelsCur"))
    lines = []
    if otype:
        lines.append(f"Owner type: {otype}.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if county:
        lines.append(f"County: {county}.")
    if current:
        lines.append(f"The county parcels are current to {current}.")
    return lines, {"owner": None, "parcel": parcel, "address": addr, "city": city, "county": county}


def build_vermont(a):
    raw = clean(a.get("OWNER1")) or ""
    owner, town, addr = tc(raw), tc(a.get("TNAME")) or tc(a.get("TOWN")), clean(a.get("E911ADDR"))
    acres, span, year = num(a.get("ACRESGL")), clean(a.get("SPAN")), num(a.get("GLYEAR"))
    unmatched = (clean(a.get("MATCHSTAT")) or "").upper() == "UNMATCHED"
    if owner:
        lines = owner_lines(owner)
    elif unmatched:
        lines = ["This parcel is not matched to the town grand list, so the file has no owner for it."]
    else:
        lines = ["The owner name is blank in this record."]
    if addr:
        lines.append(f"Site address: {addr}.")
    if town:
        lines.append(f"Town: {town}.")
    if acres:
        lines.append(f"Parcel size on the grand list: {acres:.1f} acres.")
    if span:
        lines.append(f"SPAN: {span}.")
    if year:
        lines.append(f"Grand list year: {year:.0f}.")
    lines += value_lines([("Listed real value", a.get("REAL_FLV")), ("Listed value of land", a.get("LAND_LV")),
                          ("Listed value of improvements", a.get("IMPRV_LV"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": span, "address": addr, "city": town, "acres": acres}


def build_new_jersey(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, pin, addr = tc(raw), clean(a.get("PAMS_PIN")), clean(a.get("PROP_LOC"))
    muni, county, acres = tc(a.get("MUN_NAME")), county_name(a.get("COUNTY")), num(a.get("CALC_ACRE"))
    lines = owner_lines(owner) if owner else [
        "The owner name is blank in this public record. "
        "The blanks are likely from Daniel's Law, which lets covered people have their names withheld."
    ]
    if addr:
        lines.append(f"Site address: {addr}.")
    if muni:
        lines.append(f"Municipality: {muni}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if pin:
        lines.append(f"Parcel id (municipality, block, lot): {pin}.")
    lines += value_lines([("Net value", a.get("NET_VALUE")), ("Land value", a.get("LAND_VAL")),
                          ("Improvement value", a.get("IMPRVT_VAL"))])
    deed = day(a.get("DEED_DATE"))
    lines += sale_lines(a.get("SALE_PRICE"), f"deed dated {deed}" if deed else None)
    return lines, {"owner": owner, "raw_owner": raw, "parcel": pin, "address": addr, "city": muni,
                   "county": county, "acres": acres}


def build_florida(a):
    raw = clean(a.get("OWN_NAME")) or ""
    owner, parcel = tc(raw), clean(a.get("PARCEL_ID"))
    addr, city = clean(a.get("PHY_ADDR1")), tc(a.get("PHY_CITY"))
    sqft, year = num(a.get("LND_SQFOOT")), num(a.get("ASMNT_YR"))
    acres = sqft / 43560 if sqft and sqft > 0 else None
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if acres:
        lines.append(f"Land area on the roll: {acres:.1f} acres.")
    values = value_lines([("Just value", a.get("JV")), ("Assessed value, school district", a.get("AV_SD")),
                          ("Taxable value, school district", a.get("TV_SD")), ("Land value", a.get("LND_VAL"))], year)
    if values:
        lines += values
    elif year:
        lines.append(f"Assessment year: {year:.0f}.")
    sold = None
    mo, yr = positive(a.get("SALE_MO1")), positive(a.get("SALE_YR1"))
    if yr and mo and 1 <= mo <= 12:
        sold = date(int(yr), int(mo), 1).strftime("%B %Y")
    lines += sale_lines(a.get("SALE_PRC1"), sold)
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city, "acres": acres}


def build_ohio(a):
    raw = clean(a.get("OWNER1")) or ""
    owner, parcel, county = tc(raw), clean(a.get("PIN")), county_name(a.get("COUNTY"))
    acres, current = num(a.get("ASSR_ACRES")), as_of(a.get("CurrentTo"))
    lines = owner_lines(owner)
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size on the roll: {acres:.1f} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if current:
        lines.append(f"The county data is current to {current}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "county": county, "acres": acres}


def build_minnesota(a):
    raw = clean(a.get("owner_name")) or ""
    owner, parcel, county = tc(raw), clean(a.get("county_pin")), county_name(a.get("co_name"))
    place, acres = clean(a.get("ctu_name")), num(a.get("acres_poly"))
    street = " ".join(str(p) for p in (num(a.get("anumber")), clean(a.get("st_pre_dir")), clean(a.get("st_name")),
                                        clean(a.get("st_pos_typ")), clean(a.get("st_pos_dir"))) if p)
    addr = street if num(a.get("anumber")) and clean(a.get("st_name")) else None
    lines = owner_lines(owner) if owner else ["The owner name is blank in this county's record."]
    if addr:
        lines.append(f"Site address: {addr}.")
    if place:
        lines.append(f"Place: {place}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Estimated market value", a.get("emv_total")),
                          ("Estimated market value of land", a.get("emv_land")),
                          ("Estimated market value of buildings", a.get("emv_bldg")),
                          ("Tax capacity", a.get("tax_capac"))], a.get("mkt_year"))
    lines += sale_lines(a.get("sale_value"), day(a.get("sale_date")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": place,
                   "county": county, "acres": acres}


def build_tennessee(a):
    raw = clean(a.get("OWNER")) or ""
    owner, addr, county = tc(raw), clean(a.get("ADDRESS")), county_name(a.get("COUNTY_NAME"))
    acres, parcel = num(a.get("DEEDAC")), clean(a.get("PARCELID"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Deeded acres: {acres:.1f}.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": county,
                   "acres": acres}


def build_indiana(a):
    parcel, addr, city = clean(a.get("parcel_id")), clean(a.get("prop_add")), tc(a.get("prop_city"))
    county = county_name(a.get("source_originator"))
    lines = []
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if county:
        lines.append(f"County: {county}.")
    return lines, {"owner": None, "parcel": parcel, "address": addr, "city": city, "county": county}


def build_north_dakota(a):
    parcel, county, acres = clean(a.get("UniqueGISID")), county_name(a.get("CountyName")), num(a.get("CalculatedAcres"))
    otype = clean(a.get("Ownership"))
    if otype and otype.lower() in ("none", "unknown", "<na>"):
        otype = None
    sec, twp, rng = clean(a.get("Section")), clean(a.get("Township")), clean(a.get("Range"))
    lines = []
    if otype:
        lines.append(f"Ownership class: {otype}.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size: {acres:.1f} acres.")
    if sec and twp and rng:
        lines.append(f"Section {sec}, township {twp}, range {rng}.")
    return lines, {"owner": None, "parcel": parcel, "county": county, "acres": acres}


def build_arkansas(a):
    raw = clean(a.get("ownername")) or ""
    owner, parcel, county = tc(raw), clean(a.get("parcelid")), county_name(a.get("county"))
    addr, city = clean(a.get("adrlabel")), tc(a.get("adrcity"))
    if addr:
        addr = " ".join(addr.split())
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if county:
        lines.append(f"County: {county}.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Total value", a.get("totalvalue")), ("Land value", a.get("landvalue")),
                          ("Improvement value", a.get("impvalue")), ("Assessed value", a.get("assessvalue"))])
    cama = as_of(a.get("camadate"))
    if cama and lines and lines[-1] == ROLL_NOTE:
        lines.insert(-1, f"The county values are dated {cama}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": county}


def build_texas(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, parcel, county = tc(raw), clean(a.get("PROP_ID")), county_name(a.get("COUNTY"))
    street = " ".join(p for p in (clean(a.get("SITUS_NUM")), clean(a.get("SITUS_STRE")),
                                  clean(a.get("SITUS_ST_1")), clean(a.get("SITUS_ST_2"))) if p)
    city, source, year = tc(a.get("SITUS_CITY")), tc(a.get("SOURCE")), clean(a.get("TAX_YEAR"))
    lines = owner_lines(owner)
    if street:
        lines.append(f"Site address: {join_nonblank(street, city)}.")
    if county:
        lines.append(f"County: {county}.")
    if parcel:
        lines.append(f"Property id: {parcel}.")
    if source:
        lines.append(f"Source: {source}.")
    values = value_lines([("Market value", a.get("MKT_VALUE")), ("Land value", a.get("LAND_VALUE")),
                          ("Improvement value", a.get("IMP_VALUE"))], year)
    if values:
        lines += values
    elif year:
        lines.append(f"Tax year: {year}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": street or None, "city": city,
                   "county": county}


def build_new_brunswick(a):
    pid, county, titles = clean(a.get("PID")), tc(a.get("COUNTY")), clean(a.get("Titles_Status"))
    lines = []
    if pid:
        lines.append(f"PID: {pid}.")
    if county:
        lines.append(f"County: {county}.")
    if titles:
        lines.append(f"Registration system: {titles}.")
    return lines, {"owner": None, "parcel": pid}


def build_ns_crown(a):
    crown_id, hectares, partial = clean(a.get("dnr_id")), positive(a.get("hectares")), positive(a.get("partialown"))
    lines = ["This is provincial Crown land in the open Nova Scotia Crown land file."]
    if crown_id:
        lines.append(f"Crown land id: {crown_id}.")
    if hectares:
        lines.append(f"Mapped size of the Crown land polygon: {hectares:,.1f} hectares.")
    if partial:
        lines.append(f"The file marks a partial provincial interest here (PartialOwn {partial:g}). Others may share it.")
    return lines, {"owner": None, "parcel": None, "public": True,
                   "headline": "This ground is provincial Crown land in the open Nova Scotia file."}


def acre_text(acres):
    """One decimal, or two for a lot under a tenth of an acre, so a small lot does not read as 0.0."""
    return f"{acres:.2f}" if acres < 0.1 else f"{acres:.1f}"


def one_line(v):
    """A value with its runs of spaces closed up, else None."""
    v = clean(v)
    return " ".join(str(v).split()) if v is not None else None


def build_west_virginia(a):
    raw = clean(a.get("FullOwnerName")) or clean(a.get("OWNER1")) or ""
    owner, addr = tc(raw), one_line(a.get("FullPhysicalAddress"))
    parcel, acres, legal = clean(a.get("GISPID")), num(a.get("CALC_ACRE")), one_line(a.get("FullLegalDescription"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Mapped size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if legal:
        lines.append(f"Legal description: {legal}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "acres": acres}


def build_mississippi(a):
    raw = clean(a.get("OWNNAME")) or ""
    owner, parcel, county = tc(raw), clean(a.get("PARNO")), county_name(a.get("CNTYNAME"))
    addr, city, acres = one_line(a.get("SITEADD")), tc(a.get("SCITY")), num(a.get("GISACRES"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Mapped size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    lines += value_lines([("Total value", a.get("TOTVAL")), ("Land value", a.get("LANDVAL")),
                          ("Improvement value", a.get("IMPVAL1"))], a.get("TAXYEAR"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": county, "acres": acres}


def build_maricopa(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, parcel, addr = tc(raw), clean(a.get("APN_DASH")), one_line(a.get("PHYSICAL_ADDRESS"))
    sqft = positive(a.get("LAND_SIZE"))
    acres = sqft / 43560 if sqft else None
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if parcel:
        lines.append(f"Parcel number (APN): {parcel}.")
    if acres:
        lines.append(f"Land area on the roll: {acre_text(acres)} acres.")
    lines += value_lines([("Full cash value", a.get("FCV_CUR")), ("Limited property value", a.get("LPV_CUR"))],
                         a.get("TAX_YR_CUR"))
    lines += sale_lines(a.get("SALE_PRICE"), day(a.get("SALE_DATE")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Maricopa",
                   "acres": acres}


def build_detroit(a):
    raw = clean(a.get("taxpayer_1")) or ""
    owner, parcel, addr = tc(raw), clean(a.get("parcel_id")), one_line(a.get("address"))
    acres, use = num(a.get("total_acreage")), tc(a.get("property_class_description"))
    lines = owner_lines(owner, "Taxpayer of record")
    if addr:
        lines.append(f"Site address: {addr}, Detroit.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if use:
        lines.append(f"Property class: {use}.")
    lines += value_lines([("Assessed value", a.get("amt_assessed_value")), ("Taxable value", a.get("amt_taxable_value")),
                          ("Land value", a.get("amt_land_value"))])
    lines += sale_lines(a.get("amt_sale_price"), day(a.get("sale_date")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": "Detroit",
                   "acres": acres}


def build_macomb(a):
    raw = clean(a.get("ownername1")) or ""
    owner, parcel, addr, place = tc(raw), clean(a.get("TAX_ID")), one_line(a.get("ADDRESS")), tc(a.get("CVT_NAME"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, place)}.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": place,
                   "county": "Macomb"}


def build_philadelphia(a):
    raw = clean(a.get("owner1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("owner2"))) or "")
    addr, account = one_line(a.get("address")), clean(a.get("brt_id"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}, Philadelphia.")
    if account:
        lines.append(f"OPA account: {account}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": account, "address": addr, "city": "Philadelphia"}


def build_montgomery_pa(a):
    raw = clean(a.get("OWN1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("OWN2"))) or "")
    addr, muni, parcel = one_line(a.get("LOCATION1")), tc(a.get("Muni_Name")), clean(a.get("PARCEL")) or clean(a.get("TAXPIN"))
    acres = num(a.get("LAND_ACRES"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, muni)}.")
    if acres:
        lines.append(f"Land area on the roll: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Total appraised value", a.get("TOTAL_APPR")), ("Total assessment", a.get("TOTAL_ASSE"))])
    lines += sale_lines(a.get("CONSIDERAT"), day(a.get("SALE_DATE")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": muni,
                   "county": "Montgomery", "acres": acres}


def build_lake_il(a):
    raw = clean(a.get("taxpayer_name")) or ""
    owner, parcel = tc(raw), clean(a.get("PIN"))
    addr, city = one_line(a.get("situs_addr_line_1_First")), tc(a.get("situs_addr_city_First"))
    lines = owner_lines(owner, "Taxpayer of record")
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if parcel:
        lines.append(f"PIN: {parcel}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city, "county": "Lake"}


def build_st_louis_county(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, parcel, addr = tc(raw), clean(a.get("LOCATOR")), one_line(a.get("PROP_ADD"))
    muni, acres = tc(a.get("MUNICIPALITY")), num(a.get("ACRES"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, muni)}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Locator: {parcel}.")
    lines += value_lines([("Total appraised value", a.get("TOTAPVAL")), ("Appraised land value", a.get("APPLANDVAL")),
                          ("Appraised improvement value", a.get("APPIMPVAL")), ("Total assessed value", a.get("TOTASSMT"))],
                         a.get("TAXYR"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": muni,
                   "county": "St. Louis", "acres": acres}


def build_st_louis_city(a):
    raw = clean(a.get("OwnerName")) or ""
    owner, parcel = tc(raw), clean(a.get("ParcelId"))
    street = " ".join(str(p) for p in (num(a.get("LowAddrNum")), clean(a.get("StPreDir")), clean(a.get("StName")),
                                        clean(a.get("StType"))) if p)
    addr = street if clean(a.get("StName")) else None
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}, St. Louis.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Assessed total", a.get("AsdTotal")), ("Assessed land", a.get("AsdLand")),
                          ("Assessed improvements", a.get("AsdImprove"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": "St. Louis"}


def build_oklahoma_county(a):
    raw = clean(a.get("name1")) or ""
    owner = tc(" ".join(p for p in (raw, clean(a.get("name2")), clean(a.get("name3"))) if p))
    addr, account, acres = one_line(a.get("location")), clean(a.get("accountno")), num(a.get("acres"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if account:
        lines.append(f"Account: {account}.")
    lines += value_lines([("Market value", a.get("currentmarket")), ("Assessed value", a.get("currentassessed")),
                          ("Land value", a.get("landvalue"))])
    lines += sale_lines(a.get("SalePrice"), day(a.get("RecordedDate")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": account, "address": addr, "county": "Oklahoma",
                   "acres": acres}


def build_tulsa(a):
    raw = clean(a.get("Owner")) or clean(a.get("Name1")) or ""
    owner, parcel = tc(raw), clean(a.get("ParcelNo"))
    addr, city, acres = one_line(a.get("PropertyAddress")), tc(a.get("PropertyCity")), num(a.get("GrossAcre"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    lines += value_lines([("Total value", a.get("TotalAcctValue")), ("Land value", a.get("TotalLandValue")),
                          ("Improvement value", a.get("TotalImpValue")), ("Taxable value", a.get("TaxableValue"))])
    lines += sale_lines(a.get("SalePrice"), day(a.get("SaleDate")))
    loaded = as_of(a.get("LoadDate"))
    if loaded:
        lines.append(f"This copy was loaded in {loaded}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": "Tulsa", "acres": acres}


def build_canadian(a):
    raw = clean(a.get("owners_name")) or ""
    owner, parcel = tc(raw), clean(a.get("parcel_id"))
    addr, city = one_line(a.get("situs")), tc(a.get("situs_city"))
    size, units = num(a.get("parcel_size")), (clean(a.get("parcel_size_units")) or "").lower()
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if size and units == "acres":
        lines.append(f"Parcel size: {size:.1f} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Total value", a.get("total_val")), ("Land value", a.get("land_val")),
                          ("Building value", a.get("bldg_val")), ("Taxable value", a.get("taxable_val"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": "Canadian", "acres": size if units == "acres" else None}


def build_sioux_falls(a):
    raw = clean(a.get("OWNNAME1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("OWNNAME2"))) or "")
    addr, county, acres, parcel = one_line(a.get("ADDRESS")), county_name(a.get("COUNTY")), num(a.get("ACREAGE")), clean(a.get("TAG"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}, Sioux Falls.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": "Sioux Falls",
                   "county": county, "acres": acres}


def build_pennington(a):
    raw = " ".join(p for p in (clean(a.get("GranteeLastName")), clean(a.get("Grantee1stName"))) if p)
    owner, parcel, addr = tc(raw), clean(a.get("TaxID")) or clean(a.get("PIN")), one_line(a.get("PropAddress"))
    acres = num(a.get("Acres"))
    lines = owner_lines(owner, "Grantee of record")
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Tax id: {parcel}.")
    lines += value_lines([("Total value", a.get("ValueTotal")), ("Land value", a.get("ValueLand"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Pennington",
                   "acres": acres}


def build_scott(a):
    raw = clean(a.get("DeedHold")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("DeedHold2"))) or "")
    contract = tc(clean(a.get("ContrHold")))
    parcel, addr, acres = clean(a.get("PIN")), one_line(a.get("PropertyAddress")), num(a.get("Gross_AC"))
    lines = owner_lines(owner, "Deed holder of record")
    if contract:
        lines.append(f"Contract holder: {contract}.")
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Total value", a.get("TotVal")), ("Land value", a.get("LandVal")),
                          ("Dwelling value", a.get("DwellVal")), ("Improvement value", a.get("ImpVal"))])
    lines += sale_lines(a.get("SalePrice"), day(a.get("SaleDate")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Scott",
                   "acres": acres}


def build_atlanta(a):
    raw = clean(a.get("OWNERNME1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("OWNERNME2"))) or "")
    parcel, addr = clean(a.get("PARCELID")), one_line(a.get("SITEADDRESS"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}, Atlanta.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Total appraised value", a.get("TOT_APPR")), ("Appraised land value", a.get("LANDAPPR")),
                          ("Appraised improvement value", a.get("IMPR_APPR"))], a.get("TAXYEAR"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": "Atlanta"}


def build_dekalb(a):
    raw = clean(a.get("OWNERNME1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("OWNERNME2"))) or "")
    parcel, addr, acres = clean(a.get("PARCELID")), one_line(a.get("SITEADDRESS")), num(a.get("ACREAGE"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    lines += value_lines([("Total appraised value", a.get("TOTAPR1")), ("Current assessed value", a.get("CNTASSDVAL")),
                          ("Current taxable value", a.get("CNTTXBLVAL")), ("Land value", a.get("LNDVALUE"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "DeKalb",
                   "acres": acres}


def build_gwinnett(a):
    raw = clean(a.get("OWNER1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("OWNER2"))) or "")
    parcel, addr, city = clean(a.get("PIN")), one_line(a.get("LOCADDR")), tc(a.get("LOCCITY"))
    acres, use = num(a.get("CALCULATEDACREAGE")), clean(a.get("PCDESC"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if acres:
        lines.append(f"Mapped size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if use:
        lines.append(f"Property class: {use}.")
    lines += value_lines([("Total value", a.get("TOTVAL1")), ("Land value", a.get("LANDVAL1")),
                          ("Dwelling value", a.get("DWLGVAL1"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": "Gwinnett", "acres": acres}


def build_bernalillo(a):
    raw = clean(a.get("OWNER")) or ""
    owner, parcel = tc(raw), clean(a.get("UPC"))
    addr, city, acres = one_line(a.get("SITUSADD")), tc(a.get("SITUSCITY")), num(a.get("ACREAGE"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"UPC: {parcel}.")
    lines += value_lines([("Total value", a.get("TOTVALUE")), ("Land value", a.get("LANDVALUE")),
                          ("Improvement value", a.get("IMPTVALUE")), ("Net taxable value", a.get("NETTAXABLE"))],
                         a.get("TAXYR"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": "Bernalillo", "acres": acres}


def build_dona_ana(a):
    raw = clean(a.get("OWNERNAME")) or ""
    owner, parcel, addr, acres = tc(raw), clean(a.get("PARCELNUMBER")), one_line(a.get("SITUSADDRS")), num(a.get("TOTALACRES"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    lines += value_lines([("Land value", a.get("LANDVALUE")), ("Building value", a.get("BLDGVALUE"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Doña Ana",
                   "acres": acres}


def build_santa_fe(a):
    raw = one_line(a.get("owner_name")) or ""
    owner, parcel = tc(raw), clean(a.get("parcel_number"))
    addr, city, acres = one_line(a.get("situs_line_1")), tc(one_line(a.get("situs_city"))), num(a.get("acreage"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel number: {parcel}.")
    lines += value_lines([("Current assessed land value", a.get("current_assessed_land")),
                          ("Current assessed improvement value", a.get("current_assessed_imp"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city or "Santa Fe",
                   "acres": acres}


def build_washoe(a):
    raw = " ".join(p for p in (clean(a.get("LASTNAME")), clean(a.get("FIRSTNAME"))) if p)
    owner, parcel, acres = tc(raw), clean(a.get("APN")), num(a.get("ACREAGE"))
    addr = one_line(a.get("FullAddress"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"APN: {parcel}.")
    lines += value_lines([("Total appraised value", a.get("TOTALAPR")), ("Appraised land value", a.get("LANDAPR")),
                          ("Appraised building value", a.get("BUILDAPR")), ("Total assessed value", a.get("TOTALASS"))],
                         a.get("TAXYEAR"))
    lines += sale_lines(a.get("SALEPRICE"), day(a.get("SALEDATE")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Washoe",
                   "acres": acres}


def build_laramie(a):
    raw = clean(a.get("name1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("name2"))) or "")
    street = " ".join(p for p in (clean(a.get("streetno")), clean(a.get("streetdir")), clean(a.get("streetname")),
                                  clean(a.get("streetsuf"))) if p)
    addr = street if clean(a.get("streetname")) else None
    account, acres, shared = clean(a.get("accountno")), num(a.get("netacres")), one_line(a.get("share_date"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if account:
        lines.append(f"Account: {account}.")
    lines += value_lines([("Total value", a.get("totalcostv")), ("Land value", a.get("totallandv")),
                          ("Improvements value", a.get("totalimpsv")), ("Assessed value", a.get("assessedv"))],
                         a.get("taxyear"))
    if shared:
        lines.append(f"The county shared this file on {tc(shared)}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": account, "address": addr, "county": "Laramie",
                   "acres": acres}


def build_marion(a):
    full = clean(a.get("FULLOWNERNAME")) or ""
    parts = [p.strip() for p in full.split(",") if p.strip()]
    raw = parts[0] if parts else ""
    owner = tc(", ".join(parts)) if parts else None
    street = " ".join(p for p in (clean(a.get("STNUMBER")), clean(a.get("PRE_DIR")), clean(a.get("FULL_STNAME"))) if p)
    addr = street if clean(a.get("FULL_STNAME")) else None
    city, parcel, acres = tc(a.get("CITY")), clean(a.get("STATEPARCELNUMBER")), num(a.get("ACREAGE"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"State parcel number: {parcel}.")
    lines += value_lines([("Total assessed value", a.get("ASSESSORYEAR_TOTALAV")),
                          ("Assessed land value", a.get("ASSESSORYEAR_LANDTOTAL")),
                          ("Assessed improvement value", a.get("ASSESSORYEAR_IMPTOTAL"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": "Marion", "acres": acres}


def build_cass(a):
    raw = clean(a.get("Name")) or ""
    owner, parcel = tc(raw), clean(a.get("DASHPIN"))
    addr, city, acres, venue = one_line(a.get("PropertyAddress")), tc(a.get("LandCity")), num(a.get("ACRES")), clean(a.get("VENUDESC"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    if venue:
        lines.append(f"Taxing venue: {venue}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "city": city,
                   "county": "Cass", "acres": acres}


def build_prince_william(a):
    raw = clean(a.get("CAMA_OWNER_CUR")) or ""
    owner, parcel, addr = tc(raw), clean(a.get("GPIN")), one_line(a.get("FullAddress"))
    acres, use = num(a.get("Acreage")), tc(a.get("UseDescription"))
    lines = owner_lines(owner)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"GPIN: {parcel}.")
    if use:
        lines.append(f"Use: {use}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Prince William",
                   "acres": acres}


def build_maine(a):
    parcel = one_line(a.get("Parcel_ID"))
    return ([f"Parcel id: {parcel}."] if parcel else []), {"owner": None, "parcel": parcel}


def build_new_hampshire(a):
    parcel, town, addr = clean(a.get("NH_GIS_ID")), tc(a.get("Town")), one_line(a.get("StreetAddress"))
    lines = []
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, town)}.")
    elif town:
        lines.append(f"Town: {town}.")
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    return lines, {"owner": None, "parcel": parcel, "address": addr, "city": town}


def build_delaware(a):
    parcel, county, acres, updated = clean(a.get("PIN")), tc(a.get("COUNTY")), num(a.get("ACRES")), as_of(a.get("UPDATED"))
    lines = []
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Mapped size: {acre_text(acres)} acres.")
    if updated:
        lines.append(f"The parcel was last updated in {updated}.")
    return lines, {"owner": None, "parcel": parcel, "county": county, "acres": acres}


def build_hawaii(a):
    tmk, county, acres = clean(a.get("tmk_txt")), tc(a.get("county")), num(a.get("gisacres"))
    lines = []
    if tmk:
        lines.append(f"Tax map key: {tmk}.")
    if county:
        lines.append(f"County: {county}.")
    if acres:
        lines.append(f"Mapped size: {acre_text(acres)} acres.")
    return lines, {"owner": None, "parcel": tmk, "county": county}


def build_hawaii_county(a):
    tmk, major, acres = clean(a.get("tmk_txt")), clean(a.get("majorowner")), num(a.get("taxacres"))
    lines = []
    if major and major.lower() != "other":
        lines.append(f"Major landholder named in the county file: {major}.")
    elif major:
        lines.append("The county file lists this parcel under 'other', not under one of its named major landholders.")
    if tmk:
        lines.append(f"Tax map key: {tmk}.")
    if acres:
        lines.append(f"Land area on the roll: {acre_text(acres)} acres.")
    lines += value_lines([("Land value", a.get("landvalue")), ("Land exemption", a.get("landexempt")),
                          ("Building value", a.get("bldgvalue")), ("Building exemption", a.get("bldgexempt"))])
    return lines, {"owner": None, "parcel": tmk, "county": "Hawaii", "acres": acres}


def build_pasda(a):
    parcel, county, stamp = clean(a.get("PIN")), tc(a.get("Source")), positive(a.get("Date"))
    lines = []
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if county:
        lines.append(f"County: {county}.")
    if stamp and 190001 <= stamp <= 210012 and 1 <= int(stamp) % 100 <= 12:
        lines.append(f"The county sent this parcel file in {date(int(stamp) // 100, int(stamp) % 100, 1):%B %Y}.")
    return lines, {"owner": None, "parcel": parcel, "county": county}


def build_pei(a):
    pid, area = clean(a.get("PID")), num(a.get("Shape__Area"))
    lines = []
    if pid:
        lines.append(f"PID: {pid}.")
    if area and area > 0:
        lines.append(f"Mapped size: {area / 10000:.1f} hectares.")
    return lines, {"owner": None, "parcel": pid}


def parcel_lines(owner, label, addr, acres, parcel, parcel_label):
    """The lines most county files share: who, where, how big, and the file's own parcel number."""
    lines = owner_lines(owner, label)
    if addr:
        lines.append(f"Site address: {addr}.")
    if acres:
        lines.append(f"Parcel size: {acre_text(acres)} acres.")
    if parcel:
        lines.append(f"{parcel_label}: {parcel}.")
    return lines


def name_from(*parts):
    """A name kept in separate fields, such as last and first, joined in the file's order."""
    return " ".join(str(p) for p in (clean(x) for x in parts) if p)


def build_snohomish(a):
    raw = clean(a.get("ownername")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("parcel_id")), num(a.get("gis_acres"))
    addr = join_nonblank(one_line(a.get("situsline1")), tc(a.get("situscity")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market total value", a.get("mkttl")), ("Market land value", a.get("mklnd")),
                          ("Market improvement value", a.get("mkimp"))], a.get("tax_year"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Snohomish",
                   "acres": acres}


def build_spokane(a):
    raw = clean(a.get("owner_name")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("parcel")), num(a.get("acreage"))
    addr = join_nonblank(one_line(a.get("site_address")), tc(a.get("site_city")))
    use = clean(a.get("prop_use_desc"))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    if use:
        lines.append(f"Property use: {use}.")
    lines += value_lines([("Assessed value", a.get("assessed_amt")), ("Taxable value", a.get("taxable_amt")),
                          ("Market land value", a.get("mkt_value_land")),
                          ("Market improvement value", a.get("mkt_value_impvt"))], a.get("tax_year"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Spokane",
                   "acres": acres, "type": use}


def build_clark(a):
    raw = clean(a.get("Owner")) or ""
    owner, account, acres = tc(raw), clean(a.get("serial_num")), num(a.get("Assr_Ac"))
    addr = one_line(a.get("SitAddrs"))
    lines = parcel_lines(owner, "Owner of record", addr, acres, account, "Account")
    lines += value_lines([("Total property value", a.get("TotProp")), ("Land value", a.get("LandVal")),
                          ("Building value", a.get("BldVl"))], a.get("AvYear"))
    published = as_of(a.get("PublishDt"))
    if published:
        lines.append(f"The county published this record in {published}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": account, "address": addr, "county": "Clark",
                   "acres": acres}


def build_thurston(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("PARCEL_NO")), num(a.get("TOTAL_ACRES"))
    addr = join_nonblank(one_line(a.get("SITUS_STRE")), tc(a.get("SITUS_CITY")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Total value", a.get("TOTAL_VALUE")), ("Land value", a.get("LAND_VALUE")),
                          ("Building value", a.get("BLDG_VALUE")), ("Taxable value", a.get("TAXABLE"))])
    lines += sale_lines(a.get("SALE_PRICE"), day(a.get("SALE_DATE")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Thurston",
                   "acres": acres}


def build_yakima(a):
    raw = clean(a.get("ORG_NAME")) or name_from(a.get("LAST_NAME"), a.get("FIRST_NAME"), a.get("MIDDLE_NAME"))
    owner, parcel, acres = tc(raw), clean(a.get("ASSESSOR_N")), num(a.get("ACRES"))
    addr = join_nonblank(one_line(a.get("SITUS_ADDR")), tc(a.get("SITUS_CITY")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market land value", a.get("MKT_LAND")), ("Market improvement value", a.get("MKT_IMPVT"))],
                         a.get("TAX_YEAR"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Yakima",
                   "acres": acres}


def build_whatcom(a):
    raw = clean(a.get("title_owner_name")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("geo_id")), num(a.get("legal_acreage"))
    street = join_nonblank(one_line(" ".join(str(clean(a.get(k)) or "") for k in
                                            ("situs_num", "situs_street_prefix", "situs_street"))),
                           tc(a.get("situs_city")))
    use = tc(a.get("property_use_description"))
    lines = parcel_lines(owner, "Title owner", street, acres, parcel, "Parcel number")
    if use:
        lines.append(f"Property use: {use}.")
    lines += value_lines([("Market value", a.get("market")), ("Market land value", a.get("market_land_val")),
                          ("Market improvement value", a.get("market_improvement_val")),
                          ("Taxable value", a.get("taxable_val_total"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": street, "county": "Whatcom",
                   "acres": acres, "type": use}


def build_benton(a):
    raw = clean(a.get("owner_name")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("Parcel_ID")), num(a.get("legal_acres"))
    addr = one_line(a.get("situs_address"))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Appraised value", a.get("appraised_val")), ("Land value", a.get("LandVal")),
                          ("Improvement value", a.get("imprv_val"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Benton",
                   "acres": acres}


def build_skagit(a):
    raw = clean(a.get("OwnerName")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("PARCELID")), num(a.get("Acres"))
    street = one_line(f"{clean(a.get('SitusStNo')) or ''} {clean(a.get('SitusStName')) or ''}")
    addr = join_nonblank(street, one_line(a.get("SitusCSZ")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Total market value", a.get("TotalMktValue")), ("Building value", a.get("BuildingValue")),
                          ("Assessed value", a.get("AssessedValue")), ("Taxable value", a.get("TaxableValue"))],
                         a.get("TaxYear"))
    lines += sale_lines(a.get("SalePrice"), day(a.get("SaleDate")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Skagit",
                   "acres": acres}


def build_grant(a):
    raw = clean(a.get("OwnerName")) or ""
    owner, parcel = tc(raw), clean(a.get("PARCEL"))
    lines = parcel_lines(owner, "Title owner", None, None, parcel, "Parcel number")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "county": "Grant"}


def build_island(a):
    raw = clean(a.get("taxpayer")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("ParcelNo")), num(a.get("legal_acreage")) or num(a.get("GIS_Acres"))
    addr = join_nonblank(one_line(a.get("physical_addr")), tc(a.get("physical_addr_city")))
    lines = parcel_lines(owner, "Taxpayer of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market value", a.get("market_value")), ("Land value", a.get("land_value")),
                          ("Improvement value", a.get("improvement_value")), ("Assessed value", a.get("assessed_value"))],
                         a.get("appraisal_year"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Island",
                   "acres": acres}


def build_chelan(a):
    raw = clean(a.get("sde_CHELAN_PACS_TABLE_Owner_Nam")) or ""
    owner, parcel = tc(raw), clean(a.get("sde_CHELAN_PACS_TABLE_Geo_ID"))
    acres = num(a.get("sde_CHELAN_PACS_TABLE_Acres"))
    addr = one_line(a.get("sde_CHELAN_PACS_TABLE_Site_Addr")) or one_line(a.get("SG_Address"))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    pulled = as_of(a.get("pulldate"))
    if pulled:
        lines.append(f"The city copied this record from the county assessor in {pulled}.")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Chelan",
                   "acres": acres}


def build_clallam(a):
    raw = clean(a.get("OWNER")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("PNUM")), num(a.get("ACRES_GIS"))
    street = one_line(" ".join(str(clean(a.get(k)) or "") for k in ("SITUS_ADDR", "SITUS_DIR", "SITUS_RD", "SITUS_EXT")))
    addr = join_nonblank(street, tc(a.get("SITUS_CITY")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market value", a.get("MKT_VALUE")), ("Land value", a.get("VALUE_LAND")),
                          ("Improvement value", a.get("VALUE_IMPR"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Clallam",
                   "acres": acres}


def build_mason(a):
    raw = name_from(a.get("LAST_NAME"), a.get("FIRST_NAME"))
    owner, parcel, acres = tc(raw), clean(a.get("PIN")), num(a.get("TOT_ACRES"))
    addr = one_line(a.get("SITUS_ADDR"))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market value", a.get("MARKET_VAL")), ("Market land value", a.get("MARKET_LV")),
                          ("Market building value", a.get("MARKET_BV")), ("Assessed value", a.get("ASSESS_VAL"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Mason",
                   "acres": acres}


def build_walla_walla(a):
    raw = clean(a.get("py_owner_name")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("geo_id")), num(a.get("legal_acreage"))
    addr = one_line(a.get("full_situs"))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market value", a.get("market")), ("Appraised value", a.get("appraised_val"))],
                         a.get("prop_val_yr"))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Walla Walla",
                   "acres": acres}


def build_kittitas(a):
    raw = clean(a.get("t2_Owner")) or ""
    owner, parcel = tc(raw), clean(a.get("t2_parcelNumber")) or clean(a.get("PARCELID"))
    lines = parcel_lines(owner, "Owner of record", None, None, parcel, "Parcel number")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "county": "Kittitas"}


def build_pend_oreille(a):
    raw = clean(a.get("ownr_nm")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("geo_id")), num(a.get("legal_ac")) or num(a.get("gis_acreage"))
    street = one_line(" ".join(str(clean(a.get(k)) or "") for k in ("situs_num", "situs_pref", "situs_st", "situs_sufi")))
    addr = join_nonblank(street, tc(a.get("situs_city")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market value", a.get("market")), ("Market land value", a.get("lnd_mkt_vl")),
                          ("Improvement value", a.get("imprv_val"))], a.get("prop_val_y"))
    lines += sale_lines(a.get("sl_price"), day(a.get("sl_dt")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Pend Oreille",
                   "acres": acres}


def build_skamania(a):
    raw = name_from(a.get("OwnerLast"), a.get("OwnerFirst"))
    owner, parcel, acres = tc(raw), clean(a.get("PARCEL_ID")), num(a.get("DeedAcres")) or num(a.get("GIS_Acre"))
    addr = one_line(a.get("Situs"))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "Parcel number")
    lines += value_lines([("Market value", a.get("MrkTotVal")), ("Market land value", a.get("MrkLndVal")),
                          ("Market improvement value", a.get("MrkImpVal")), ("Assessed value", a.get("AssTotVal"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Skamania",
                   "acres": acres}


def build_lincoln_wa(a):
    raw = (clean(a.get("TitleOwner")) or "").rstrip(" ,")
    owner, parcel, addr = tc(raw), clean(a.get("ParcelNum")), one_line(a.get("Situs"))
    lines = parcel_lines(owner, "Title owner", addr, None, parcel, "Parcel number")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Lincoln"}


KING_LINK = "https://blue.kingcounty.com/Assessor/eRealProperty/Dashboard.aspx?ParcelNbr="


def build_king(a):
    """King County parcels, with the public taxpayer and the latest sale in the last three years joined by PIN.
    A public taxpayer wins over a buyer. A buyer is named as the buyer in that sale, not as the taxpayer."""
    parcel = clean(a.get("PIN"))
    public = clean(a.get("pub_KCTP_NAME"))
    buyer = clean(a.get("sale_buyername"))
    when = day(a.get("sale_SaleDate"))
    if public:
        raw, label = public, "Taxpayer of record"
    elif buyer:
        raw, label = buyer, (f"Buyer in the sale of {when}" if when else "Buyer in the latest sale")
    else:
        raw, label = "", None
    owner = tc(raw) if raw else None
    addr = join_nonblank(one_line(a.get("ADDR_FULL")), tc(a.get("CTYNAME")))
    lines = parcel_lines(owner, label, addr, num(a.get("KCA_ACRES")), parcel, "Parcel number")
    if not owner:
        lines.insert(0, "King County names no owner for this parcel in a free file. It is not public land "
                        "and has not sold in the last three years.")
    lines += value_lines([("Appraised land value", a.get("APPRLNDVAL")),
                          ("Appraised improvement value", a.get("APPR_IMPR"))])
    if buyer and not public:
        lines += sale_lines(a.get("sale_SalePrice"), when)
        lines.append("A buyer named here may have sold since. The assessor's page names the current taxpayer.")
    info = {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "King",
            "acres": num(a.get("KCA_ACRES"))}
    if parcel and re.fullmatch(r"\d{10}", parcel):
        info["links"] = [{"label": WA_PAGE_LABELS["033"], "url": KING_LINK + parcel}]
    return lines, info


def build_san_diego(a):
    raw = clean(a.get("OWN_NAME1")) or ""
    owner = tc(join_nonblank(raw, clean(a.get("OWN_NAME2")), clean(a.get("OWN_NAME3"))) or "")
    parcel, acres = clean(a.get("APN")), num(a.get("ACREAGE"))
    street = one_line(" ".join(str(clean(a.get(k)) or "") for k in
                               ("SITUS_ADDRESS", "SITUS_PRE_DIR", "SITUS_STREET", "SITUS_SUFFIX", "SITUS_POST_DIR")))
    addr = join_nonblank(street, tc(a.get("SITUS_COMMUNITY")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "APN")
    lines += value_lines([("Total assessed value", a.get("ASR_TOTAL")), ("Assessed land value", a.get("ASR_LAND")),
                          ("Assessed improvement value", a.get("ASR_IMPR"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "San Diego",
                   "acres": acres}


def santa_clara_builder(file_name):
    """Santa Clara County assessor rows as a town keeps them (Los Altos Hills fire district, Los Gatos): the
    assessee, the name the bill is in care of, the roll values and the latest transfer."""
    def build(a):
        raw = clean(a.get("ASSESSEE")) or ""
        owner = tc(raw)
        care = clean(a.get("IN_CARE_OF_NAME"))
        parcel = clean(a.get("APN"))
        acres = num(a.get("PARCEL_IN_ACRES"))
        street = one_line(" ".join(str(clean(a.get(k)) or "") for k in
                                   ("SITUS_HOUSE_NBR", "SITUS_STREET_DIR", "SITUS_STREET_NAM", "SITUS_STREET_TYP")))
        addr = join_nonblank(street, tc(a.get("SITUS_CITY_NAME")))
        lines = parcel_lines(owner, "Owner of record", None, None, None, "APN")
        if care:
            lines.append(f"In care of: {tc(care)}.")
        if addr:
            lines.append(f"Site address: {addr}.")
        if acres:
            lines.append(f"Parcel size: {acre_text(acres)} acres.")
        if parcel:
            lines.append(f"APN: {parcel}.")
        lines += value_lines([("Assessed land value", a.get("LAND")),
                              ("Assessed improvement value", a.get("IMPROVEMENT"))])
        sold = day(a.get("LTST_TRANSFER_DT"))
        if sold:
            lines.append(f"Latest transfer on the roll: {sold}.")
        return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Santa Clara",
                       "acres": acres}
    build.__name__ = "build_" + slug(file_name).replace("-", "_")
    return build


SANTA_CLARA_NOTE = ("This is the Santa Clara County assessor roll as {town} keeps it in its own public map layer. "
                    "The county's own parcel file leaves the owner out, and this layer covers only {area}.")


def build_san_bernardino(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("APN")), num(a.get("ACREAGE"))
    street = one_line(" ".join(str(clean(a.get(k)) or "") for k in
                               ("SITUS_NBR", "SITUS_PREDIR", "SITUS_NAME", "SITUS_TYPE")))
    addr = join_nonblank(street, tc(a.get("SITUS_CITY")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "APN")
    lines += value_lines([("Assessed land value", a.get("LAND_VALUE")),
                          ("Assessed improvement value", a.get("IMPR_VALUE"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "San Bernardino",
                   "acres": acres}


def build_el_dorado(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, parcel, addr = tc(raw), clean(a.get("PRCL_ID")), one_line(a.get("PRCL_ADDR"))
    if addr and addr.upper() == "UNASSIGNED":
        addr = None
    lines = parcel_lines(owner, "Owner of record", addr, None, parcel, "APN")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "El Dorado"}


def build_mendocino(a):
    raw = clean(a.get("OWNER")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("APNFULL")) or clean(a.get("APN")), num(a.get("ACRES"))
    addr = join_nonblank(one_line(a.get("SITUS_ADD")), tc(a.get("SITUS_CTY")))
    lines = parcel_lines(owner, "Owner of record", addr, acres, parcel, "APN")
    lines += value_lines([("Assessed land value", a.get("LANDV")), ("Assessed improvement value", a.get("IMPV"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Mendocino",
                   "acres": acres}


def build_contra_costa(a):
    raw = clean(a.get("P_OWNER_NM")) or ""
    owner, parcel, addr = tc(raw), clean(a.get("APN")), one_line(a.get("Situs_Address"))
    lines = parcel_lines(owner, "Owner of record", addr, None, parcel, "APN")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Contra Costa"}


def build_oakland(a):
    raw = clean(a.get("OWNER_NAME")) or ""
    owner, parcel = tc(raw), clean(a.get("APN_GROUND")) or clean(a.get("APN_AIR"))
    addr = join_nonblank(one_line(a.get("FULL_SITUS")), tc(a.get("SITUSCITY_")))
    lines = parcel_lines(owner, "Owner of record", addr, None, parcel, "APN")
    lines += value_lines([("Assessed value", a.get("ASSESSED_V")), ("Assessed land value", a.get("LAND")),
                          ("Assessed improvement value", a.get("IMPROVEMEN"))])
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Alameda"}


def build_los_angeles(a):
    raw = clean(a.get("OwnerFullName")) or join_nonblank(clean(a.get("OwnerName")), clean(a.get("OwnerOverflow"))) or ""
    second = clean(a.get("SecondOwner"))
    owner = tc(re.sub(r"^L A ", "LOS ANGELES ", raw)) if raw else None
    parcel, addr = clean(a.get("AIN")), one_line(a.get("SitusFullAddress"))
    lines = parcel_lines(owner, "Owner of record", addr, None, parcel, "AIN")
    if second:
        lines.insert(1, f"Second owner: {tc(second)}.")
    lines += value_lines([("Assessed land value", a.get("Roll_LandValue")),
                          ("Assessed improvement value", a.get("Roll_ImpValue"))], a.get("Roll_Year"))
    lines += sale_lines(a.get("LastSaleAmount"), day(a.get("LastSaleDate")))
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "address": addr, "county": "Los Angeles"}


def build_mariposa(a):
    raw = clean(a.get("OwnerFull")) or ""
    owner, parcel, acres = tc(raw), clean(a.get("APN_D")) or clean(a.get("APN")), positive(a.get("Acres"))
    lines = parcel_lines(owner, "Owner of record", None, acres, parcel, "APN")
    return lines, {"owner": owner, "raw_owner": raw, "parcel": parcel, "county": "Mariposa", "acres": acres}


ARCHIVE_NOTE = "This is an archived borough extract, not the live assessor roll."
NORTH_SLOPE_NOTE = (
    "This is an archived borough extract, not the live assessor roll. "
    "It names an owner type, not a person."
)
SK_NOTE = (
    "The public Saskatchewan file identifies the parcel. It does not name the owner. "
    "A title is a separate purchase."
)
BC_NOTE = (
    "The public British Columbia file names an owner type, not a person. "
    "This rectangle also covers a strip of Alberta and the Alaska panhandle, so a miss there is expected. "
    "The map is not the legal survey."
)


UT_NOTE = (
    "The public Utah file names an owner type, not a person. "
    "The type does not come from the county roll. UGRC takes it from a statewide land-ownership map "
    "at the parcel's center, and that map counts city, county, and other government land "
    "outside the public-lands inventory as private. That is why the State Capitol parcel is marked Private."
)
MN_NOTE = "The Minnesota file only covers the 60 of 87 counties that publish open parcel data."
TN_NOTE = (
    "The state file covers 86 of the 95 counties. "
    "Chester, Davidson, Hamilton, Hickman, Knox, Montgomery, Rutherford, Shelby, and Williamson are not in it."
)
IN_NOTE = "The public Indiana file identifies the parcel. It does not include the owner name."
ND_NOTE = (
    "The North Dakota statewide file does not include the owner name. "
    "Some counties fill an ownership class, such as Private or State."
)
TX_NOTE = "TxGIO compiles this file from county appraisal districts, so the tax year differs by county."
NB_NOTE = (
    "The public New Brunswick file identifies the parcel by PID. It does not name the owner. "
    "The rectangle also covers part of Maine and Quebec, so a miss there is expected."
)
NS_NOTE = (
    "The open Nova Scotia Crown land file covers land the Department of Natural Resources and Renewables holds "
    "in full or in part. It names no PID and no private owner. "
    "The province's parcel map (NSPRD) is under a restricted, paid licence, so it is not used."
)
NS_MISS = (
    "This point is not in the open Nova Scotia Crown land file. "
    "Other provincial, federal, and private land is not in that file, and the open data names no parcel here."
)
WV_NOTE = "The West Virginia statewide file names the owner. It carries no values."
MS_NOTE = (
    "This is the August 2024 MARIS and MDEQ compilation of county files, not the live roll. "
    "Some counties are thin or missing, so a miss here does not mean there is no parcel."
)
MD_NOTE = (
    "The Maryland state parcel file has no owner name. "
    "The linked SDAT record is the state's own page for the account, and it is where the owner is shown."
)
MARICOPA_NOTE = "Maricopa County Assessor parcels. This is one county, not a statewide Arizona file."
TAXPAYER_NOTE = "The file names the taxpayer. The taxpayer is usually the owner, but not always."
TULSA_NOTE = "This is the INCOG copy of the Tulsa County Assessor file. It can lag the assessor's own record."
PENNINGTON_NOTE = "The file names the grantee on the last recorded deed, which is not a title search."
SIOUX_FALLS_NOTE = "City of Sioux Falls parcels, under CC BY 4.0. It covers the city, not all of Minnehaha County."
ATLANTA_NOTE = "This is the City of Atlanta copy of the Fulton and DeKalb rolls, inside the city only."
BERNALILLO_NOTE = (
    "This is the City of Albuquerque copy of the Bernalillo County Assessor file. "
    "The city refreshes it about twice a year, so the assessor's own record can be newer."
)
SANTA_FE_NOTE = "This is the City of Santa Fe copy of the county assessor file, inside the city only."
LARAMIE_NOTE = "This is the Laramie County Assessor file. The tax year is the one the county shared, not this year."
ME_NOTE = (
    "The Maine statewide file covers the organized towns and gives a parcel id only. It does not name the owner. "
    "Towns send updates on their own schedule, so some are years old. "
    "The unorganized territory is in a separate Maine Revenue Services file that is not connected."
)
NH_NOTE = "The GRANIT parcel mosaic gives a parcel id, the town, and an address. It does not name the owner."
DE_NOTE = "The Delaware statewide file gives a parcel id. It does not name the owner."
HI_NOTE = "The Hawaii statewide file gives the tax map key. It does not name the owner."
HI_COUNTY_NOTE = (
    "The County of Hawaii file names a major landholder, such as Govt. State, when one holds the parcel, "
    "and says other for the rest. That is not the owner of record."
)
PA_MISSING = (
    "Armstrong, Beaver, Cameron, Carbon, Clarion, Clearfield, Clinton, Delaware, Elk, Greene, Huntingdon, "
    "Jefferson, Lackawanna, Lawrence, Lebanon, Luzerne, McKean, Northampton, Northumberland, Potter, Schuylkill, "
    "Somerset, Sullivan, Susquehanna, Tioga, Wayne, and Westmoreland"
)
PA_NOTE = (
    "The Pennsylvania clearinghouse (PASDA) mosaic gives a parcel id for the 40 of 67 counties that send it parcels. "
    "It does not name the owner. " + PA_MISSING + " counties are not in it. "
    "Philadelphia's parcels carry no usable id there."
)
PEI_NOTE = "The public Prince Edward Island file identifies the parcel by PID. It does not name the owner."
SPOKANE_NOTE = (
    "This is the City of Spokane copy of the Spokane County parcels. "
    "The city names the service as a test, so it can change without notice."
)
CLARK_NOTE = "This is the City of Battle Ground copy of the Clark County taxlots, under the county's data-use terms."
GRANT_NOTE = "The Grant County file names the title owner. It carries no values, and it was last updated in October 2023."
CHELAN_NOTE = "This is the City of Wenatchee copy of the Chelan County assessor record. It carries no values."
CLALLAM_NOTE = "The Clallam County file does not say when its records were last updated."
MASON_NOTE = "The Mason County file was last updated in January 2024."
KITTITAS_NOTE = (
    "This is a Kittitas County water-bank assessment layer from 2022, not the live roll. It carries no values."
)
LINCOLN_WA_NOTE = (
    "The Lincoln County file names the title owner and carries no values. "
    "The service does not say who publishes it."
)
KING_NOTE = (
    "King County publishes owner names in two free layers: publicly owned land, and sales in the last three years. "
    "Other parcels carry no name in any free King County file."
)
SAN_DIEGO_NOTE = (
    "This is the assessor parcel layer in San Diego County's planning service. "
    "It is a working layer, not a published open-data file."
)
SAN_BERNARDINO_NOTE = (
    "This is a San Bernardino County layer kept for its permit system, not a published open-data file, "
    "so it can change without notice."
)
EL_DORADO_NOTE = "This is a November 2022 snapshot published by El Dorado County, not the live roll. It carries no values."
CONTRA_COSTA_NOTE = (
    "This countywide Contra Costa owner layer is kept by the City of San Ramon for its mailing app. "
    "It is not a published open-data file, carries no date, and has no values."
)
OAKLAND_NOTE = (
    "This City of Oakland layer names owners inside Oakland only. Elsewhere in Alameda County the assessor "
    "keeps owner names off the web."
)
LOS_ANGELES_NOTE = (
    "This is the assessor parcel layer in an LA County Regional Planning service. "
    "The LA County Assessor does not show owner names on its own website, so treat a name here as the planning "
    "department's copy of the roll, not the assessor's publication."
)
MARIPOSA_NOTE = "The Mariposa County file names the owner. It carries no values."


def slug(name):
    """A stable id for a parcel file, from its name: Clark County, outside Battle Ground -> clark-county-outside-battle-ground."""
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower().replace("ñ", "n")).strip("-")


def svc(name, url, box, fields, source, build, note=None, wkid=None, limit=True, identify=False,
        level="state", socrata=False, miss=None, roll=True, envelope_first=False, where=None,
        joins=None, join_key=None, join_pattern=None):
    """limit=False leaves out resultRecordCount, which some hosts reject on a point query.
    identify=True asks the map service to identify, for a layer that does not allow a query.
    level="county" puts a county or city file ahead of the statewide files that share its box.
    socrata=True queries a Socrata dataset with an intersects filter instead of an ArcGIS layer.
    miss replaces the general sentence when the file has nothing at the point.
    roll=False leaves out the tax-roll sentence, for a file that is not a tax roll.
    envelope_first=True skips the point query, for a server where a point is slow or misses and a small box is not.
    where narrows a query layer to some rows, for a file that keeps several rows for one parcel.
    joins are other layers asked by the parcel's join_key after a hit. Their fields come back with each join's
    prefix. join_pattern is the shape a key must have before it goes into a where clause.
    The owner page adds owner_field, mail, value_field and date_field from OWNER_FIELDS below."""
    return {"id": slug(name), "name": name, "url": url, "box": box, "fields": fields, "source": source,
            "build": build, "note": note, "wkid": wkid, "limit": limit, "identify": identify,
            "level": level, "socrata": socrata, "miss": miss, "roll": roll, "envelope_first": envelope_first,
            "where": where, "joins": joins or [], "join_key": join_key, "join_pattern": join_pattern,
            "owner_field": None, "mail": None, "value_field": None, "date_field": None}


def county(name, url, box, fields, source, build, note=None, **kw):
    return svc(name, url, box, fields, source, build, note, level="county", **kw)


# County and city files come first in this list. matching_services also sorts them ahead of statewide files.
SERVICES = [
    county("Maricopa County", "https://gis.mcassessor.maricopa.gov/arcgis/rest/services/Parcels/MapServer/0",
           (32.5, 34.053, -113.34, -111.035),
           "OWNER_NAME,APN_DASH,PHYSICAL_ADDRESS,LAND_SIZE,FCV_CUR,LPV_CUR,TAX_YR_CUR,SALE_PRICE,SALE_DATE",
           "Maricopa County Assessor parcels", build_maricopa, MARICOPA_NOTE),
    county("Detroit", "https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services/parcel_file_current/FeatureServer/0",
           (42.25, 42.455, -83.293, -82.905),
           ("taxpayer_1,parcel_id,address,total_acreage,property_class_description,amt_assessed_value,amt_taxable_value,"
            "amt_land_value,amt_sale_price,sale_date"),
           "City of Detroit Assessor, current parcel file", build_detroit, TAXPAYER_NOTE,
           limit=False, envelope_first=True),
    county("Macomb County", "https://services6.arcgis.com/K0qS4r8AEJxrE8em/arcgis/rest/services/Macomb_County_Parcel_Data/FeatureServer/10",
           (42.442, 42.903, -83.108, -82.701), "ownername1,TAX_ID,ADDRESS,CVT_NAME",
           "Macomb County tax parcels", build_macomb, "The Macomb County file names the owner. It carries no values."),
    county("Philadelphia", "https://services.arcgis.com/fLeGjb7u4uXqeF9q/arcgis/rest/services/PWD_PARCELS/FeatureServer/0",
           (39.862, 40.143, -75.285, -74.951), "owner1,owner2,address,brt_id",
           "City of Philadelphia Water Department parcels", build_philadelphia,
           "The Philadelphia parcel file names the owner. It carries no values."),
    county("Montgomery County, Pennsylvania",
           "https://services1.arcgis.com/kOChldNuKsox8qZD/arcgis/rest/services/Montgomery_County_Parcels/FeatureServer/6",
           (39.972, 40.452, -75.702, -75.01),
           "OWN1,OWN2,LOCATION1,Muni_Name,LAND_ACRES,PARCEL,TAXPIN,TOTAL_APPR,TOTAL_ASSE,CONSIDERAT,SALE_DATE",
           "Montgomery County, Pennsylvania, parcels", build_montgomery_pa),
    county("Lake County, Illinois",
           "https://services3.arcgis.com/HESxeTbDliKKvec2/arcgis/rest/services/OpenData_ParcelPolygons/FeatureServer/0",
           (42.144, 42.501, -88.205, -87.015), "taxpayer_name,PIN,situs_addr_line_1_First,situs_addr_city_First",
           "Lake County, Illinois, open data parcel polygons", build_lake_il,
           TAXPAYER_NOTE + " The file carries no values."),
    county("St. Louis City", "https://maps8.stlouis-mo.gov/arcgis/rest/services/ASSESSOR/Assessor_Public_Parcels/MapServer/11",
           (38.527, 38.779, -90.326, -90.162),
           "OwnerName,ParcelId,LowAddrNum,StPreDir,StName,StType,AsdTotal,AsdLand,AsdImprove",
           "City of St. Louis Assessor public parcels", build_st_louis_city),
    county("St. Louis County", "https://services2.arcgis.com/w657bnjzrjguNyOy/arcgis/rest/services/Pardata_Juris/FeatureServer/1",
           (38.382, 38.897, -90.741, -90.113),
           "OWNER_NAME,LOCATOR,PROP_ADD,MUNICIPALITY,ACRES,TOTAPVAL,APPLANDVAL,APPIMPVAL,TOTASSMT,TAXYR",
           "St. Louis County parcel data", build_st_louis_county),
    county("Oklahoma County", "https://services8.arcgis.com/euhkr1dAJeQBIjV0/arcgis/rest/services/TaxParcelsPublics_view/FeatureServer/0",
           (35.372, 35.731, -97.679, -97.136),
           "name1,name2,name3,location,accountno,acres,currentmarket,currentassessed,landvalue,SalePrice,RecordedDate",
           "Oklahoma County tax parcels, public view", build_oklahoma_county),
    county("Tulsa County", "https://map11.incog.org/arcgis11wa/rest/services/Parcels_TulsaCo/FeatureServer/0",
           (35.851, 36.429, -96.303, -95.757),
           ("Owner,Name1,ParcelNo,PropertyAddress,PropertyCity,GrossAcre,TotalAcctValue,TotalLandValue,TotalImpValue,"
            "TaxableValue,SalePrice,SaleDate,LoadDate"),
           "Tulsa County Assessor parcels, via INCOG", build_tulsa, TULSA_NOTE),
    county("Canadian County", "https://services2.arcgis.com/0NjdXxmJp53hZWPd/arcgis/rest/services/ParcelDataService_2_view/FeatureServer/3",
           (35.319, 35.731, -98.318, -97.666),
           "owners_name,parcel_id,situs,situs_city,parcel_size,parcel_size_units,total_val,land_val,bldg_val,taxable_val",
           "Canadian County Assessor parcel data", build_canadian),
    county("Sioux Falls", "https://gis.siouxfalls.gov/arcgis/rest/services/Data/Property/MapServer/1",
           (43.459, 43.65, -96.866, -96.593), "OWNNAME1,OWNNAME2,ADDRESS,COUNTY,ACREAGE,TAG",
           "City of Sioux Falls property parcels, CC BY 4.0", build_sioux_falls, SIOUX_FALLS_NOTE),
    county("Pennington County", "https://gis.rcgov.org/server/rest/services/OpenData/TaxParcels/FeatureServer/0",
           (43.68, 44.516, -104.06, -101.996),
           "GranteeLastName,Grantee1stName,TaxID,PIN,PropAddress,Acres,ValueTotal,ValueLand",
           "Rapid City and Pennington County open data tax parcels", build_pennington, PENNINGTON_NOTE),
    county("Scott County, Iowa", "https://services.arcgis.com/ovln19YRWV44nBqV/arcgis/rest/services/Cadastral/FeatureServer/3",
           (41.445, 41.781, -90.905, -90.308),
           "DeedHold,DeedHold2,ContrHold,PIN,PropertyAddress,Gross_AC,TotVal,LandVal,DwellVal,ImpVal,SalePrice,SaleDate",
           "Scott County, Iowa, cadastral parcels", build_scott),
    county("Atlanta", "https://gis.atlantaga.gov/dpcd/rest/services/AdministrativeArea/TaxParcel/MapServer/0",
           (33.643, 33.892, -84.556, -84.285),
           "OWNERNME1,OWNERNME2,PARCELID,SITEADDRESS,TOT_APPR,LANDAPPR,IMPR_APPR,TAXYEAR",
           "City of Atlanta tax parcels", build_atlanta, ATLANTA_NOTE),
    county("DeKalb County", "https://dcgis.dekalbcountyga.gov/hosted/rest/services/PropertyAppraisal/Parcels_IASWorld/FeatureServer/0",
           (33.61, 33.976, -84.355, -84.019),
           "OWNERNME1,OWNERNME2,PARCELID,SITEADDRESS,ACREAGE,TOTAPR1,CNTASSDVAL,CNTTXBLVAL,LNDVALUE",
           "DeKalb County property appraisal parcels", build_dekalb),
    county("Gwinnett County", "https://services3.arcgis.com/RfpmnkSAQleRbndX/ArcGIS/rest/services/Property_and_Tax/FeatureServer/7",
           (33.748, 34.174, -84.282, -83.794),
           "OWNER1,OWNER2,PIN,LOCADDR,LOCCITY,CALCULATEDACREAGE,PCDESC,TOTVAL1,LANDVAL1,DWLGVAL1",
           "Gwinnett County parcel owners", build_gwinnett),
    county("Bernalillo County", "https://abqgis01.cabq.gov/arcgis/rest/services/agis/BaseMapLayers/MapServer/5",
           (34.864, 35.224, -107.202, -106.145),
           "OWNER,UPC,SITUSADD,SITUSCITY,ACREAGE,TOTVALUE,LANDVALUE,IMPTVALUE,NETTAXABLE,TAXYR",
           "Bernalillo County Assessor parcels, via the City of Albuquerque", build_bernalillo, BERNALILLO_NOTE),
    county("Doña Ana County", "https://services7.arcgis.com/JMIoqakAkedEx0oU/arcgis/rest/services/DAC_Parcels/FeatureServer/0",
           (31.779, 33.058, -107.305, -106.336),
           "OWNERNAME,PARCELNUMBER,SITUSADDRS,TOTALACRES,LANDVALUE,BLDGVALUE",
           "Doña Ana County Assessor parcels", build_dona_ana),
    county("Santa Fe", "https://gis.santafenm.gov/server/rest/services/Public_Viewer/MapServer/126",
           (35.583, 35.76, -106.117, -105.889),
           "owner_name,parcel_number,situs_line_1,situs_city,acreage,current_assessed_land,current_assessed_imp",
           "City of Santa Fe public viewer parcels", build_santa_fe, SANTA_FE_NOTE),
    county("Washoe County", "https://wcgisweb.washoecounty.us/arcgis/rest/services/OpenData/OpenData/MapServer/0",
           (39.161, 42.002, -120.011, -119.166),
           "LASTNAME,FIRSTNAME,APN,FullAddress,ACREAGE,TOTALAPR,LANDAPR,BUILDAPR,TOTALASS,TAXYEAR,SALEPRICE,SALEDATE",
           "Washoe County open data parcels", build_washoe),
    county("Laramie County", "https://maps.laramiecounty.com/arcgis/rest/services/features/CountyBaseMapFeatures/MapServer/2",
           (40.993, 41.662, -105.286, -104.047),
           ("name1,name2,streetno,streetdir,streetname,streetsuf,accountno,netacres,totalcostv,totallandv,totalimpsv,"
            "assessedv,taxyear,share_date"),
           "Laramie County Assessor parcels", build_laramie, LARAMIE_NOTE),
    county("Marion County", "https://gis.indy.gov/server/rest/services/MapIndy/MapIndyProperty/MapServer/10",
           (39.627, 39.932, -86.333, -85.932),
           ("FULLOWNERNAME,STNUMBER,PRE_DIR,FULL_STNAME,CITY,STATEPARCELNUMBER,ACREAGE,ASSESSORYEAR_TOTALAV,"
            "ASSESSORYEAR_LANDTOTAL,ASSESSORYEAR_IMPTOTAL"),
           "Indianapolis and Marion County parcels with owner information and assessed values", build_marion),
    county("Cass County", "https://gisweb.casscountynd.gov/arcgis/rest/services/OpenData/OpenData/FeatureServer/7",
           (46.624, 47.245, -97.711, -96.748), "Name,DASHPIN,PropertyAddress,LandCity,ACRES,VENUDESC",
           "Cass County, North Dakota, open data tax parcels", build_cass,
           "The Cass County file names the owner. It carries no values."),
    county("Prince William County", "https://gisweb.pwcva.gov/arcgis/rest/services/GTS/Cadastral/MapServer/5",
           (38.496, 38.948, -77.721, -77.215), "CAMA_OWNER_CUR,GPIN,FullAddress,Acreage,UseDescription",
           "Prince William County parcels with CAMA", build_prince_william,
           "The Prince William County file names the current owner. It carries no values."),
    county("Hawaii County", "https://geodata.hawaii.gov/arcgis/rest/services/ParcelsZoning/MapServer/5",
           (18.89, 20.28, -156.08, -154.78),
           "tmk_txt,majorowner,taxacres,landvalue,landexempt,bldgvalue,bldgexempt",
           "County of Hawaii parcels, via the Hawaii Statewide GIS Program", build_hawaii_county, HI_COUNTY_NOTE),
    county("Snohomish County", "https://gis.snoco.org/host/rest/services/Hosted/CADASTRAL__parcels/FeatureServer/0",
           (47.775, 48.299, -122.459, -120.907),
           "ownername,parcel_id,situsline1,situscity,gis_acres,mkttl,mklnd,mkimp,tax_year",
           "Snohomish County Assessor parcels", build_snohomish),
    county("Spokane County",
           "https://services.arcgis.com/3PDwyTturHqnGCu0/arcgis/rest/services/CRM_WM_Dynamic_HostedTest/FeatureServer/8",
           (47.259, 48.048, -117.824, -117.039),
           ("owner_name,parcel,site_address,site_city,acreage,prop_use_desc,assessed_amt,taxable_amt,mkt_value_land,"
            "mkt_value_impvt,tax_year"),
           "Spokane County tax parcels, via the City of Spokane", build_spokane, SPOKANE_NOTE),
    county("Clark County, outside Battle Ground",
           "https://services6.arcgis.com/EryudxPhATqan49t/arcgis/rest/services/Taxlots_OutsideBG/FeatureServer/0",
           (45.543, 46.06, -122.796, -122.244),
           "Owner,serial_num,SitAddrs,Assr_Ac,TotProp,LandVal,BldVl,AvYear,PublishDt",
           "Clark County taxlots, via the City of Battle Ground", build_clark, CLARK_NOTE),
    county("Clark County, inside Battle Ground",
           "https://services6.arcgis.com/EryudxPhATqan49t/arcgis/rest/services/Taxlots_InsideBG/FeatureServer/0",
           (45.744, 45.808, -122.581, -122.5),
           "Owner,serial_num,SitAddrs,Assr_Ac,TotProp,LandVal,BldVl,AvYear,PublishDt",
           "Clark County taxlots, via the City of Battle Ground", build_clark, CLARK_NOTE),
    county("Thurston County", "https://tconline.co.thurston.wa.us/server/rest/services/Common_Layers/Parcels/FeatureServer/4",
           (46.762, 47.195, -123.204, -122.203),
           "OWNER_NAME,PARCEL_NO,SITUS_STRE,SITUS_CITY,TOTAL_ACRES,TOTAL_VALUE,LAND_VALUE,BLDG_VALUE,TAXABLE,SALE_PRICE,SALE_DATE",
           "Thurston County parcels", build_thurston),
    county("Yakima County", "https://maps.yakimacounty.us/server/rest/services/Assessor/Taxlots/MapServer/2",
           (46.04, 47.089, -121.524, -119.865),
           "ORG_NAME,LAST_NAME,FIRST_NAME,MIDDLE_NAME,ASSESSOR_N,SITUS_ADDR,SITUS_CITY,ACRES,MKT_LAND,MKT_IMPVT,TAX_YEAR",
           "Yakima County Assessor taxlots", build_yakima),
    county("Whatcom County",
           "https://wcgis.whatcomcounty.us/arcgis/rest/services/EnterprisePublishing/WhatcomCo_Property/MapServer/2",
           (48.625, 49.003, -123.323, -120.655),
           ("title_owner_name,geo_id,situs_num,situs_street_prefix,situs_street,situs_city,legal_acreage,"
            "property_use_description,market,market_land_val,market_improvement_val,taxable_val_total"),
           "Whatcom County Assessor tax parcels", build_whatcom),
    county("Benton County", "https://services7.arcgis.com/NURlY7V8UHl6XumF/arcgis/rest/services/Parcels_and_Assess/FeatureServer/0",
           (45.836, 46.728, -119.877, -118.941),
           "owner_name,Parcel_ID,situs_address,legal_acres,appraised_val,LandVal,imprv_val",
           "Benton County parcels and assessment", build_benton),
    county("Skagit County", "https://geo.skagitcountywa.gov/server/rest/services/Assessor/PropertyMap/MapServer/5",
           (48.295, 48.658, -122.765, -120.686),
           ("OwnerName,PARCELID,SitusStNo,SitusStName,SitusCSZ,Acres,TotalMktValue,BuildingValue,AssessedValue,"
            "TaxableValue,TaxYear,SalePrice,SaleDate"),
           "Skagit County Assessor tax parcels", build_skagit),
    county("Grant County", "https://services2.arcgis.com/hQZvdtFxRzJpMtdS/arcgis/rest/services/Parcel_Owner_Names/FeatureServer/0",
           (46.625, 47.963, -120.043, -118.972), "OwnerName,PARCEL",
           "Grant County parcel owner names", build_grant, GRANT_NOTE, where="IsPrimary = 'Yes'"),
    county("Island County", "https://services6.arcgis.com/Q2crTJYujvn27IJC/arcgis/rest/services/Parcels/FeatureServer/0",
           (47.828, 48.418, -122.864, -122.328),
           ("taxpayer,ParcelNo,physical_addr,physical_addr_city,legal_acreage,GIS_Acres,market_value,land_value,"
            "improvement_value,assessed_value,appraisal_year"),
           "Island County Assessor parcels", build_island, TAXPAYER_NOTE),
    county("Chelan County",
           "https://services1.arcgis.com/yRJwhpord26CsXKm/arcgis/rest/services/Public_Assessor_Information/FeatureServer/0",
           (47.26, 48.551, -121.181, -119.859),
           ("sde_CHELAN_PACS_TABLE_Owner_Nam,sde_CHELAN_PACS_TABLE_Geo_ID,sde_CHELAN_PACS_TABLE_Acres,"
            "sde_CHELAN_PACS_TABLE_Site_Addr,SG_Address,pulldate"),
           "Chelan County assessor information, via the City of Wenatchee", build_chelan, CHELAN_NOTE),
    county("Clallam County", "https://services8.arcgis.com/noCZ2SM2C0rVag8y/arcgis/rest/services/Parcels_agol/FeatureServer/4",
           (47.866, 48.5, -124.849, -122.896),
           "OWNER,PNUM,SITUS_ADDR,SITUS_DIR,SITUS_RD,SITUS_EXT,SITUS_CITY,ACRES_GIS,MKT_VALUE,VALUE_LAND,VALUE_IMPR",
           "Clallam County parcels", build_clallam, CLALLAM_NOTE),
    county("Mason County", "https://services2.arcgis.com/jJDDJN0XbP5tQU8H/arcgis/rest/services/Public_Map_Viewer/FeatureServer/18",
           (47.082, 47.608, -123.507, -122.8),
           "LAST_NAME,FIRST_NAME,PIN,SITUS_ADDR,TOT_ACRES,MARKET_VAL,MARKET_LV,MARKET_BV,ASSESS_VAL",
           "Mason County public map viewer parcels", build_mason, MASON_NOTE),
    county("Walla Walla County", "https://services8.arcgis.com/COL6rRPkF9w28VGX/arcgis/rest/services/Tax_Parcels/FeatureServer/0",
           (45.999, 46.607, -119.042, -117.991),
           "py_owner_name,geo_id,full_situs,legal_acreage,market,appraised_val,prop_val_yr",
           "Walla Walla County tax parcels", build_walla_walla),
    county("Kittitas County", "https://services.arcgis.com/eSnyVpqwqWBADfzp/arcgis/rest/services/Final_Assessment_Layer/FeatureServer/0",
           (46.736, 47.598, -121.466, -119.925), "t2_Owner,t2_parcelNumber,PARCELID",
           "Kittitas County water bank assessment layer", build_kittitas, KITTITAS_NOTE),
    county("Pend Oreille County",
           "https://services1.arcgis.com/o3wuEYcU5N00WpI1/arcgis/rest/services/PendOreilleCountyParcels/FeatureServer/0",
           (48.045, 49.001, -117.63, -117.032),
           ("ownr_nm,geo_id,situs_num,situs_pref,situs_st,situs_sufi,situs_city,legal_ac,gis_acreage,market,lnd_mkt_vl,"
            "imprv_val,prop_val_y,sl_price,sl_dt"),
           "Pend Oreille County parcels", build_pend_oreille),
    county("Skamania County", "https://services3.arcgis.com/uKh72TYBlxpm42Cm/arcgis/rest/services/Parcel/FeatureServer/0",
           (45.548, 46.389, -122.251, -121.514),
           "OwnerLast,OwnerFirst,PARCEL_ID,Situs,DeedAcres,GIS_Acre,MrkTotVal,MrkLndVal,MrkImpVal,AssTotVal",
           "Skamania County parcels", build_skamania),
    county("Lincoln County, Washington", "https://services3.arcgis.com/caAn57sZq4ktyly4/arcgis/rest/services/Parcel/FeatureServer/0",
           (47.26, 47.958, -118.98, -117.819), "TitleOwner,ParcelNum,Situs",
           "Lincoln County, Washington, parcels", build_lincoln_wa, LINCOLN_WA_NOTE),
    county("King County",
           "https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/2",
           (47.084, 47.781, -122.542, -121.065), "PIN,ADDR_FULL,CTYNAME,KCA_ACRES,APPRLNDVAL,APPR_IMPR",
           "King County parcels, publicly owned lands, and sales in the last three years", build_king, KING_NOTE,
           roll=False, join_key="PIN", join_pattern=r"\d{10}", joins=[
               {"url": "https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/7",
                "key": "PIN", "fields": "KCTP_NAME", "prefix": "pub_"},
               {"url": "https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/3",
                "key": "PIN", "fields": "buyername,SaleDate,SalePrice", "prefix": "sale_",
                "order": "SaleDate DESC"},
           ]),
    county("Los Altos Hills fire district, Santa Clara County",
           "https://services8.arcgis.com/i3jpfo53l6Z3lemr/arcgis/rest/services/ParcelsFS/FeatureServer/0",
           (37.243, 37.445, -122.266, -122.052),
           ("ASSESSEE,IN_CARE_OF_NAME,APN,SITUS_HOUSE_NBR,SITUS_STREET_DIR,SITUS_STREET_NAM,SITUS_STREET_TYP,"
            "SITUS_CITY_NAME,PARCEL_IN_ACRES,LAND,IMPROVEMENT,LTST_TRANSFER_DT"),
           "Los Altos Hills County Fire District parcels, with the Santa Clara County assessor roll",
           santa_clara_builder("Los Altos Hills fire district"),
           SANTA_CLARA_NOTE.format(town="the Los Altos Hills County Fire District",
                                   area="the fire district: Los Altos Hills and the hills around it")),
    county("Los Gatos area, Santa Clara County",
           "https://services3.arcgis.com/JAU7IM34hqT9y9ew/arcgis/rest/services/Parcels/FeatureServer/0",
           (37.155, 37.27, -122.026, -121.869),
           ("ASSESSEE,IN_CARE_OF_NAME,APN,SITUS_HOUSE_NBR,SITUS_STREET_DIR,SITUS_STREET_NAM,SITUS_STREET_TYP,"
            "SITUS_CITY_NAME,LAND,IMPROVEMENT"),
           "Town of Los Gatos parcels, with the Santa Clara County assessor roll",
           santa_clara_builder("Los Gatos area"),
           SANTA_CLARA_NOTE.format(town="the Town of Los Gatos", area="Los Gatos and the land around it")),
    county("San Diego County", "https://gis-public.sandiegocounty.gov/arcgis/rest/services/PDS/PDS_Layers/MapServer/0",
           (32.529, 33.506, -117.612, -116.08),
           ("OWN_NAME1,OWN_NAME2,OWN_NAME3,APN,SITUS_ADDRESS,SITUS_PRE_DIR,SITUS_STREET,SITUS_SUFFIX,SITUS_POST_DIR,"
            "SITUS_COMMUNITY,ACREAGE,ASR_TOTAL,ASR_LAND,ASR_IMPR"),
           "San Diego County Planning and Development Services, assessor parcels", build_san_diego, SAN_DIEGO_NOTE),
    county("San Bernardino County",
           "https://services.arcgis.com/aA3snZwJfFkVyDuP/arcgis/rest/services/Accela_Master_pp/FeatureServer/0",
           (33.871, 35.81, -117.803, -114.131),
           "OWNER_NAME,APN,SITUS_NBR,SITUS_PREDIR,SITUS_NAME,SITUS_TYPE,SITUS_CITY,ACREAGE,LAND_VALUE,IMPR_VALUE",
           "San Bernardino County parcels, permit system layer", build_san_bernardino, SAN_BERNARDINO_NOTE),
    county("El Dorado County", "https://services.arcgis.com/UHg8l1wC48WQyDSO/arcgis/rest/services/2021_Parcel_Layer/FeatureServer/0",
           (38.502, 39.068, -121.142, -119.877), "OWNER_NAME,PRCL_ID,PRCL_ADDR",
           "County of El Dorado, 2022 parcel layer", build_el_dorado, EL_DORADO_NOTE),
    county("Mendocino County", "https://services8.arcgis.com/vVsGmpWOxUEQGPFl/arcgis/rest/services/Assessors_Parcels/FeatureServer/0",
           (38.758, 40.003, -124.135, -122.821), "OWNER,APNFULL,APN,SITUS_ADD,SITUS_CTY,ACRES,LANDV,IMPV",
           "Mendocino County Planning and Building Services, assessor parcels", build_mendocino),
    county("Mariposa County",
           "https://services2.arcgis.com/wEula7SYiezXcdRv/arcgis/rest/services/Mariposa_County_GIS_TylerTech_FEATURE_SERVICE/FeatureServer/0",
           (37.183, 37.905, -120.396, -119.307), "OwnerFull,APN_D,APN,Acres",
           "Mariposa County parcels", build_mariposa, MARIPOSA_NOTE),
    county("Los Angeles County", "https://arcgis.gis.lacounty.gov/arcgis/rest/services/DRP/ESGV_Base_Layers/MapServer/81",
           (33.70, 34.823, -118.952, -117.646),
           ("AIN,OwnerName,OwnerOverflow,SecondOwner,OwnerFullName,SitusFullAddress,Roll_Year,Roll_LandValue,"
            "Roll_ImpValue,LastSaleDate,LastSaleAmount"),
           "LA County Department of Regional Planning, assessor parcels", build_los_angeles, LOS_ANGELES_NOTE),
    county("Contra Costa County",
           "https://gis.sanramon.ca.gov/server/rest/services/Basemaps/Mailing_Parcels_DBView/MapServer/0",
           (37.718, 38.1, -122.43, -121.534), "P_OWNER_NM,APN,Situs_Address",
           "City of San Ramon mailing parcels, Contra Costa County", build_contra_costa, CONTRA_COSTA_NOTE),
    county("Oakland", "https://services.arcgis.com/9tC74aDHuml0x5Yz/arcgis/rest/services/Parcel_join_to_Creek_layer/FeatureServer/0",
           (37.699, 37.886, -122.356, -122.114),
           "OWNER_NAME,APN_GROUND,APN_AIR,FULL_SITUS,SITUSCITY_,ASSESSED_V,LAND,IMPROVEMEN",
           "City of Oakland parcels, 2025 Alameda County roll", build_oakland, OAKLAND_NOTE,
           where="OWNER_NAME IS NOT NULL"),
    svc("Montana", "https://gisservice.mt.gov/ArcGIS/rest/services/msdi_cadastral_map_v1/MapServer/1",
        (44.3, 49.1, -116.1, -104.0),
        "PARCELID,CountyName,OwnerName,GISAcres,PropType,LegalDescriptionShort,TotalValue,TotalLandValue,TotalBuildingValue,"
        "TaxYear",
        "Montana State Library cadastral, parcel layer", build_montana),
    svc("California",
        "https://bz1uwWPKUInZBK94.svcs5.arcgis.com/bz1uwWPKUInZBK94/arcgis/rest/services/CA_Statewide_Parcels_Public_view/FeatureServer/0",
        (32.5, 42.1, -124.5, -114.1), "PARCEL_APN,COUNTYNAME,FullStreetAddress,SITE_CITY",
        "CAL FIRE, California statewide parcels, public view", build_california,
        "The public California file does not include the owner name.", 6414),
    svc("Idaho",
        "https://services1.arcgis.com/CNPdEkvnGl65jCX8/arcgis/rest/services/Public_Idaho_Parcels_/FeatureServer/7",
        (41.9, 49.1, -117.3, -111.0), "PARCEL_ID,County,ASR_ACRES,VAL_TOTAL,VAL_LAND,VAL_IMPVTS",
        "Idaho public parcels", build_idaho,
        "The public Idaho file does not include the owner name, and it only covers some counties."),
    svc("Washington",
        "https://services.arcgis.com/jsIt88o09Q0r1j8h/arcgis/rest/services/Current_Parcels/FeatureServer/0",
        (45.5, 49.1, -124.8, -116.9), "PARCEL_ID_NR,SITUS_ADDRESS,SITUS_CITY_NM,VALUE_LAND,VALUE_BLDG,DATA_LINK",
        "Washington State parcels", build_washington,
        "The public Washington file does not include the owner name."),
    svc("Wyoming",
        "https://services3.arcgis.com/r0iJ85SKZ4zAzz3P/arcgis/rest/services/Wyoming_Parcels_for_2026/FeatureServer/0",
        (40.9, 45.1, -111.1, -104.0), "parcelnb,jurisdicti,actualvalu,assessedva,taxyear",
        "Wyoming parcels for 2026", build_wyoming,
        "The public Wyoming file does not include the owner name."),
    svc("North Carolina", "https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/MapServer/1",
        (33.8, 36.6, -84.4, -75.4), "ownname,siteadd,scity,gisacres,cntyname,parval,parvaltype,landval,improvval,saledate",
        "NC OneMap parcels", build_north_carolina),
    svc("Virginia",
        "https://vginmaps.vdem.virginia.gov/arcgis/rest/services/VA_Base_Layers/VA_Parcels/FeatureServer/0",
        (36.5, 39.5, -83.7, -75.2), "PARCELID",
        "VGIN Virginia parcels", build_virginia,
        "This public extract did not include an owner or a site address."),
    svc("Maryland", "https://mdgeodata.md.gov/imap/rest/services/PlanningCadastre/MD_ParcelBoundaries/MapServer/0",
        (37.9, 39.8, -79.5, -75.0), "PARCEL,ACRES,CITY,NFMTTLVL,NFMLNDVL,NFMIMPVL,CONSIDR1,TRADATE,SDATWEBADR,SDATDATE",
        "Maryland iMAP parcel boundaries", build_maryland, MD_NOTE),
    svc("New York",
        "https://services6.arcgis.com/EbVsqZ18sv1kVJ3k/arcgis/rest/services/NYS_Tax_Parcels_Public/FeatureServer/1",
        (40.5, 45.1, -79.8, -71.8), "PRIMARY_OWNER,PARCEL_ADDR,COUNTY_NAME,MUNI_NAME,ACRES,TOTAL_AV,LAND_AV,FULL_MARKET_VAL,ROLL_YR",
        "New York State tax parcels, public", build_new_york),
    svc("Connecticut",
        "https://services3.arcgis.com/3FL1kr7L4LvwA2Kb/arcgis/rest/services/Connecticut_CAMA_and_Parcel_Layer/FeatureServer/0",
        (40.9, 42.1, -73.8, -71.8), ("Owner,Town_Name,Land_Acres,Parcel_ID,Property_City,Assessed_Total,Assessed_Land,Assessed_Building,"
         "Appraised_Land,Appraised_Building,Valuation_Year,Sale_Price,Sale_Date"),
        "Connecticut parcel and CAMA layer", build_connecticut, None, 6434),
    svc("Massachusetts",
        "https://services1.arcgis.com/hGdibHYSPO59RG1h/arcgis/rest/services/Massachusetts_Property_Tax_Parcels/FeatureServer/0",
        (41.2, 42.9, -73.5, -69.9), "OWNER1,SITE_ADDR,CITY,TOTAL_VAL,LAND_VAL,BLDG_VAL,FY,LS_PRICE,LS_DATE",
        "Massachusetts property tax parcels", build_massachusetts),
    svc("Wisconsin",
        "https://services3.arcgis.com/n6uYoouQZW75n5WI/arcgis/rest/services/Wisconsin_Statewide_Parcels_DB/FeatureServer/0",
        (42.4, 47.1, -92.9, -86.8), ("OWNERNME1,SITEADRESS,PLACENAME,DEEDACRES,CONAME,PARCELID,CNTASSDVALUE,LNDVALUE,IMPVALUE,"
         "ESTFMKVALUE,TAXROLLYEAR"),
        "Wisconsin statewide parcels, V12", build_wisconsin),
    svc("Utah",
        "https://services1.arcgis.com/99lidPhWCzftIe9K/arcgis/rest/services/UtahStatewideParcels/FeatureServer/0",
        (37.0, 42.0, -114.05, -109.04), "PARCEL_ID,PARCEL_ADD,PARCEL_CITY,OWN_TYPE,County,ParcelsCur",
        "UGRC Utah statewide parcels", build_utah, UT_NOTE),
    svc("Vermont",
        "https://services1.arcgis.com/BkFxaEFNwHqX3tAw/arcgis/rest/services/FS_VCGI_OPENDATA_Cadastral_VTPARCELS_poly_standardized_parcels_SP_v1/FeatureServer/0",
        (42.72, 45.02, -73.44, -71.46), "SPAN,TOWN,TNAME,OWNER1,E911ADDR,ACRESGL,GLYEAR,MATCHSTAT,REAL_FLV,LAND_LV,IMPRV_LV",
        "VCGI Vermont standardized parcels with the grand list", build_vermont),
    svc("New Jersey", "https://maps.nj.gov/arcgis/rest/services/Framework/Cadastral/MapServer/0",
        (38.92, 41.36, -75.56, -73.89), ("PAMS_PIN,PROP_LOC,MUN_NAME,COUNTY,CALC_ACRE,OWNER_NAME,NET_VALUE,LAND_VAL,IMPRVT_VAL,SALE_PRICE,"
         "DEED_DATE"),
        "NJGIN parcels with MOD-IV tax list attributes", build_new_jersey),
    svc("Florida",
        "https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/Florida_Statewide_Cadastral/FeatureServer/0",
        (24.4, 31.0, -87.64, -79.97), ("PARCEL_ID,OWN_NAME,PHY_ADDR1,PHY_CITY,LND_SQFOOT,ASMNT_YR,JV,AV_SD,TV_SD,LND_VAL,SALE_PRC1,SALE_YR1,"
         "SALE_MO1"),
        "Florida Department of Revenue statewide cadastral, via the Florida Geographic Information Office",
        build_florida, None, None, False),
    svc("Ohio", "https://gis.ohiodnr.gov/arcgis/rest/services/OIT_Services/odnr_landbase/MapServer/4",
        (38.4, 42.0, -84.82, -80.51), "OWNER1,PIN,COUNTY,ASSR_ACRES,CurrentTo",
        "Ohio Department of Natural Resources, statewide parcels", build_ohio),
    svc("North Dakota",
        "https://services1.arcgis.com/GOcSXpzwBHyk2nog/arcgis/rest/services/NDGISHUB_Parcels/FeatureServer/0",
        (45.93, 49.0, -104.05, -96.55),
        "UniqueGISID,CountyName,Ownership,CalculatedAcres,Section,Township,Range",
        "NDGISHub statewide parcels", build_north_dakota, ND_NOTE),
    svc("Minnesota",
        "https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mngeo/plan_parcels_open/FeatureServer/0",
        (43.49, 49.39, -97.24, -89.48),
        ("county_pin,co_name,ctu_name,owner_name,acres_poly,anumber,st_pre_dir,st_name,st_pos_typ,st_pos_dir,"
         "emv_total,emv_land,emv_bldg,tax_capac,mkt_year,sale_value,sale_date"),
        "MnGeo parcels compiled from opt-in open data counties", build_minnesota, MN_NOTE, None, False),
    svc("Indiana",
        "https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0",
        (37.77, 41.77, -88.1, -84.78), "parcel_id,prop_add,prop_city,source_originator",
        "IndianaMap parcel boundaries, current", build_indiana, IN_NOTE),
    svc("Tennessee",
        "https://services1.arcgis.com/YuVBSS7Y1of2Qud1/arcgis/rest/services/Tennessee_Property_Boundaries_Public_Use/FeatureServer/0",
        (34.98, 36.68, -90.31, -81.64), "OWNER,ADDRESS,COUNTY_NAME,DEEDAC,PARCELID",
        "Tennessee property boundaries, public use", build_tennessee, TN_NOTE),
    svc("Arkansas", "https://gis.arkansas.gov/arcgis/rest/services/FEATURESERVICES/Planning_Cadastre/FeatureServer/6",
        (33.0, 36.5, -94.62, -89.64), "ownername,parcelid,county,adrlabel,adrcity,totalvalue,landvalue,impvalue,assessvalue,camadate",
        "Arkansas GIS Office parcel polygons", build_arkansas),
    svc("Texas",
        "https://feature.geographic.texas.gov/arcgis/rest/services/Parcels/stratmap_land_parcels_48_most_recent/MapServer/0",
        (25.83, 36.5, -106.65, -93.5),
        "OWNER_NAME,PROP_ID,COUNTY,SITUS_NUM,SITUS_STRE,SITUS_ST_1,SITUS_ST_2,SITUS_CITY,SOURCE,TAX_YEAR",
        "TxGIO StratMap land parcels, most recent", build_texas, TX_NOTE, None, True, True),
    svc("West Virginia", "https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels/MapServer/0",
        (37.197, 40.644, -82.65, -77.715), "FullOwnerName,OWNER1,FullPhysicalAddress,GISPID,CALC_ACRE,FullLegalDescription",
        "West Virginia statewide parcels, WV GIS Technical Center", build_west_virginia, WV_NOTE),
    svc("Mississippi West", "https://gis.mississippi.edu/server/rest/services/Cadastral/MS_Parcels_August_2024/MapServer/1",
        (30.99, 35.0, -91.71, -89.36), "OWNNAME,PARNO,SITEADD,SCITY,CNTYNAME,GISACRES,TOTVAL,LANDVAL,IMPVAL1,TAXYEAR",
        "MARIS and MDEQ Mississippi parcels, August 2024, west layer", build_mississippi, MS_NOTE,
        limit=False),
    svc("Mississippi East", "https://gis.mississippi.edu/server/rest/services/Cadastral/MS_Parcels_August_2024/MapServer/2",
        (30.17, 35.005, -90.0, -88.09), "OWNNAME,PARNO,SITEADD,SCITY,CNTYNAME,GISACRES,TOTVAL,LANDVAL,IMPVAL1,TAXYEAR",
        "MARIS and MDEQ Mississippi parcels, August 2024, east layer", build_mississippi, MS_NOTE,
        limit=False, envelope_first=True),
    svc("Delaware", "https://enterprise.firstmap.delaware.gov/arcgis/rest/services/PlanningCadastre/DE_StateParcels/FeatureServer/0",
        (38.446, 39.845, -75.794, -74.979), "PIN,COUNTY,ACRES,UPDATED",
        "FirstMap Delaware state parcels", build_delaware, DE_NOTE),
    svc("New Hampshire", "https://nhgeodata.unh.edu/nhgeodata/rest/services/CAD/ParcelMosaic/MapServer/1",
        (42.692, 45.311, -72.562, -70.57), "NH_GIS_ID,Town,StreetAddress",
        "NH GRANIT parcel mosaic", build_new_hampshire, NH_NOTE),
    svc("Maine", "https://services1.arcgis.com/RbMX0mRVOFNTdLzd/ArcGIS/rest/services/Parcels/FeatureServer/38",
        (42.912, 47.465, -71.089, -66.88), "Parcel_ID",
        "Maine GeoLibrary parcels, organized towns", build_maine, ME_NOTE),
    svc("Pennsylvania", "https://services.pasda.psu.edu/server/rest/services/PA_Parcels/MapServer/1",
        (39.715, 42.521, -80.525, -74.685), "PIN,Source,Date",
        "PASDA Pennsylvania parcels mosaic, Penn State", build_pasda, PA_NOTE),
    svc("Hawaii", "https://geodata.hawaii.gov/arcgis/rest/services/ParcelsZoning/MapServer/25",
        (18.86, 22.25, -160.3, -154.7), "tmk_txt,county,gisacres",
        "Hawaii Statewide GIS Program, statewide tax map keys", build_hawaii, HI_NOTE),
    svc("Anchorage",
        "https://services2.arcgis.com/Ce3DhLRthdwbHlfF/ArcGIS/rest/services/PropertyInformation_Hosted/FeatureServer/0",
        (60.85, 61.48, -150.5, -148.4),
        ("Parcel_ID,Owner_Name,Parcel_Address,Property_Type,Appraised_Total_Value,Appraised_Land_Value,"
         "Appraised_Building_Value,Taxable_Value,Appraisal_Year"),
        "Municipality of Anchorage property information", build_anchorage),
    svc("Fairbanks North Star",
        "https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/9",
        (63.7, 66.0, -149.8, -145.5), "OWNER_LAST,OWNER_FIRS,ACRES,PAN,PRIMARY_US,TOTAL,LAND,IMPROVEMEN,TAX_YEAR",
        "Alaska DNR open data, Fairbanks North Star borough parcels, archive",
        build_fairbanks, ARCHIVE_NOTE, 3338),
    svc("Juneau",
        "https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/3",
        (57.9, 58.7, -135.3, -133.7), "OWNERS,TAX_ID,SITE_ADDRS,PRC_ACRES,AE_CAMAVAL,AE_LANDVAL,AE_BLDGVAL,AE_TAXYR",
        "Alaska DNR open data, Juneau parcels, archive", build_juneau, ARCHIVE_NOTE, 3338),
    svc("North Slope",
        "https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/8",
        (68.0, 71.6, -166.5, -141.0), "PARCEL_NO,OWNER_TYPE,ACRES,PLANNAME,LEGAL_DESC",
        "Alaska DNR open data, North Slope borough parcels, archive",
        build_north_slope, NORTH_SLOPE_NOTE, 3338),
    svc("Skagway",
        "https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/11",
        (59.30, 59.60, -135.50, -135.05), "OWNER,OWNERSHIP,PARCEL_NUM",
        "Alaska DNR open data, Skagway parcels, archive", build_skagway, ARCHIVE_NOTE, 3338),
    svc("Sitka",
        "https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/10",
        (56.8, 57.4, -135.8, -134.8), "MSPARCELID,MSAREACAC",
        "Alaska DNR open data, Sitka parcels, archive", build_sitka,
        "This public extract does not include the owner name.", 3338),
    svc("British Columbia",
        "https://delivery.maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_cadastre/MapServer/1",
        (48.2, 60.0, -139.2, -114.0),
        "PID,OWNER_TYPE,MUNICIPALITY,PARCEL_CLASS,FEATURE_AREA_SQM",
        "ParcelMap BC, public parcel polygons", build_british_columbia, BC_NOTE, 3005),
    svc("Saskatchewan", "https://geis.tsask.ca/arcgis/rest/services/GEIS/MapServer/3",
        (49.0, 60.0, -110.05, -101.4), "PPID,LLD,OWNPRCLNO",
        "Information Services Corporation surface parcels, via SaskGIS",
        build_saskatchewan, SK_NOTE, 2957),
    svc("Prince Edward Island",
        "https://gis.princeedwardisland.ca/server/rest/services/property_parcels/FeatureServer/0",
        (45.9, 47.07, -64.42, -61.95), "PID,Shape__Area",
        "Government of Prince Edward Island property parcels", build_pei, PEI_NOTE),
    svc("Nova Scotia", "https://data.novascotia.ca/resource/3nka-59nz.json",
        (43.4, 47.05, -66.4, -59.65), "dnr_id,partialown,hectares",
        "Nova Scotia Crown land, open data under the Open Government Licence - Nova Scotia", build_ns_crown, NS_NOTE,
        socrata=True, miss=NS_MISS, roll=False),
    svc("New Brunswick", "https://geonb.snb.ca/arcgis/rest/services/GeoNB_SNB_Parcels/MapServer/0",
        (44.55, 48.1, -69.06, -63.75), "PID,COUNTY,Titles_Status",
        "GeoNB, Service New Brunswick parcels", build_new_brunswick, NB_NOTE),
]


def o(owner_field, value_field=None, date_field=None, mail=None, like=True, by_address=True):
    """like=False for a server that must not be asked with LIKE: the owner page then asks for a range of names.
    by_address=False for a file too slow to search by mailing address (the query runs past the timeout): its
    address still gives the tax-bill state, but no same-address guess is made."""
    out = {"owner_field": owner_field, "value_field": value_field, "date_field": date_field, "mail": mail}
    if not like:
        out["like"] = False
    if not by_address:
        out["by_address"] = False
    return out


# For the owner page: the column that holds the owner as the file writes it, the roll value (one column, or
# several to add up), the purchase date (one column, or year and month columns), and the mailing address
# columns (street, city, state). A street given as several columns takes the last one filled in (care-of and
# co-owner lines come first); a city given as several takes the first. With no state column, or a blank one,
# the state is read from the end of the city line, or of a street line that holds the whole address. The mailing
# address is used on the server only, to find other organisations at the same address. It never reaches the
# browser. A file left out here, or one whose owner is spread over several columns, gets no list.
OWNER_FIELDS = {
    "Maricopa County": o("OWNER_NAME", "FCV_CUR", "SALE_DATE", ("MAIL_ADDR1", "MAIL_CITY", "MAIL_STATE")),
    "Detroit": o("taxpayer_1", "amt_assessed_value", "sale_date", ("taxpayer_address", "taxpayer_city", "taxpayer_state"),
                 by_address=False),
    "Macomb County": o("ownername1"),
    "Philadelphia": o("owner1"),
    "Montgomery County, Pennsylvania": o("OWN1", "TOTAL_APPR", "SALE_DATE", ("ADDR1", "ADDR3", None)),
    "Lake County, Illinois": o("taxpayer_name", None, None,
                               ("taxpayer_addr_line_1", "taxpayer_addr_city", "taxpayer_addr_state")),
    "St. Louis City": o("OwnerName", "AsdTotal", None, ("OwnerAddr", "OwnerCity", "OwnerState")),
    "St. Louis County": o("OWNER_NAME", "TOTAPVAL", None, ("OWN_ADD", "OWN_CITY", "OWN_STATE")),
    "Oklahoma County": o("name1", "currentmarket", "RecordedDate", ("mailingaddress1", "city", "state")),
    "Tulsa County": o("Owner", "TotalAcctValue", "SaleDate", ("Address1", "City", "State")),
    "Canadian County": o("owners_name", "total_val", None, ("mail_address", "mail_city", "mail_state")),
    "Sioux Falls": o("OWNNAME1", None, None, ("OWNADDRESS", "OWNCITY", "OWNSTATE")),
    "Scott County, Iowa": o("DeedHold", "TotVal", "SaleDate", ("MailAddr1", "MailAddr3", None)),
    "Atlanta": o("OWNERNME1", "TOT_APPR", None, ("PSTLADDRESS", "PSTLCITY", "PSTLSTATE")),
    "DeKalb County": o("OWNERNME1", "TOTAPR1", None, ("PSTLADDRESS", "PSTLCITY", "PSTLSTATE")),
    "Gwinnett County": o("OWNER1", "TOTVAL1", None, ("MAILADDR", "MAILCITY", "MAILSTAT")),
    "Bernalillo County": o("OWNER", "TOTVALUE", None, ("OWNADD", "OWNCITY", "OWNSTATE")),
    "Doña Ana County": o("OWNERNAME", ("LANDVALUE", "BLDGVALUE"), None, ("MAILADDR1", "CITY", "STATE")),
    "Santa Fe": o("owner_name", ("current_assessed_land", "current_assessed_imp"), None,
                  ("owner_line_1", "owner_city", "owner_state")),
    "Laramie County": o("name1", "totalcostv", None, ("address1", "city", "state")),
    # its firewall answers any LIKE with a 429
    "Marion County": o("FULLOWNERNAME", "ASSESSORYEAR_TOTALAV", None, ("OWNERADDRESS", "OWNERCITY", "OWNERSTATE"),
                       like=False),
    "Cass County": o("Name", None, None, ("MailAddr", "MailCity", "MailState")),
    "Prince William County": o("CAMA_OWNER_CUR", None, "RecordedDate", ("CAMA_ADDRESS2", "CAMA_CITY", "CAMA_STATE")),
    "Snohomish County": o("ownername", "mkttl", None, ("ownerline1", "ownercity", "ownerstate")),
    "Spokane County": o("owner_name", "assessed_amt"),
    "Clark County, outside Battle Ground": o("Owner", "TotProp", None, ("Addrs", "City", "State")),
    "Clark County, inside Battle Ground": o("Owner", "TotProp", None, ("Addrs", "City", "State")),
    "Thurston County": o("OWNER_NAME", "TOTAL_VALUE", "SALE_DATE", ("ADDRESS1", "CITY", "STATE")),
    "Yakima County": o("ORG_NAME", ("MKT_LAND", "MKT_IMPVT"), None, ("MAILING_AD", "MAILING_CI", "MAILING_STATE")),
    "Whatcom County": o("title_owner_name", "market", None,
                        (("title_owner_line1", "title_owner_line2", "title_owner_line3"), "title_owner_city",
                         "title_owner_state")),
    "Benton County": o("owner_name", "appraised_val", None, ("owner_address", None, None)),
    "Skagit County": o("OwnerName", "TotalMktValue", "SaleDate",
                       (("OwnerAdd1", "OwnerAdd2", "OwnerAdd3"), "OwnerCity", "OwnerState")),
    "Grant County": o("OwnerName", None, None, (("Address1", "Address2"), "City", "State")),
    "Island County": o("taxpayer", "market_value", None, ("mailing_addr1", "mailing_addr_city", "mailing_addr_state")),
    "Chelan County": o("sde_CHELAN_PACS_TABLE_Owner_Nam", None, None,
                       (("sde_CHELAN_PACS_TABLE_Address_1", "sde_CHELAN_PACS_TABLE_Address_2",
                         "sde_CHELAN_PACS_TABLE_Address_3"), "sde_CHELAN_PACS_TABLE_City",
                        "sde_CHELAN_PACS_TABLE_State")),
    "Clallam County": o("OWNER", "MKT_VALUE", None, ("OWN_ADDR1", "OWN_CITY", "OWN_STATE")),
    "Walla Walla County": o("py_owner_name", "market", "deed_book_dt",
                            (("py_addr_line1", "py_addr_line2", "py_addr_line3"), "py_addr_city", "py_addr_state")),
    "Kittitas County": o("t2_Owner"),
    "Pend Oreille County": o("ownr_nm", "market", "sl_dt",
                             (("addr_line1", "addr_line2", "addr_line3"), "addr_city", "addr_state")),
    "Lincoln County, Washington": o("TitleOwner", None, None, ("Address1", "CityM", "StateM")),
    "Los Altos Hills fire district, Santa Clara County": o(
        "ASSESSEE", ("LAND", "IMPROVEMENT"), "LTST_TRANSFER_DT", ("MAILING_ADDRESS", "MAILCITY", "MAILSTATE")),
    "Los Gatos area, Santa Clara County": o(
        "ASSESSEE", ("LAND", "IMPROVEMENT"), None, ("MAILING_ADDRESS", "MAILCITY", "MAILSTATE")),
    "San Diego County": o("OWN_NAME1", "ASR_TOTAL", None, ("OWN_ADDR1", "OWN_ADDR2", None)),
    "San Bernardino County": o("OWNER_NAME", ("LAND_VALUE", "IMPR_VALUE"), None,
                               ("OWNER_ADDRESS", "OWNER_CTYSTZIP", None)),
    "El Dorado County": o("OWNER_NAME", None, None, ("MAIL_ADDR1", "MAIL_ADDR2", None)),
    "Mendocino County": o("OWNER", ("LANDV", "IMPV"), "TRANS_DATE", ("ADDRESS", "CITY", "STATE")),
    "Mariposa County": o("OwnerFull", None, None, ("AddressStreet", "AddressCity", "AddressState")),
    "Los Angeles County": o("OwnerFullName", ("Roll_LandValue", "Roll_ImpValue"), "LastSaleDate",
                            ("MailAddress", "MailCity", None)),
    "Contra Costa County": o("P_OWNER_NM", None, None, ("Mail_Address", "Mail_City_State", None)),
    "Oakland": o("OWNER_NAME", "ASSESSED_V", None, ("MAILING__2", "MAILING__4", None)),
    "Montana": o("OwnerName", "TotalValue", None, ("OwnerAddress1", "OwnerCity", "OwnerState")),
    "North Carolina": o("ownname", "parval", "saledate", ("mailadd", "mcity", "mstate")),
    "New York": o("PRIMARY_OWNER", "FULL_MARKET_VAL", None, ("MAIL_ADDR", "MAIL_CITY", "MAIL_STATE")),
    "Connecticut": o("Owner", "Assessed_Total", "Sale_Date", ("Mailing_Address", "Mailing_City", "Mailing_State")),
    "Massachusetts": o("OWNER1", "TOTAL_VAL", "LS_DATE", ("OWN_ADDR", "OWN_CITY", "OWN_STATE"), by_address=False),
    "Wisconsin": o("OWNERNME1", "ESTFMKVALUE", None, ("PSTLADRESS", None, None)),
    "Vermont": o("OWNER1", "REAL_FLV", None, ("ADDRGL1", "CITYGL", "STGL")),
    "New Jersey": o("OWNER_NAME", "NET_VALUE", "DEED_DATE", ("ST_ADDRESS", "CITY_STATE", None)),
    "Florida": o("OWN_NAME", "JV", ("SALE_YR1", "SALE_MO1"), ("OWN_ADDR1", "OWN_CITY", "OWN_STATE"),
                 by_address=False),
    "Ohio": o("OWNER1"),
    "Minnesota": o("owner_name", "emv_total", "sale_date",
                   ("own_add_l1", ("own_add_l2", "own_add_l3"), None)),
    "Tennessee": o("OWNER"),
    "Arkansas": o("ownername", "totalvalue"),
    "Texas": o("OWNER_NAME"),
    "West Virginia": o("FullOwnerName", None, None, ("FullOwnerAddress", None, None)),
    "Mississippi West": o("OWNNAME", "TOTVAL", "DEEDDATE", ("MAILADD1", "MCITY1", "MSTATE1"), by_address=False),
    "Mississippi East": o("OWNNAME", "TOTVAL", "DEEDDATE", ("MAILADD1", "MCITY1", "MSTATE1"), by_address=False),
    "Anchorage": o("Owner_Name", "Appraised_Total_Value", "Deed_Date", ("Owner_Address", "Owner_City", "Owner_State")),
    "Juneau": o("OWNERS", "AE_CAMAVAL", None, ("MAIL_ADDRS", None, None)),
    "Skagway": o("OWNER", None, None, ("ADDRESS", None, None)),
}
# Owner files with no mailing address of the owner, each with the reason. The owner page then makes no
# same-address guess and takes the tax-bill state from nowhere (the land's state is still used).
NO_MAIL = {
    "Macomb County": "its only address columns are the site address",
    "Philadelphia": "the water department file carries the site address only",
    "Spokane County": "the layer has no owner or taxpayer address columns",
    "Kittitas County": "the layer carries the owner's name and nothing else",
    "Ohio": "the statewide layer carries owner names and parcel ids only",
    "Tennessee": "its ADDRESS column is the site address",
    "Arkansas": "its adr columns are the site address",
}
for _s in SERVICES:
    if _s["name"] in OWNER_FIELDS and not _s["identify"] and not _s["socrata"]:
        _s.update(OWNER_FIELDS[_s["name"]])
SERVICE_BY_ID = {_s["id"]: _s for _s in SERVICES}


def matching_services(lat, lon, services=None):
    """The files whose box holds the point. County and city files come before statewide ones, else list order."""
    hits = [s for s in (SERVICES if services is None else services)
            if s["box"][0] <= lat <= s["box"][1] and s["box"][2] <= lon <= s["box"][3]]
    return sorted(hits, key=lambda s: 0 if s.get("level") == "county" else 1)


def in_alaska(lat, lon):
    """West of the 141st meridian, plus the panhandle where a box stays clear of British Columbia."""
    if 51.0 <= lat <= 71.6 and -180.0 <= lon <= -141.0:
        return True
    if 51.0 <= lat <= 54.8 and 170.0 <= lon <= 180.0:
        return True
    if 54.6 <= lat <= 56.4 and -141.0 < lon <= -131.2:
        return True
    return 56.4 < lat <= 60.3 and -141.0 < lon <= -132.2


def in_canada(lat, lon):
    """North of the 49th parallel, and the Maritimes. The Great Lakes border is left out."""
    if in_alaska(lat, lon):
        return False
    if 54.5 <= lat <= 60.5 and -141.0 < lon <= -129.5:
        return False
    if 49.02 <= lat <= 83.2 and -141.0 < lon <= -96.5:
        return True
    if 49.25 <= lat <= 83.2 and -96.5 < lon <= -52.0:
        return True
    return 43.5 <= lat <= 52.0 and -66.7 <= lon <= -52.0


def in_eastern_canada(lat, lon):
    """Ottawa, Montreal, Quebec City, and the Gaspe. A rough line keeps Vermont, New Hampshire, and Maine out."""
    if not (45.1 <= lat <= 52.0 and -79.5 <= lon <= -64.5):
        return False
    border = 45.1 if lon <= -71.5 else min(47.5, 45.1 + (lon + 71.5))
    return lat >= border


def in_hawaii(lat, lon):
    return 18.8 <= lat <= 22.3 and -160.3 <= lon <= -154.7


def in_lower_48(lat, lon):
    """The states already on the map, minus boxes that also cover Canada or northern Mexico."""
    if not (24.5 <= lat <= 49.4 and -125.0 <= lon <= -66.9):
        return False
    if 41.6 <= lat < 49.25 and -89.0 <= lon <= -52.0:
        return False
    if lat < 31.5 and lon < -106.0:
        return False
    if lat < 25.9:
        return False
    return True


def ownership_gap(lat, lon):
    """Why this click has no owner. A rectangle is not a border, so mixed edges stay general."""
    if in_alaska(lat, lon):
        return (
            "The statewide Alaska compilation now requires a token, so it is not used. "
            "Anchorage publishes the owner. "
            "Archived extracts cover Fairbanks, Juneau, and Skagway, and they name the owner. "
            "The North Slope archive names an owner type. "
            "The Sitka archive names a parcel and no owner. "
            "Most of the unorganized borough has no parcel in a free file."
        )
    if in_canada(lat, lon) or in_eastern_canada(lat, lon):
        return (
            "Canada has no national owner file. "
            "British Columbia names an owner type. "
            "Saskatchewan identifies the parcel and does not name the owner. "
            "New Brunswick and Prince Edward Island identify the parcel by PID and do not name the owner. "
            "Nova Scotia's parcel map is under a restricted, paid licence, so only the open Crown land file is used. "
            "Ontario, Quebec, Manitoba, and Alberta have no free owner data. "
            "Quebec's open cadastre gives a lot number and keeps the owner in the paid land register."
        )
    if in_hawaii(lat, lon):
        return (
            "This point is outside the Hawaii parcel files connected here. "
            "Those give the tax map key and do not name the owner. The brief does not invent an owner."
        )
    if in_lower_48(lat, lon):
        return (
            "No free ownership file is connected for this state or county. "
            "Some states publish the owner. "
            "Some, like California, publish the parcel and leave the name out. "
            "Some keep the roll at the county, and only some counties are connected. "
            "Colorado and Nebraska publish statewide parcel services, but they timed out from where this was built. "
            "This click does not guess, and it does not invent an owner."
        )
    return (
        "No ownership file is connected for this point yet. "
        "Some governments publish the owner. "
        "Some publish the parcel and leave the name out, as California does. "
        "Some publish no free file at all. "
        "This click does not guess, and it does not invent an owner."
    )


async def identify_parcel(client, s, lat, lon):
    """One identify call on a map service layer. Blank and "Null" values come back as None."""
    base, layer = s["url"].rsplit("/", 1)
    d = 0.0005
    r = await client.get(base + "/identify", params={
        "f": "json", "geometry": json.dumps({"x": lon, "y": lat}), "geometryType": "esriGeometryPoint",
        "sr": 4326, "layers": f"all:{layer}", "tolerance": 0, "returnGeometry": "true",
        "maxAllowableOffset": SHAPE_PARAMS["maxAllowableOffset"], "geometryPrecision": 6,
        "mapExtent": f"{lon - d},{lat - d},{lon + d},{lat + d}", "imageDisplay": "400,400,96",
    }, timeout=50)
    r.raise_for_status()
    data = r.json()
    if data.get("error"):
        raise ValueError("service error")
    return [{"attributes": {k: (None if v in ("Null", "") else v) for k, v in (x.get("attributes") or {}).items()},
             "geometry": x.get("geometry")}
            for x in data.get("results") or []]


ENVELOPE_M = 50.0


def ring_contains(ring, x, y):
    """Even-odd test of one ring of [x, y] points."""
    inside = False
    for i in range(len(ring)):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[i - 1][0], ring[i - 1][1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def polygon_contains(rings, lat, lon):
    """Esri rings: outer rings and holes together, so an odd count of crossings means inside."""
    inside = False
    for ring in rings or []:
        if ring_contains(ring, lon, lat):
            inside = not inside
    return inside


def geometry_distance_m(geom, lat, lon):
    """Meters from the point to a polygon's edge, or to a point feature. None without a usable geometry."""
    if not geom:
        return None
    if "x" in geom and "y" in geom:
        return haversine_m(lat, lon, geom["y"], geom["x"])
    best = None
    for ring in geom.get("rings") or []:
        for i in range(len(ring) - 1):
            d = segment_distance_m(lat, lon, ring[i][1], ring[i][0], ring[i + 1][1], ring[i + 1][0])
            if best is None or d < best:
                best = d
    return best


def pick_feature(features, lat, lon):
    """From an envelope answer, the feature that holds the point, else the nearest one.
    Returns (feature, None) for a feature that holds the point, (feature, meters) for the nearest,
    or (None, None) when no feature has a usable geometry."""
    nearest = None
    for f in features or []:
        geom = f.get("geometry") or {}
        if geom.get("rings") and polygon_contains(geom["rings"], lat, lon):
            return f, None
        d = geometry_distance_m(geom, lat, lon)
        if d is not None and d < 1.0:
            return f, None
        if d is not None and (nearest is None or d < nearest[1]):
            nearest = (f, d)
    return nearest if nearest else (None, None)


def envelope_params(lat, lon, s, half_m=ENVELOPE_M):
    dlat = half_m / 111320.0
    dlon = half_m / (111320.0 * max(math.cos(math.radians(lat)), 0.01))
    params = {
        "f": "json",
        "geometry": json.dumps({"xmin": lon - dlon, "ymin": lat - dlat, "xmax": lon + dlon, "ymax": lat + dlat,
                                "spatialReference": {"wkid": 4326}}),
        "geometryType": "esriGeometryEnvelope",
        "inSR": 4326,
        "outSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        **SHAPE_PARAMS,
        "outFields": s["fields"],
    }
    if s["limit"]:
        params["resultRecordCount"] = 50
    if s.get("where"):
        params["where"] = s["where"]
    return params


async def envelope_parcel(client, s, lat, lon, strict=False):
    """The fallback for a server that answers a small box but not a point.
    A failure here leaves the point answer, which was an empty one, as it was.
    strict=True is for a file asked only by envelope: a failure there is a failure of the file."""
    try:
        r = await client.get(s["url"] + "/query", params=envelope_params(lat, lon, s), timeout=50)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError):
        if strict:
            raise
        return []
    if data.get("error"):
        if strict:
            raise ValueError("service error")
        return []
    feature, meters = pick_feature(data.get("features") or [], lat, lon)
    if feature is None:
        return []
    hit = {"attributes": feature.get("attributes") or {}, "geometry": feature.get("geometry")}
    if meters is not None:
        hit["nearest_m"] = meters
    return [hit]


async def socrata_parcel(client, s, lat, lon):
    r = await client.get(s["url"], params={
        "$where": f"intersects(the_geom, 'POINT ({lon} {lat})')", "$select": s["fields"] + ",the_geom", "$limit": 1,
    }, timeout=30)
    r.raise_for_status()
    rows = r.json()
    if not isinstance(rows, list):
        raise ValueError("service error")
    return [{"attributes": row, "geometry": row.pop("the_geom", None)} for row in rows if isinstance(row, dict)]


async def point_parcel(client, s, lat, lon):
    """One point query, sent as a JSON point. Projects first when the service has a wkid,
    else reprojects after a spatial reference error."""
    url = s["url"] + "/query"
    params = None
    if s["wkid"]:
        try:
            pr = await client.get(PROJECT_URL, params={
                "f": "json", "inSR": 4326, "outSR": s["wkid"],
                "geometries": json.dumps({"geometryType": "esriGeometryPoint",
                                          "geometries": [{"x": lon, "y": lat}]}),
            }, timeout=20)
            pr.raise_for_status()
            pt = pr.json()["geometries"][0]
            params = point_params(pt["y"], pt["x"], s["fields"], s["wkid"], shape=True)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            params = None
    if params is None:
        params = point_params(lat, lon, s["fields"], shape=True)
    if s["limit"]:
        params["resultRecordCount"] = 1
    if s.get("where"):
        params["where"] = s["where"]
    r = await client.get(url, params=params, timeout=50)
    r.raise_for_status()
    data = r.json()
    err = data.get("error")
    if err:
        text = json.dumps(err).lower()
        if s["wkid"] and ("srid" in text or "spatial reference" in text):
            wkid = s["wkid"]
            pr = await client.get(PROJECT_URL, params={
                "f": "json", "inSR": 4326, "outSR": wkid,
                "geometries": json.dumps({"geometryType": "esriGeometryPoint",
                                          "geometries": [{"x": lon, "y": lat}]}),
            }, timeout=20)
            pr.raise_for_status()
            pt = pr.json()["geometries"][0]
            params = point_params(pt["y"], pt["x"], s["fields"], wkid, shape=True)
            if s["limit"]:
                params["resultRecordCount"] = 1
            if s.get("where"):
                params["where"] = s["where"]
            r = await client.get(url, params=params, timeout=50)
            r.raise_for_status()
            data = r.json()
            err = data.get("error")
        if err:
            raise ValueError("service error")
    return data.get("features") or []


async def query_parcel(client, s, lat, lon):
    """Features at the point. A point miss on a query layer is tried again with a small envelope,
    and a feature found that way carries nearest_m when it does not hold the point."""
    if s["socrata"]:
        return await socrata_parcel(client, s, lat, lon)
    if s["identify"]:
        return await identify_parcel(client, s, lat, lon)
    if s["envelope_first"]:
        return await envelope_parcel(client, s, lat, lon, strict=True)
    features = await point_parcel(client, s, lat, lon)
    if features:
        return features
    return await envelope_parcel(client, s, lat, lon)


async def join_layers(client, s, feature):
    """Fills a hit with the first row of each joined layer. A join that fails leaves its fields out."""
    a = feature.setdefault("attributes", {})
    key = clean(a.get(s["join_key"]))
    if not key or not re.fullmatch(s["join_pattern"] or r"[\w-]+", str(key)):
        return

    async def one(j):
        params = {"f": "json", "where": f"{j['key']} = '{key}'", "outFields": j["fields"],
                  "returnGeometry": "false", "resultRecordCount": 1}
        if j.get("order"):
            params["orderByFields"] = j["order"]
        try:
            r = await client.get(j["url"] + "/query", params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError):
            return
        rows = data.get("features") or [] if isinstance(data, dict) else []
        if rows:
            for k, v in (rows[0].get("attributes") or {}).items():
                a[j["prefix"] + k] = v

    await asyncio.gather(*(one(j) for j in s["joins"]))


async def try_service(client, s, lat, lon):
    """("hit", features), ("miss", None), or ("failed", None). Never raises for a service problem."""
    try:
        features = await query_parcel(client, s, lat, lon)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return "failed", None
    if features and s.get("joins"):
        await join_layers(client, s, features[0])
    return ("hit", features) if features else ("miss", None)


def hit_section(s, feature, lat=None, lon=None):
    lines, info = s["build"](feature.get("attributes") or {})
    lines = list(lines)
    info = {"raw_owner": "", **info}
    links = info.pop("links", None)
    meters = feature.get("nearest_m")
    if meters is not None:
        lines.insert(0, f"No parcel in this file holds the exact point. This is the nearest one, {near_dist(meters)} away.")
        info["nearest_m"] = meters
    shape = parcel_shape(feature.get("geometry"), lat, lon)
    if shape:
        info["shape"] = shape
    if info.get("owner") and s["roll"]:
        lines.append("The tax roll can lag a sale. It shows who was assessed, not a title search.")
    if s["note"]:
        lines.append(s["note"])
    info["service"] = s.get("id")
    field = s.get("owner_field")
    info["owner_value"] = clean((feature.get("attributes") or {}).get(field)) if field else None
    return section("holding", "Who holds it", lines, s["source"], "ok", links), info


def empty_from_several(asked):
    """Near a border several statewide boxes hold the point. Name every file asked, since a box is not a border."""
    names = [s["name"] for s in asked]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    lines = [f"No parcel polygon covers this point in the files asked here: {listed}."]
    notes = [s["note"] for s in asked if s["note"]]
    lines += list(dict.fromkeys(notes))
    if not notes:
        lines.append("The rolls are connected. An empty answer means no parcel was drawn here, not that the owner was withheld.")
    return section("holding", "Who holds it", lines, "; ".join(s["source"] for s in asked), "empty")


async def holding(client, lat, lon):
    """County and city files are asked first, then the statewide files, each tier at once.
    Within a tier the first file to answer with a parcel that holds the point wins. A statewide file only
    holds its own state, so a box that spills over a border costs time, not the answer.
    A nearest parcel is used only when no file in either tier holds the point."""
    title = "Who holds it"
    matched = matching_services(lat, lon)
    if not matched:
        return section("holding", title, [ownership_gap(lat, lon)],
                       "No ownership file connected", "empty"), None
    failed, nearest = None, None
    tiers = [[s for s in matched if s.get("level") == "county"], [s for s in matched if s.get("level") != "county"]]
    for tier in tiers:
        if not tier:
            continue

        async def ask(s):
            return s, await try_service(client, s, lat, lon)

        tasks = [asyncio.ensure_future(ask(s)) for s in tier]
        try:
            for done in asyncio.as_completed(tasks):
                s, (status, features) = await done
                if status == "failed":
                    failed = failed or s
                elif status == "hit":
                    f = features[0]
                    if f.get("nearest_m") is None:
                        return hit_section(s, f, lat, lon)
                    if nearest is None or f["nearest_m"] < nearest[1]["nearest_m"] or (
                            f["nearest_m"] == nearest[1]["nearest_m"] and nearest[0] in tier
                            and tier.index(s) < tier.index(nearest[0])):
                        nearest = (s, f)
        finally:
            for task in tasks:
                task.cancel()
    if nearest:
        return hit_section(*nearest, lat, lon)
    bc = next((s for s in matched if s["name"] in (
        "British Columbia", "Saskatchewan", "Prince Edward Island", "Nova Scotia", "New Brunswick")), None)
    if not bc and lat >= 49.02 and -141.0 < lon <= -96.5 and not in_alaska(lat, lon):
        return section("holding", title, [ownership_gap(lat, lon)],
                       "No ownership file connected", "empty"), None
    if failed:
        return section("holding", title, [f"The {failed['name']} roll did not answer."],
                       failed["source"], "error"), None
    statewide = [s for s in matched if s.get("level") != "county"]
    if not bc and len(statewide) > 1:
        return empty_from_several(statewide), None
    first = bc or (statewide or matched)[0]
    if first["miss"]:
        lines = [first["miss"]]
    else:
        lines = [f"No {bc['name']} parcel covers this point." if bc else "No parcel polygon covers this point."]
    if first["note"]:
        lines.append(first["note"])
    else:
        lines.append("The roll is connected. An empty answer means no parcel was drawn here, not that the owner was withheld.")
    if first["name"] == "New York" and 43.15 <= lat <= 44.5 and -79.9 <= lon <= -76.0:
        lines.append(
            "The same rectangle covers the Canadian shore of Lake Ontario. "
            "Ontario keeps the owner off the free map, and no Ontario file is connected."
        )
    return section("holding", title, lines, first["source"], "empty"), None


# ---------- land ----------

async def land(client, lat, lon):
    title, source = "What kind of land", "USGS PAD-US 4.1, fee layer"
    params = point_params(lat, lon, "Unit_Nm,Loc_Nm,Mang_Name,Des_Tp,GAP_Sts,Pub_Access")
    try:
        r = await client.get(PAD_URL, params=params, timeout=25)
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise ValueError("service error")
        features = data.get("features") or []
    except (httpx.HTTPError, ValueError):
        return section("land", title, ["The US public-land inventory did not answer."], source, "error"), None
    if not features:
        if in_lower_48(lat, lon):
            note = "The ground is private, or it is public land the inventory has not drawn yet."
        else:
            note = (
                "This inventory is a United States dataset. "
                "Outside the United States an empty result is expected. "
                "In Alaska or Hawaii, no protected unit was returned for this point."
            )
        return section(
            "land", title,
            ["There is no US public-land record at this point.", note],
            source, "empty",
        ), None

    a = features[0].get("attributes") or {}
    unit = a.get("Unit_Nm") or a.get("Loc_Nm") or "an unnamed unit"
    manager = a.get("Mang_Name") or "an unrecorded manager"
    code = (a.get("Des_Tp") or "").strip()
    designation = DESIGNATIONS.get(code, code)
    gap = str(a.get("GAP_Sts") or "").strip()
    private = code == "PCON" or (manager or "").upper() == "NGO"
    if private:
        lines = [f"This is private conservation land: {unit}, managed by {manager}. It is not a public lot."]
    else:
        lines = [f"This is public land: {unit}, managed by {manager}. It is not a vacant lot."]
    if designation:
        lines.append(f"Designation: {designation}.")
    if gap == "1":
        lines.append("Protection: GAP 1, the strongest. Natural processes are left alone.")
    elif gap == "2":
        lines.append("Protection: GAP 2. Managed for nature, with some disturbance allowed.")
    elif gap == "3":
        lines.append("Protection: GAP 3. Logging or similar use can happen here.")
    elif gap == "4":
        lines.append("Protection: GAP 4. No known conservation mandate.")
    access = (a.get("Pub_Access") or "").strip()
    if access in ACCESS_CODES:
        lines.append(f"Public access: {ACCESS_CODES[access]}.")
    if code == "NP" or gap == "1":
        lines.append("A private cabin is not something you just build here.")
    lines.append("This is the protected-areas fee layer. It does not mark wilderness designations.")
    return section("land", title, lines, source, "ok"), {
        "unit": unit, "manager": manager, "private": private,
    }


# ---------- indigenous land ----------

US_CLASSES = {"1": "tribal land area", "2": "tribal statistical area", "3": "public-domain allotment"}


def in_us_flood_box(lat, lon):
    return (in_lower_48(lat, lon) or in_alaska(lat, lon) or in_hawaii(lat, lon)
            or (41.6 <= lat <= 49.4 and -125 <= lon <= -66.9))


def in_us_tribal_box(lat, lon):
    return in_lower_48(lat, lon) or (41.6 <= lat <= 49.4 and -125 <= lon <= -66.9)


def in_canada_query_box(lat, lon):
    return in_canada(lat, lon) or (41.6 <= lat < 49.3 and -95 <= lon <= -52)


async def query_us_tribal(client, lat, lon):
    params = point_params(lat, lon, "LARNAME,CLASSIFICATION")
    params["resultRecordCount"] = 1
    r = await client.get(BIA_URL, params=params, timeout=25)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise ValueError("service error")
    return data.get("features") or []


async def query_canada_land(client, lat, lon):
    pr = await client.get(PROJECT_URL, params={
        "f": "json", "inSR": 4326, "outSR": 3979,
        "geometries": json.dumps({"geometryType": "esriGeometryPoint",
                                  "geometries": [{"x": lon, "y": lat}]}),
    }, timeout=20)
    pr.raise_for_status()
    pt = pr.json()["geometries"][0]
    params = point_params(pt["y"], pt["x"], "adminAreaNameEng,distributionTypeEng", 3979)
    params["resultRecordCount"] = 1
    r = await client.get(CLSS_URL, params=params, timeout=25)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise ValueError("service error")
    return data.get("features") or []


async def indigenous(client, lat, lon):
    title = "Indigenous land"
    us_q, ca_q = in_us_tribal_box(lat, lon), in_canada_query_box(lat, lon)
    if not us_q and not ca_q:
        if in_alaska(lat, lon) or in_hawaii(lat, lon):
            line = "The tribal-land copy connected here covers the lower 48. Alaska and Hawaii are not in it."
        else:
            line = "No indigenous-land inventory is connected for this country."
        return section("people", title, [line], "No indigenous-land inventory connected", "empty"), None

    us_src = "Bureau of Indian Affairs land-area representation, hosted copy"
    ca_src = "Natural Resources Canada, Aboriginal Lands of Canada legislative boundaries"
    sources = ([us_src] if us_q else []) + ([ca_src] if ca_q else [])
    lines, hits, failures, empties = [], [], 0, []
    if us_q:
        try:
            feats = await query_us_tribal(client, lat, lon)
        except (httpx.HTTPError, ValueError):
            failures += 1
            lines.append("The tribal-land copy did not answer.")
        else:
            if feats:
                a = feats[0].get("attributes") or {}
                name = tc(a.get("LARNAME")) or "an unnamed area"
                raw = str(a.get("CLASSIFICATION") or "").strip()
                kind = US_CLASSES.get(raw, raw or "an unrecorded class")
                hits.append((name, "us"))
                lines.append(f"A tribal land-area record covers this point: {name}.")
                lines.append(f"Class: {kind}.")
                lines.append("This is an inventory of land areas. It is not a title.")
            else:
                empties.append("us")
    if ca_q:
        try:
            feats = await query_canada_land(client, lat, lon)
        except (httpx.HTTPError, ValueError, KeyError, IndexError):
            failures += 1
            lines.append("The Canadian lands service did not answer.")
        else:
            if feats:
                a = feats[0].get("attributes") or {}
                name = tc(a.get("adminAreaNameEng")) or "an unnamed area"
                dist = clean(a.get("distributionTypeEng"))
                hits.append((name, "canada"))
                lines.append(f"A Canadian legislative boundary covers this point: {name}.")
                if dist:
                    lines.append(f"Type: {dist}.")
                lines.append("This is a legislative boundary. It is not a title.")
            else:
                empties.append("canada")
    for kind in empties:
        lines.append("No polygon in this inventory covers the point. "
                     "That is not a finding that the land has no indigenous interest.")
        if kind == "us":
            lines.append("The tribal-land layer is illustrative, and not every tribe has a polygon.")
        else:
            lines.append("The Canadian boundaries are legislative, not a title.")

    if hits:
        status = "ok"
    elif failures:
        status = "error"
    else:
        status = "empty"
    source = " and ".join(sources)
    info = {"name": hits[0][0], "kind": hits[0][1]} if len(hits) == 1 else None
    return section("people", title, lines, source, status), info


# ---------- ground cover ----------

# The service returns raster values, which skip 3 and 6 and run to 11.
COVER_CLASSES = {
    "1": "water", "2": "trees", "4": "flooded vegetation", "5": "crops",
    "7": "built area", "8": "bare ground", "9": "snow or ice", "11": "rangeland",
}


async def cover(client, lat, lon):
    title = "Ground cover"
    source = "Esri, Impact Observatory, and Microsoft, Sentinel-2 10 m land cover, 2023 mosaic"
    params = {
        "f": "json",
        "geometryType": "esriGeometryPoint",
        "geometry": json.dumps({"x": lon, "y": lat, "spatialReference": {"wkid": 4326}}),
        "mosaicRule": json.dumps({"mosaicMethod": "esriMosaicAttribute", "sortField": "Year",
                                  "sortValue": 2023, "ascending": False, "mosaicOperation": "MT_FIRST"}),
        "returnCatalogItems": "false",
        "returnGeometry": "false",
    }
    try:
        r = await client.get(COVER_URL, params=params, timeout=25)
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise ValueError("service error")
        value = str(data["value"]).strip()
    except (httpx.HTTPError, ValueError, KeyError):
        return section("cover", title, ["The ground-cover map did not answer."], source, "error")
    if value.lower() == "nodata":
        lines = ["The 2023 mosaic had no class at this point."]
        status = "empty"
    elif value == "10":
        lines = ["The 2023 pixel here was cloud. Cloud is not a land type, so the map names no ground."]
        status = "empty"
    elif value in COVER_CLASSES:
        lines = [f"The 2023 pixel here is classed as {COVER_CLASSES[value]}."]
        status = "ok"
    else:
        lines = [f"The 2023 pixel here carries code {value}, which is unlisted."]
        status = "ok"
    lines.append("This is one 10 m pixel from 2023, not a survey of what can be built here.")
    return section("cover", title, lines, source, status)


# ---------- flood ----------

FLOOD_COPY_NOTE = (
    "This is a reduced copy of FEMA zones from about October 2022, not the live FEMA service. "
    "It leaves out much of ordinary zone X and open water. An empty result is not a certificate of dry ground."
)


def flood_zone_words(zone):
    z = (zone or "").strip().upper()
    if z in {"A", "AE", "AH", "AO", "AR", "A99"}:
        return f"Zone {z} is a 1 percent annual-chance flood zone."
    if z in {"V", "VE"}:
        return f"Zone {z} is a coastal 1 percent annual-chance zone with waves."
    if z == "X":
        return "Zone X is outside the 1 percent zone in this copy."
    if z == "D":
        return "Zone D means the flood hazard was undetermined."
    return f"Zone {z or 'unrecorded'} is not one this brief translates."


async def flood(client, lat, lon):
    title = "Flood"
    source = "Esri copy of FEMA flood zones, reduced set, about October 2022"
    if not in_us_flood_box(lat, lon):
        return section("flood", title, ["This flood map is a United States copy. It does not cover this country."],
                       source, "empty")
    params = point_params(lat, lon, "FLD_ZONE,ZONE_SUBTY,SFHA_TF")
    params["resultRecordCount"] = 2
    try:
        r = await client.get(FLOOD_URL, params=params, timeout=25)
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise ValueError("service error")
        features = data.get("features") or []
    except (httpx.HTTPError, ValueError):
        return section("flood", title, ["The flood-zone copy did not answer."], source, "error")
    if not features:
        lines = ["No flood zone in this copy covers the point.", FLOOD_COPY_NOTE]
        if not (in_lower_48(lat, lon) or in_alaska(lat, lon) or in_hawaii(lat, lon)):
            lines.append(
                "This rectangle also covers southern Canada. "
                "On that side of the border the United States map does not apply."
            )
        return section("flood", title, lines, source, "empty")
    lines, seen = [], set()
    for f in features:
        a = f.get("attributes") or {}
        zone = str(a.get("FLD_ZONE") or "").strip()
        sub = str(a.get("ZONE_SUBTY") or "").strip()
        sfha = str(a.get("SFHA_TF") or "").strip().upper()
        if (zone, sub, sfha) in seen:
            continue
        seen.add((zone, sub, sfha))
        lines.append(flood_zone_words(zone))
        if sub:
            lines.append(f"Subtype: {sub}.")
        if sfha == "T":
            lines.append("It is inside the special flood hazard area.")
        elif sfha == "F":
            lines.append("It is not flagged as a special flood hazard area.")
    lines.append(FLOOD_COPY_NOTE)
    return section("flood", title, lines, source, "ok")


# ---------- soil ----------

async def soil(client, lat, lon):
    title, source = "Soil", "ISRIC SoilGrids 2.0"
    note = "This is a 250 m model of the top 5 cm, not a pit dug on this spot."
    params = [("lon", lon), ("lat", lat), ("property", "clay"), ("property", "sand"),
              ("property", "silt"), ("property", "phh2o"), ("depth", "0-5cm"), ("value", "mean")]
    try:
        r = await client.get(SOIL_URL, params=params, timeout=30)
        r.raise_for_status()
        layers = r.json()["properties"]["layers"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return section("soil", title, ["The soil model did not answer."], source, "error")
    values = {}
    for layer in layers:
        try:
            d = layer["unit_measure"]["d_factor"] or 1
            mean = layer["depths"][0]["values"]["mean"]
        except (KeyError, IndexError, TypeError):
            continue
        if mean is None:
            continue
        values[layer.get("name")] = mean / d
    lines = [f"{label}: {values[k]:.0f} percent."
             for k, label in (("clay", "Clay"), ("sand", "Sand"), ("silt", "Silt")) if k in values]
    if "phh2o" in values:
        lines.append(f"pH in water: {values['phh2o']:.1f}.")
    if not lines:
        return section("soil", title, ["The soil model has no value for this point.", note], source, "empty")
    return section("soil", title, lines + [note], source, "ok")


# ---------- winter ----------

def frost_free_days(days, mins):
    """Mean frost-free season in days, split at 15 July. None if no year can be computed."""
    years = {}
    for day, lo in zip(days, mins):
        if lo is None:
            continue
        d = date.fromisoformat(day)
        years.setdefault(d.year, []).append((d, lo))
    counts = []
    for year, pts in years.items():
        if all(lo <= 0 for _, lo in pts):
            counts.append(0)
            continue
        if all(lo > 0 for _, lo in pts):
            counts.append((date(year, 12, 31) - date(year, 1, 1)).days + 1)
            continue
        mid = date(year, 7, 15)
        before = [d for d, lo in pts if lo <= 0 and d <= mid]
        after = [d for d, lo in pts if lo <= 0 and d >= mid]
        if not before or not after:
            continue
        counts.append(max(0, (min(after) - max(before)).days - 1))
    if not counts:
        return None
    return round(sum(counts) / len(counts))


async def fetch_winter(client, lat, lon):
    key = (round(lat, 2), round(lon, 2))
    if key in _winter_cache:
        return _winter_cache[key]
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": "2015-01-01", "end_date": "2024-12-31",
        "daily": "temperature_2m_min,temperature_2m_max", "timezone": "auto",
    }
    r = await client.get(ARCHIVE_URL, params=params, timeout=45)
    r.raise_for_status()
    daily = r.json()["daily"]
    mins, maxs = [], []
    for day, lo, hi in zip(daily["time"], daily["temperature_2m_min"], daily["temperature_2m_max"]):
        if day[5:7] != "01":
            continue
        if lo is not None:
            mins.append(lo)
        if hi is not None:
            maxs.append(hi)
    if not mins or not maxs:
        raise ValueError("no January data")
    result = {"night": sum(mins) / len(mins), "day": sum(maxs) / len(maxs), "coldest": min(mins)}
    try:
        result["frost_free"] = frost_free_days(daily["time"], daily["temperature_2m_min"])
    except (ValueError, TypeError):
        result["frost_free"] = None
    if len(_winter_cache) >= _CACHE_LIMIT:
        _winter_cache.clear()
    _winter_cache[key] = result
    return result


async def winter(client, lat, lon):
    title, source = "Winter", "Open-Meteo, ERA5, 2015 through 2024"
    try:
        w = await fetch_winter(client, lat, lon)
    except (httpx.HTTPError, ValueError, KeyError):
        return section("winter", title, ["The winter reading did not come back."], source, "error")
    lines = [
        f"A January night averages {temp(w['night'])}.",
        f"A January afternoon averages {temp(w['day'])}.",
        f"The coldest January night in ten years reached {temp(w['coldest'])}.",
    ]
    if lat < 0:
        lines.append("The frost-free count is measured around 15 July, so it is not computed south of the equator.")
    elif w.get("frost_free") is None:
        lines.append("The frost-free count did not come back.")
    else:
        lines.append(f"The frost-free season averages {w['frost_free']} days.")
        lines.append("The frost-free count uses that same ten-kilometer grid.")
    lines.append(
        "The number is from a weather model on a grid of roughly ten kilometers, "
        "so a cold hollow and the ridge above it can share one reading."
    )
    return section("winter", title, lines, source, "ok")


# ---------- water ----------

WATER_HONESTY = [
    "A line on a map is not water in August.",
    "It is also not a right to take that water.",
    "No sample of water quality is tied to this click, so there is no quality reading here.",
]


async def water(client, lat, lon):
    title, source = "Water", "OpenStreetMap via Overpass"
    query = (
        "[out:json][timeout:20];\n(\n"
        f'  way(around:4000,{lat},{lon})["waterway"];\n'
        f'  node(around:8000,{lat},{lon})["natural"="spring"];\n'
        ");\nout tags geom;"
    )
    try:
        elements = await overpass(client, query)
    except (httpx.HTTPError, ValueError):
        return section("water", title, ["The map servers for water did not answer."] + WATER_HONESTY, source, "error")

    lines = []
    ways = [e for e in elements if e.get("type") == "way"]
    stream = nearest(elements, lat, lon, kind="way")
    if stream:
        d, tags = stream
        name = tags.get("name") or "unnamed"
        kind = tags.get("waterway", "waterway")
        flow = ", marked intermittent" if tags.get("intermittent") == "yes" else ""
        lines.append(f"Nearest mapped waterway: {name}, a {kind}{flow}, {fmt_dist(d)} away.")
        if len(ways) > 1:
            lines.append(f"{len(ways)} mapped waterways sit within 4 km.")
    else:
        lines.append("No waterway is mapped within 4 km.")
    spring = nearest(elements, lat, lon, kind="node")
    if spring:
        d, tags = spring
        lines.append(f"Nearest mapped spring: {tags.get('name') or 'unnamed'}, {fmt_dist(d)} away.")
    else:
        lines.append("No spring is mapped within 8 km.")
    status = "ok" if (stream or spring) else "empty"
    return section("water", title, lines + WATER_HONESTY, source, status)


# ---------- grid ----------

async def grid(client, lat, lon):
    title, source = "Power", "OpenStreetMap via Overpass"
    query = (
        "[out:json][timeout:20];\n"
        f'way(around:20000,{lat},{lon})["power"~"^(line|minor_line)$"];\n'
        "out tags geom;"
    )
    try:
        elements = await overpass(client, query)
    except (httpx.HTTPError, ValueError):
        return section("grid", title, ["The map servers for power lines did not answer."], source, "error")
    best = nearest(elements, lat, lon, kind="way")
    if not best:
        return section("grid", title, [
            "No mapped power line within 20 km.",
            "That is a sign of being off the grid, not proof. Buried distribution lines are often missing from the map.",
        ], source, "empty")
    d, tags = best
    kind = "transmission line" if tags.get("power") == "line" else "distribution line"
    extra = f", {tags['voltage'].split(';')[0]} V" if tags.get("voltage", "").split(";")[0].isdigit() else ""
    return section("grid", title, [
        f"Nearest mapped power line: a {kind}{extra}, {fmt_dist(d)} away.",
        "Buried distribution lines are often missing from the map, so a line may run closer than this.",
    ], source, "ok")


# ---------- access and elevation ----------

async def elevation(client, lat, lon):
    """Return a line about elevation and slope, and the source name."""
    dlat = SLOPE_STEP_M / 111320.0
    dlon = SLOPE_STEP_M / (111320.0 * max(math.cos(math.radians(lat)), 0.01))

    async def epqs():
        r = await client.get(EPQS_URL, params={"x": lon, "y": lat, "units": "Meters", "wkid": 4326}, timeout=12)
        r.raise_for_status()
        value = float(r.json()["value"])
        if value < -1000:
            raise ValueError("no value")
        return value

    async def open_meteo():
        lats = [lat, lat + dlat, lat - dlat, lat, lat]
        lons = [lon, lon, lon, lon + dlon, lon - dlon]
        r = await client.get(
            OM_ELEVATION_URL,
            params={"latitude": ",".join(f"{v:.6f}" for v in lats),
                    "longitude": ",".join(f"{v:.6f}" for v in lons)},
            timeout=12,
        )
        r.raise_for_status()
        values = r.json()["elevation"]
        if len(values) != 5 or any(v is None for v in values):
            raise ValueError("bad elevation")
        return values

    usgs, om = await asyncio.gather(epqs(), open_meteo(), return_exceptions=True)
    if isinstance(usgs, Exception) and isinstance(om, Exception):
        return None, None
    if not isinstance(usgs, Exception):
        height, source = usgs, "USGS 3DEP"
    else:
        height, source = om[0], "Copernicus 90 m"
    text = f"Elevation {height:,.0f} m ({height * 3.28084:,.0f} ft)"
    if not isinstance(om, Exception):
        rise = max(abs(v - om[0]) for v in om[1:])
        text += f", slope about {rise / SLOPE_STEP_M * 100:.0f} percent over {SLOPE_STEP_M:.0f} m"
        text += f". Elevation from {source}; slope from Copernicus 90 m."
    else:
        text += f". Elevation from {source}; slope did not come back."
    return text, source


async def access(client, lat, lon):
    title = "Getting there"
    query = (
        "[out:json][timeout:20];\n"
        f'way(around:8000,{lat},{lon})["highway"]["highway"!="proposed"];\n'
        "out tags geom;"
    )
    elev_task = asyncio.create_task(elevation(client, lat, lon))
    try:
        elements = await overpass(client, query)
        failed = False
    except (httpx.HTTPError, ValueError):
        elements, failed = [], True
    elev_line, elev_source = await elev_task
    source = "OpenStreetMap via Overpass"
    if elev_source:
        source += "; elevation: " + elev_source + " and Copernicus 90 m"
    extra = [elev_line] if elev_line else ["Elevation did not come back."]

    if failed:
        return section("access", title, ["The map servers for roads did not answer."] + extra, source, "error")

    top = nearest(elements, lat, lon, kind="way")
    if not top:
        return section("access", title, [
            "No road on the open map within 8 km.",
            "Forest and private roads are often missing, so absence is not a cliff.",
        ] + extra, source, "empty")

    d, tags = top
    cls = tags.get("highway", "road")
    name = tags.get("name") or "unnamed"
    lines = [f"Nearest mapped way: {name}, class {cls}, {fmt_dist(d)} away."]
    close = nearest(elements, lat, lon, keep=lambda t: t.get("highway") in AT_ROAD_CLASSES, kind="way")
    if close and close[0] <= 150:
        lines.append("You are at a mapped road.")
    elif cls in ROUGH_CLASSES:
        if d > 1000:
            lines.append(f"The nearest way is a {cls}, which is rough. At this distance the approach is a walk, and winter would make it harder.")
        else:
            lines.append(f"The nearest way is a {cls}, which is rough going.")
    else:
        lines.append(f"The nearest mapped road is a {cls} way, so the last stretch is over ground the map does not show.")
    lines.append("Forest and private roads are often missing, so absence is not a cliff.")
    return section("access", title, lines + extra, source, "ok")


# ---------- headline ----------

def parcel_sentence(info):
    """A parcel with no owner in the public file: say what is known, and that."""
    subject = info.get("address") or (f"Parcel {info['parcel']}" if info.get("parcel") else "A parcel polygon")
    place = ""
    if info.get("county"):
        place = f", in {info['county']} County,"
    elif info.get("city"):
        place = f", in {info['city']},"
    return f"{subject}{place} covers this ground, and the public file does not name the owner."


def base_headline(hold_info, land_info, connected=False):
    has_owner = bool(hold_info and hold_info.get("owner"))
    if land_info and land_info.get("private"):
        if has_owner:
            return (
                f"{hold_info['owner']} is on the tax roll. "
                f"A private conservation record also covers this ground: {land_info['unit']}."
            )
        return f"A private conservation record covers this ground: {land_info['unit']}."
    if land_info:
        return f"This ground is public land: {land_info['unit']}, managed by {land_info['manager']}."
    if hold_info and hold_info.get("headline"):
        return hold_info["headline"]
    if hold_info and hold_info.get("nearest_m") is not None:
        away = near_dist(hold_info["nearest_m"])
        if has_owner:
            return (f"No parcel in the file holds this exact point. "
                    f"The nearest one, {away} away, is on the roll under {hold_info['owner']}.")
        return (f"No parcel in the file holds this exact point. "
                f"The nearest one is {away} away, and the public file does not name its owner.")
    if has_owner and is_public_owner(hold_info["raw_owner"]):
        return f"This ground is public land held by {hold_info['owner']}."
    if hold_info and not has_owner:
        return parcel_sentence(hold_info)
    if hold_info:
        parts = [f"{hold_info['owner']} holds this ground"]
        if isinstance(hold_info.get("acres"), (int, float)):
            parts.append(f"{hold_info['acres']:.1f} acres")
        if hold_info.get("type"):
            parts.append(hold_info["type"].lower())
        sentence = ", ".join(parts)
        if hold_info.get("county"):
            sentence += f", in {hold_info['county']} County"
        return sentence + "."
    if connected:
        return "No parcel on the roll answered here, but winter, water, and access still answer."
    return "No ownership file is connected here, but winter, water, and access still answer."


def make_headline(hold_info, land_info, connected=False, ind_info=None):
    base = base_headline(hold_info, land_info, connected)
    if not ind_info:
        return base
    name = ind_info["name"]
    if land_info or hold_info:
        if ind_info["kind"] == "canada":
            return f"{base} A Canadian legislative boundary also names this ground: {name}."
        return f"{base} A tribal land-area record also names this ground: {name}."
    return f"{name} is named on the indigenous-land map. It is not a title."


# ---------- entry ----------

async def safe(coro, id_, title):
    """Last line of defence: a provider bug becomes one error section."""
    try:
        return await coro
    except Exception:
        return section(id_, title, ["This part of the brief failed."], "", "error")


async def build_brief(lat, lon):
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        hold, ld, ind, cov, fld, sol, win, wat, grd, acc = await asyncio.gather(
            safe(holding(client, lat, lon), "holding", "Who holds it"),
            safe(land(client, lat, lon), "land", "What kind of land"),
            safe(indigenous(client, lat, lon), "people", "Indigenous land"),
            safe(cover(client, lat, lon), "cover", "Ground cover"),
            safe(flood(client, lat, lon), "flood", "Flood"),
            safe(soil(client, lat, lon), "soil", "Soil"),
            safe(winter(client, lat, lon), "winter", "Winter"),
            safe(water(client, lat, lon), "water", "Water"),
            safe(grid(client, lat, lon), "grid", "Power"),
            safe(access(client, lat, lon), "access", "Getting there"),
        )
    hold_sec, hold_info = hold if isinstance(hold, tuple) else (hold, None)
    land_sec, land_info = ld if isinstance(ld, tuple) else (ld, None)
    ind_sec, ind_info = ind if isinstance(ind, tuple) else (ind, None)
    shape = hold_info.pop("shape", None) if hold_info else None
    owner_page = False
    if hold_info:
        owner_value = hold_info.pop("owner_value", None)
        hold_info.pop("service", None)
        name = owner_value or hold_info.get("raw_owner")
        if name and hold_info.get("owner"):
            from .owner import person_pages
            from .owner_kind import is_org, page_owner
            owner_page = is_org(page_owner(name)[0]) or person_pages()
    out = {
        "lat": lat,
        "lon": lon,
        "headline": make_headline(hold_info, land_info, bool(matching_services(lat, lon)), ind_info),
        "sections": [hold_sec, land_sec, ind_sec, cov, fld, sol, win, wat, grd, acc],
        "owner_page": owner_page,
    }
    if shape:
        out["parcel"] = {"shape": shape, "nearest": hold_info.get("nearest_m") is not None}
    return out
