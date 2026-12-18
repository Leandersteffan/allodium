"""Who is behind a family trust: the trust and its trustees as the owner line writes them, and where the tax bill
goes. Every name here is made up. No network."""

import asyncio

import pytest

from app import brief, owner, owner_land, owner_net


@pytest.fixture(autouse=True)
def fresh():
    owner_net.reset()
    yield
    owner_net.reset()


@pytest.mark.parametrize("name, trust, trustees, co", [
    ("DOE,JOHN A CO TR J AND M DOE TRUST", "J and M Doe Trust", ["John A Doe"], True),
    ("DOE JOHN TR DOE FAMILY TRUST", "Doe Family Trust", ["John Doe"], False),
    ("DOE,JOHN & DOE,MARY TRS DOE LIVING TRUST", "Doe Living Trust", ["John Doe", "Mary Doe"], False),
    ("DOE JANE REVOCABLE LIVING TRUST", "Doe Jane Revocable Living Trust", [], False),
    ("DOE FAMILY TRUST DOE JOHN TTEE", "Doe Family Trust", ["John Doe"], False),
    ("DOE JOHN & MARY TRUSTEES", None, ["John Doe", "Mary Doe"], False),
    ("JURY DOYLE A TR &", None, ["Doyle A Jury"], False),
])
def test_the_owner_line_gives_the_trust_and_its_trustees(name, trust, trustees, co):
    t = owner.trust_parts(name)
    assert t["trust"] == trust and t["trustees"] == trustees and t["co"] is co


def test_trust_lines_say_who_and_that_the_terms_are_private():
    lines = owner.trust_lines(owner.trust_parts("DOE,JOHN A CO TR J AND M DOE TRUST"))
    assert lines == [
        "The trust: J and M Doe Trust.",
        "Trustee named in the record: John A Doe (co-trustee). A co-trustee means there is at least one more "
        "trustee the record does not name.",
        "Who the trust is for is not public. A family trust's terms stay private.",
    ]
    assert owner.trust_lines(owner.trust_parts("DOE JANE REVOCABLE LIVING TRUST"))[1] == owner.NO_TRUSTEE_LINE
    assert "not public" in owner.NO_TRUSTEE_LINE


MT = brief.SERVICE_BY_ID["montana"]


def rows(mail_street, site_streets):
    out = []
    for i, site in enumerate(site_streets):
        out.append({"attributes": {"PARCELID": f"P{i}", "OwnerName": "DOE FAMILY TRUST", "GISAcres": 1 + i,
                                   "OwnerAddress1": mail_street, "OwnerCity": "EXAMPLE CITY", "OwnerState": "MT",
                                   "AddressLine1": site, "CountyName": "Gallatin"},
                    "geometry": {"rings": [[[-111.0, 45.0], [-111.0, 45.001], [-110.999, 45.001], [-111.0, 45.0]]]}})
    return out


def test_the_tax_bill_lot_is_found_among_its_own_lots():
    s = {**MT, "build": lambda a: ([], {"parcel": a["PARCELID"], "acres": a["GISAcres"], "address": a["AddressLine1"]})}
    lots = [owner_land.lot_from(s, r, None) for r in rows("12 EXAMPLE RD", ["99 OTHER WAY", "12 EXAMPLE ROAD"])]
    tb = owner_land.tax_bill(s, rows("12 EXAMPLE RD", ["99 OTHER WAY", "12 EXAMPLE ROAD"]), lots)
    assert owner_land.public_tax_bill(tb) == {"city": "Example City", "state": "MT", "lot": 1}
    none = owner_land.tax_bill(s, rows("5 ELSEWHERE ST", ["99 OTHER WAY"]), lots[:1])
    assert owner_land.public_tax_bill(none) == {"city": "Example City", "state": "MT", "lot": None}


def test_the_browser_gets_city_state_and_lot_but_never_the_street():
    h = {"searchable": True, "lots": [], "tax_bill": {"city": "Example City", "state": "MT", "lot": 0,
                                                      "street": "12 EXAMPLE RD", "point": None}}
    pub = owner_land.public(h)
    assert pub["tax_bill"] == {"city": "Example City", "state": "MT", "lot": 0}


