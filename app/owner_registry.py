"""Registration: the open state registries, then GLEIF, then Wikidata (only through an LEI or a CIK).

A registry hit counts as fact only when the normalised names are equal and a state agrees: the roll's mailing
state equals the registry's principal state or state of formation. A name match with no state to check goes
under "Possible matches". Officers appear as the registry lists them, title and name, and nothing else: no home
address, email or phone ever leaves this module (Connecticut's principals table is asked for two columns only)."""

import re
from dataclasses import dataclass, field

from .owner_kind import FORM_WORDS, name_key
from .owner_net import BUSY_LINE, Busy, Failed, client, fetch, get_json

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "the District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
CODE_OF = {v.upper().replace("THE ", ""): k for k, v in STATES.items()}

# A state's own business search, for the states with no open registry file here. Search it by name there.
STATE_SEARCH = {
    "AK": "https://www.commerce.alaska.gov/cbp/main/search/entities",
    "AL": "https://arc-sos.state.al.us/CGI/CORPNAME.MBR/INPUT",
    "AR": "https://www.ark.org/corp-search/",
    "AZ": "https://ecorp.azcc.gov/EntitySearch/Index",
    "CO": "https://www.sos.state.co.us/biz/BusinessEntityCriteriaExt.do",
    "CT": "https://service.ct.gov/business/s/onlinebusinesssearch",
    "CA": "https://bizfileonline.sos.ca.gov/search/business",
    "DC": "https://corponline.dcra.dc.gov/",
    "DE": "https://icis.corp.delaware.gov/ecorp/entitysearch/namesearch.aspx",
    "FL": "https://search.sunbiz.org/Inquiry/CorporationSearch/ByName",
    "GA": "https://ecorp.sos.ga.gov/BusinessSearch",
    "HI": "https://hbe.ehawaii.gov/documents/search.html",
    "IA": "https://sos.iowa.gov/search/business/search.aspx",
    "ID": "https://sosbiz.idaho.gov/search/business",
    "IL": "https://apps.ilsos.gov/businessentitysearch/",
    "IN": "https://bsd.sos.in.gov/publicbusinesssearch",
    "KS": "https://www.sos.ks.gov/eforms/BusinessEntity/Search.aspx",
    "KY": "https://web.sos.ky.gov/bussearchnprofile/search.aspx",
    "LA": "https://coraweb.sos.la.gov/commercialsearch/commercialsearch.aspx",
    "MA": "https://corp.sec.state.ma.us/corpweb/CorpSearch/CorpSearch.aspx",
    "MD": "https://egov.maryland.gov/BusinessExpress/EntitySearch",
    "ME": "https://apps3.web.maine.gov/nei-sos-icrs/ICRS?MainPage=x",
    "MI": "https://mibusinessregistry.lara.state.mi.us/search/business",
    "MN": "https://mblsportal.sos.state.mn.us/Business/Search",
    "MO": "https://bsd.sos.mo.gov/BusinessEntity/BESearch.aspx",
    "MS": "https://corp.sos.ms.gov/corp/portal/c/page/corpBusinessIdSearch/portal.aspx",
    "MT": "https://biz.sosmt.gov/search/business",
    "NC": "https://www.sosnc.gov/online_services/search/by_title/_Business_Registration",
    "ND": "https://firststop.sos.nd.gov/search/business",
    "NE": "https://www.nebraska.gov/sos/corp/corpsearch.cgi",
    "NH": "https://quickstart.sos.nh.gov/online/BusinessInquire",
    "NJ": "https://www.njportal.com/DOR/BusinessNameSearch/",
    "NM": "https://enterprise.sos.nm.gov/search/business",
    "NV": "https://esos.nv.gov/EntitySearch/OnlineEntitySearch",
    "NY": "https://apps.dos.ny.gov/publicInquiry/",
    "OH": "https://businesssearch.ohiosos.gov/",
    "OK": "https://www.sos.ok.gov/corp/corpInquiryFind.aspx",
    "OR": "https://egov.sos.state.or.us/br/pkg_web_name_srch_inq.login",
    "PA": "https://file.dos.pa.gov/search/business",
    "RI": "https://business.sos.ri.gov/CorpWeb/CorpSearch/CorpSearch.aspx",
    "SC": "https://businessfilings.sc.gov/BusinessFiling/Entity/Search",
    "SD": "https://sosenterprise.sd.gov/BusinessServices/Business/FilingSearch.aspx",
    "TN": "https://tnbear.tn.gov/Ecommerce/FilingSearch.aspx",
    # Texas charges for its own registry search; the Comptroller's free franchise-tax search lists the same
    # companies with their registered agent and officers.
    "TX": "https://comptroller.texas.gov/taxes/franchise/account-status/search",
    "UT": "https://businessregistration.utah.gov/EntitySearch/OnlineEntitySearch",
    "VA": "https://cis.scc.virginia.gov/EntitySearch/Index",
    "VT": "https://bizfilings.vermont.gov/online/BusinessInquire/",
    "WA": "https://ccfs.sos.wa.gov/#/BusinessSearch",
    "WI": "https://www.wdfi.org/apps/CorpSearch/Search.aspx",
    "WV": "https://apps.wv.gov/SOS/BusinessEntitySearch/",
    "WY": "https://wyobiz.wyo.gov/Business/FilingSearch.aspx",
}

