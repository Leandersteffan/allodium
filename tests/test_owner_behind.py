"""Who is behind it, on recorded GLEIF, registry and ICIJ answers. No network.
UCC lenders, Form D people and the offshore entity are made up."""

import asyncio
import json

import pytest

from app import brief, owner, owner_behind, owner_net, owner_registry
from owner_fakes import Reply, install, load

MT = brief.SERVICE_BY_ID["montana"]
WNR = "WEYERHAEUSER NR COMPANY"
TNC = "THE NATURE CONSERVANCY"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    owner_net.reset()
    monkeypatch.delenv("ALLODIUM_SEC_CONTACT", raising=False)
    yield
    owner_net.reset()


def gleif(url, params, body):
    if url.endswith("G3VLLZM2CFXAWBULNP79/direct-parent"):
        return load("gleif_wnr_direct_parent.json")
    if url.endswith("549300GJ1IZME7V1JJ28/direct-parent-reporting-exception"):
        return load("gleif_tnc_direct_exception.json")
    if url.endswith("549300GJ1IZME7V1JJ28/ultimate-parent-reporting-exception"):
        return load("gleif_tnc_ultimate_exception.json")
    if "filter[entity.legalName]" in (params or {}):
        n = params["filter[entity.legalName]"]
        return load("gleif_wnr.json") if "WEYERHAEUSER" in n else load("gleif_tnc.json") if "NATURE" in n else {"data": []}
    return Reply({"errors": [{"status": "404"}]}, 404)


def base_routes(**over):
    r = {
        "data.ny.gov": [], "4ykn-tg5h": [], "data.oregon.gov": [], "n7gp-d28j": [], "data.texas.gov": [],
        "data.pa.gov": [], "xfev-8smz": [], "8upq-58vz": [], "ap62-sav4": [],
        "api.gleif.org": gleif,
        "query.wikidata.org": {"results": {"bindings": []}},
        "offshoreleaks": load("icij_wnr.json"),
    }
    r.update(over)
    return list(r.items())


def run(monkeypatch, name, mail_state="WA", **over):
    fake = install(monkeypatch, base_routes(**over), owner_registry, owner_behind)

    async def land(o):
        return {"mail_state": mail_state}
    monkeypatch.setattr(owner, "land_data", land)
    o = owner.Owner(name=name, kind=owner.owner_kind(name), service=MT, value=name, parcel=None, lat=48.2, lon=-114.3)
    return asyncio.run(owner_behind.behind_section(o)), fake


def test_gleif_names_the_direct_parent(monkeypatch):
    s, _ = run(monkeypatch, WNR)
    assert "Direct parent: Weyerhaeuser Company (US-WA), from its LEI record at GLEIF." in s["lines"]
    assert s["links"][0]["url"] == "https://search.gleif.org/#/record/08IRJODWFYBI7QWRGS31"
    assert s["status"] == "ok"


def test_gleif_reason_for_no_parent(monkeypatch):
    s, _ = run(monkeypatch, TNC, mail_state="DC")
    assert "It reports that no known person controls it (direct parent, GLEIF)." in s["lines"]


def test_sec_is_off_without_a_contact(monkeypatch):
    s, fake = run(monkeypatch, WNR)
    assert owner_behind.SEC_OFF_LINE in s["lines"]
    assert not any("sec.gov" in url for url, _, _ in fake.asked)


def test_offshore_leaks_only_on_an_exact_entity_name(monkeypatch):
    s, _ = run(monkeypatch, WNR)   # the recorded answer is an address node, not an entity
    assert not any("Offshore" in line for line in s["lines"])
    hit = {"q0": {"result": [{"id": "10000001", "name": "Example Timber Holdings LLC", "match": False,
                              "types": [{"id": "x", "name": "Entity"}]},
                             {"id": "10000002", "name": "Example Timber Holdings Limited Partnership",
                              "types": [{"id": "x", "name": "Entity"}]}]}}
    s, _ = run(monkeypatch, "EXAMPLE TIMBER HOLDINGS LLC", offshoreleaks=hit)
    assert "A name like this appears in the ICIJ Offshore Leaks database." in s["lines"]
    assert {"label": "ICIJ Offshore Leaks record", "url": "https://offshoreleaks.icij.org/nodes/10000001"} in s["links"]


def test_ucc_lenders_are_organisations_only(monkeypatch):
    debtors = [{"fileid": "111", "organizationname": "EXAMPLE TIMBER HOLDINGS LLC"}]
    secured = [{"fileid": "111", "organizationname": "EXAMPLE FARM CREDIT ACA"},
               {"fileid": "111", "lastname": "Doe", "firstname": "Jane"},
               {"fileid": "111", "organizationname": "JANE DOE"}]
    s, _ = run(monkeypatch, "EXAMPLE TIMBER HOLDINGS LLC", mail_state="CO", **{"8upq-58vz": debtors, "ap62-sav4": secured})
    assert "UCC filings in Colorado list it as a debtor to: EXAMPLE FARM CREDIT ACA." in s["lines"]
    assert owner_behind.UCC_NOTE in s["lines"]
    assert "Doe" not in json.dumps(s) and "DOE" not in json.dumps(s)


