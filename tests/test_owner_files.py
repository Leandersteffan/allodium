"""The owner page on every parcel file that names owners: mailing-address columns in each file's layout, split
purchase dates, and land queries that each server's SQL accepts. No network. Every name and address is made up."""

import asyncio

import pytest

from app import brief, owner_land, owner_net


@pytest.fixture(autouse=True)
def fresh():
    owner_net.reset()
    owner_land.WAY.clear()
    owner_land.NO_PAGE_SIZE.clear()
    yield
    owner_net.reset()
    owner_land.WAY.clear()
    owner_land.NO_PAGE_SIZE.clear()


def svc(id_, **kw):
    s = dict(brief.SERVICE_BY_ID[id_])
    s.update(kw)
    return s


# ---------- mailing address columns ----------

def test_separate_columns():
    s = svc("florida")
    a = {"OWN_ADDR1": "100 EXAMPLE BLVD STE 4", "OWN_CITY": "MIAMI", "OWN_STATE": "FL"}
    assert owner_land.mail_of(s, a) == ("100 EXAMPLE BLVD STE 4", "MIAMI", "FL")


def test_the_state_is_read_from_the_city_line_when_the_file_has_no_state_column():
    s = svc("los-angeles-county")
    a = {"MailAddress": "1 EXAMPLE WAY", "MailCity": "SHERMAN OAKS CA"}
    assert owner_land.mail_of(s, a) == ("1 EXAMPLE WAY", "SHERMAN OAKS CA", "CA")
    s = svc("scott-county-iowa")
    assert owner_land.mail_of(s, {"MailAddr1": "PO BOX 1", "MailAddr3": "BETTENDORF, IA 52722"})[2] == "IA"


def test_a_blank_state_column_falls_back_to_the_city_line():
    s = svc("north-carolina")
    a = {"mailadd": "PO BOX 7     RALEIGH, NC  27601", "mcity": "", "mstate": " "}
    street, city, state = owner_land.mail_of(s, a)
    assert (street, city, state) == ("PO BOX 7", "RALEIGH", "NC")


@pytest.mark.parametrize("line,street,city,state", [
    ("100 EXAMPLE RD   RICHLAND, WA 99352", "100 EXAMPLE RD", "RICHLAND", "WA"),
    ("PO BOX 12 , MADISON, WI 53701", "PO BOX 12", "MADISON", "WI"),
    ("12 Example St - Juneau, AK  99801-1234", "12 Example St", "Juneau", "AK"),
    ("5 EXAMPLE AVE, STE 2, CHARLESTON, WV 25301", "5 EXAMPLE AVE, STE 2", "CHARLESTON", "WV"),
])
def test_a_whole_address_in_one_column_is_split(line, street, city, state):
    s = svc("benton-county")
    assert owner_land.mail_of(s, {"owner_address": line}) == (street, city, state)


def test_a_street_line_without_a_zip_gives_no_state():
    # NE and CT here are a direction and a street type, not Nebraska and Connecticut
    s = svc("benton-county")
    assert owner_land.mail_of(s, {"owner_address": "100 EXAMPLE ST NE"}) == ("100 EXAMPLE ST NE", None, None)
    assert owner_land.state_in("12 EXAMPLE CT", need_zip=True) is None


def test_a_care_of_line_is_not_split():
    s = svc("wisconsin")
    street, city, _ = owner_land.mail_of(s, {"PSTLADRESS": "C/O EXAMPLE CPA, 1 MAIN ST, MADISON, WI 53701"})
    assert city is None and street.startswith("C/O")


def test_several_street_columns_take_the_last_filled_in():
    s = svc("chelan-county")
    pre = "sde_CHELAN_PACS_TABLE_"
    a = {pre + "Address_1": "C/O EXAMPLE MANAGER", pre + "Address_2": "1 EXAMPLE ST", pre + "Address_3": "",
         pre + "City": "WENATCHEE", pre + "State": "WA"}
    p = owner_land.mail_parts(s, a)
    assert (p["street"], p["street_col"]) == ("1 EXAMPLE ST", pre + "Address_2")
    a[pre + "Address_1"], a[pre + "Address_2"] = "1 EXAMPLE ST", ""
    assert owner_land.mail_parts(s, a)["street_col"] == pre + "Address_1"


