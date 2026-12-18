"""Money, on recorded ProPublica and USAspending answers for The Nature Conservancy. No network."""

import asyncio
import copy

import pytest

from app import brief, owner, owner_money, owner_net, owner_registry
from owner_fakes import Reply, install, load

MT = brief.SERVICE_BY_ID["montana"]
TNC = "THE NATURE CONSERVANCY"
TOP = "f4c98aa6-d977-f0bf-9a0f-43d4df01359a-R"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    owner_net.reset()
    monkeypatch.delenv("ALLODIUM_SEC_CONTACT", raising=False)
    yield
    owner_net.reset()


def profile(url, params, body):
    p = load("usa_profile_tnc.json")
    if TOP not in url:   # every other recipient of that name is placed elsewhere
        p = copy.deepcopy(p)
        p["location"]["state_code"] = "MT"
        p["uei"] = "EXAMPLEUEI00"
        p["name"] = "THE NATURE CONSERVANCY"
    return p


def routes(**over):
    r = {
        "nonprofits/api/v2/search.json": load("pp_search_tnc.json"),
        "nonprofits/api/v2/organizations/530242652.json": load("pp_org_tnc.json"),
        "spending_over_time": load("usa_time_tnc.json"),
        "/api/v2/recipient/f": profile,
        "/api/v2/recipient/": load("usa_recipients_tnc.json"),
        "api.gleif.org": {"data": []},
        "query.wikidata.org": {"results": {"bindings": []}},
    }
    r.update(over)
    return list(r.items())


def run(monkeypatch, name=TNC, kind="nonprofit", mail_state="VA", value=12345678.0, **over):
    fake = install(monkeypatch, routes(**over), owner_registry, owner_money)

    async def land(o):
        return {"mail_state": mail_state, "value": value}
    monkeypatch.setattr(owner, "land_data", land)
    o = owner.Owner(name=name, kind=kind, service=MT, value=name, parcel=None, lat=46.0, lon=-112.0)
    return asyncio.run(owner_money.money_section(o)), fake


def test_a_nonprofit_gets_its_latest_990(monkeypatch):
    s, _ = run(monkeypatch)
    assert ("Latest 990 (2024): revenue $1.48B, assets $9.50B. Officer pay in total: $5.7M. "
            "From its IRS Form 990, via ProPublica.") in s["lines"]
    assert s["ids"]["ein"]["value"] == "530242652"


def test_usaspending_sums_by_type_for_the_recipient_in_the_same_state(monkeypatch):
    s, _ = run(monkeypatch)
    fed = next(line for line in s["lines"] if line.startswith("Federal money"))
    assert fed.startswith("Federal money obligated since fiscal 2018: ")
    assert "grants $" in fed and "other $" in fed
    assert "Matched on USAspending as THE NATURE CONSERVANCY in VA." in s["lines"]
    assert s["ids"]["uei"]["value"] == "THG1JDUEQKQ8"


def test_recipients_elsewhere_are_only_possible(monkeypatch):
    s, _ = run(monkeypatch, mail_state="OR")
    assert not any(line.startswith("Federal money") for line in s["lines"])
    assert any(p.startswith("USAspending recipient THE NATURE CONSERVANCY in VA") for p in s["possible"])
    assert any(p.startswith("Nonprofit Explorer: Nature Conservancy in VA") for p in s["possible"])
    assert "uei" not in s.get("ids", {})


def test_a_private_company_without_the_sec_lookup(monkeypatch):
    s, fake = run(monkeypatch, name="EXAMPLE TIMBER HOLDINGS LLC", kind="company",
                  **{"/api/v2/recipient/": {"results": []}})
    assert owner_money.PRIVATE_LINE in s["lines"]
    assert owner_money.SEC_OFF_LINE in s["lines"]
    assert not any("sec.gov" in url for url, _, _ in fake.asked)


def test_the_roll_total_always_shows(monkeypatch):
    s, _ = run(monkeypatch, name="EXAMPLE TIMBER HOLDINGS LLC", kind="company",
               **{"/api/v2/recipient/": {"results": []}})
    assert "The land listed in this file: $12.3M on the roll. A roll value is the assessor's figure, not a sale price." \
        in s["lines"]


def test_a_busy_usaspending_leaves_the_990(monkeypatch):
    s, _ = run(monkeypatch, **{"/api/v2/recipient/": Reply({}, 429)})
    assert "USAspending: This source is busy. Try again in an hour." in s["lines"]
    assert any(line.startswith("Latest 990") for line in s["lines"])


def test_sec_facts_for_a_listed_parent(monkeypatch):
    monkeypatch.setenv("ALLODIUM_SEC_CONTACT", "owner-page-test")
    facts = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 7.1e9, "form": "10-K", "fp": "FY"},
            {"start": "2025-01-01", "end": "2025-12-31", "val": 6.905e9, "form": "10-K", "fp": "FY"},
            {"start": "2025-07-01", "end": "2025-09-30", "val": 1.7e9, "form": "10-Q", "fp": "Q3"}]}},
        "Assets": {"units": {"USD": [{"end": "2025-12-31", "val": 16.613e9, "form": "10-K", "fp": "FY"}]}}}}}

    def gleif(url, params, body):
        if url.endswith("/direct-parent"):
            return load("gleif_wnr_direct_parent.json")
        return load("gleif_wnr.json")

    def wd(url, params, body):
        if "08IRJODWFYBI7QWRGS31" in params["query"]:
            return load("wikidata_weyerhaeuser.json")
        return {"results": {"bindings": []}}
    s, fake = run(monkeypatch, name="WEYERHAEUSER NR COMPANY", kind="company", mail_state="WA",
                  **{"api.gleif.org": gleif, "query.wikidata.org": wd, "data.sec.gov": facts,
                     "/api/v2/recipient/": {"results": []}})
    assert ("Revenue 2025: $6.91B. Assets: $16.61B. These are the parent's figures, from its SEC filings."
            in s["lines"])
    sec = [url for url, _, _ in fake.asked if "data.sec.gov" in url]
    assert sec == ["https://data.sec.gov/api/xbrl/companyfacts/CIK0000106535.json"]


def test_one_recipient_listed_at_several_levels_counts_once(monkeypatch):
    rows = {"results": [
        {"id": "de416c32-49dc-30fb-5f38-8b0a79bc849f-P", "uei": "J5FWD9Y4KNN8", "name": "WEYERHAEUSER NR COMPANY",
         "recipient_level": "P"},
        {"id": "de416c32-49dc-30fb-5f38-8b0a79bc849f-R", "uei": "J5FWD9Y4KNN8", "name": "WEYERHAEUSER NR COMPANY",
         "recipient_level": "R"}]}
    prof = {"name": "WEYERHAEUSER NR COMPANY", "uei": "J5FWD9Y4KNN8", "location": {"state_code": "WA"},
            "total_transaction_amount": 1.0}
    s, fake = run(monkeypatch, name="WEYERHAEUSER NR COMPANY", kind="company", mail_state="WA",
                  **{"/api/v2/recipient/d": prof, "/api/v2/recipient/": rows})
    assert "Matched on USAspending as WEYERHAEUSER NR COMPANY in WA." in s["lines"]
    assert not any("other recipient" in line for line in s["lines"])
    assert len([u for u, _, _ in fake.asked if "/api/v2/recipient/d" in u]) == 1
