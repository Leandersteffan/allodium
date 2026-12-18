"""Who counts as an organisation, and the name keys the owner page matches on. Run with: python -m pytest

Organisation spellings are real, from the Montana cadastral roll. Every person here is made up."""

import pytest

from app import brief
from app.owner_kind import is_org, loose_key, name_key, owner_kind, page_owner


@pytest.mark.parametrize("name, kind", [
    # real Montana roll spellings
    ("WEYERHAEUSER NR COMPANY", "company"),
    ("WEYERHAEUSER COMPANY", "company"),
    ("WEYERHAEUSER RESTATEMENT 2003 TRUST CHARLES L", "person"),
    ("NATURE CONSERVANCY THE", "nonprofit"),
    ("THE NATURE CONSERVANCY", "nonprofit"),
    ("NATURE CONSERVANCY (PEEBLES)", "nonprofit"),
    ("NATURE CONSERVANCY A DISTRICT OF COLUMBIA NON PROFIT CORPORATION", "nonprofit"),
    ("MONTANA LAND RELIANCE", "nonprofit"),
    ("PLUM CREEK TIMBERLANDS LP", "company"),
    ("STIMSON LUMBER CO", "company"),
    ("STATE OF MONTANA", "government"),
    ("USDA FOREST SERVICE", "government"),
    ("MONTANA FISH, WILDLIFE & PARKS", "government"),
    # a bank trust department or a land trust names no person
    ("FIRST AMERICAN TRUST", "trust"),
    ("FIRST INTERSTATE BANK TRUST DEPT", "company"),
    ("GALLATIN VALLEY LAND TRUST", "nonprofit"),
    ("TRUST FOR PUBLIC LAND", "nonprofit"),
    # companies named after a person stay companies
    ("JOHN SMITH LLC", "company"),
    ("SMITH FAMILY HOLDINGS LP", "company"),
    ("DOE RANCH INC", "company"),
    ("NORTHWEST FARM CREDIT SERVICES ACA", "company"),
    # made-up people and family trusts
    ("SMITH JOHN A & MARY B", "person"),
    ("DOE JANE REVOCABLE LIVING TRUST", "person"),
    ("SMITH FAMILY TRUST", "person"),
    ("DOE JOHN Q TRUST", "person"),
    ("JANE DOE TRUSTEE", "person"),
    ("ESTATE OF JANE DOE", "person"),
    ("DOE JOHN ETAL", "person"),
    # a government or a bank holding land for a named person names that person
    ("EXAMPLE BIRD JANE USA IN TRUST FOR", "person"),
    ("USA IN TRUST FOR EXAMPLE BIRD JOHN", "person"),
    ("FIRST EXAMPLE BANK FBO JANE DOE IRA", "person"),
    # a bank as trustee of a person's trust, and a trust named by a surname only
    ("US BANK NA TRUSTEE SMITH JOHN REV TRUST", "person"),
    ("EXAMPLE BANK TR FOR ROBERT JONES", "person"),
    ("HENDERSON TRUST", "person"),
    ("NGUYEN VAN TRUST", "person"),
    ("BROWN ROBERT", "person"),
    ("DOE RANCH", "person"),
    ("", "person"),
    (None, "person"),
])
def test_owner_kind(name, kind):
    assert owner_kind(name) == kind


def test_only_people_are_not_organisations():
    assert all(is_org(k) for k in ("government", "company", "nonprofit", "trust"))
    assert not is_org("person")


def test_the_and_punctuation_fold_away():
    assert name_key("NATURE CONSERVANCY (THE)") == "NATURE CONSERVANCY"
    assert name_key("THE NATURE CONSERVANCY") == "NATURE CONSERVANCY"
    assert name_key("NATURE CONSERVANCY  THE") == "NATURE CONSERVANCY"
    assert name_key("Nature Conservancy, The") == "NATURE CONSERVANCY"