def test_several_city_columns_take_the_first_filled_in_and_find_the_state_in_any():
    s = svc("minnesota")
    a = {"own_add_l1": "1 Example Rd", "own_add_l2": "Example Town", "own_add_l3": "Mn"}
    assert owner_land.mail_of(s, a) == ("1 Example Rd", "Example Town", "MN")
    a = {"own_add_l1": "1 Example Rd", "own_add_l2": None, "own_add_l3": "Example Town, MN 55101"}
    assert owner_land.mail_of(s, a) == ("1 Example Rd", "Example Town, MN 55101", "MN")


def test_mail_columns_are_asked_for_but_never_reach_the_browser():
    s = svc("chelan-county")
    asked = owner_land.out_fields(s).split(",")
    assert "sde_CHELAN_PACS_TABLE_Address_3" in asked and "sde_CHELAN_PACS_TABLE_State" in asked


# ---------- purchase dates ----------

def test_a_year_and_month_date():
    s = svc("florida")
    assert owner_land.date_of(s, {"SALE_YR1": 2019, "SALE_MO1": "03"}) == "March 2019"
    assert owner_land.date_of(s, {"SALE_YR1": 0, "SALE_MO1": " "}) is None
    assert owner_land.date_of(s, {"SALE_YR1": 2019, "SALE_MO1": "13"}) is None


def test_a_one_column_date():
    assert owner_land.date_of(svc("mississippi-west"), {"DEEDDATE": "6/3/2009"}) == "3 June 2009"
    assert owner_land.date_of(svc("anchorage"), {"Deed_Date": 1489665600000}) == "16 March 2017"


# ---------- queries each server accepts ----------

class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx
            req = httpx.Request("GET", "https://example.test")
            raise httpx.HTTPStatusError("x", request=req, response=httpx.Response(self.status_code, request=req))

    def json(self):
        return self.data


class Layer:
    """A parcel layer with a few owners. refuse(where) says which where clauses its SQL turns away."""

    def __init__(self, s, owners, refuse=lambda w: False, status=None):
        self.s, self.owners, self.refuse, self.status = s, owners, refuse, status
        self.asked, self.posted = [], []

    def answer(self, p):
        where = p.get("where", "")
        self.asked.append(where)
        if self.refuse(where):
            if self.status:
                return Reply({}, self.status)
            return Reply({"error": {"code": 400, "message": "Unable to complete operation."}})
        f = self.s["owner_field"]
        if p.get("returnCountOnly"):
            return Reply({"count": sum(1 for o in self.owners if owner_land.sql_text(o["attributes"][f]) in where)})
        if p.get("returnDistinctValues"):
            if " >= " in where:
                import re
                lo_hi = re.findall(r">= '((?:[^']|'')*)' AND \S+ < '((?:[^']|'')*)'", where)
                names = {o["attributes"][f] for o in self.owners
                         if any(lo.replace("''", "'") <= o["attributes"][f] < hi.replace("''", "'")
                                for lo, hi in lo_hi)}
            else:
                names = {o["attributes"][f] for o in self.owners}
            return Reply({"features": [{"attributes": {f: n}} for n in sorted(names)]})
        return Reply({"features": [o for o in self.owners if owner_land.sql_text(o["attributes"][f]) in where]})

    async def get(self, url, params=None, timeout=None):
        return self.answer(dict(params or {}))

    async def post(self, url, data=None, timeout=None):
        self.posted.append(data)
        return self.answer(dict(data or {}))


def rows(s, name, n=2, **extra):
    f = s["owner_field"]
    return [{"attributes": {f: name, **extra}, "geometry": None} for _ in range(n)]