# The state each parcel file covers, for files whose name is not a state's. Canadian files have none.
LAND_STATE = {
    "maricopa-county": "AZ", "detroit": "MI", "macomb-county": "MI", "philadelphia": "PA",
    "montgomery-county-pennsylvania": "PA", "lake-county-illinois": "IL", "st-louis-city": "MO",
    "st-louis-county": "MO", "oklahoma-county": "OK", "tulsa-county": "OK", "canadian-county": "OK",
    "sioux-falls": "SD", "pennington-county": "SD", "scott-county-iowa": "IA", "atlanta": "GA",
    "dekalb-county": "GA", "gwinnett-county": "GA", "bernalillo-county": "NM", "dona-ana-county": "NM",
    "santa-fe": "NM", "washoe-county": "NV", "laramie-county": "WY", "marion-county": "IN", "cass-county": "ND",
    "prince-william-county": "VA", "hawaii-county": "HI", "snohomish-county": "WA", "spokane-county": "WA",
    "clark-county-outside-battle-ground": "WA", "clark-county-inside-battle-ground": "WA",
    "thurston-county": "WA", "yakima-county": "WA", "whatcom-county": "WA", "benton-county": "WA",
    "skagit-county": "WA", "grant-county": "WA", "island-county": "WA", "chelan-county": "WA",
    "clallam-county": "WA", "mason-county": "WA", "walla-walla-county": "WA", "kittitas-county": "WA",
    "pend-oreille-county": "WA", "skamania-county": "WA", "lincoln-county-washington": "WA", "king-county": "WA",
    "san-diego-county": "CA", "los-altos-hills-fire-district-santa-clara-county": "CA",
    "los-gatos-area-santa-clara-county": "CA", "san-bernardino-county": "CA", "el-dorado-county": "CA", "mendocino-county": "CA",
    "mariposa-county": "CA", "los-angeles-county": "CA", "contra-costa-county": "CA", "oakland": "CA",
    "mississippi-west": "MS", "mississippi-east": "MS", "anchorage": "AK", "fairbanks-north-star": "AK",
    "juneau": "AK", "north-slope": "AK", "skagway": "AK", "sitka": "AK",
}


def land_state(service):
    """The two-letter state the parcel file covers, or None outside the US."""
    if service.get("id") in LAND_STATE:
        return LAND_STATE[service["id"]]
    by_name = {v: k for k, v in STATES.items()}
    return by_name.get(service.get("name"))


FORM_TAIL = {"LLC", "INC", "CORP", "CO", "LP", "LLP", "LLLP", "PLLC", "LTD", "COMPANY", "CORPORATION",
             "INCORPORATED", "LIMITED"}


def search_term(name):
    """The owner's name as a state's search box finds it: letters the county spaced out are joined
    (R S F SUNNYDALE LLC -> RSF SUNNYDALE), punctuation, a leading THE and the company form at the end are dropped,
    because registries write those differently (RSF SUNNYDALE, LLC)."""
    text = re.sub(r"\bL\.?\s?L\.?\s?C\.?(?=\s|$)", "LLC", str(name or "").upper())
    text = re.sub(r"(?<=\b[A-Z])\.(?=[A-Z]\b|\s|$)", " ", text)
    words = re.sub(r"[^A-Z0-9& ]", " ", text).split()
    joined, run = [], False
    for w in words:
        single = len(w) == 1 and w.isalpha()
        if single and run:
            joined[-1] += w          # R S F -> RSF
        else:
            joined.append(w)
        run = single
    out = joined
    if out and out[0] == "THE" and len(out) > 1:
        out = out[1:]
    while len(out) > 1 and out[-1] in FORM_TAIL:
        out = out[:-1]
    return " ".join(out) or str(name or "").strip()