def test_nothing_found_in_wyoming_says_why(monkeypatch):
    co = [{"entityname": "EXAMPLE TIMBER HOLDINGS LLC", "jurisdictonofformation": "WYOMING", "principalstate": "WY",
           "entityformdate": "2019-01-01T00:00:00.000", "entitytype": "FLLC"}]
    s, _ = run(monkeypatch, "EXAMPLE TIMBER HOLDINGS LLC", mail_state="WY", **{"4ykn-tg5h": co})
    assert "No public source named a parent, an owner or a lender." in s["lines"]
    assert "Wyoming does not ask a company to name its members or owners." in s["lines"]
    assert owner_behind.FINCEN_LINE in s["lines"]
    assert s["status"] == "empty"


def test_other_organisations_at_the_registry_address(monkeypatch):
    co = [{"entityname": "Example Timber Holdings LLC", "jurisdictonofformation": "COLORADO", "principalstate": "CO",
           "principaladdress1": "1 Example Way", "principalcity": "Denver", "entitytype": "DLLC"}]

    def registry(url, params, body):
        if "principaladdress1" in params.get("$where", ""):
            return [{"entityname": "Example Timber Holdings LLC"}, {"entityname": "Example Land II LLC"},
                    {"entityname": "Example Land III LLC"}, {"entityname": "Jane Doe"}]
        return co
    s, _ = run(monkeypatch, "EXAMPLE TIMBER HOLDINGS LLC", mail_state="CO", **{"4ykn-tg5h": registry})
    assert ("2 other organisations in the Colorado registry give the same principal address: "
            "Example Land II LLC, Example Land III LLC.") in s["lines"]
    assert "1 Example Way" not in json.dumps(s)


def test_a_busy_source_leaves_the_others(monkeypatch):
    s, _ = run(monkeypatch, WNR, offshoreleaks=Reply({}, 429))
    assert "ICIJ Offshore Leaks: This source is busy. Try again in an hour." in s["lines"]
    assert any(line.startswith("Direct parent") for line in s["lines"])


def test_sec_on_reads_exhibit_21_and_form_d(monkeypatch):
    monkeypatch.setenv("ALLODIUM_SEC_CONTACT", "owner-page-test")
    ex21 = {"hits": {"hits": [{"_source": {"file_type": "EX-21.1", "display_names": ["EXAMPLE PARENT CORP  (CIK 0000000042)"],
                                           "ciks": ["0000000042"], "file_date": "2025-02-14"}}]}}
    formd = {"hits": {"hits": [{"_source": {"display_names": ["EXAMPLE TIMBER HOLDINGS LLC  (CIK 0000000077)"],
                                            "ciks": ["0000000077"], "file_date": "2024-05-01", "adsh": "0000000077-24-000001"}}]}}
    xml = ("<edgarSubmission><offeringData/><relatedPersonsList><relatedPersonInfo><relatedPersonName>"
           "<firstName>Jane</firstName><lastName>Example</lastName></relatedPersonName><relatedPersonRelationshipList>"
           "<relationship>Executive Officer</relationship></relatedPersonRelationshipList></relatedPersonInfo>"
           "</relatedPersonsList></edgarSubmission>")

    class Text(Reply):
        text = xml

    def sec(url, params, body):
        if "primary_doc.xml" in url:
            return Text({})
        return ex21 if params.get("forms") == "10-K" else formd
    s, fake = run(monkeypatch, "EXAMPLE TIMBER HOLDINGS LLC", **{"sec.gov": sec})
    assert ("Listed as a subsidiary in the annual report of EXAMPLE PARENT CORP (CIK 42), Exhibit 21, filed 2025."
            in s["lines"])
    assert "It filed 1 Form D notice of a private offering, the latest in 2024." in s["lines"]
    assert "The latest Form D names these related persons: Jane Example (Executive Officer)." in s["lines"]
    sec_asks = [url for url, _, _ in fake.asked if "sec.gov" in url]
    assert sec_asks


def test_ucc_in_another_state_is_only_possible(monkeypatch):
    debtors = [{"fileid": "111", "organizationname": "EXAMPLE TIMBER HOLDINGS LLC"}]
    secured = [{"fileid": "111", "organizationname": "EXAMPLE FARM CREDIT ACA"}]
    s, _ = run(monkeypatch, "EXAMPLE TIMBER HOLDINGS LLC", mail_state="MT", **{"8upq-58vz": debtors, "ap62-sav4": secured})
    assert not any(line.startswith("UCC filings") for line in s["lines"])
    assert any(p.startswith("UCC filings in Colorado") for p in s["possible"])
    assert "No public source named a parent, an owner or a lender." in s["lines"]


def test_a_busy_registry_leaves_a_line_here_too(monkeypatch):
    s, _ = run(monkeypatch, WNR, **{"data.ny.gov": Reply({}, 429)})
    assert "The New York registry: This source is busy. Try again in an hour." in s["lines"]


