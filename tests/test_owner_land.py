"""Land it holds in this file, on recorded Montana answers. No network.

The Weyerhaeuser NR Company rows are real (a company). Every person here is made up."""

import asyncio
import json
from pathlib import Path

import pytest

from app import brief, owner_land, owner_net

FIX = Path(__file__).parent / "fixtures" / "owner"
MT = brief.SERVICE_BY_ID["montana"]

TNC_SPELLINGS = [
    "NATURE CONSERVANCY (PEEBLES)", "NATURE CONSERVANCY DISTRICT OF COLUMBIA NON PROFIT CORP",
    "NATURE CONSERVANCY THE", "NATURE CONSERVANCY  THE", "NATURE CONSERVANCY THE  (GUTHRIE)",
    "NATURE CONSERVANCY -GLEASON", "NATURE CONSERVANCY (THE)", "THE NATURE CONSERVANCY",
    "NATURE CONSERVANCY OF MONTANA", "NATURE CONSERVANCY",
]


def load(name):
    return json.loads((FIX / name).read_text())


class Reply:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeArc:
    """Answers a parcel layer's /query from tables keyed by what is asked."""

    def __init__(self, spellings, rows, counts=None, at_address=None, rows_for=None):
        self.spellings, self.rows, self.counts = spellings, rows, counts or {}
        self.at_address = at_address or []
        self.rows_for = rows_for or {}   # owner name -> its rows, for the same-address land query
        self.asked = []

    async def get(self, url, params=None, timeout=None):
        p = dict(params or {})
        self.asked.append(p)
        where = p.get("where", "")
        if p.get("returnCountOnly"):
            for k, n in self.counts.items():
                if k in where:
                    return Reply({"count": n})
            return Reply({"count": len(self.rows)})
        if p.get("returnDistinctValues"):
            names = self.at_address if "OwnerAddress1" in where else self.spellings
            return Reply({"features": [{"attributes": {MT["owner_field"]: n}} for n in names]})
        hits = [r for n, rs in self.rows_for.items() if sql(n) in where for r in rs]
        if hits:
            return Reply({"features": hits})
        return Reply({"features": self.rows})


@pytest.fixture(autouse=True)
def fresh():
    owner_net.reset()
    owner_land.WAY.clear()
    owner_land.NO_PAGE_SIZE.clear()
    yield
    owner_net.reset()
    owner_land.WAY.clear()
    owner_land.NO_PAGE_SIZE.clear()


def wnr_rows():
    return load("mt_wnr_rows.json")["features"]


def run(client, value, kind, clicked=None):
    return asyncio.run(owner_land.holdings(client, MT, value, kind, clicked))


def test_the_spellings_query_asks_with_and_without_the():
    c = FakeArc(["WEYERHAEUSER NR COMPANY", "WEYERHAEUSER COMPANY"], wnr_rows())
    run(c, "WEYERHAEUSER NR COMPANY", "company")
    where = c.asked[0]["where"]
    assert "UPPER(OwnerName) LIKE 'WEYERHAEUSER%'" in where
    assert "UPPER(OwnerName) LIKE 'THE WEYERHAEUSER%'" in where


def test_holdings_list_parcel_acres_value_and_mark_the_clicked_one():
    c = FakeArc(["WEYERHAEUSER NR COMPANY", "WEYERHAEUSER COMPANY"], wnr_rows())
    h = run(c, "WEYERHAEUSER NR COMPANY", "company", clicked="07407832403010000")
    assert h["count"] == 3 and h["shown"] == 3
    assert h["lots"][0]["parcel"] == "07407832403010000" and h["lots"][0]["clicked"]
    assert h["lots"][0]["acres"] == 27.53 and h["lots"][0]["value"] == 755352
    assert all(lot["shape"]["type"] == "MultiPolygon" and lot["point"] for lot in h["lots"])
    assert h["acres"] == pytest.approx(43.0, abs=0.1)
    assert h["value"] == 103276 + 755352 + 23021
    # WEYERHAEUSER COMPANY is a different company, not a spelling of this one
    assert h["same"] == []
    rows_query = next(p for p in c.asked if "IN (" in p.get("where", "") and not p.get("returnCountOnly"))
    assert rows_query["where"] == "OwnerName IN ('WEYERHAEUSER NR COMPANY')"


