"""OpenCorporates, only with a key: the company's registration, agent and officers. Made-up answers in the
documented v0.4 shape. No network."""

import asyncio

import pytest

from app import brief, owner_net, owner_oc
from owner_fakes import Reply, install


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    owner_net.reset()
    monkeypatch.setenv("ALLODIUM_OPENCORPORATES_TOKEN", "test-token")
    yield
    owner_net.reset()


def company(name, jur, number, **kw):
    c = {"name": name, "jurisdiction_code": jur, "company_number": number, "company_type": "Limited Liability Company",
         "current_status": "Active", "incorporation_date": "2004-05-06", "dissolution_date": None, "inactive": False,
         "opencorporates_url": f"https://opencorporates.com/companies/{jur}/{number}"}
    c.update(kw)
    return {"company": c}


SEARCH = {"api_version": "0.4", "results": {"companies": [
    company("YP EXAMPLE, LLC", "us_ca", "200412345678"),
    company("YP EXAMPLE HOLDINGS LLC", "us_ca", "201900000001"),
], "total_count": 2}}
DETAIL = {"api_version": "0.4", "results": company(
    "YP EXAMPLE, LLC", "us_ca", "200412345678", agent_name="EXAMPLE AGENT SERVICES INC",
    agent_address="1 EXAMPLE WAY, EXAMPLE CITY, CA",
    officers=[{"officer": {"name": "JANE Q EXAMPLE", "position": "manager", "end_date": None,
                           "address": "9 PRIVATE LANE"}},
              {"officer": {"name": "OLD EXAMPLE", "position": "manager", "end_date": "2010-01-01"}}])}
EMPTY = {"api_version": "0.4", "results": {"companies": [], "total_count": 0}}


def run(monkeypatch, routes, name="YP EXAMPLE LLC", land="MT", mail="CA"):
    fake = install(monkeypatch, routes, owner_oc)
    return asyncio.run(owner_oc.oc_lines(name, land, mail)), fake


def test_without_a_key_nothing_is_asked(monkeypatch):
    monkeypatch.delenv("ALLODIUM_OPENCORPORATES_TOKEN")
    out, fake = run(monkeypatch, [])
    assert fake.asked == []
    assert out["lines"] == [owner_oc.NO_KEY_LINE]


def test_an_exact_name_in_a_state_gives_registration_agent_and_current_officers(monkeypatch):
    routes = [("companies/search", Reply(EMPTY)), ("jurisdiction_code=us_ca", SEARCH),
              ("companies/us_ca/200412345678", DETAIL)]
    fake = install(monkeypatch, [], owner_oc)

    async def get(url, params=None, headers=None, timeout=None):
        fake.asked.append((url, dict(params or {}), None))
        if "companies/us_ca/200412345678" in url:
            return Reply(DETAIL)
        if (params or {}).get("jurisdiction_code") == "us_ca":
            return Reply(SEARCH)
        return Reply(EMPTY)
    fake.get = get
    out = asyncio.run(owner_oc.oc_lines("YP EXAMPLE LLC", "MT", "CA"))
    assert out["lines"] == [
        "OpenCorporates: registered in California since 2004 as a Limited Liability Company, number 200412345678, "
        "status Active.",
        "Registered agent: Example Agent Services INC.",
        "Managers and officers on file: Jane Q Example (manager).",
    ]
    assert out["registered"] == "registered in California · since 2004"
    assert out["links"] == [{"label": "The OpenCorporates record",
                             "url": "https://opencorporates.com/companies/us_ca/200412345678"}]
    text = " ".join(out["lines"])
    assert "PRIVATE" not in text.upper() and "EXAMPLE WAY" not in text.upper() and "Old Example" not in text
    jurs = [p.get("jurisdiction_code") for url, p, _ in fake.asked if "search" in url]
    assert jurs == ["us_mt", "us_ca"]   # it stops at the first state with the exact name
    assert all(p.get("api_token") == "test-token" for url, p, _ in fake.asked)


def test_a_similar_name_is_not_a_match(monkeypatch):
    other = {"api_version": "0.4", "results": {"companies": [company("YP EXAMPLE HOLDINGS LLC", "us_ca", "1")]}}
    out, _ = run(monkeypatch, [("api.opencorporates.com", other)])
    assert out["lines"] == ["OpenCorporates has no company under this exact name in Montana, California or Delaware."]


def test_a_refused_key_or_a_used_up_quota_says_so(monkeypatch):
    out, _ = run(monkeypatch, [("api.opencorporates.com", Reply({}, 401))])
    assert out["lines"] == ["OpenCorporates turned the key away. Check ALLODIUM_OPENCORPORATES_TOKEN in .env."]
    owner_net.reset()
    out, _ = run(monkeypatch, [("api.opencorporates.com", Reply({}, 429))])
    assert out["lines"] == ["OpenCorporates: " + owner_net.BUSY_LINE]


def test_only_current_officers_who_are_people_get_a_search_link():
    c = {"officers": [{"officer": {"name": "JANE Q DOE", "position": "manager"}},
                      {"officer": {"name": "ACME HOLDINGS LLC", "position": "member"}},
                      {"officer": {"name": "OLD PARTNER", "end_date": "2020-01-01"}}]}
    assert owner_oc.officer_people(c) == ["Jane Q Doe"]
