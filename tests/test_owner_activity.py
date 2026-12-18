"""What it does, on recorded lda.gov, ECHO and OpenFEMA answers. No network.
The ECHO success answer follows ECHO's documented summary fields; live calls were throttled while building."""

import asyncio
import json

import pytest

from app import brief, owner, owner_activity, owner_court, owner_fec, owner_net, owner_registry
from owner_fakes import Reply, install, load

MT = brief.SERVICE_BY_ID["montana"]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    owner_net.reset()
    monkeypatch.setattr(owner_activity, "lda_year", lambda: 2024)
    monkeypatch.setattr(owner_fec, "fec_cycles", lambda: [2024, 2026])
    monkeypatch.delenv("ALLODIUM_FEC_KEY", raising=False)
    monkeypatch.delenv("ALLODIUM_COURTLISTENER_TOKEN", raising=False)
    yield
    owner_net.reset()


ECHO_OK = {"Results": {"QueryRows": "651", "INSPRows": "86", "TotalPenalties": "$2,210,000", "QueryID": "1"}}


def run(monkeypatch, name, kind="company", mail_state="WA", **over):
    r = {"echodata.epa.gov": ECHO_OK, "lda.gov": load("lda_weyerhaeuser_2024.json"),
         "PublicAssistanceApplicants": load("fema_applicants_missoula.json"),
         "PublicAssistanceFundedProjectsDetails": load("fema_projects_missoula.json"),
         "api.open.fec.gov": {"pagination": {"count": 0}, "results": []},
         "courtlistener.com": {"count": 0, "results": []}}
    r.update(over)
    fake = install(monkeypatch, list(r.items()), owner_activity, owner_fec, owner_court)

    async def land(o):
        return {"mail_state": mail_state}
    monkeypatch.setattr(owner, "land_data", land)
    o = owner.Owner(name=name, kind=kind, service=MT, value=name, parcel=None, lat=46.9, lon=-114.0)
    return asyncio.run(owner_activity.activity_section(o)), fake


def test_lobbying_sums_the_latest_report_per_quarter(monkeypatch):
    s, _ = run(monkeypatch, "WEYERHAEUSER COMPANY")
    assert "Lobbying in 2024: about $1.6M, filed by itself." in s["lines"]


def test_echo_counts_facilities_inspections_and_penalties(monkeypatch):
    s, _ = run(monkeypatch, "WEYERHAEUSER COMPANY")
    assert "651 facilities on EPA records under this name in Washington, 86 inspected in the last five years, $2.2M in penalties." \
        in s["lines"]


def test_a_throttled_echo_is_busy_and_stays_busy(monkeypatch):
    s, fake = run(monkeypatch, "WEYERHAEUSER COMPANY", **{"echodata.epa.gov": load("echo_throttled.json")})
    assert "EPA ECHO: This source is busy. Try again in an hour." in s["lines"]
    assert any(line.startswith("Lobbying in 2024") for line in s["lines"])
    o = owner.Owner(name="ANOTHER EXAMPLE LLC", kind="company", service=MT, value="x", parcel=None, lat=1, lon=1)
    with pytest.raises(owner_net.Busy):
        asyncio.run(owner_activity.echo(o.name))


def test_another_company_with_a_similar_name_gets_no_lobbying(monkeypatch):
    s, _ = run(monkeypatch, "WEYERHAEUSER NR COMPANY")
    assert not any(line.startswith("Lobbying") for line in s["lines"])


def test_a_government_gets_fema_public_assistance_in_its_state_only(monkeypatch):
    s, fake = run(monkeypatch, "MISSOULA COUNTY", kind="government", mail_state="MT")
    assert "FEMA public assistance: $7.2M in federal share, over 4 disaster declarations." in s["lines"]
    asks = [p for url, p, _ in fake.asked if "FundedProjects" in url]
    assert asks and all("stateAbbreviation eq 'MT'" in p["$filter"] for p in asks)
    assert all("063-99063-00" in p["$filter"] for p in asks)
    assert not any("echodata" in url or "lda.gov" in url for url, _, _ in fake.asked)


def test_city_of_matches_femas_comma_form(monkeypatch):
    assert owner_activity.gov_tokens("CITY OF MISSOULA") == owner_activity.gov_tokens("Missoula, City of")
    assert owner_activity.gov_tokens("MISSOULA COUNTY") != owner_activity.gov_tokens("Missoula County Airport Authority")