def test_no_mailing_address_or_street_reaches_the_browser():
    c = FakeArc(["WEYERHAEUSER NR COMPANY"], wnr_rows(), at_address=["WEYERHAEUSER NR COMPANY"])
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    assert h["mail_state"] == "WA"
    text = json.dumps(owner_land.public(h)).upper()
    assert "OCCIDENTAL" not in text   # the street never; the city and state of the tax bill are shown
    assert owner_land.public(h)["tax_bill"] == {"city": "Seattle", "state": "WA", "lot": None}
    assert "MAIL_STATE" not in text and "OWNERADDRESS" not in text
    assert set(owner_land.public(h)["lots"][0]) == {"parcel", "acres", "value", "date", "shape", "point", "clicked"}


def test_spellings_that_differ_by_the_or_punctuation_are_the_same_lots():
    c = FakeArc(TNC_SPELLINGS, [], counts={"'NATURE CONSERVANCY (PEEBLES)'": 2, "'NATURE CONSERVANCY THE  (GUTHRIE)'": 1})
    h = run(c, "NATURE CONSERVANCY THE", "nonprofit")
    rows_query = next(p for p in c.asked if p.get("outFields", "").startswith("PARCELID"))
    for n in ("NATURE CONSERVANCY THE", "NATURE CONSERVANCY  THE", "NATURE CONSERVANCY (THE)", "THE NATURE CONSERVANCY",
              "NATURE CONSERVANCY"):
        assert sql(n) in rows_query["where"]
    assert sql("NATURE CONSERVANCY OF MONTANA") not in rows_query["where"]
    assert {s["name"]: s["count"] for s in h["same"]} == {
        "NATURE CONSERVANCY (PEEBLES)": 2, "NATURE CONSERVANCY THE  (GUTHRIE)": 1}


def sql(n):
    return "'" + n.replace("'", "''") + "'"


def test_shared_mailing_address_names_organisations_only():
    at = ["WEYERHAEUSER NR COMPANY", "WEYERHAEUSER COMPANY", "WEYERHAEUSER REAL ESTATE CO", "DOE JANE Q",
          "SMITH FAMILY TRUST"]
    c = FakeArc(["WEYERHAEUSER NR COMPANY"], wnr_rows(), at_address=at)
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    assert h["shared"] == ["WEYERHAEUSER COMPANY", "WEYERHAEUSER REAL ESTATE CO"]
    lines = owner_land.land_lines(owner_land.public(h), "Montana")
    assert ("Maybe connected, a guess: 2 other organisations in this file get their tax bill at the same "
            "mailing address: WEYERHAEUSER COMPANY, WEYERHAEUSER REAL ESTATE CO.") in lines
    assert not any("DOE" in line or "SMITH" in line for line in lines)


def test_an_address_shared_by_more_than_fifty_names_links_nothing():
    at = [f"EXAMPLE HOLDINGS {i} LLC" for i in range(60)]
    c = FakeArc(["WEYERHAEUSER NR COMPANY"], wnr_rows(), at_address=at)
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    assert h["shared"] == []
    assert "more than 50 names" in h["shared_note"]


def test_a_registered_agent_address_links_nothing():
    rows = wnr_rows()
    for r in rows:
        r["attributes"]["OwnerAddress1"] = "251 LITTLE FALLS DRIVE"
        r["attributes"]["OwnerCity"] = "WILMINGTON"
    c = FakeArc(["WEYERHAEUSER NR COMPANY"], rows, at_address=["ACME LLC", "OTHER CO"])
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    assert h["shared"] == [] and "registered agent" in h["shared_note"]
    assert not any("OwnerAddress1" in p.get("where", "") for p in c.asked)


