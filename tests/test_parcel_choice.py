"""Which file answers a click, and which feature an envelope answer picks. No network. Run with: python -m pytest"""

import asyncio

import pytest

from app import brief
from app.brief import matching_services, pick_feature, polygon_contains


def names(lat, lon):
    return [s["name"] for s in matching_services(lat, lon)]


# ---------- region and box order ----------

@pytest.mark.parametrize("lat, lon, county, state", [
    (33.4482, -112.0970, "Maricopa County", None),
    (39.9524, -75.1636, "Philadelphia", "Pennsylvania"),
    (40.1146, -75.3433, "Montgomery County, Pennsylvania", "Pennsylvania"),
    (41.1404, -104.8202, "Laramie County", "Wyoming"),
    (39.7684, -86.1625, "Marion County", "Indiana"),
    (46.8752, -96.7875, "Cass County", "North Dakota"),
    (38.6510, -77.3337, "Prince William County", "Virginia"),
    (19.7240, -155.0880, "Hawaii County", "Hawaii"),
    (47.9782, -122.2076, "Snohomish County", "Washington"),
    (47.6648, -117.4289, "Spokane County", "Washington"),
    (45.6314, -122.6777, "Clark County, outside Battle Ground", "Washington"),
    (47.0295, -122.9114, "Thurston County", "Washington"),
    (46.6047, -120.5063, "Yakima County", "Washington"),
    (48.7545, -122.4801, "Whatcom County", "Washington"),
    (46.2032, -119.7708, "Benton County", "Washington"),
    (48.4371, -122.3252, "Skagit County", "Washington"),
    (47.3220, -119.5536, "Grant County", "Washington"),
    (48.2183, -122.6856, "Island County", "Washington"),
    (47.4220, -120.3149, "Chelan County", "Washington"),
    (48.1158, -123.4326, "Clallam County", "Washington"),
    (47.2157, -123.1030, "Mason County", "Washington"),
    (46.0645, -118.3436, "Walla Walla County", "Washington"),
    (48.1778, -117.0480, "Pend Oreille County", "Washington"),
    (45.6942, -121.8840, "Skamania County", "Washington"),
    (47.6555, -118.1479, "Lincoln County, Washington", "Washington"),
    (47.6039, -122.3301, "King County", "Washington"),
    (32.7225, -117.1721, "San Diego County", "California"),
    (34.1064, -117.2887, "San Bernardino County", "California"),
    (38.7275, -120.8264, "El Dorado County", "California"),
    (39.1589, -123.2151, "Mendocino County", "California"),
    (37.4894, -119.9678, "Mariposa County", "California"),
    (37.9900, -122.1000, "Contra Costa County", "California"),
    (34.0537, -118.2428, "Los Angeles County", "California"),
])
def test_county_file_comes_before_the_statewide_file(lat, lon, county, state):
    order = names(lat, lon)
    assert order[0] == county
    if state:
        assert state in order
        assert order.index(county) < order.index(state)


def test_overlapping_county_boxes_all_come_before_the_statewide_file():
    order = names(46.9971, -120.5494)   # Ellensburg, in the Kittitas and Yakima boxes
    assert "Kittitas County" in order and "Yakima County" in order
    assert max(order.index("Kittitas County"), order.index("Yakima County")) < order.index("Washington")


def test_county_files_come_first_even_when_listed_later():
    services = [
        brief.svc("Statewide", "u", (0, 10, 0, 10), "", "", None),
        brief.county("County", "u", (4, 6, 4, 6), "", "", None),
    ]
    assert [s["name"] for s in matching_services(5, 5, services)] == ["County", "Statewide"]
    assert [s["name"] for s in matching_services(1, 1, services)] == ["Statewide"]


def test_statewide_files_keep_list_order():
    services = [
        brief.svc("First", "u", (0, 10, 0, 10), "", "", None),
        brief.svc("Second", "u", (0, 10, 0, 10), "", "", None),
    ]
    assert [s["name"] for s in matching_services(5, 5, services)] == ["First", "Second"]