def search_links(land, mail, name=None):
    """The business-search pages of the land's state, the mailing state and Delaware, each once, in that order.
    Delaware is where many companies that hold land elsewhere are formed. copy is the search term a click
    copies, so it can be pasted into the state's search box."""
    copy = search_term(name) if name else True
    links, seen = [], set()
    for code, why in ((land, f"the land is in {STATES.get(land)}"), (mail, f"the tax bill goes to {STATES.get(mail)}"),
                      ("DE", "many companies are formed there")):
        if code and code in STATE_SEARCH and code not in seen:
            seen.add(code)
            links.append({"label": f"Look it up in {STATES[code]} ({why})", "url": STATE_SEARCH[code], "copy": copy})
    return links


GOV_LINE = "A public body. Its land is held for the public."
GLEIF_URL = "https://api.gleif.org/api/v1/lei-records"
WIKIDATA_URL = "https://query.wikidata.org/sparql"


@dataclass
class Match:
    registry: str            # two-letter state of the registry
    source: str
    legal_name: str
    formed_in: str | None    # state or country of formation, in words
    since: str | None        # year registered in this registry
    status: str | None
    kind_text: str | None
    agent: str | None
    officers: list = field(default_factory=list)
    principal_state: str | None = None
    address: tuple | None = None   # (street, city) for the shared-address search, server only
    strong: bool = False
    link: str | None = None
    ids: dict = field(default_factory=dict)


def year(v):
    m = re.match(r"(\d{4})", str(v or ""))
    return m.group(1) if m else None


def state_code(v):
    if not v:
        return None
    t = str(v).strip().upper()
    if t.startswith("US-"):
        t = t[3:]
    if t in STATES:
        return t
    return CODE_OF.get(t.replace("THE ", ""))


def state_words(v):
    c = state_code(v)
    return STATES[c] if c else (str(v).strip().title() if v else None)


def soql_text(v):
    return "'" + str(v).replace("'", "''") + "'"


def prefix_of(name):
    """Two words of the name key, or one when the second is a company form, for a LIKE that catches punctuation."""
    w = name_key(name).split()
    if len(w) >= 2 and w[1] not in FORM_WORDS:
        w = w[:2]
    else:
        w = w[:1]
    p = " ".join(w)
    return re.sub(r"[^A-Z0-9 &]", "", p)


def clean(v):
    v = (v or "").strip() if isinstance(v, str) else v
    return v or None


def agent_name(v):
    v = clean(v)
    if not v:
        return None
    return re.sub(r"^C/O\s+", "", v, flags=re.I).strip().title()


async def socrata(url, where, select=None, limit=200):
    params = {"$where": where, "$limit": limit}
    if select:
        params["$select"] = select

    async def call():
        async with client() as c:
            rows = await get_json(c, "socrata", url, params)
        if not isinstance(rows, list):
            raise ValueError("not a list")
        return rows
    host = url.split("/")[2]
    return await fetch("socrata:" + host, url + "|" + where + "|" + (select or ""), call)


def like_where(column, name):
    p = prefix_of(name)
    return f"upper({column}) like {soql_text(p + '%')} OR upper({column}) like {soql_text('THE ' + p + '%')}"


def same_name(rows, column, name):
    key = name_key(name)
    return [r for r in rows if isinstance(r, dict) and name_key(r.get(column)) == key]


# ---------- one function per registry: rows for the name, parsed into a Match ----------