def test_a_person_page_starts_with_who_is_behind_it(monkeypatch):
    monkeypatch.setenv("ALLODIUM_PERSON_PAGES", "1")
    assert owner.SECTIONS["person"] == ["trust", "land"]
    o = owner.Owner(name="DOE,JOHN A CO TR J AND M DOE TRUST", kind="person", service=MT,
                    value="DOE,JOHN A CO TR J AND M DOE TRUST", parcel=None, lat=45.0, lon=-111.0)

    async def land(_):
        return {"searchable": True, "lots": [], "tax_bill": {"city": "Example City", "state": "MT", "lot": None},
                "mail_state": "MT", "mail_address": None}
    async def habit(c, s):
        return None
    monkeypatch.setattr(owner, "land_data", land)
    monkeypatch.setattr(owner_land, "name_habit", habit)
    s = asyncio.run(owner.trust_section(o))
    assert s["title"] == "Who is behind it"
    assert s["lines"][0] == "The trust: J and M Doe Trust."
    assert s["tax_bill"] == {"city": "Example City", "state": "MT", "lot": None}
    assert "point" not in s["tax_bill"]


def test_an_organisations_tax_bill_is_placed_on_the_map(monkeypatch):
    from owner_fakes import install
    fake = install(monkeypatch, [("geocoding.geo.census.gov", {"result": {"addressMatches": [
        {"coordinates": {"x": -122.33, "y": 47.6}, "matchedAddress": "1 EXAMPLE WAY, EXAMPLE CITY, WA"}]}})], owner)
    tb = {"city": "Example City", "state": "WA", "lot": None, "street": "1 EXAMPLE WAY", "city_raw": "EXAMPLE CITY"}
    assert asyncio.run(owner.place_tax_bill(tb, "company")) == {"city": "Example City", "state": "WA", "lot": None,
                                                                "point": [-122.33, 47.6]}
    asked = [p for url, p, _ in fake.asked if "census" in url][0]
    assert asked["street"] == "1 EXAMPLE WAY" and asked["state"] == "WA"


def test_a_persons_tax_bill_is_never_placed(monkeypatch):
    from owner_fakes import install
    fake = install(monkeypatch, [], owner)
    tb = {"city": "Example City", "state": "WA", "lot": None, "street": "1 EXAMPLE WAY", "city_raw": "EXAMPLE CITY"}
    assert asyncio.run(owner.place_tax_bill(tb, "person")) == {"city": "Example City", "state": "WA", "lot": None}
    assert fake.asked == []


def test_a_tax_bill_at_its_own_lot_needs_no_lookup(monkeypatch):
    from owner_fakes import install
    fake = install(monkeypatch, [], owner)
    tb = {"city": "Example City", "state": "WA", "lot": 2, "street": "1 EXAMPLE WAY", "city_raw": "EXAMPLE CITY"}
    assert asyncio.run(owner.place_tax_bill(tb, "company"))["lot"] == 2
    assert fake.asked == []


def test_a_trustee_on_the_second_owner_line_is_found():
    t = owner.merged_trust(["DOE FAMILY TRUST", "DOE,JOHN A TR"])
    assert t == {"trust": "Doe Family Trust", "trustees": ["John A Doe"], "co": False}
    t = owner.merged_trust(["DOE,JOHN A CO TR J AND M DOE TRUST", "DOE,MARY B CO TR"])
    assert t["trustees"] == ["John A Doe", "Mary B Doe"] and t["co"] is True


def test_owner_lines_are_read_from_the_brief():
    lines = ["Owner of record: Doe Family Trust.", "Second owner: Doe,john a Tr.", "Site address: 1 EXAMPLE WAY."]
    assert owner.owner_texts(lines) == ["Doe Family Trust", "Doe,john a Tr"]


@pytest.mark.parametrize("trust, guess", [
    ("Doe Jane Revocable Living Trust", "Jane Doe"),
    ("The Michael A Smith Living Trust Dtd 3/4/1999", "Michael A Smith"),
    ("John and Mary Doe Trust", "John and Mary Doe"),
    ("Doe John & Mary Trust", "John and Mary Doe"),
    ("Quorra T Vantblad Trust", "Quorra T Vantblad"),
    ("Alvin Oscar Revocable Trust 09-25-24", "Alvin Oscar"),
    ("Pearl Harbor Trust", None),
    ("Sunset Ridge Trust", None),
    ("Jury Doyle A Revocable Trust", "Doyle A Jury"),
    ("J and M Doe Trust", None),
    ("Doe Family Trust", None),
    ("Sunrise Meadows Trust", None),
    ("Mary Land Trust", None),
    ("John Doe Investments Trust", None),
    (None, None),
])
def test_a_trust_named_after_a_person_gives_a_guess(trust, guess):
    assert owner.name_in_trust(trust) == guess