# ---------- who else files with the SEC from the tax-bill address ----------

ADDR = ("1 EXAMPLE WAY STE 200", "EXAMPLE CITY")


def run_addr(monkeypatch, name="YP EXAMPLE LLC", address=ADDR, mail_state="CA", contact="someone@example.org",
             **over):
    if contact:
        monkeypatch.setenv("ALLODIUM_SEC_CONTACT", contact)
    else:
        monkeypatch.delenv("ALLODIUM_SEC_CONTACT", raising=False)
    fake = install(monkeypatch, base_routes(**{"efts.sec.gov": load("efts_address_made_up.json"), **over}),
                   owner_registry, owner_behind)

    async def land(o):
        return {"mail_state": mail_state, "mail_address": address}
    monkeypatch.setattr(owner, "land_data", land)
    o = owner.Owner(name=name, kind=owner.owner_kind(name), service=MT, value=name, parcel=None, lat=45.2, lon=-111.3)
    return asyncio.run(owner_behind.behind_section(o)), fake


def addr_asks(fake):
    """The address searches: the SEC asks that are not about the owner's own name."""
    return [p for url, p, _ in fake.asked if "efts.sec.gov" in url and "YP EXAMPLE" not in p.get("q", "")]


def test_the_tax_bill_address_is_searched_with_the_sec_contact(monkeypatch):
    s, fake = run_addr(monkeypatch)
    asks = addr_asks(fake)
    assert len(asks) == 1 and asks[0]["q"] == '"1 EXAMPLE"'
    ua = [h for url, h in fake.headers if "efts.sec.gov" in url][0]["User-Agent"]
    assert "someone@example.org" in ua


def test_without_the_sec_contact_the_address_is_not_searched(monkeypatch):
    s, fake = run_addr(monkeypatch, contact="")
    assert not addr_asks(fake)
    assert owner_behind.SEC_OFF_LINE in s["lines"]
    assert "ALLODIUM_SEC_CONTACT" in owner_behind.SEC_OFF_LINE and ".env" in owner_behind.SEC_OFF_LINE


def test_address_filers_are_organisations_in_its_state_and_the_address_is_not_shown(monkeypatch):
    s, _ = run_addr(monkeypatch)
    line = next(x for x in s["lines"] if x.startswith("The tax-bill address is also used"))
    assert line.startswith("The tax-bill address is also used in SEC filings by EXAMPLE ADVISORS LLC, "
                           "Sample Growth Fund I, L.P., Placeholder Ventures Inc. and 1 other.")
    assert "probably an accounting firm, law office or manager that handles mail for many clients" in line
    text = json.dumps(s).upper()
    assert "DOE" not in text and "FARAWAY" not in text
    assert "EXAMPLE WAY" not in text and "EXAMPLE CITY" not in text
    assert "It files with the SEC from its tax-bill address itself." in s["lines"]


def test_one_or_two_address_filers_are_a_plain_guess(monkeypatch):
    one = {"hits": {"hits": [load("efts_address_made_up.json")["hits"]["hits"][0]]}}
    s, _ = run_addr(monkeypatch, **{"efts.sec.gov": one})
    line = next(x for x in s["lines"] if x.startswith("The tax-bill address is also used"))
    assert line == ("The tax-bill address is also used in SEC filings by EXAMPLE ADVISORS LLC. A guess: it may "
                    "manage this company's affairs or handle its mail.")


@pytest.mark.parametrize("address", [("PO BOX 12", "EXAMPLE CITY"), ("C/O EXAMPLE CPA", "EXAMPLE CITY"),
                                     ("251 LITTLE FALLS DR", "WILMINGTON"), ("EXAMPLE RANCH RD", "EXAMPLE CITY"),
                                     None])
def test_no_street_number_a_box_or_an_agent_office_is_not_searched(monkeypatch, address):
    s, fake = run_addr(monkeypatch, address=address)
    assert not addr_asks(fake)
    assert not any(x.startswith("The tax-bill address") for x in s["lines"])


def test_a_refused_or_busy_address_search_says_so(monkeypatch):
    s, _ = run_addr(monkeypatch, **{"efts.sec.gov": Reply({}, 403)})
    assert owner_behind.SEC_REFUSED_LINE in s["lines"]
    owner_net.reset()
    s, _ = run_addr(monkeypatch, **{"efts.sec.gov": Reply({}, 429)})
    assert "SEC full-text search: This source is busy. Try again in an hour." in s["lines"]


def test_the_address_search_is_cached(monkeypatch):
    run_addr(monkeypatch)
    _, fake = run_addr(monkeypatch)
    assert not addr_asks(fake)


def test_no_filers_says_nothing_about_the_address(monkeypatch):
    s, _ = run_addr(monkeypatch, **{"efts.sec.gov": {"hits": {"hits": []}}})
    assert not any(x.startswith(("The tax-bill address", "It files")) for x in s["lines"])