async def ny(name):
    url = "https://data.ny.gov/resource/n9v6-gdp6.json"
    rows = same_name(await socrata(url, like_where("current_entity_name", name),
                                   "dos_id,current_entity_name,initial_dos_filing_date,jurisdiction,entity_type,"
                                   "dos_process_name,registered_agent_name,chairman_name"), "current_entity_name", name)
    if not rows:
        return None
    r = rows[0]
    officers = [f"Chairman or chief executive: {r['chairman_name'].title()}"] if clean(r.get("chairman_name")) else []
    return Match("NY", "New York Department of State, active corporations", r["current_entity_name"],
                 state_words(r.get("jurisdiction")), year(r.get("initial_dos_filing_date")), "Active",
                 (r.get("entity_type") or "").lower() or None,
                 agent_name(r.get("registered_agent_name") or r.get("dos_process_name")), officers,
                 link="https://apps.dos.ny.gov/publicInquiry/")


async def co(name):
    url = "https://data.colorado.gov/resource/4ykn-tg5h.json"
    rows = same_name(await socrata(url, like_where("entityname", name),
                                   "entityid,entityname,principaladdress1,principalcity,principalstate,entitystatus,"
                                   "jurisdictonofformation,entitytype,agentorganizationname,agentfirstname,"
                                   "agentlastname,entityformdate"), "entityname", name)
    if not rows:
        return None
    r = rows[0]
    agent = clean(r.get("agentorganizationname")) or " ".join(
        x for x in (clean(r.get("agentfirstname")), clean(r.get("agentlastname"))) if x) or None
    kinds = {"FPC": "foreign corporation", "DPC": "corporation", "FLLC": "foreign limited liability company",
             "DLLC": "limited liability company", "DNC": "nonprofit corporation", "FNC": "foreign nonprofit corporation",
             "FLP": "foreign limited partnership", "DLP": "limited partnership"}
    return Match("CO", "Colorado Secretary of State, business entities", r["entityname"],
                 state_words(r.get("jurisdictonofformation")), year(r.get("entityformdate")), clean(r.get("entitystatus")),
                 kinds.get(r.get("entitytype"), None), agent_name(agent), [],
                 principal_state=state_code(r.get("principalstate")),
                 address=(clean(r.get("principaladdress1")), clean(r.get("principalcity"))),
                 link="https://www.coloradosos.gov/biz/BusinessEntityCriteriaExt.do")


async def oregon(name):
    url = "https://data.oregon.gov/resource/tckn-sxa6.json"
    rows = same_name(await socrata(url, like_where("business_name", name),
                                   "registry_number,business_name,entity_type,registry_date,associated_name_type,"
                                   "entity_of_record_name,first_name,last_name,address,city,state,jurisdiction,"
                                   "business_details"), "business_name", name)
    if not rows:
        return None
    number = rows[0].get("registry_number")
    rows = [r for r in rows if r.get("registry_number") == number]
    r = rows[0]
    agent, officers, principal, address = None, [], None, None
    for x in rows:
        t = (x.get("associated_name_type") or "").upper()
        person = " ".join(p for p in (clean(x.get("first_name")), clean(x.get("last_name"))) if p)
        who = clean(x.get("entity_of_record_name")) or person or None
        if t == "REGISTERED AGENT":
            agent = who
        elif t == "PRINCIPAL PLACE OF BUSINESS":
            principal = state_code(x.get("state"))
            address = (clean(x.get("address")), clean(x.get("city")))
        elif t != "MAILING ADDRESS" and who:
            officers.append(f"{t.title()}: {who.title()}")
    link = (r.get("business_details") or {}).get("url") if isinstance(r.get("business_details"), dict) else None
    if link:
        link = link.replace("http://", "https://", 1)
    return Match("OR", "Oregon Secretary of State, active businesses", r["business_name"],
                 state_words(r.get("jurisdiction")), year(r.get("registry_date")), "Active",
                 (r.get("entity_type") or "").lower() or None, agent_name(agent), officers,
                 principal_state=principal, address=address, link=link)