def test_the_guess_is_only_a_name_and_says_it_is_a_guess():
    lines = owner.trust_lines(owner.trust_parts("DOE JANE REVOCABLE LIVING TRUST"))
    line = [x for x in lines if "Jane Doe" in x][0]
    assert line.startswith("Maybe the owner, a guess") and "does not prove" in line
    assert lines.index(owner.NO_TRUSTEE_LINE) < lines.index(line)


def test_no_guess_when_the_trustee_named_is_the_same_person():
    lines = owner.trust_lines(owner.trust_parts("DOE,JANE TR JANE DOE TRUST"))
    assert not any("guess" in x for x in lines)


@pytest.mark.parametrize("name, line", [
    ("HINDEMITH JESSE&DEBRA", "Owners named in the record: Jesse Hindemith and Debra Hindemith."),
    ("DOE,JOHN A & MARY", "Owners named in the record: John A Doe and Mary Doe."),
    ("DOE JOHN & SMITH MARY", "Owners named in the record: John Doe and Mary Smith."),
    ("JOHN DOE", "Owner named in the record: John Doe."),
    ("ESTATE OF JOHN DOE", None),
    ("ACME LLC", None),
])
def test_a_plain_owner_line_gives_the_people_it_names(name, line):
    assert owner.people_line([name]) == line


def test_an_unknown_name_order_is_said():
    line = owner.people_line(["QUORRA VANTBLAD"])
    assert "Vantblad Quorra" in line and "family name first" in line


def test_short_city_words_in_mail_files_are_spelled_out():
    assert owner_land.city_only("RCHO SANTA FE CA 92067") == "Rancho Santa Fe"
    assert owner_land.city_only("COLORADO SPGS") == "Colorado Springs"


@pytest.mark.parametrize("raw, name", [
    ("JURY DOYLE A", "Doyle A Jury"),
    ("JOHN A DOE", "John A Doe"),
    ("DOE JOHN ALAN", "John Alan Doe"),
    ("JOHN ALAN DOE", "John Alan Doe"),
    ("DOE,JOHN A", "John A Doe"),
])
def test_names_come_out_first_name_first(raw, name):
    assert owner.person_name(raw) == name


def test_a_file_that_writes_first_names_first_keeps_unclear_names_as_written():
    # QUORRA VANTBLAD is on neither name list: the file's habit decides
    assert owner.person_name("QUORRA VANTBLAD", habit=0.1) == "Quorra Vantblad"
    assert owner.person_name("QUORRA VANTBLAD", habit=0.9) == "Vantblad Quorra"
    # a clear name is read the same whatever the habit
    assert owner.person_name("HINDEMITH JESSE", habit=0.1) == "Jesse Hindemith"


@pytest.mark.parametrize("raw, vote", [
    ("DOE,JOHN A", 1), ("JURY DOYLE A", 1), ("JOHN A DOE", -1), ("HINDEMITH JESSE", 1), ("JESSE HINDEMITH", -1),
    ("DOE JOHN TR DOE TRUST", 0), ("ACME LLC", 0), ("ALVIN OSCAR", 0),
])
def test_owner_lines_vote_on_the_files_name_order(raw, vote):
    assert owner_land.habit_evidence(raw) == vote


def test_the_habit_needs_enough_clear_lines(monkeypatch):
    async def few(c, s, params):
        return {"features": [{"attributes": {"OWNER": "JURY DOYLE A"}}] * 5}

    async def many(c, s, params):
        rows = ["JURY DOYLE A"] * 30 + ["JOHN A DOE"] * 10 + ["ACME LLC"] * 50
        return {"features": [{"attributes": {"OWNER": r}} for r in rows]}
    s = {"id": "x", "owner_field": "OWNER", "url": "https://example.test/0"}
    monkeypatch.setattr(owner_land, "ask", few)
    assert asyncio.run(owner_land.name_habit(None, s)) is None
    monkeypatch.setattr(owner_land, "ask", many)
    assert asyncio.run(owner_land.name_habit(None, s)) == 31 / 42


def test_a_buyer_line_counts_as_an_owner_line():
    assert owner.owner_texts(["Buyer in the sale of 4 June 2026: Example Holdings LLC.",
                              "Buyer in the latest sale: Jane Doe."]) == ["Example Holdings LLC", "Jane Doe"]