def test_echo_asks_in_the_mailing_state(monkeypatch):
    s, fake = run(monkeypatch, "WEYERHAEUSER COMPANY")
    ask = next(p for url, p, _ in fake.asked if "echodata" in url)
    assert ask["p_st"] == "WA"


def test_without_a_mailing_state_activity_is_only_possible(monkeypatch):
    s, fake = run(monkeypatch, "WEYERHAEUSER COMPANY", mail_state=None)
    assert not any(line.startswith(("Lobbying", "651")) for line in s["lines"])
    assert any(p.startswith("651 facilities") for p in s["possible"])
    assert any(p.startswith("Lobbying in 2024") for p in s["possible"])


def test_lobbying_in_another_state_is_only_possible(monkeypatch):
    s, _ = run(monkeypatch, "WEYERHAEUSER COMPANY", mail_state="OR")
    assert not any(line.startswith("Lobbying") for line in s["lines"])


# ---------- political giving (FEC) ----------

WCO = "WEYERHAEUSER COMPANY"


def fec(**over):
    return {"api.open.fec.gov": load("fec_weyerhaeuser.json"), **over}


def test_fec_sums_giving_by_its_committee_and_under_its_own_name(monkeypatch):
    s, fake = run(monkeypatch, WCO, **fec())
    pac = next(x for x in s["lines"] if "its committee" in x)
    assert pac.startswith("Federal political giving from 2023 to 2026 by its committee "
                          "WEYERHAEUSER COMPANY POLITICAL ACTION COMMITTEE (FEC C00007948): $416k in 96 contributions "
                          "to 52 committees. Largest: ")
    assert pac.count("($20k)") == 3   # the three largest, $20k each in the recorded answer
    own = next(x for x in s["lines"] if "under its own name" in x)
    assert own == ("Federal political giving from 2023 to 2026 under its own name: $25k in 1 contribution "
                   "to 1 committee. Largest: EXAMPLE SUPER PAC ($25k).")
    assert any("100 largest records" in x for x in s["lines"])
    assert {"label": "FEC page of WEYERHAEUSER COMPANY POLITICAL ACTION COMMITTEE",
            "url": "https://www.fec.gov/data/committee/C00007948/"} in s["links"]
    assert "Federal Election Commission" in s["source"]


def test_fec_never_shows_a_person(monkeypatch):
    s, fake = run(monkeypatch, WCO, **fec())
    text = json.dumps(s).upper()
    assert "JANE" not in text and "EXAMPLE VICTORY FUND" not in text and "99,999" not in text
    cached = [v for k, (_, v) in owner_net._cache.items() if k[0] == "fec"]
    assert cached and "JANE" not in json.dumps(cached).upper()   # people are dropped before the answer is kept


def test_fec_asks_by_name_for_recent_cycles_with_the_demo_key(monkeypatch):
    _, fake = run(monkeypatch, WCO, **fec())
    url, p, _ = next(a for a in fake.asked if "api.open.fec.gov" in a[0])
    assert url.endswith("/v1/schedules/schedule_a/")
    assert p["contributor_name"] == "WEYERHAEUSER" and p["api_key"] == "DEMO_KEY"
    assert p["two_year_transaction_period"] == [2024, 2026] and p["is_individual"] == "false"


def test_fec_uses_the_key_from_the_environment_and_never_shows_it(monkeypatch):
    monkeypatch.setenv("ALLODIUM_FEC_KEY", "test-key-123")
    s, fake = run(monkeypatch, WCO, **fec())
    _, p, _ = next(a for a in fake.asked if "api.open.fec.gov" in a[0])
    assert p["api_key"] == "test-key-123"
    assert "test-key-123" not in json.dumps(s)
    assert not any("test-key-123" in str(k) for k in owner_net._cache)


def test_fec_in_another_state_or_without_a_state_is_only_possible(monkeypatch):
    s, _ = run(monkeypatch, WCO, mail_state="OR", **fec())
    assert not any(x.startswith("Federal political giving") for x in s["lines"])
    assert any(x.startswith("Federal political giving") for x in s["possible"])
    owner_net.reset()
    s, _ = run(monkeypatch, WCO, mail_state=None, **fec())
    assert any(x.startswith("Federal political giving") for x in s["possible"])


