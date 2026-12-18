"""The public-holder check behind the headline. Run with: python -m pytest"""

import pytest

from app.brief import is_public_owner

PUBLIC = [
    "STATE OF FLORIDA",
    "State of Florida",
    "STATE OF TEXAS",
    "TEXAS STATE OF",
    "BOARD OF TRUSTEES OF THE INTERNAL IMPROVEMENT TRUST FUND",
    "Ohio Department of Administrative Services",
    "STATE BOARD OF EDUCATION",
    "COMMONWEALTH OF MASSACHUSETTS",
    "LEON COUNTY",
    "COUNTY OF TRAVIS",
    "BOARD OF COUNTY COMMISSIONERS OF LEON COUNTY",
    "CITY OF TALLAHASSEE",
    "TOWN OF HARTFORD",
    "SALT LAKE CITY CORPORATION",
    "PULASKI COUNTY SPECIAL SCHOOL DISTRICT",
    "AUSTIN ISD",
    "UNITED STATES OF AMERICA",
    "USA",
    "U.S.A.",
    "USDA FOREST SERVICE",
    "STATE OF MONTANA DNRC",
    "MONTANA FISH, WILDLIFE & PARKS",
    "STATE",
    "WEST VIRGINIA STATE CAPITOL",
    "ARIZONA STATE OF",
    "PHOENIX CITY OF",
    "ST LOUIS COUNTY MISSOURI",
    "DETROIT-WAYNE JOINT BUILDING AUTH",
    "PROVINCE OF NOVA SCOTIA",
    "SEATTLE CITY OF FAS",
    "WALLA WALLA COUNTY OF",
    "KING COUNTY-FMD FACILITIES",
    "WHATCOM COUNTY-MISCELLANEOUS",
    "CLARK COUNTY INTERNAL SERVICES",
    "ISLAND COUNTY & FACILITIES MANAGEMENT",
    "BENTON COUNTY COURTHOUSE",
    "L A CITY",
    "LONG BEACH CITY",
    "SANTA MONICA CITY",
]

PRIVATE = [
    "STATE STREET LLC",
    "State Street Bank and Trust Company",
    "City Market Inc",
    "COUNTY LINE RANCH",
    "UNITED STATES STEEL CORP",
    "STATEWIDE PROPERTIES",
    "SMITH FAMILY TRUST",
    "TOWNSHIP ROAD PARTNERS LP",
    "STATE FARM MUTUAL",
    "ORANGE COUNTY RANCH",
    "CAPITOL CITY OF DREAMS LLC",
    "TWIN CITY OFFICE SUPPLY",
    "ORANGE COUNTY-WIDE TRUST",
    "COUNTY LINE FACILITIES",
    "",
    None,
]


@pytest.mark.parametrize("name", PUBLIC)
def test_public_holders(name):
    assert is_public_owner(name)


@pytest.mark.parametrize("name", PRIVATE)
def test_private_names_stay_private(name):
    assert not is_public_owner(name)