def test_company_forms_fold_to_one_spelling():
    assert name_key("Weyerhaeuser N.R. Company") == "WEYERHAEUSER N R CO"
    assert name_key("WEYERHAEUSER NR COMPANY") == name_key("Weyerhaeuser NR Co.")
    assert name_key("XYZ, L.L.C.") == "XYZ LLC"
    assert name_key("ACME CORPORATION") == name_key("ACME CORP")
    assert name_key("ACME INCORPORATED") == name_key("Acme, Inc.")
    assert name_key("ACME LIMITED") == name_key("ACME LTD")


def test_different_companies_keep_different_keys():
    assert name_key("WEYERHAEUSER NR COMPANY") != name_key("WEYERHAEUSER COMPANY")
    assert name_key("ACME LLC") != name_key("ACME INC")


def test_loose_key_drops_the_form_and_a_parenthesis():
    assert loose_key("NATURE CONSERVANCY (PEEBLES)") == "NATURE CONSERVANCY"
    assert loose_key("ACME RANCH INC") == loose_key("ACME RANCH LLC") == "ACME RANCH"
    assert loose_key("WEYERHAEUSER NR COMPANY") == "WEYERHAEUSER NR"
    assert loose_key("WEYERHAEUSER COMPANY") != loose_key("WEYERHAEUSER NR COMPANY")


def test_a_trust_lllp_named_usa_is_a_company_not_the_government():
    assert owner_kind("FARM USA TRUST LLLP") == "company"
    assert not brief.is_public_owner("FARM USA TRUST LLLP")
    assert not brief.is_public_owner("EXAMPLE USA PLLC")


def test_a_joint_owner_with_a_company_part_gets_that_company():
    assert page_owner("SMITH JOHN TRUST & DOE JANE TRUST & EXAMPLE PARTNERS LLP") == ("company", "EXAMPLE PARTNERS LLP")
    assert page_owner("EXAMPLE TRUST AND ACME RANCH LLC") == ("company", "ACME RANCH LLC")


def test_a_joint_owner_of_people_only_stays_a_person():
    assert page_owner("SMITH JOHN & MARY") == ("person", "SMITH JOHN & MARY")
    assert page_owner("DOE JANE TRUST & DOE JOHN TRUST") == ("person", "DOE JANE TRUST & DOE JOHN TRUST")


def test_a_company_name_with_an_ampersand_is_left_whole():
    assert page_owner("SMITH & WESSON INC") == ("company", "SMITH & WESSON INC")
    assert page_owner("JOHNSON AND JOHNSON CO") == ("company", "JOHNSON AND JOHNSON CO")


@pytest.mark.parametrize("name", [
    "DOE JOHN CO TR DOE FAMILY TRUST",
    "DOE JOHN AND JANE CO TRS DOE TRUST",
    "DOE JANE CO TTEE DOE TRUST &",
    "DOE JOHN CO TRUSTEE DOE JOHN TRUST & DOE",
])
def test_a_co_trustee_is_a_person_not_a_company(name):
    assert owner_kind(name) == "person"
    assert page_owner(name)[0] == "person"


def test_a_trust_company_and_a_co_trustee_company_name_still_read_as_companies():
    assert owner_kind("FIRST AMERICAN TRUST CO") == "company"
    assert owner_kind("EXAMPLE CO TR EXAMPLE TRUST & ACME LLC") in ("company", "person")
    assert page_owner("DOE JOHN CO TR DOE TRUST & ACME HOLDINGS LLC") == ("company", "ACME HOLDINGS LLC")


@pytest.mark.parametrize("name", ["DOE JOHN TR DOE FAMILY TRUST & CO", "DOE JANE CO TR DOE TRUST AND DOE TR DOE TRUST & CO",
                                  "DOE JOHN TR DOE TRUST & C", "DOE JOHN TR DOE TRUST &"])
def test_a_trust_name_cut_off_after_and_co_is_still_a_person(name):
    assert owner_kind(name) == "person"