def test_fec_committee_rows_in_another_state_count_through_the_committee_id(monkeypatch):
    s, _ = run(monkeypatch, WCO, **fec())
    pac = next(x for x in s["lines"] if "its committee" in x)
    assert "in 96 contributions" in pac   # 88 WA rows and 8 MI/DC rows, one committee ID


def test_a_differently_named_company_gets_no_giving(monkeypatch):
    s, _ = run(monkeypatch, "WEYERHAEUSER NR COMPANY", **fec())
    assert not any("political giving" in x for x in s["lines"] + s.get("possible", []))


def test_a_busy_fec_says_so(monkeypatch):
    s, _ = run(monkeypatch, WCO, **fec(**{"api.open.fec.gov": Reply({}, 429)}))
    assert "Political donations (FEC): This source is busy. Try again in an hour." in s["lines"]


def test_a_government_is_not_looked_up_at_fec_or_in_court(monkeypatch):
    monkeypatch.setenv("ALLODIUM_COURTLISTENER_TOKEN", "t")
    _, fake = run(monkeypatch, "MISSOULA COUNTY", kind="government", mail_state="MT")
    assert not any("fec.gov" in u or "courtlistener" in u for u, _, _ in fake.asked)


# ---------- court cases (CourtListener) ----------

ETH = "EXAMPLE TIMBER HOLDINGS LLC"


def test_without_a_token_court_cases_are_one_line(monkeypatch):
    s, fake = run(monkeypatch, ETH)
    assert owner_court.NO_TOKEN_LINE in s["lines"]
    assert owner_court.NO_TOKEN_LINE == ("Court cases are not searched: this site has no CourtListener token. "
                                         "A free account gives one.")
    assert not any("courtlistener" in u for u, _, _ in fake.asked)


def test_with_a_token_cases_are_possible_matches_with_links(monkeypatch):
    monkeypatch.setenv("ALLODIUM_COURTLISTENER_TOKEN", "tok-1")
    s, fake = run(monkeypatch, ETH, **{"courtlistener.com": load("courtlistener_made_up.json")})
    asks = [(u, p) for u, p, _ in fake.asked if "courtlistener" in u]
    assert {p["type"] for _, p in asks} == {"r", "o"}
    assert all(p["q"] == '"EXAMPLE TIMBER HOLDINGS LLC"' for _, p in asks)
    assert all(u == "https://www.courtlistener.com/api/rest/v4/search/" for u, _ in asks)
    auth = [h for u, h in fake.headers if "courtlistener" in u]
    assert auth and all(h["Authorization"] == "Token tok-1" for h in auth)
    cases = [x for x in s["possible"] if isinstance(x, dict)]
    assert len(cases) == 5
    assert cases[0] == {"text": "A private party v. Example Timber Holdings, LLC. District Court, D. Montana, "
                                "filed 2024-03-04.",
                        "url": "https://www.courtlistener.com/docket/1001/a-private-party-v-example-timber-holdings-llc/"}
    assert any(x["text"].startswith("Example Timber Holdings LLC v. a private party. Montana Supreme Court")
               and x["url"].endswith("/opinion/2001/example-timber-holdings-llc-v-a-private-party/")
               for x in cases)
    text = json.dumps(s)
    assert "Doe" not in text and "Jane" not in text and "Roe" not in text and "Water District" not in text
    assert "/doe-" not in text and "water-district" not in text   # nor in the link
    assert any("possible matches" in x and "CourtListener" in x for x in s["lines"])
    assert "tok-1" not in text


def test_a_busy_or_refused_courtlistener_says_so(monkeypatch):
    monkeypatch.setenv("ALLODIUM_COURTLISTENER_TOKEN", "tok-1")
    s, _ = run(monkeypatch, ETH, **{"courtlistener.com": Reply({}, 429)})
    assert "Court cases (CourtListener): This source is busy. Try again in an hour." in s["lines"]
    owner_net.reset()
    s, _ = run(monkeypatch, ETH, **{"courtlistener.com": Reply({}, 401)})
    assert "Court cases (CourtListener) did not answer." in s["lines"]
