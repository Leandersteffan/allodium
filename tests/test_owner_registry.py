"""Registration, on recorded registry and GLEIF answers for Weyerhaeuser NR Company. No network.
Officer names and addresses in the fixtures are made up."""

import asyncio
import json

import pytest

from app import brief, owner, owner_net, owner_registry
from owner_fakes import Reply, install, load

MT = brief.SERVICE_BY_ID["montana"]
WNR = "WEYERHAEUSER NR COMPANY"


@pytest.fixture(autouse=True)
def fresh():
    owner_net.reset()
    yield
    owner_net.reset()


def routes(**over):
    r = {
        "data.ny.gov": load("ny_wnr.json"),
        "4ykn-tg5h": load("co_wnr.json"),
        "data.oregon.gov": load("or_wnr.json"),
        "n7gp-d28j": load("ct_wnr.json"),
        "ka36-64k6": load("ct_principals_made_up.json"),
        "data.texas.gov": load("tx_wnr.json"),
        "data.pa.gov": [],
        "api.gleif.org": load("gleif_wnr.json"),
        "query.wikidata.org": {"results": {"bindings": []}},
    }
    r.update(over)
    return list(r.items())


def section_for(monkeypatch, name=WNR, kind="company", mail_state="WA", **over):
    fake = install(monkeypatch, routes(**over), owner_registry)

    async def land(o):
        return {"mail_state": mail_state}
    monkeypatch.setattr(owner, "land_data", land)
    o = owner.Owner(name=name, kind=kind, service=MT, value=name, parcel=None, lat=48.23, lon=-114.29)
    return asyncio.run(owner_registry.registration_section(o)), fake


def test_a_registry_hit_with_the_mailing_state_is_fact(monkeypatch):
    s, _ = section_for(monkeypatch)
    assert s["lines"][0] == ("Registered in New York since 2008 as a foreign business corporation "
                             "formed in Washington.")
    assert "Registered agent: Corporation Service Company." in s["lines"]
    assert "Officers on file: Chairman or chief executive: Jane Q Example." in s["lines"]
    assert "LEI record: WEYERHAEUSER NR COMPANY, created 2008, jurisdiction US-WA, status active." in s["lines"]
    assert s["ids"]["lei"]["value"] == "G3VLLZM2CFXAWBULNP79"
    assert s["registered"] == "registered in Washington · since 2008"
    assert s["status"] == "ok"


def test_no_home_address_or_email_reaches_the_answer(monkeypatch):
    s, _ = section_for(monkeypatch)
    text = json.dumps(s).upper()
    assert "MADE UP LANE" not in text and "NOWHERE" not in text and "@" not in text
    assert "OCCIDENTAL" not in text


def test_without_a_state_to_check_a_name_match_is_only_possible(monkeypatch):
    s, _ = section_for(monkeypatch, mail_state=None)
    assert not any(line.startswith("Registered in") for line in s["lines"])
    assert any(p.startswith("New York registry: WEYERHAEUSER NR COMPANY, formed in Washington") and
               p.endswith("The name matches; the roll gives no mailing state to check it against.") for p in s["possible"])
    assert any(p.startswith("LEI record") for p in s["possible"])
    assert "lei" not in s.get("ids", {})


def test_the_mailing_states_registry_goes_first():
    assert [c for c, _ in owner_registry.ordered("CO")] == ["CO", "NY", "OR", "CT", "TX", "PA"]
    assert [c for c, _ in owner_registry.ordered("WA")] == ["NY", "CO", "OR", "CT", "TX", "PA"]


def test_a_foreign_registration_whose_states_disagree_is_only_possible(monkeypatch):
    s, _ = section_for(monkeypatch, mail_state="CO")
    assert not any(line.startswith("Registered in") for line in s["lines"])
    assert any(p.startswith("Colorado registry") and p.endswith(
        "The name matches, but none of its states is the roll's mailing state.") for p in s["possible"])


def test_a_busy_registry_gives_its_line_and_the_next_one_answers(monkeypatch):
    s, _ = section_for(monkeypatch, **{"data.ny.gov": Reply({}, 429)})
    assert "The New York registry: This source is busy. Try again in an hour." in s["lines"]
    assert any(line.startswith("Registered in Colorado") for line in s["lines"])


def test_connecticut_officers_are_asked_for_name_and_title_only(monkeypatch):
    fake = install(monkeypatch, routes(), owner_registry)
    m = asyncio.run(owner_registry.ct(WNR))
    assert m.officers == ["President: Jane Q. Example", "Secretary: John R. Sample"]
    ask = next(p for url, p, _ in fake.asked if "ka36-64k6" in url)
    assert ask["$select"] == "name__c,designation"
    assert m.formed_in == "Washington" and m.since == "2008"


def test_a_government_owner_gets_one_line(monkeypatch):
    s, fake = section_for(monkeypatch, name="STATE OF MONTANA", kind="government")
    assert s["lines"] == ["A public body. Its land is held for the public."]
    assert fake.asked == []


def test_no_record_anywhere_links_the_states_search(monkeypatch):
    empty = {k: [] for k in ("data.ny.gov", "4ykn-tg5h", "data.oregon.gov", "n7gp-d28j", "data.texas.gov")}
    s, _ = section_for(monkeypatch, name="EXAMPLE TIMBER HOLDINGS LLC", **empty,
                       **{"api.gleif.org": {"data": []}})
    assert s["lines"][0] == "No open registry connected here has a record under this exact name."
    assert [x["url"] for x in s["links"]] == [owner_registry.STATE_SEARCH[c] for c in ("MT", "WA", "DE")]
    assert s["links"][0]["label"] == "Look it up in Montana (the land is in Montana)"
    assert s["links"][1]["label"] == "Look it up in Washington (the tax bill goes to Washington)"
    assert s["links"][2]["label"] == "Look it up in Delaware (many companies are formed there)"
    assert all(x["copy"] for x in s["links"])
    assert s["status"] == "empty"