@pytest.mark.parametrize("lat, lon, absent", [
    (40.4406, -79.9959, "Philadelphia"),        # Pittsburgh
    (36.1627, -86.7816, "Marion County"),       # Nashville
    (32.2226, -110.9747, "Maricopa County"),    # Tucson
    (44.9778, -93.2650, "Cass County"),         # Minneapolis
    (21.3073, -157.8573, "Hawaii County"),      # Honolulu
    (47.6062, -122.3321, "Snohomish County"),   # Seattle
    (45.5152, -122.6784, "Clark County, outside Battle Ground"),  # Portland, Oregon
    (46.7298, -117.1817, "Spokane County"),     # Pullman
    (49.2827, -123.1207, "Whatcom County"),     # Vancouver, British Columbia
    (47.2529, -122.4443, "Snohomish County"),   # Tacoma
    (34.0522, -118.2437, "San Bernardino County"),  # Los Angeles
    (32.5149, -117.0382, "San Diego County"),   # Tijuana
    (38.5816, -121.4944, "El Dorado County"),   # Sacramento
])
def test_county_boxes_stay_near_their_county(lat, lon, absent):
    assert absent not in names(lat, lon)


def test_every_county_box_is_tight():
    for s in brief.SERVICES:
        if s["level"] != "county":
            continue
        south, north, west, east = s["box"]
        assert south < north and west < east, s["name"]
        # San Bernardino is the largest county in the lower 48, 3.7 degrees from west to east.
        wide = 4.0 if s["name"] == "San Bernardino County" else 3.0
        assert north - south < 3.0 and east - west < wide, s["name"]


def test_battle_ground_sits_inside_the_clark_box():
    clark = next(s for s in brief.SERVICES if s["name"] == "Clark County, outside Battle Ground")
    town = next(s for s in brief.SERVICES if s["name"] == "Clark County, inside Battle Ground")
    assert clark["box"][0] <= town["box"][0] and town["box"][1] <= clark["box"][1]
    assert clark["box"][2] <= town["box"][2] and town["box"][3] <= clark["box"][3]
    order = names(45.7798, -122.5395)
    assert order.index("Clark County, inside Battle Ground") < order.index("Washington")


def test_washington_counties_keep_the_order_they_were_added_in():
    wa = [s["name"] for s in brief.SERVICES if s["level"] == "county" and s["box"][0] >= 45.5
          and s["box"][2] >= -124.9 and s["box"][3] <= -116.9]
    assert wa == [
        "Snohomish County", "Spokane County", "Clark County, outside Battle Ground",
        "Clark County, inside Battle Ground", "Thurston County", "Yakima County", "Whatcom County", "Benton County",
        "Skagit County", "Grant County", "Island County", "Chelan County", "Clallam County", "Mason County",
        "Walla Walla County", "Kittitas County", "Pend Oreille County", "Skamania County",
        "Lincoln County, Washington", "King County",
    ]


def test_no_copy_by_a_consultant_or_nonprofit_is_connected():
    urls = " ".join(s["url"] for s in brief.SERVICES)
    for host in ("A1mc9jYGh92BooOr", "HWBSgnJp58geleBu", "0f1lEgyGhvhdHiGE", "y8bkPZiS2xXhSsGl",
                 "RS42cddEKpypuvEN", "geodataservices.wdfw.wa.gov", "Flood_Modeling_Base_Layers"):
        assert host not in urls


def test_a_where_clause_goes_with_the_box_query():
    grant = next(s for s in brief.SERVICES if s["name"] == "Grant County")
    assert brief.envelope_params(47.32, -119.55, grant)["where"] == "IsPrimary = 'Yes'"
    plain = next(s for s in brief.SERVICES if s["name"] == "Thurston County")
    assert "where" not in brief.envelope_params(47.03, -122.91, plain)