def test_a_person_gets_no_spellings_and_no_shared_address():
    rows = wnr_rows()
    for r in rows:
        r["attributes"]["OwnerName"] = "DOE JANE REVOCABLE LIVING TRUST"
    c = FakeArc(["DOE JANE REVOCABLE LIVING TRUST", "DOE JANE REV TRUST LLC"], rows,
                at_address=["ACME LLC"])
    h = run(c, "DOE JANE REVOCABLE LIVING TRUST", "person")
    assert h["same"] == [] and h["shared"] == []
    assert not any("OwnerAddress1" in p.get("where", "") for p in c.asked)
    assert h["count"] == 3


def test_more_parcels_than_one_page_says_so():
    c = FakeArc(["WEYERHAEUSER NR COMPANY"], wnr_rows(), counts={"IN (": 2400})
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    lines = owner_land.land_lines(owner_land.public(h), "Montana")
    assert lines[0].startswith("2400 parcels")
    assert "The file sends 3 of them in one page. The totals count the ones listed." in lines


def test_a_file_without_an_owner_column_says_so():
    s = brief.SERVICE_BY_ID["california"]
    h = asyncio.run(owner_land.holdings(None, s, "ACME LLC", "company"))
    assert owner_land.land_lines(h, "California") == [owner_land.NO_FIELD_LINE]


def test_quotes_in_a_name_are_doubled():
    assert owner_land.sql_text("O'NEIL RANCH LLC") == "'O''NEIL RANCH LLC'"
    assert owner_land.like_prefix("THE O'NEIL RANCH LLC") == "O'NEIL"
    assert owner_land.like_prefix("100% LAND LLC") == "100"


def test_inside_point_of_a_concave_parcel_is_inside():
    # a U shape whose centroid falls in the notch
    u = [[0, 0], [3, 0], [3, 3], [2, 3], [2, 1], [1, 1], [1, 3], [0, 3], [0, 0]]
    x, y = owner_land.inside_point({"type": "MultiPolygon", "coordinates": [[u]]})
    assert brief.polygon_contains([u], y, x)


def test_service_ids_are_stable_and_unique():
    assert brief.slug("Clark County, outside Battle Ground") == "clark-county-outside-battle-ground"
    assert brief.slug("Doña Ana County") == "dona-ana-county"
    ids = [s["id"] for s in brief.SERVICES]
    assert len(ids) == len(set(ids))


def test_owner_config_names_real_services_and_known_columns():
    """Every column the owner page asks for is a column of its layer, as the layer's metadata listed them
    (fixtures/owner/layer_columns.json, recorded from each layer's ?f=json)."""
    names = {s["name"] for s in brief.SERVICES}
    assert set(brief.OWNER_FIELDS) <= names
    known = load("layer_columns.json")
    for s in brief.SERVICES:
        if not s["owner_field"]:
            continue
        cols = set(known[s["id"]])
        assert s["owner_field"] in cols, s["name"]
        assert s["owner_field"] in set(s["fields"].split(",")), s["name"]
        asked = [s["value_field"], s["date_field"]] + list(s["mail"] or ())
        for f in asked:
            for x in owner_land.columns(f):
                assert x in cols, (s["name"], x)
        if s["mail"]:
            assert len(s["mail"]) == 3, s["name"]


def test_every_owner_file_has_a_mailing_address_or_says_why_not():
    for s in brief.SERVICES:
        if not s["owner_field"]:
            continue
        assert bool(s["mail"]) != (s["name"] in brief.NO_MAIL), s["name"]
    assert set(brief.NO_MAIL) <= {s["name"] for s in brief.SERVICES if s["owner_field"]}


@pytest.mark.parametrize("street", ["C/O CT CORPORATION SYSTEM", "C/O CORPORATION SERVICE COMPANY",
                                    "1209 N ORANGE ST", "251 LITTLE FALLS DR STE 100"])
def test_agent_addresses_in_any_spelling_link_nothing(street):
    assert owner_land.is_agent_address(street)


