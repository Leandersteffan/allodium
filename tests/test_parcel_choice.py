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
])
def test_county_file_comes_before_the_statewide_file(lat, lon, county, state):
    order = names(lat, lon)
    assert order[0] == county
    if state:
        assert state in order
        assert order.index(county) < order.index(state)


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
])
def test_county_boxes_stay_near_their_county(lat, lon, absent):
    assert absent not in names(lat, lon)


def test_every_county_box_is_tight():
    for s in brief.SERVICES:
        if s["level"] != "county":
            continue
        south, north, west, east = s["box"]
        assert south < north and west < east, s["name"]
        assert north - south < 3.0 and east - west < 3.0, s["name"]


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