def test_a_where_clause_goes_with_the_point_query(monkeypatch):
    sent = []

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"features": [{"attributes": {}}]}

    class Client:
        async def get(self, url, params=None, timeout=None):
            sent.append(params)
            return Reply()

    grant = next(s for s in brief.SERVICES if s["name"] == "Grant County")
    asyncio.run(brief.point_parcel(Client(), grant, 47.32, -119.55))
    assert sent[0]["where"] == "IsPrimary = 'Yes'"


# ---------- Washington assessor links ----------

def test_the_washington_file_links_the_county_page():
    lines, info = brief.build_washington({"PARCEL_ID_NR": "033-0942000810",
                                          "DATA_LINK": "https://blue.kingcounty.com/Assessor/eRealProperty/Dashboard.aspx?ParcelNbr=0942000810"})
    assert info["links"][0]["label"] == "The county assessor's page for this parcel names the taxpayer"
    assert info["links"][0]["url"].startswith("https://blue.kingcounty.com/")


def test_a_county_page_not_seen_to_name_anyone_gets_a_plain_label():
    lines, info = brief.build_washington({"PARCEL_ID_NR": "053-2009120010",
                                          "DATA_LINK": "https://atip.piercecountywa.gov/app/v2/propertyDetail/2009120010/summary"})
    assert info["links"][0]["label"] == "County assessor's page"


def test_a_link_that_is_not_a_web_address_is_left_out():
    lines, info = brief.build_washington({"PARCEL_ID_NR": "033-0942000810", "DATA_LINK": "javascript:alert(1)"})
    assert "links" not in info
    lines, info = brief.build_washington({"PARCEL_ID_NR": "033-0942000810"})
    assert "links" not in info


def test_nova_scotia_uses_the_open_crown_land_file():
    ns = [s for s in brief.SERVICES if s["name"] == "Nova Scotia"]
    assert len(ns) == 1
    assert "data.novascotia.ca" in ns[0]["url"]
    assert not any("NSPRD" in s["url"] for s in brief.SERVICES)


# ---------- envelope choice ----------

def square(lon0, lat0, size):
    return {"rings": [[[lon0, lat0], [lon0 + size, lat0], [lon0 + size, lat0 + size],
                       [lon0, lat0 + size], [lon0, lat0]]]}


def feature(name, geometry):
    return {"attributes": {"name": name}, "geometry": geometry}


def test_the_feature_that_holds_the_point_wins():
    features = [
        feature("west", square(-90.002, 40.0, 0.001)),
        feature("holds", square(-90.0005, 39.9995, 0.001)),
        feature("east", square(-89.998, 40.0, 0.001)),
    ]
    f, meters = pick_feature(features, 40.0, -90.0)
    assert f["attributes"]["name"] == "holds"
    assert meters is None


def test_the_nearest_feature_is_marked_with_its_distance():
    features = [
        feature("far", square(-90.0, 40.0010, 0.001)),    # about 111 m north
        feature("near", square(-90.0, 40.0003, 0.001)),   # about 33 m north
    ]
    f, meters = pick_feature(features, 40.0, -90.0)
    assert f["attributes"]["name"] == "near"
    assert 30 < meters < 37


def test_a_hole_does_not_hold_the_point():
    outer = [[-90.001, 39.999], [-89.999, 39.999], [-89.999, 40.001], [-90.001, 40.001], [-90.001, 39.999]]
    hole = [[-90.0002, 39.9998], [-89.9998, 39.9998], [-89.9998, 40.0002], [-90.0002, 40.0002], [-90.0002, 39.9998]]
    assert not polygon_contains([outer, hole], 40.0, -90.0)
    assert polygon_contains([outer, hole], 40.0005, -90.0)


def test_no_usable_geometry_gives_nothing():
    assert pick_feature([], 40.0, -90.0) == (None, None)
    assert pick_feature([{"attributes": {}}], 40.0, -90.0) == (None, None)