def test_a_server_that_refuses_upper_and_like_is_asked_for_a_range():
    s = svc("detroit")
    layer = Layer(s, rows(s, "EXAMPLE HOLDINGS LLC") + rows(s, "EXAMPLE HOLDINGS, LLC", 1),
                  refuse=lambda w: " LIKE " in w)
    names = asyncio.run(owner_land.spellings(layer, s, "EXAMPLE HOLDINGS LLC"))
    assert set(names) == {"EXAMPLE HOLDINGS LLC", "EXAMPLE HOLDINGS, LLC"}
    assert any(" >= 'EXAMPLE' AND " in w for w in layer.asked)
    # the next time the refused ways are not asked again
    layer.asked.clear()
    owner_net.reset()
    asyncio.run(owner_land.spellings(layer, s, "EXAMPLE HOLDINGS LLC"))
    assert not any(" LIKE " in w for w in layer.asked)


def test_a_server_that_takes_no_prefix_query_still_lists_the_exact_name():
    s = svc("detroit")
    layer = Layer(s, rows(s, "EXAMPLE HOLDINGS LLC", 3), refuse=lambda w: " LIKE " in w or " >= " in w)
    h = asyncio.run(owner_land.holdings(layer, s, "EXAMPLE HOLDINGS LLC", "company"))
    assert h["searchable"] and h["count"] == 3 and h["same"] == [] and h["similar"] == []


def test_a_file_marked_like_false_is_never_asked_with_like():
    s = svc("marion-county")
    assert s["like"] is False
    layer = Layer(s, rows(s, "EXAMPLE HOLDINGS LLC"), refuse=lambda w: " LIKE " in w, status=429)
    h = asyncio.run(owner_land.holdings(layer, s, "EXAMPLE HOLDINGS LLC", "company"))
    assert h["count"] == 2
    assert not any(" LIKE " in w for w in layer.asked)


def test_a_429_from_one_server_does_not_stop_the_others():
    md = svc("marion-county", like=True)
    busy = Layer(md, rows(md, "EXAMPLE HOLDINGS LLC"), refuse=lambda w: True, status=429)
    with pytest.raises(owner_net.Busy):
        asyncio.run(owner_land.holdings(busy, md, "EXAMPLE HOLDINGS LLC", "company"))
    fl = svc("florida")
    ok = Layer(fl, rows(fl, "EXAMPLE HOLDINGS LLC", OWN_STATE="FL"))
    assert asyncio.run(owner_land.holdings(ok, fl, "EXAMPLE HOLDINGS LLC", "company"))["count"] == 2


@pytest.mark.parametrize("name", ["EXAMPLE FAMILY TRUST & EXAMPLE VENTURES LLC", "100% EXAMPLE LAND LLC",
                                  "O'EXAMPLE & SONS, INC.", "EXAMPLE_ONE [A] LLC"])
def test_like_patterns_end_in_one_wildcard_and_names_go_in_quoted(name):
    # Florida and Massachusetts refuse a LIKE with a wildcard before the end, such as '%TRUST%&%LLC%'
    for words in (1, 2):
        p = owner_land.like_prefix(name, words)
        for where in owner_land.prefix_wheres(svc("florida"), "OWN_NAME", p):
            for pattern in __import__("re").findall(r"LIKE '((?:[^']|'')*)'", where):
                assert "%" not in pattern[:-1] and pattern.endswith("%") and "_" not in pattern
    assert owner_land.in_list("OWN_NAME", [name]) == "OWN_NAME IN (" + owner_land.sql_text(name) + ")"


def test_a_joint_owner_with_an_ampersand_is_found_in_florida():
    s = svc("florida")
    name = "EXAMPLE FAMILY TRUST & EXAMPLE VENTURES LLC"
    layer = Layer(s, rows(s, name, 2, OWN_ADDR1="1 EXAMPLE WAY", OWN_CITY="MIAMI", OWN_STATE="FL",
                          SALE_YR1=2020, SALE_MO1="07"),
                  refuse=lambda w: "%" in w.split("LIKE '")[-1][:-2] if "LIKE" in w else False)
    h = asyncio.run(owner_land.holdings(layer, s, name, "company"))
    assert h["count"] == 2 and h["mail_state"] == "FL"
    assert h["lots"][0]["date"] == "July 2020"
    assert "1 EXAMPLE WAY" not in str(owner_land.public(h))


