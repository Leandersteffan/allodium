"""Builds the land brief for one point. Each provider fails on its own."""

import asyncio
import json
import math
import re

import httpx

HEADERS = {"User-Agent": "allodium/0.1 (land briefing, personal project)"}

PARCEL_URL = "https://gisservice.mt.gov/ArcGIS/rest/services/msdi_cadastral_map_v1/MapServer/1/query"
PAD_URL = "https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
EPQS_URL = "https://epqs.nationalmap.gov/v1/json"
OM_ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
OVERPASS_URLS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.fr/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]

SLOPE_STEP_M = 90.0
MONTANA = {"lat": (44.3, 49.1), "lon": (-116.1, -104.0)}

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
PUBLIC_OWNER = re.compile(
    r"united states|\busa\b|\bu\.?s\.?a\.?\b|usda|forest service|\bblm\b|"
    r"bureau of land|state of montana|\bmontana (state|dnrc|fish)|\bdnrc\b|"
    r"fish,? wildlife|national park",
    re.I,
)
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
    keep = {"LLC", "LP", "LLP", "USA", "US", "USDA", "BLM", "II", "III", "IV", "DNRC", "INC"}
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


def in_montana(lat, lon):
    return MONTANA["lat"][0] <= lat <= MONTANA["lat"][1] and MONTANA["lon"][0] <= lon <= MONTANA["lon"][1]


def point_params(lat, lon, out_fields):
    geometry = {"x": lon, "y": lat, "spatialReference": {"wkid": 4326}}
    return {
        "f": "json",
        "geometry": json.dumps(geometry),
        "geometryType": "esriGeometryPoint",
        "inSR": 4326,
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

async def holding(client, lat, lon):
    title, source = "Who holds it", "Montana State Library cadastral, parcel layer"
    if not in_montana(lat, lon):
        return section("holding", title, ["Ownership files are connected for Montana only."], source, "empty"), None
    fields = "PARCELID,CountyName,OwnerName,GISAcres,PropType,LegalDescriptionShort,TotalValue,TotalLandValue,TotalBuildingValue"
    params = point_params(lat, lon, fields)
    params["resultRecordCount"] = 1
    try:
        r = await client.get(PARCEL_URL, params=params, timeout=20)
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise ValueError("service error")
        features = data.get("features") or []
    except (httpx.HTTPError, ValueError):
        return section("holding", title, ["The Montana roll did not answer."], source, "error"), None
    if not features:
        return section("holding", title, ["No parcel polygon covers this point."], source, "empty"), None

    a = features[0].get("attributes") or {}
    owner = title_case(a.get("OwnerName") or "") or "Owner not recorded"
    info = {"owner": owner, "raw_owner": a.get("OwnerName") or "", "county": a.get("CountyName"),
            "acres": a.get("GISAcres"), "type": a.get("PropType")}
    lines = [f"Owner of record: {owner}."]
    if a.get("CountyName"):
        lines.append(f"County: {a['CountyName']}.")
    if isinstance(a.get("GISAcres"), (int, float)):
        lines.append(f"Parcel size: {a['GISAcres']:.1f} acres.")
    if a.get("PropType"):
        lines.append(f"Property type: {a['PropType']}.")
    if a.get("LegalDescriptionShort"):
        lines.append(f"Legal description: {a['LegalDescriptionShort']}.")
    if isinstance(a.get("TotalValue"), (int, float)) and a["TotalValue"] > 0:
        lines.append(f"Assessed total value: ${a['TotalValue']:,.0f}.")
    lines.append("The tax roll can lag a sale. It shows who was assessed, not a title search.")
    return section("holding", title, lines, source, "ok"), info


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
        if 24 <= lat <= 50 and -125 <= lon <= -66:
            note = "The ground is private, or it is public land the inventory has not drawn yet."
        else:
            note = "Outside the lower 48 that is expected. Alaska, Hawaii, and other countries are not in this layer yet."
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


# ---------- winter ----------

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
        "The number is from a weather model on a grid of roughly ten kilometers, "
        "so a cold hollow and the ridge above it can share one reading.",
    ]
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

def make_headline(hold_info, land_info):
    if land_info and land_info.get("private"):
        if hold_info:
            return (
                f"{hold_info['owner']} is on the tax roll. "
                f"A private conservation record also covers this ground: {land_info['unit']}."
            )
        return f"A private conservation record covers this ground: {land_info['unit']}."
    if land_info:
        return f"This ground is public land: {land_info['unit']}, managed by {land_info['manager']}."
    if hold_info and PUBLIC_OWNER.search(hold_info["raw_owner"]):
        return f"This ground is public land held by {hold_info['owner']}."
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
    return "Ownership is not connected here, but winter, water, and access still answer."


# ---------- entry ----------

async def safe(coro, id_, title):
    """Last line of defence: a provider bug becomes one error section."""
    try:
        return await coro
    except Exception:
        return section(id_, title, ["This part of the brief failed."], "", "error")


async def build_brief(lat, lon):
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        hold, ld, win, wat, grd, acc = await asyncio.gather(
            safe(holding(client, lat, lon), "holding", "Who holds it"),
            safe(land(client, lat, lon), "land", "What kind of land"),
            safe(winter(client, lat, lon), "winter", "Winter"),
            safe(water(client, lat, lon), "water", "Water"),
            safe(grid(client, lat, lon), "grid", "Power"),
            safe(access(client, lat, lon), "access", "Getting there"),
        )
    hold_sec, hold_info = hold if isinstance(hold, tuple) else (hold, None)
    land_sec, land_info = ld if isinstance(ld, tuple) else (ld, None)
    return {
        "lat": lat,
        "lon": lon,
        "headline": make_headline(hold_info, land_info),
        "sections": [hold_sec, land_sec, win, wat, grd, acc],
    }