def test_a_point_on_the_edge_counts_as_held():
    f, meters = pick_feature([feature("edge", square(-90.0, 40.0, 0.001))], 40.0, -90.0)
    assert f is not None and meters is None


# ---------- fall-through in holding ----------

def run_holding(monkeypatch, services, answers, lat=5.0, lon=5.0):
    """answers maps a service name to a feature list, or to an exception to raise."""
    async def fake_query(client, s, lat, lon):
        a = answers[s["name"]]
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(brief, "SERVICES", services)
    monkeypatch.setattr(brief, "query_parcel", fake_query)
    return asyncio.run(brief.holding(None, lat, lon))


def build_named(a):
    return [f"Owner of record: {a['owner']}."], {"owner": a["owner"], "raw_owner": a["owner"]}


def two_tiers():
    return [
        brief.svc("Statewide", "u", (0, 10, 0, 10), "", "statewide source", build_named),
        brief.county("County", "u", (4, 6, 4, 6), "", "county source", build_named),
    ]


def test_a_county_hit_wins(monkeypatch):
    sec, info = run_holding(monkeypatch, two_tiers(), {
        "County": [{"attributes": {"owner": "County holder"}}],
        "Statewide": [{"attributes": {"owner": "State holder"}}],
    })
    assert sec["source"] == "county source"
    assert info["owner"] == "County holder"


def test_a_county_miss_falls_through_to_the_statewide_file(monkeypatch):
    sec, info = run_holding(monkeypatch, two_tiers(), {
        "County": [],
        "Statewide": [{"attributes": {"owner": "State holder"}}],
    })
    assert sec["source"] == "statewide source"
    assert info["owner"] == "State holder"


def test_a_county_failure_falls_through_to_the_statewide_file(monkeypatch):
    sec, info = run_holding(monkeypatch, two_tiers(), {
        "County": ValueError("service error"),
        "Statewide": [{"attributes": {"owner": "State holder"}}],
    })
    assert sec["status"] == "ok"
    assert info["owner"] == "State holder"


def test_a_statewide_parcel_that_holds_the_point_beats_a_nearest_county_parcel(monkeypatch):
    sec, info = run_holding(monkeypatch, two_tiers(), {
        "County": [{"attributes": {"owner": "County holder"}, "nearest_m": 40.0}],
        "Statewide": [{"attributes": {"owner": "State holder"}}],
    })
    assert info["owner"] == "State holder"
    assert "nearest_m" not in info


def test_a_nearest_parcel_says_so(monkeypatch):
    sec, info = run_holding(monkeypatch, two_tiers(), {
        "County": [{"attributes": {"owner": "County holder"}, "nearest_m": 40.0}],
        "Statewide": [],
    })
    assert info["owner"] == "County holder"
    assert info["nearest_m"] == 40.0
    assert sec["lines"][0].startswith("No parcel in this file holds the exact point.")
    headline = brief.make_headline(info, None, True)
    assert "nearest" in headline and "County holder" in headline
    assert "holds this ground" not in headline


def test_no_answer_anywhere_reports_the_statewide_file(monkeypatch):
    sec, info = run_holding(monkeypatch, two_tiers(), {"County": [], "Statewide": []})
    assert info is None
    assert sec["status"] == "empty"
    assert sec["source"] == "statewide source"


def test_equal_nearest_parcels_from_both_tiers_keep_the_county_one(monkeypatch):
    sec, info = run_holding(monkeypatch, two_tiers(), {
        "County": [{"attributes": {"owner": "County holder"}, "nearest_m": 40.0}],
        "Statewide": [{"attributes": {"owner": "State holder"}, "nearest_m": 40.0}],
    })
    assert info["owner"] == "County holder"
    assert info["nearest_m"] == 40.0


# ---------- King County joins ----------