def test_a_long_list_of_names_goes_as_a_post():
    s = svc("florida")
    names = [f"EXAMPLE HOLDINGS {i} LLC" for i in range(60)]
    layer = Layer(s, rows(s, names[0]))
    asyncio.run(owner_land.land_of(layer, s, names))
    assert layer.posted and len(layer.posted[0]["where"]) > owner_land.LONG_WHERE


def test_the_shared_address_query_uses_the_column_the_street_came_from():
    s = svc("walla-walla-county")
    mine = rows(s, "EXAMPLE ORCHARDS LLC", 1, py_addr_line1=None, py_addr_line2="9 EXAMPLE RD",
                py_addr_city="WALLA WALLA", py_addr_state="WA")
    theirs = rows(s, "EXAMPLE PACKING LLC", 1, py_addr_line1=None, py_addr_line2="9 EXAMPLE RD",
                  py_addr_city="WALLA WALLA", py_addr_state="WA")
    layer = Layer(s, mine + theirs)
    seen = []

    async def get(url, params=None, timeout=None):
        w = (params or {}).get("where", "")
        if "py_addr_line2 = " in w:
            seen.append(w)
            f = s["owner_field"]
            return Reply({"features": [{"attributes": {f: "EXAMPLE PACKING LLC"}},
                                       {"attributes": {f: "EXAMPLE ORCHARDS LLC"}}]})
        return layer.answer(dict(params or {}))
    layer.get = get
    h = asyncio.run(owner_land.holdings(layer, s, "EXAMPLE ORCHARDS LLC", "company"))
    assert seen and "py_addr_city = 'WALLA WALLA'" in seen[0]
    assert h["shared"] == ["EXAMPLE PACKING LLC"] and h["mail_state"] == "WA"


def test_a_server_that_refuses_distinct_values_with_a_page_size_is_asked_without_it():
    # Los Angeles and many other map servers answer "Failed to execute query." to this pair
    s = svc("los-angeles-county")
    layer = Layer(s, rows(s, "EXAMPLE HOLDINGS LLC", 2, MailAddress="1 EXAMPLE WAY", MailCity="EXAMPLE CITY CA"))
    plain = layer.answer

    def answer(p):
        if p.get("returnDistinctValues") and p.get("resultRecordCount"):
            layer.asked.append(p.get("where", ""))
            return Reply({"error": {"code": 400, "message": "Failed to execute query."}})
        return plain(p)
    layer.answer = answer
    h = asyncio.run(owner_land.holdings(layer, s, "EXAMPLE HOLDINGS LLC", "company"))
    assert h["count"] == 2 and h["mail_state"] == "CA"
    assert h["shared_note"] is None   # the same-address search answered
    assert s["id"] in owner_land.NO_PAGE_SIZE


@pytest.mark.parametrize("id_", ["florida", "massachusetts", "detroit", "mississippi-west", "mississippi-east"])
def test_a_file_too_slow_to_search_by_address_still_gives_the_tax_bill_state(id_):
    s = svc(id_)
    assert s["by_address"] is False and s["mail"]
    m = s["mail"]
    layer = Layer(s, rows(s, "EXAMPLE HOLDINGS LLC", 2, **{m[0]: "1 EXAMPLE WAY", m[1]: "EXAMPLE", m[2]: "TN"}))
    h = asyncio.run(owner_land.holdings(layer, s, "EXAMPLE HOLDINGS LLC", "company"))
    assert h["mail_state"] == "TN" and h["shared"] == [] and h["shared_note"] == owner_land.SLOW_ADDRESS_LINE
    assert not any(m[0] + " = " in w for w in layer.asked)
