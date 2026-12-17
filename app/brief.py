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
PUBLIC_OWNER = re.compile("|".join([
    # federal
    r"\bunited states\b", r"\bu ?s ?a\b", r"\busda\b", r"\bforest service\b", r"\bblm\b",
    r"\bbureau of (land|reclamation|indian)", r"\bnational park", r"\bfish (and |& )?wildlife",
    r"\bfederal government\b", r"\bgeneral services administration\b", r"\bcorps of engineers\b",
    # a state, a commonwealth, and their boards and departments
    r"^(the )?(state|commonwealth) of\b", r"^[a-z ]+ state of$",
    r"\bstate (board|department|dept|commission|agency|land|lands|highway|parks?|forest|university)\b",
    r"\bdep(ar)?t(ment)? of\b", r"\binternal improvement (trust )?fund\b", r"\btiitf\b",
    r"\bboard of regents\b", r"\bgeneral land office\b", r"\bparks (and|&) wildlife\b",
    r"\bmontana (state|dnrc|fish)\b", r"\bdnrc\b",
    # counties, cities, towns, school districts, and public authorities
    r"^(the )?(city|town|village|township|borough|county|parish) of\b", r"^(the )?city and county of\b",
    r"^[a-z .'-]+ (county|parish|township|borough)$", r"\bcounty (board|commission|commissioners)\b",
    r"\bboard of county commissioners\b", r"\bcity corp(oration)?$",
    r"\bschool district\b", r"\bisd\b", r"\bboard of education\b", r"\bschool board\b", r"\bpublic schools\b",
    r"\b(housing|port|transit|airport|turnpike|water|sewer) authority\b", r"\bwater management district\b",
]))
PRIVATE_FORM = re.compile(
    r"\b(llc|l l c|inc|incorporated|corp|corporation|company|lp|llp|ltd|limited|bank|partners|partnership|"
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

def section(id_, title, lines, source, status):
    return {"id": id_, "title": title, "lines": lines, "source": source, "status": status}


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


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


def point_params(lat, lon, out_fields, wkid=4326):
    geometry = {"x": lon, "y": lat, "spatialReference": {"wkid": wkid}}
    return {
        "f": "json",
        "geometry": json.dumps(geometry),
        "geometryType": "esriGeometryPoint",
        "inSR": wkid,
        "spatialRel": "esriSpatialRelIntersects",
        "returnGeometry": "false",
        "outFields": out_fields,
    }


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
            elif re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", v):
                mo, dd, yr = (int(x) for x in v.split("/"))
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


def owner_lines(owner):
    return [f"Owner of record: {owner}."] if owner else []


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


def build_washington(a):
    parcel, addr, city = clean(a.get("PARCEL_ID_NR")), clean(a.get("SITUS_ADDRESS")), tc(a.get("SITUS_CITY_NM"))
    lines = []
    if parcel:
        lines.append(f"Parcel id: {parcel}.")
    if addr:
        lines.append(f"Site address: {join_nonblank(addr, city)}.")
    lines += value_lines([("Market land value", a.get("VALUE_LAND")),
                          ("Market building value", a.get("VALUE_BLDG"))])
    return lines, {"parcel": parcel, "address": addr, "city": city}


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
    lines += sale_lines(a.get("CONSIDR1"), day(a.get("TRADATE")))
    return lines, {"parcel": parcel, "acres": acres, "city": city}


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
    lines = owner_lines(owner) if owner else ["The owner name is blank in this public record."]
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


def build_nova_scotia(a):
    pid = clean(a.get("PID"))
    return ([f"PID: {pid}."] if pid else []), {"owner": None, "parcel": pid}


def build_pei(a):
    pid, area = clean(a.get("PID")), num(a.get("Shape__Area"))
    lines = []
    if pid:
        lines.append(f"PID: {pid}.")
    if area and area > 0:
        lines.append(f"Mapped size: {area / 10000:.1f} hectares.")
    return lines, {"owner": None, "parcel": pid}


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
NS_NOTE = "The public Nova Scotia map identifies the parcel by PID. It does not name the owner."
PEI_NOTE = "The public Prince Edward Island file identifies the parcel by PID. It does not name the owner."


def svc(name, url, box, fields, source, build, note=None, wkid=None, limit=True, identify=False):
    """limit=False leaves out resultRecordCount, which some hosts reject on a point query.
    identify=True asks the map service to identify, for a layer that does not allow a query."""
    return {"name": name, "url": url, "box": box, "fields": fields, "source": source,
            "build": build, "note": note, "wkid": wkid, "limit": limit, "identify": identify}


SERVICES = [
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
        (45.5, 49.1, -124.8, -116.9), "PARCEL_ID_NR,SITUS_ADDRESS,SITUS_CITY_NM,VALUE_LAND,VALUE_BLDG",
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
        (37.9, 39.8, -79.5, -75.0), "PARCEL,ACRES,CITY,NFMTTLVL,NFMLNDVL,NFMIMPVL,CONSIDR1,TRADATE",
        "Maryland iMAP parcel boundaries", build_maryland,
        "The public Maryland extract used here does not include the owner name."),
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
    svc("Nova Scotia", "https://nsgiwa2.novascotia.ca/arcgis/rest/services/PLAN/PLAN_NSPRD_WM84/MapServer/0",
        (43.4, 47.05, -66.4, -59.65), "PID",
        "Service Nova Scotia, Nova Scotia Property Records Database map", build_nova_scotia, NS_NOTE),
    svc("New Brunswick", "https://geonb.snb.ca/arcgis/rest/services/GeoNB_SNB_Parcels/MapServer/0",
        (44.55, 48.1, -69.06, -63.75), "PID,COUNTY,Titles_Status",
        "GeoNB, Service New Brunswick parcels", build_new_brunswick, NB_NOTE),
]


