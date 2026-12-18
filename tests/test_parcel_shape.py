"""The parcel outline sent to the map. No network. Run with: python -m pytest"""

from app import brief
from app.brief import parcel_shape, point_params

LAT, LON = 47.0621, -113.4819

# Esri rings: the outer ring clockwise, the hole counterclockwise.
OUTER = [[-113.483, 47.061], [-113.483, 47.063], [-113.480, 47.063], [-113.480, 47.061], [-113.483, 47.061]]
HOLE = [[-113.482, 47.0615], [-113.481, 47.0615], [-113.481, 47.0620], [-113.482, 47.0620], [-113.482, 47.0615]]


def test_rectangle_becomes_one_polygon():
    shape = parcel_shape({"rings": [OUTER]}, LAT, LON)
    assert shape["type"] == "MultiPolygon"
    assert shape["coordinates"] == [[OUTER]]


def test_hole_stays_with_its_outer_ring():
    shape = parcel_shape({"rings": [OUTER, HOLE]}, LAT, LON)
    assert len(shape["coordinates"]) == 1
    assert shape["coordinates"][0] == [OUTER, HOLE]


def test_two_pieces_stay_two_polygons():
    other = [[x + 0.01, y] for x, y in OUTER]
    shape = parcel_shape({"rings": [OUTER, other]}, LAT, LON)
    assert len(shape["coordinates"]) == 2


def test_open_ring_is_closed():
    shape = parcel_shape({"rings": [OUTER[:-1]]}, LAT, LON)
    ring = shape["coordinates"][0][0]
    assert ring[0] == ring[-1]


def test_counterclockwise_only_ring_is_still_drawn():
    shape = parcel_shape({"rings": [list(reversed(OUTER))]}, LAT, LON)
    assert len(shape["coordinates"]) == 1


def test_socrata_geojson_passes_through():
    geom = {"type": "MultiPolygon", "coordinates": [[OUTER]]}
    assert parcel_shape(geom, LAT, LON)["coordinates"] == [[OUTER]]
    assert parcel_shape({"type": "Polygon", "coordinates": [OUTER]}, LAT, LON)["coordinates"] == [[OUTER]]


def test_projected_coordinates_are_dropped():
    """A server that ignored outSR answers in meters. That is not drawn."""
    ring = [[312000.0, 5214000.0], [312000.0, 5214200.0], [312200.0, 5214200.0], [312000.0, 5214000.0]]
    assert parcel_shape({"rings": [ring]}, LAT, LON) is None


def test_shape_far_from_the_click_is_dropped():
    far = [[x + 2.0, y] for x, y in OUTER]
    assert parcel_shape({"rings": [far]}, LAT, LON) is None


def test_too_many_points_is_dropped(monkeypatch):
    monkeypatch.setattr(brief, "SHAPE_MAX_POINTS", 4)
    assert parcel_shape({"rings": [OUTER]}, LAT, LON) is None


def test_nothing_usable():
    assert parcel_shape(None) is None
    assert parcel_shape({}) is None
    assert parcel_shape({"x": LON, "y": LAT}) is None
    assert parcel_shape({"rings": [[[1, 2], [3, 4]]]}) is None
    assert parcel_shape({"rings": "bad"}) is None


def test_point_query_asks_for_the_outline_only_when_told():
    assert point_params(LAT, LON, "*")["returnGeometry"] == "false"
    p = point_params(LAT, LON, "*", shape=True)
    assert p["returnGeometry"] == "true"
    assert p["outSR"] == 4326


def svc():
    return {"build": lambda a: (["Owner: Example."], {"owner": "Example", "parcel": "1"}),
            "roll": False, "note": None, "source": "Test file"}


def test_hit_section_carries_the_shape():
    _, info = brief.hit_section(svc(), {"attributes": {}, "geometry": {"rings": [OUTER]}}, LAT, LON)
    assert info["shape"]["coordinates"] == [[OUTER]]


def test_hit_section_without_geometry_has_no_shape():
    _, info = brief.hit_section(svc(), {"attributes": {}}, LAT, LON)
    assert "shape" not in info