def test_the_land_state_link_is_not_repeated_when_the_mail_goes_there_too(monkeypatch):
    empty = {k: [] for k in ("data.ny.gov", "4ykn-tg5h", "data.oregon.gov", "n7gp-d28j", "data.texas.gov")}
    s, _ = section_for(monkeypatch, name="EXAMPLE TIMBER HOLDINGS LLC", mail_state="MT", **empty,
                       **{"api.gleif.org": {"data": []}})
    assert [x["url"] for x in s["links"]] == [owner_registry.STATE_SEARCH["MT"], owner_registry.STATE_SEARCH["DE"]]


def test_every_us_parcel_file_knows_its_state():
    canada = {"british-columbia", "saskatchewan", "prince-edward-island", "nova-scotia", "new-brunswick"}
    for sid, s in brief.SERVICE_BY_ID.items():
        code = owner_registry.land_state(s)
        if sid in canada:
            assert code is None, sid
        else:
            assert code in owner_registry.STATES, sid
    assert owner_registry.land_state(brief.SERVICE_BY_ID["marion-county"]) == "IN"
    assert owner_registry.land_state(brief.SERVICE_BY_ID["mississippi-east"]) == "MS"
    assert owner_registry.land_state(brief.SERVICE_BY_ID["oakland"]) == "CA"


def test_a_different_company_with_a_similar_name_is_not_matched(monkeypatch):
    s, _ = section_for(monkeypatch, name="WEYERHAEUSER COMPANY")
    assert not any("NR" in line for line in s["lines"])
    assert not any("NR" in p for p in s.get("possible", []))


def test_opencorporates_fills_in_when_no_open_registry_has_it(monkeypatch):
    from app import owner_oc

    async def oc(name, land, mail):
        assert (land, mail) == ("MT", "WA")
        return {"lines": ["OpenCorporates: registered in Washington since 2004, number 1, status Active."],
                "links": [{"label": "The OpenCorporates record", "url": "https://opencorporates.com/companies/us_wa/1"}],
                "registered": "registered in Washington · since 2004"}
    monkeypatch.setattr(owner_oc, "oc_lines", oc)
    empty = {k: [] for k in ("data.ny.gov", "4ykn-tg5h", "data.oregon.gov", "n7gp-d28j", "data.texas.gov")}
    s, _ = section_for(monkeypatch, name="EXAMPLE TIMBER HOLDINGS LLC", **empty, **{"api.gleif.org": {"data": []}})
    assert s["lines"][0] == "OpenCorporates: registered in Washington since 2004, number 1, status Active."
    assert s["registered"] == "registered in Washington · since 2004" and s["status"] == "ok"
    assert "OpenCorporates" in s["source"]
    assert s["links"][0]["url"].startswith("https://opencorporates.com/")


def test_without_an_opencorporates_hit_the_search_links_stay(monkeypatch):
    from app import owner_oc

    async def oc(name, land, mail):
        return {"lines": [owner_oc.NO_KEY_LINE], "links": [], "registered": None}
    monkeypatch.setattr(owner_oc, "oc_lines", oc)
    empty = {k: [] for k in ("data.ny.gov", "4ykn-tg5h", "data.oregon.gov", "n7gp-d28j", "data.texas.gov")}
    s, _ = section_for(monkeypatch, name="EXAMPLE TIMBER HOLDINGS LLC", **empty, **{"api.gleif.org": {"data": []}})
    assert owner_oc.NO_KEY_LINE in s["lines"] and s["status"] == "empty"
    assert [x["url"] for x in s["links"]][:1] == [owner_registry.STATE_SEARCH["MT"]]


@pytest.mark.parametrize("name, term", [
    ("R S F SUNNYDALE LLC", "RSF SUNNYDALE"),
    ("YP EIGHT LLC", "YP EIGHT"),
    ("THE NATURE CONSERVANCY", "NATURE CONSERVANCY"),
    ("WEYERHAEUSER NR COMPANY", "WEYERHAEUSER NR"),
    ("A.B.C. HOLDINGS, L.L.C.", "ABC HOLDINGS"),
    ("SMITH & JONES PROPERTIES LP", "SMITH & JONES PROPERTIES"),
    ("1035 LAKESIDE LLC", "1035 LAKESIDE"),
    ("LLC", "LLC"),
])
def test_the_copied_search_term_is_what_state_searches_find(name, term):
    assert owner_registry.search_term(name) == term


def test_search_links_carry_the_term_to_copy():
    links = owner_registry.search_links("CA", "NV", "R S F SUNNYDALE LLC")
    assert [x["copy"] for x in links] == ["RSF SUNNYDALE"] * 3


def test_every_state_has_a_search_page_and_delaware_is_listed_once():
    assert set(owner_registry.STATES) <= set(owner_registry.STATE_SEARCH)
    links = owner_registry.search_links("DE", "DE", "EXAMPLE LLC")
    assert [x["url"] for x in links] == [owner_registry.STATE_SEARCH["DE"]]
    assert links[0]["label"] == "Look it up in Delaware (the land is in Delaware)"


def test_the_search_links_stay_when_a_registry_finds_the_company(monkeypatch):
    s, _ = section_for(monkeypatch)
    assert s["status"] == "ok"
    assert [x["url"] for x in s["links"] if x["label"].startswith("Look it up")][-1] == \
        owner_registry.STATE_SEARCH["DE"]