def matching_services(lat, lon):
    return [s for s in SERVICES
            if s["box"][0] <= lat <= s["box"][1] and s["box"][2] <= lon <= s["box"][3]]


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
            "New Brunswick, Nova Scotia, and Prince Edward Island identify the parcel by PID and do not name the owner. "
            "Quebec publishes a name, and that service refused the connection, so it is not used. "
            "Ontario and Alberta keep the owner off the free map."
        )
    if in_hawaii(lat, lon):
        return "No free statewide ownership file is connected for Hawaii yet. The brief does not invent an owner."
    if in_lower_48(lat, lon):
        return (
            "No free statewide ownership file is connected for this state. "
            "Some states publish the owner. "
            "Some, like California, publish the parcel and leave the name out. "
            "Some keep the roll at the county. "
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
        "sr": 4326, "layers": f"all:{layer}", "tolerance": 0, "returnGeometry": "false",
        "mapExtent": f"{lon - d},{lat - d},{lon + d},{lat + d}", "imageDisplay": "400,400,96",
    }, timeout=50)
    r.raise_for_status()
    data = r.json()
    if data.get("error"):
        raise ValueError("service error")
    return [{"attributes": {k: (None if v in ("Null", "") else v) for k, v in (x.get("attributes") or {}).items()}}
            for x in data.get("results") or []]


async def query_parcel(client, s, lat, lon):
    """One point query. Projects first when the service has a wkid, else reprojects after a spatial reference error."""
    if s["identify"]:
        return await identify_parcel(client, s, lat, lon)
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
            params = point_params(pt["y"], pt["x"], s["fields"], s["wkid"])
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            params = None
    if params is None:
        params = point_params(lat, lon, s["fields"])
    if s["limit"]:
        params["resultRecordCount"] = 1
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
            params = point_params(pt["y"], pt["x"], s["fields"], wkid)
            if s["limit"]:
                params["resultRecordCount"] = 1
            r = await client.get(url, params=params, timeout=50)
            r.raise_for_status()
            data = r.json()
            err = data.get("error")
        if err:
            raise ValueError("service error")
    return data.get("features") or []


async def holding(client, lat, lon):
    title = "Who holds it"
    matched = matching_services(lat, lon)
    if not matched:
        return section("holding", title, [ownership_gap(lat, lon)],
                       "No ownership file connected", "empty"), None
    failed = None
    for s in matched:
        try:
            features = await query_parcel(client, s, lat, lon)
        except (httpx.HTTPError, ValueError, KeyError, IndexError):
            failed = failed or s
            continue
        if not features:
            continue
        lines, info = s["build"](features[0].get("attributes") or {})
        lines = list(lines)
        if info.get("owner"):
            lines.append("The tax roll can lag a sale. It shows who was assessed, not a title search.")
        if s["note"]:
            lines.append(s["note"])
        info = {"raw_owner": "", **info}
        return section("holding", title, lines, s["source"], "ok"), info
    bc = next((s for s in matched if s["name"] in (
        "British Columbia", "Saskatchewan", "Prince Edward Island", "Nova Scotia", "New Brunswick")), None)
    if not bc and lat >= 49.02 and -141.0 < lon <= -96.5 and not in_alaska(lat, lon):
        return section("holding", title, [ownership_gap(lat, lon)],
                       "No ownership file connected", "empty"), None
    if failed:
        return section("holding", title, [f"The {failed['name']} roll did not answer."],
                       failed["source"], "error"), None
    first = bc or matched[0]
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
    return {
        "lat": lat,
        "lon": lon,
        "headline": make_headline(hold_info, land_info, bool(matching_services(lat, lon)), ind_info),
        "sections": [hold_sec, land_sec, ind_sec, cov, fld, sol, win, wat, grd, acc],
    }