async def ct(name):
    url = "https://data.ct.gov/resource/n7gp-d28j.json"
    rows = same_name(await socrata(url, like_where("name", name),
                                   "id,name,business_type,status,date_registration,billingstreet,billingcity,"
                                   "billingstate,citizenship,state_or_territory_formation,formation_place"), "name", name)
    if not rows:
        return None
    r = rows[0]
    officers = []
    if clean(r.get("id")) and re.fullmatch(r"[A-Za-z0-9]+", r["id"]):
        try:
            people = await socrata("https://data.ct.gov/resource/ka36-64k6.json",
                                   f"business_id={soql_text(r['id'])}", "name__c,designation", 50)
        except (Busy, Failed):
            people = []
        for p in people:
            who, title = clean(p.get("name__c")), clean(p.get("designation"))
            if who:
                officers.append(f"{title.title()}: {who}" if title else who)
    formed = state_words(r.get("state_or_territory_formation") or r.get("formation_place"))
    kind = (r.get("business_type") or "").lower()
    if (r.get("citizenship") or "").lower() == "foreign" and kind:
        kind = f"foreign {kind} company" if kind == "stock" else f"foreign {kind}"
    return Match("CT", "Connecticut Secretary of the State, business master data", r["name"], formed,
                 year(r.get("date_registration")), clean(r.get("status")), kind or None, None, officers,
                 principal_state=state_code(r.get("billingstate")),
                 address=(clean(r.get("billingstreet")), clean(r.get("billingcity"))),
                 link="https://service.ct.gov/business/s/onlinebusinesssearch")


async def tx(name):
    url = "https://data.texas.gov/resource/9cir-efmm.json"
    rows = same_name(await socrata(url, like_where("taxpayer_name", name),
                                   "taxpayer_number,taxpayer_name,taxpayer_address,taxpayer_city,taxpayer_state,"
                                   "sos_charter_date,sos_status_code"), "taxpayer_name", name)
    if not rows:
        return None
    r = rows[0]
    status = {"A": "Active", "I": "Inactive"}.get(r.get("sos_status_code"))
    return Match("TX", "Texas Comptroller, active franchise tax permit holders", r["taxpayer_name"], None,
                 year(r.get("sos_charter_date")), status, "franchise tax permit holder", None, [],
                 principal_state=state_code(r.get("taxpayer_state")),
                 address=(clean(r.get("taxpayer_address")), clean(r.get("taxpayer_city"))),
                 link="https://comptroller.texas.gov/taxes/franchise/account-status/search")


async def pa(name):
    url = "https://data.pa.gov/resource/xvd7-5r2c.json"
    rows = same_name(await socrata(url, like_where("business_name", name),
                                   "business_name,filing_number,typeofbusinessregistration,creationdate,address_line1,"
                                   "city,state,party_type,first_name,last_name"), "business_name", name)
    if not rows:
        return None
    r = rows[0]
    rows = [x for x in rows if x.get("filing_number") == r.get("filing_number")]   # one entity, not two of a name
    officers = []
    for x in rows:
        who = " ".join(p for p in (clean(x.get("first_name")), clean(x.get("last_name"))) if p)
        if who and clean(x.get("party_type")):
            officers.append(f"{x['party_type'].title()}: {who.title()}")
    kind = (r.get("typeofbusinessregistration") or "").lower() or None
    formed = "Pennsylvania" if kind and kind.startswith("domestic") else None
    return Match("PA", "Pennsylvania Department of State, business registrations", r["business_name"], formed,
                 year(r.get("creationdate")), None, kind, None, officers,
                 principal_state=state_code(r.get("state")),
                 address=(clean(r.get("address_line1")), clean(r.get("city"))),
                 link="https://file.dos.pa.gov/search/business")


REGISTRIES = [("NY", ny), ("CO", co), ("OR", oregon), ("CT", ct), ("TX", tx), ("PA", pa)]


def ordered(mail_state):
    """The registry of the owner's mailing state goes first, then the usual order."""
    regs = list(REGISTRIES)
    regs.sort(key=lambda r: 0 if r[0] == mail_state else 1)
    return regs


def agrees(m, mail_state):
    if not mail_state:
        return False
    return mail_state in {state_code(m.formed_in), m.principal_state}


async def registry_match(name, mail_state):
    """(first match, possible matches, failures). The first strong match stops the search."""
    possible, failed = [], []
    for code, ask in ordered(mail_state):
        try:
            m = await ask(name)
        except Busy:
            failed.append((code, "busy"))
            continue
        except Failed:
            failed.append((code, "failed"))
            continue
        if not m:
            continue
        m.strong = agrees(m, mail_state)
        if m.strong:
            return m, possible, failed
        possible.append(m)
    return None, possible, failed


# ---------- GLEIF ----------

async def gleif_get(path, params=None):
    async def call():
        async with client() as c:
            r = await c.get(GLEIF_URL + path, params=params)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()
    return await fetch("gleif", path + "|" + repr(sorted((params or {}).items())), call)


