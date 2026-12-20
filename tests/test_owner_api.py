"""The owner API: a point in, never a name. People get no page unless the local setting is on. No network."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import brief, main, owner, owner_net

MT = brief.SERVICE_BY_ID["montana"]
CA = brief.SERVICE_BY_ID["california"]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    owner_net.reset()
    monkeypatch.setenv("ALLODIUM_PERSON_PAGES", "0")
    monkeypatch.delenv("ALLODIUM_SEC_CONTACT", raising=False)
    yield
    owner_net.reset()


def holder(monkeypatch, name, service=MT, parcel="P1"):
    async def fake_holding(client, lat, lon):
        info = {"owner": brief.title_case(name), "raw_owner": name, "parcel": parcel, "service": service["id"],
                "owner_value": name if service["owner_field"] else None}
        return {"id": "holding"}, info
    monkeypatch.setattr(brief, "holding", fake_holding)


def lands(monkeypatch, h=None):
    async def fake_holdings(c, s, value, kind, clicked=None):
        return h or {"searchable": True, "lots": [], "count": 0, "shown": 0, "acres": None, "value": None,
                     "same": [], "shared": [], "shared_note": None, "mail_state": "WA"}
    monkeypatch.setattr(owner.owner_land, "holdings", fake_holdings)


api = TestClient(main.app)


def test_a_company_point_opens_a_page(monkeypatch):
    holder(monkeypatch, "WEYERHAEUSER NR COMPANY")
    r = api.get("/api/owner", params={"lat": 48.23, "lon": -114.29})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "WEYERHAEUSER NR COMPANY" and body["kind"] == "company"
    assert body["file"] == "Montana"
    assert [s["id"] for s in body["sections"]] == ["land", "registration", "behind", "money", "activity"]


def test_a_person_point_is_refused(monkeypatch):
    holder(monkeypatch, "DOE JANE REVOCABLE LIVING TRUST")
    for path in ("/api/owner", "/api/owner/land", "/api/owner/registration"):
        r = api.get(path, params={"lat": 46.0, "lon": -112.0})
        assert r.status_code == 404
        assert r.json() == {"error": "No organisation holds this point."}


def test_a_name_parameter_does_nothing(monkeypatch):
    holder(monkeypatch, "DOE JANE REVOCABLE LIVING TRUST")
    r = api.get("/api/owner", params={"lat": 46.0, "lon": -112.0, "name": "WEYERHAEUSER NR COMPANY",
                                      "owner": "WEYERHAEUSER NR COMPANY"})
    assert r.status_code == 404


def test_the_api_needs_a_point():
    assert api.get("/api/owner").status_code == 422
    assert api.get("/api/owner", params={"name": "WEYERHAEUSER NR COMPANY"}).status_code == 422
    assert api.get("/api/owner/land", params={"name": "WEYERHAEUSER NR COMPANY"}).status_code == 422


def test_an_unknown_section_is_404(monkeypatch):
    holder(monkeypatch, "WEYERHAEUSER NR COMPANY")
    assert api.get("/api/owner/secrets", params={"lat": 1, "lon": 1}).status_code == 404


def test_person_pages_setting_gives_the_trust_and_land_only(monkeypatch):
    monkeypatch.setenv("ALLODIUM_PERSON_PAGES", "1")
    holder(monkeypatch, "DOE JANE REVOCABLE LIVING TRUST")
    lands(monkeypatch)
    r = api.get("/api/owner", params={"lat": 46.0, "lon": -112.0})
    assert r.status_code == 200 and [s["id"] for s in r.json()["sections"]] == ["trust", "land"]
    assert api.get("/api/owner/land", params={"lat": 46.0, "lon": -112.0}).status_code == 200
    for other in ("registration", "behind", "money", "activity"):
        assert api.get(f"/api/owner/{other}", params={"lat": 46.0, "lon": -112.0}).status_code == 404


def test_a_government_page_has_no_who_is_behind_it(monkeypatch):
    holder(monkeypatch, "STATE OF MONTANA")
    r = api.get("/api/owner", params={"lat": 46.0, "lon": -112.0})
    assert [s["id"] for s in r.json()["sections"]] == ["land", "registration", "money", "activity"]
    assert api.get("/api/owner/behind", params={"lat": 46.0, "lon": -112.0}).status_code == 404


def test_a_file_without_an_owner_column_answers_without_a_list(monkeypatch):
    holder(monkeypatch, "ACME LLC", service=CA)
    r = api.get("/api/owner/land", params={"lat": 36.0, "lon": -119.0})
    assert r.status_code == 200
    assert r.json()["lines"] == ["This file cannot be searched by owner, so no list is shown."]


def test_the_land_answer_carries_no_mailing_state(monkeypatch):
    holder(monkeypatch, "WEYERHAEUSER NR COMPANY")
    lands(monkeypatch)
    body = api.get("/api/owner/land", params={"lat": 48.23, "lon": -114.29}).json()
    assert "mail_state" not in body["holdings"]


def brief_flag(monkeypatch, name):
    async def fake_holding(client, lat, lon):
        return {"id": "holding", "title": "Who holds it", "lines": [], "source": "", "status": "ok"}, {
            "owner": brief.title_case(name), "raw_owner": name, "service": "montana", "owner_value": name}

    async def nothing(client, lat, lon):
        return {"id": "x", "title": "x", "lines": [], "source": "", "status": "empty"}

    monkeypatch.setattr(brief, "holding", fake_holding)
    for f in ("land", "indigenous", "cover", "flood", "soil", "winter", "water", "grid", "access"):
        monkeypatch.setattr(brief, f, nothing)
    out = asyncio.run(brief.build_brief(46.0, -112.0))
    assert "owner_value" not in str(out) and "'service'" not in str(out)
    return out["owner_page"]


def test_the_brief_links_organisations_only(monkeypatch):
    assert brief_flag(monkeypatch, "WEYERHAEUSER NR COMPANY") is True
    assert brief_flag(monkeypatch, "DOE JANE REVOCABLE LIVING TRUST") is False
    monkeypatch.setenv("ALLODIUM_PERSON_PAGES", "1")
    assert brief_flag(monkeypatch, "DOE JANE REVOCABLE LIVING TRUST") is True


def test_a_person_page_asks_the_land_query_as_a_person(monkeypatch):
    monkeypatch.setenv("ALLODIUM_PERSON_PAGES", "1")
    holder(monkeypatch, "DOE JANE REVOCABLE LIVING TRUST")
    seen = {}

    async def fake_holdings(c, s, value, kind, clicked=None):
        seen["kind"] = kind
        return {"searchable": True, "lots": [], "count": 1, "shown": 1, "acres": 2.0, "value": 1000.0,
                "same": [], "shared": [], "shared_note": None, "mail_state": "MT"}
    monkeypatch.setattr(owner.owner_land, "holdings", fake_holdings)
    body = api.get("/api/owner/land", params={"lat": 46.0, "lon": -112.0}).json()
    assert seen["kind"] == "person"
    assert not any("mailing address" in line for line in body["lines"])
    assert "mail_state" not in body["holdings"]


def test_env_file_is_read_without_overriding_the_environment(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# local\nALLODIUM_PERSON_PAGES=1\nALLODIUM_SEC_CONTACT='x'\n")
    monkeypatch.setenv("ALLODIUM_SEC_CONTACT", "kept")
    monkeypatch.delenv("ALLODIUM_PERSON_PAGES", raising=False)
    main.load_env(env)
    import os
    assert os.environ["ALLODIUM_PERSON_PAGES"] == "1"
    assert os.environ["ALLODIUM_SEC_CONTACT"] == "kept"
    os.environ.pop("ALLODIUM_PERSON_PAGES", None)


def test_an_owner_column_that_reads_as_a_company_but_names_a_person_overall_is_a_person(monkeypatch):
    async def fake_holding(client, lat, lon):
        return {"id": "holding"}, {"owner": "x", "raw_owner": "EXAMPLE BANK NA TRUSTEE DOE JANE REV TRUST",
                                   "parcel": "P1", "service": "montana", "owner_value": "EXAMPLE BANK NA"}
    monkeypatch.setattr(brief, "holding", fake_holding)
    assert api.get("/api/owner", params={"lat": 46.0, "lon": -112.0}).status_code == 404


def test_trusts_and_a_company_together_open_the_companys_page(monkeypatch):
    joint = "DOE JANE TRUST & DOE JOHN TRUST & EXAMPLE PARTNERS LLP"
    holder(monkeypatch, joint)
    seen = []

    async def fake_holdings(c, s, value, kind, clicked=None):
        seen.append(value)
        return {"searchable": True, "lots": [], "count": 0, "shown": 0, "acres": None, "value": None,
                "same": [], "shared": [], "shared_note": None, "mail_state": None}
    monkeypatch.setattr(owner.owner_land, "holdings", fake_holdings)
    body = api.get("/api/owner", params={"lat": 47.1, "lon": -104.6}).json()
    assert body["name"] == "EXAMPLE PARTNERS LLP" and body["kind"] == "company" and body["written"] == joint
    assert api.get("/api/owner/land", params={"lat": 47.1, "lon": -104.6}).status_code == 200
    assert seen == [joint]   # the land search keeps the whole name as the file writes it


def test_person_pages_are_on_when_the_setting_is_missing(monkeypatch):
    from app.owner import person_pages
    monkeypatch.delenv("ALLODIUM_PERSON_PAGES", raising=False)
    assert person_pages() is True
    monkeypatch.setenv("ALLODIUM_PERSON_PAGES", "0")
    assert person_pages() is False