def test_a_busy_side_query_keeps_the_lots(monkeypatch):
    class Busy(FakeArc):
        async def get(self, url, params=None, timeout=None):
            if "OwnerAddress1" in (params or {}).get("where", ""):
                from owner_fakes import Reply as R
                return R({}, 429)
            return await super().get(url, params, timeout)
    c = Busy(["WEYERHAEUSER NR COMPANY"], wnr_rows())
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    assert h["shown"] == 3 and h["shared"] == []
    assert h["shared_note"] == "The same-address search: This source is busy. Try again in an hour."
    assert h["mail_state"] == "WA"


def test_the_mailing_state_is_a_state_code():
    rows = wnr_rows()
    for r in rows:
        r["attributes"]["OwnerState"] = "Washington"
    h = run(FakeArc(["WEYERHAEUSER NR COMPANY"], rows), "WEYERHAEUSER NR COMPANY", "company")
    assert h["mail_state"] == "WA"


def owned_by(name, rows, parcel_prefix):
    out = []
    for i, r in enumerate(rows):
        r = json.loads(json.dumps(r))
        r["attributes"]["OwnerName"] = name
        r["attributes"]["PARCELID"] = f"{parcel_prefix}{i}"
        out.append(r)
    return out


def test_land_at_a_shared_address_is_listed_apart_as_a_guess():
    at = ["WEYERHAEUSER NR COMPANY", "WEYERHAEUSER COMPANY", "DOE JANE Q"]
    theirs = owned_by("WEYERHAEUSER COMPANY", wnr_rows()[:2], "X")
    c = FakeArc(["WEYERHAEUSER NR COMPANY"], wnr_rows(), at_address=at, rows_for={"WEYERHAEUSER COMPANY": theirs})
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    mine = run(FakeArc(["WEYERHAEUSER NR COMPANY"], wnr_rows()), "WEYERHAEUSER NR COMPANY", "company")
    assert h["count"] == mine["count"] and h["acres"] == mine["acres"] and h["value"] == mine["value"]
    g = h["shared_land"]
    assert g["count"] == 2 and all(x["owner"] == "WEYERHAEUSER COMPANY" for x in g["lots"])
    assert all(not x["clicked"] for x in g["lots"])
    acres = [x["acres"] or 0 for x in g["lots"]]
    assert acres == sorted(acres, reverse=True)
    pub = owner_land.public(h)
    assert set(pub["shared_land"]["lots"][0]) == {"owner", "why", "parcel", "acres", "value", "date", "shape", "point",
                                                   "clicked"}
    asked = [p["where"] for p in c.asked if "WEYERHAEUSER COMPANY'" in p.get("where", "")
             and not p.get("returnCountOnly")]
    assert asked and "DOE" not in asked[-1]
    lines = owner_land.land_lines(pub, "Montana")
    assert any(line.startswith("Their land, 2 parcels") and "not added to the totals" in line for line in lines)


def test_no_shared_address_means_no_shared_land():
    c = FakeArc(["WEYERHAEUSER NR COMPANY"], wnr_rows(), at_address=["WEYERHAEUSER NR COMPANY"])
    h = run(c, "WEYERHAEUSER NR COMPANY", "company")
    assert h["shared_land"] is None


# ---------- similar-name companies (a guess by name only) ----------

def yp_rows(name="YP EIGHT LLC"):
    return owned_by(name, wnr_rows()[:1], "YP")


def yp(spellings, at=None, rows_for=None, kind="company", name="YP EIGHT LLC"):
    c = FakeArc(spellings, yp_rows(name), at_address=at or [name], rows_for=rows_for or {})
    return run(c, name, kind), c