def gleif_record(rec):
    a = rec.get("attributes") or {}
    e = a.get("entity") or {}
    region = (e.get("legalAddress") or {}).get("region") or e.get("jurisdiction")
    hq = (e.get("headquartersAddress") or {}).get("region")
    return {
        "lei": rec.get("id") or a.get("lei"),
        "legal_name": (e.get("legalName") or {}).get("name"),
        "jurisdiction": e.get("jurisdiction"),
        "created": (e.get("creationDate") or "")[:10] or None,
        "status": (e.get("status") or "").lower() or None,
        "states": {state_code(region), state_code(hq), state_code(e.get("jurisdiction"))} - {None},
    }


async def gleif_match(name, mail_state):
    """The LEI record whose legal name has this name key. Strong when a state agrees."""
    data = await gleif_get("", {"filter[entity.legalName]": name, "page[size]": 20})
    key = name_key(name)
    hits = [gleif_record(r) for r in (data or {}).get("data") or []]
    hits = [h for h in hits if name_key(h["legal_name"]) == key]
    if not hits:
        return None
    strong = [h for h in hits if mail_state and mail_state in h["states"]]
    h = (strong or hits)[0]
    h["strong"] = bool(strong)
    return h


def lei_link(lei):
    return f"https://search.gleif.org/#/record/{lei}"


# ---------- Wikidata, only through an LEI or a CIK ----------

async def wikidata(lei=None, cik=None):
    if lei and re.fullmatch(r"[A-Z0-9]{20}", lei):
        match = f'?item wdt:P1278 "{lei}".'
    elif cik and re.fullmatch(r"\d{1,10}", str(cik)):
        match = f'?item wdt:P5531 "{str(cik).zfill(10)}".'
    else:
        return None
    q = ("SELECT ?item ?itemLabel ?cik ?inception ?parentLabel ?ownerLabel WHERE { " + match +
         " OPTIONAL{?item wdt:P5531 ?cik} OPTIONAL{?item wdt:P571 ?inception} OPTIONAL{?item wdt:P749 ?parent}"
         " OPTIONAL{?item wdt:P127 ?owner} SERVICE wikibase:label { bd:serviceParam wikibase:language \"en\". } }"
         " LIMIT 20")

    async def call():
        async with client() as c:
            return await get_json(c, "wikidata", WIKIDATA_URL, {"query": q, "format": "json"})
    data = await fetch("wikidata", q, call)
    rows = [{k: v.get("value") for k, v in b.items()} for b in (data.get("results") or {}).get("bindings") or []]
    if not rows:
        return None
    out = {"qid": rows[0]["item"].rsplit("/", 1)[-1], "label": rows[0].get("itemLabel"), "cik": None,
           "inception": None, "parents": [], "owners": []}
    for r in rows:
        out["cik"] = out["cik"] or (str(int(r["cik"])) if r.get("cik", "").isdigit() else None)
        out["inception"] = out["inception"] or year(r.get("inception"))
        for k, dest in (("parentLabel", "parents"), ("ownerLabel", "owners")):
            v = r.get(k)
            if v and not re.fullmatch(r"Q\d+", v) and v not in out[dest]:
                out[dest].append(v)
    return out


# ---------- the section ----------

def match_lines(m):
    since = f" since {m.since}" if m.since else ""
    kind = f" as a {m.kind_text}" if m.kind_text else ""
    formed = f" formed in {m.formed_in}" if m.formed_in and m.formed_in != STATES.get(m.registry) else ""
    if m.registry == "TX":
        lines = [f"On the Texas Comptroller's list of franchise tax payers, chartered{since or ' on an unknown date'}."]
    else:
        lines = [f"Registered in {STATES[m.registry]}{since}{kind}{formed}."]
    if m.status:
        lines.append(f"Status: {m.status}.")
    if m.agent:
        lines.append(f"Registered agent: {m.agent}.")
    if m.officers:
        lines.append("Officers on file: " + "; ".join(m.officers[:12]) + ("; and others." if len(m.officers) > 12 else "."))
    return lines


def why_possible(mail_state):
    if mail_state:
        return "The name matches, but none of its states is the roll's mailing state."
    return "The name matches; the roll gives no mailing state to check it against."