def test_king_names_the_public_taxpayer_first():
    lines, info = brief.build_king({"PIN": "0942000810", "ADDR_FULL": "516 3RD AVE", "CTYNAME": "SEATTLE",
                                    "APPRLNDVAL": 1000000, "APPR_IMPR": 0, "pub_KCTP_NAME": "KING COUNTY-FMD",
                                    "sale_buyername": "SOMEONE ELSE", "sale_SaleDate": 1745193600000})
    assert lines[0].startswith("Taxpayer of record: King County-")
    assert not any(l.startswith("Last sale") or "Buyer" in l for l in lines)
    assert info["links"][0]["url"].endswith("0942000810")


def test_king_names_a_recent_buyer_as_the_buyer():
    lines, info = brief.build_king({"PIN": "1565930290", "sale_buyername": "ACME HOLDINGS LLC",
                                    "sale_SaleDate": 1745193600000, "sale_SalePrice": 680000})
    assert lines[0] == "Buyer in the sale of 21 April 2025: Acme Holdings LLC."
    assert any("may have sold since" in l for l in lines)
    assert any("$680,000" in l for l in lines)


def test_king_without_a_name_says_why():
    lines, info = brief.build_king({"PIN": "1565930290", "APPRLNDVAL": 500000})
    assert info["owner"] is None
    assert "has not sold in the last three years" in lines[0]


def test_a_join_asks_each_layer_by_pin_and_keeps_the_newest_sale():
    sent = []

    class Reply:
        def __init__(self, rows):
            self.rows = rows

        def raise_for_status(self):
            pass

        def json(self):
            return {"features": [{"attributes": r} for r in self.rows]}

    class Client:
        async def get(self, url, params=None, timeout=None):
            sent.append((url, params))
            return Reply([{"buyername": "A"}] if url.endswith("/3/query") else [])

    king = next(s for s in brief.SERVICES if s["name"] == "King County")
    f = {"attributes": {"PIN": "1565930290"}}
    asyncio.run(brief.join_layers(Client(), king, f))
    assert f["attributes"]["sale_buyername"] == "A"
    sale = next(p for u, p in sent if u.endswith("/3/query"))
    assert sale["where"] == "PIN = '1565930290'" and sale["orderByFields"] == "SaleDate DESC"


def test_a_join_key_of_the_wrong_shape_is_not_sent():
    class Client:
        async def get(self, *a, **k):
            raise AssertionError("no request expected")

    king = next(s for s in brief.SERVICES if s["name"] == "King County")
    asyncio.run(brief.join_layers(Client(), king, {"attributes": {"PIN": "1' OR '1'='1"}}))


def test_oakland_names_only_rows_that_carry_an_owner():
    oak = next(s for s in brief.SERVICES if s["name"] == "Oakland")
    assert oak["where"] == "OWNER_NAME IS NOT NULL"
    lines, info = brief.build_oakland({"OWNER_NAME": "CITY OF OAKLAND", "APN_GROUND": "003 006700300",
                                       "FULL_SITUS": "1 CITY HALL PLZ", "LAND": 1000, "IMPROVEMEN": 2000})
    assert lines[0] == "Owner of record: City of Oakland."
    assert any("$2,000" in l for l in lines)


def test_contra_costa_names_the_owner():
    lines, info = brief.build_contra_costa({"P_OWNER_NM": "SAN RAMON CITY OF", "APN": "218080028"})
    assert lines[0] == "Owner of record: San Ramon City of."
    assert info["county"] == "Contra Costa"


def test_los_angeles_names_the_owner_and_skips_an_empty_sale():
    lines, info = brief.build_los_angeles({"AIN": "5161005906", "OwnerFullName": "L A CITY", "SecondOwner": " ",
                                           "SitusFullAddress": "200 N SPRING ST LOS ANGELES CA 90012",
                                           "LastSaleDate": "00000000", "LastSaleAmount": 0})
    assert lines[0] == "Owner of record: Los Angeles City."
    assert not any("sale" in l.lower() for l in lines)
    assert brief.is_public_owner(info["raw_owner"])