def test_a_distinctive_leading_word_finds_similar_names():
    theirs = owned_by("YP PTARMIGAN LLC", wnr_rows()[:2], "P")
    h, _ = yp(["YP EIGHT LLC", "YP PTARMIGAN LLC", "YP BAR LLC", "YP BAR LLC ", "YPSILANTI FARMS LLC",
               "YP DOE JANE"], rows_for={"YP PTARMIGAN LLC": theirs})
    assert h["similar"] == ["YP PTARMIGAN LLC", "YP BAR LLC"]
    assert h["shared"] == []
    g = h["shared_land"]
    assert g and {x["why"] for x in g["lots"]} == {"similar name"}
    lines = owner_land.land_lines(owner_land.public(h), "Montana")
    assert ("Maybe connected, a guess by name only: 2 other organisations in this file have names that start "
            "with YP, like this one: YP PTARMIGAN LLC, YP BAR LLC. Names can match by chance.") in lines
    assert not any("DOE" in line for line in lines)


def test_similar_names_never_change_the_totals():
    theirs = owned_by("YP PTARMIGAN LLC", wnr_rows()[:2], "P")
    h, _ = yp(["YP EIGHT LLC", "YP PTARMIGAN LLC"], rows_for={"YP PTARMIGAN LLC": theirs})
    alone, _ = yp(["YP EIGHT LLC"])
    assert (h["count"], h["acres"], h["value"]) == (alone["count"], alone["acres"], alone["value"])


@pytest.mark.parametrize("name,other", [
    ("THE MONTANA RANCH CO", "MONTANA TIMBER LLC"), ("FIRST INTERSTATE LLC", "FIRST BANK LLC"),
    ("SMITH RANCH LLC", "SMITH TIMBER LLC"), ("BIG SKY LAND LLC", "BIG SKY RESORT LLC"),
    ("1035 LAKESIDE LLC", "1035 RIDGE LLC"), ("ACME LLC", "ACME TIMBER LLC"), ("CO OP LAND LLC", "CO OP FARM LLC"),
])
def test_a_common_or_bare_leading_word_finds_nothing(name, other):
    h, c = yp([name, other], name=name)
    assert h["similar"] == []


def test_a_leading_word_shared_by_too_many_names_gives_up():
    many = ["GALLATIN EIGHT LLC"] + [f"GALLATIN {w} LLC" for w in range(25)]
    h, _ = yp(many, name="GALLATIN EIGHT LLC")
    assert h["similar"] == []
    assert "too many to mean anything" in h["similar_note"]


def test_similar_names_leave_out_same_spellings_and_shared_address_names():
    at = ["YP EIGHT LLC", "YP PTARMIGAN LLC"]
    h, _ = yp(["YP EIGHT LLC", "YP EIGHT L.L.C. (X)", "YP PTARMIGAN LLC", "YP BAR LLC"], at=at)
    assert h["shared"] == ["YP PTARMIGAN LLC"]
    assert [s["name"] for s in h["same"]] == ["YP EIGHT L.L.C. (X)"]
    assert h["similar"] == ["YP BAR LLC"]


def test_a_person_gets_no_similar_names():
    h, c = yp(["YP DOE JANE", "YP PTARMIGAN LLC"], kind="person", name="YP DOE JANE")
    assert h["similar"] == [] and h["shared_land"] is None


def test_each_guess_lot_says_why_when_both_groups_exist():
    rows_for = {"YP PTARMIGAN LLC": owned_by("YP PTARMIGAN LLC", wnr_rows()[:1], "P"),
                "YP BAR LLC": owned_by("YP BAR LLC", wnr_rows()[1:2], "B")}
    h, c = yp(["YP EIGHT LLC", "YP PTARMIGAN LLC", "YP BAR LLC"], at=["YP EIGHT LLC", "YP BAR LLC"],
              rows_for=rows_for)
    pub = owner_land.public(h)
    why = {x["owner"]: x["why"] for x in pub["shared_land"]["lots"]}
    assert why == {"YP BAR LLC": "same address", "YP PTARMIGAN LLC": "similar name"}
    assert "why" in pub["shared_land"]["lots"][0]


def test_the_mailing_address_is_kept_on_the_server_only():
    h, _ = yp(["YP EIGHT LLC"])
    assert h["mail_address"] == ("220 OCCIDENTAL AVE S", "SEATTLE")
    text = json.dumps(owner_land.public(h)).upper()
    assert "OCCIDENTAL" not in text and "MAIL_ADDRESS" not in text