def possible_line(m, mail_state):
    where = f", formed in {m.formed_in}" if m.formed_in else ""
    since = f", on file since {m.since}" if m.since else ""
    return f"{STATES[m.registry]} registry: {m.legal_name}{where}{since}. {why_possible(mail_state)}"


def failure_line(code, how):
    if how == "busy":
        return f"The {STATES[code]} registry: {BUSY_LINE}"
    return f"The {STATES[code]} registry did not answer."


async def mail_state_of(o):
    from .owner import land_data
    try:
        h = await land_data(o)
    except (Busy, Failed):
        return None
    return h.get("mail_state")


async def mail_address_of(o):
    """The (street, city) the owner's tax bills go to, for server-side searches only. Never sent to the browser."""
    from .owner import land_data
    try:
        h = await land_data(o)
    except (Busy, Failed):
        return None
    return h.get("mail_address")


async def registration_section(o):
    from .owner import make_section
    if o.kind == "government":
        return make_section("registration", [GOV_LINE], "", "ok")
    mail_state = await mail_state_of(o)
    lines, possible, links, sources, ids = [], [], [], [], {}
    registered = None
    m, maybe, failed = await registry_match(o.name, mail_state)
    if m:
        lines += match_lines(m)
        if m.legal_name and m.legal_name.upper() != o.name.upper():
            lines.append(f"The registry writes the name as {m.legal_name}.")
        sources.append(m.source)
        if m.link:
            links.append({"label": f"The {STATES[m.registry]} registry", "url": m.link})
        if m.formed_in:
            registered = f"registered in {m.formed_in}"
    possible += [possible_line(x, mail_state) for x in maybe]
    lines += [failure_line(code, how) for code, how in failed]
    g = None
    try:
        g = await gleif_match(o.name, mail_state)
    except Busy:
        lines.append("GLEIF: " + BUSY_LINE)
    except Failed:
        lines.append("GLEIF did not answer.")
    if g:
        created = f", created {g['created'][:4]}" if g.get("created") else ""
        text = (f"LEI record: {g['legal_name']}{created}, jurisdiction {g['jurisdiction']}, "
                f"status {g['status'] or 'not given'}.")
        if g["strong"]:
            lines.append(text)
            ids["lei"] = {"value": g["lei"], "url": lei_link(g["lei"])}
            sources.append("GLEIF")
            if not registered and g.get("jurisdiction"):
                registered = f"registered in {state_words(g['jurisdiction'])}"
            if g.get("created"):
                registered = (registered or "registered") + f" · since {g['created'][:4]}"
        else:
            possible.append(f"{text} {why_possible(mail_state)}")
    if not registered and m and m.since and m.formed_in == STATES.get(m.registry):
        registered = f"registered in {m.formed_in} · since {m.since}"
    if "lei" in ids:
        try:
            w = await wikidata(lei=ids["lei"]["value"])
        except (Busy, Failed):
            w = None
            lines.append("Wikidata did not answer, or is busy.")
        if w:
            if w.get("inception"):
                lines.append(f"Wikidata, through the LEI, gives its founding year as {w['inception']}.")
            if w.get("cik"):
                ids["cik"] = {"value": w["cik"],
                              "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={w['cik']}"}
            links.append({"label": "Wikidata", "url": f"https://www.wikidata.org/wiki/{w['qid']}"})
            sources.append("Wikidata")
    oc_hit, people = False, []
    if not m:
        from . import owner_oc
        oc = await owner_oc.oc_lines(o.name, land_state(o.service), mail_state)
        oc_hit = bool(oc["registered"])
        if oc_hit:
            lines = oc["lines"] + lines
            links = oc["links"] + links
            sources.append("OpenCorporates (Open Database Licence)")
            registered = registered or oc["registered"]
            people = oc.get("people") or []
        elif not g:
            lines += oc["lines"]
    if not m and not g and not oc_hit:
        lines.insert(0, "No open registry connected here has a record under this exact name.")
        lines.append("Most states publish their registry only through a search page, not as open data.")
    # the states' own search pages, always, to check by hand
    links += search_links(land_state(o.service), mail_state, o.name)
    status = "ok" if (m or (g and g["strong"]) or oc_hit) else "empty"
    out = make_section("registration", lines, "; ".join(dict.fromkeys(sources)) or "Open state registries; GLEIF",
                       status, links=links, possible=possible, ids=ids, people=people)
    if registered:
        out["registered"] = registered
    return out
