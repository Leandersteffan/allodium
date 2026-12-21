"""Who is behind it. Each line names the filing it comes from: GLEIF parents or GLEIF's stated reason for none,
SEC filings (only when ALLODIUM_SEC_CONTACT is set), the organisations that file with the SEC from its
tax-bill address (always; the address itself stays on the server), Wikidata through an LEI, UCC filings where it is a debtor,
other registered organisations at the same registry address, and an exact name in the ICIJ Offshore Leaks.
When nothing answers, one line says why the owners are not public."""

import re
import xml.etree.ElementTree as ET

from .owner_kind import is_org, name_key, owner_kind
from .owner_land import AGENT_NAMES, MAX_SHARED_NAMES, is_agent_address, street_key
from .owner_net import BUSY_LINE, Busy, Failed, block, client, fetch, get_json, sec_contact
from .owner_registry import (STATES, gleif_get, gleif_match, lei_link, mail_address_of, registry_match, socrata,
                             soql_text, state_code, wikidata, mail_state_of)

NO_MEMBERS_STATES = {"DE", "WY", "NV", "NM", "SD", "MO", "OH"}
FINCEN_LINE = ("FinCEN's list of company owners was only ever open to law enforcement and banks, never to the "
               "public, and the 2026 rule deleted the entries for US companies, including those filed before "
               "August 2026.")
SEC_OFF_LINE = ("SEC filings are not searched. The SEC asks for a contact email: put yours after "
                "ALLODIUM_SEC_CONTACT= in the .env file to turn the SEC lookups on.")
UCC_NOTE = "The open UCC files name the lender but not what the loan is secured by."
SEC_REFUSED_LINE = ("The SEC turned away the search for other filers at its tax-bill address. It asks automated "
                    "tools to send a contact email, and this site sends none.")
STREET_TYPES = {"ST", "AVE", "RD", "DR", "BLVD", "LN", "PKWY", "HWY", "CT", "PL", "WAY", "CIR", "TER", "TRL", "SQ",
                "PLZ", "LOOP", "STE", "N", "S", "E", "W", "NE", "NW", "SE", "SW", "FL", "FLOOR", "UNIT", "APT"}
MAIL_DROP = 3   # this many other filers at one address, and it is likely a firm that takes mail for clients

REASONS = {
    "NO_KNOWN_PERSON": "It reports that no known person controls it",
    "NATURAL_PERSONS": "It reports that people, not a company, control it. GLEIF does not name them",
    "NON_CONSOLIDATING": "It reports a parent that does not consolidate it in its accounts, and does not name it",
    "NON_PUBLIC": "It reports a parent but keeps the name off the public record, which GLEIF allows",
    "NO_LEI": "It reports a parent that has no LEI of its own, so GLEIF does not name it",
    "BINDING_LEGAL_COMMITMENTS": "It reports a parent but does not name it, citing a legal commitment",
    "LEGAL_OBSTACLES": "It reports a parent but does not name it, citing a legal obstacle",
    "DISCLOSURE_DETRIMENTAL": "It reports a parent but does not name it, saying that would harm it",
    "DETRIMENT_NOT_EXCLUDED": "It reports a parent but does not name it, saying that would harm it",
    "CONSENT_NOT_OBTAINED": "It reports a parent but does not name it, saying the parent did not consent",
}

# Datasets with an address column, for "other registered organisations at the same address".
ADDRESS_SEARCH = {
    "CO": ("https://data.colorado.gov/resource/4ykn-tg5h.json", "entityname", "principaladdress1", "principalcity"),
    "OR": ("https://data.oregon.gov/resource/tckn-sxa6.json", "business_name", "address", "city"),
    "CT": ("https://data.ct.gov/resource/n7gp-d28j.json", "name", "billingstreet", "billingcity"),
    "TX": ("https://data.texas.gov/resource/9cir-efmm.json", "taxpayer_name", "taxpayer_address", "taxpayer_city"),
    "PA": ("https://data.pa.gov/resource/xvd7-5r2c.json", "business_name", "address_line1", "city"),
}

EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
ICIJ_URL = "https://offshoreleaks.icij.org/api/v1/reconcile"


def sec_headers():
    return {"User-Agent": f"allodium/0.1 (land briefing, owner page; contact {sec_contact()})"}


# ---------- GLEIF ----------

def parent_line(label, data):
    rec = (data or {}).get("data") or {}
    e = (rec.get("attributes") or {}).get("entity") or {}
    name = (e.get("legalName") or {}).get("name")
    if not name:
        return None, None
    where = f" ({e.get('jurisdiction')})" if e.get("jurisdiction") else ""
    return f"{label}: {name}{where}, from its LEI record at GLEIF.", {"label": f"GLEIF record of {name}",
                                                                     "url": lei_link(rec.get("id"))}


def exception_line(kind, data):
    a = ((data or {}).get("data") or {}).get("attributes") or {}
    reason = a.get("reason")
    if not reason:
        return None
    words = REASONS.get(reason, "It reports no parent, for a reason GLEIF codes as " + reason.replace("_", " ").lower())
    return f"{words} ({kind} parent, GLEIF)."


async def gleif_parents(lei):
    lines, links, parent_leis = [], [], []
    direct = await gleif_get(f"/{lei}/direct-parent")
    line, link = parent_line("Direct parent", direct)
    if line:
        lines.append(line)
        links.append(link)
        parent_leis.append(direct["data"]["id"])
    else:
        ex = exception_line("direct", await gleif_get(f"/{lei}/direct-parent-reporting-exception"))
        if ex:
            lines.append(ex)
    ultimate = await gleif_get(f"/{lei}/ultimate-parent")
    line, link = parent_line("Ultimate parent", ultimate)
    if line and ultimate["data"]["id"] not in parent_leis:
        lines.append(line)
        links.append(link)
        parent_leis.append(ultimate["data"]["id"])
    elif not line and not parent_leis:
        ex = exception_line("ultimate", await gleif_get(f"/{lei}/ultimate-parent-reporting-exception"))
        if ex and ex not in lines:
            lines.append(ex)
    return lines, links, parent_leis


# ---------- SEC (off unless ALLODIUM_SEC_CONTACT is set) ----------

async def efts(q, forms):
    async def call():
        async with client() as c:
            return await get_json(c, "sec", EFTS_URL, {"q": f'"{q}"', "forms": forms}, headers=sec_headers())
    return await fetch("sec", f"efts|{forms}|{q}", call)


def hits_of(data):
    return [h.get("_source") or {} for h in ((data or {}).get("hits") or {}).get("hits") or []]


def filer_name(display):
    return re.sub(r"\s*\(.*$", "", display or "").strip()


async def sec_subsidiary_of(name):
    """Annual reports whose Exhibit 21 lists this exact name: the filers are its parents, as filed."""
    key = name_key(name)
    parents = {}
    for src in hits_of(await efts(name, "10-K")):
        if not str(src.get("file_type", "")).upper().startswith("EX-21"):
            continue
        for display, cik in zip(src.get("display_names") or [], src.get("ciks") or []):
            if name_key(filer_name(display)) == key:
                continue
            parents.setdefault(cik.lstrip("0"), (filer_name(display), (src.get("file_date") or "")[:4]))
    return [f"Listed as a subsidiary in the annual report of {n} (CIK {cik}), Exhibit 21, filed {y}."
            for cik, (n, y) in list(parents.items())[:5]]


async def form_d_people(name):
    """Form D filings where it is the issuer, and the related persons each names, as filed."""
    key = name_key(name)
    filings = []
    for src in hits_of(await efts(name, "D")):
        for display, cik in zip(src.get("display_names") or [], src.get("ciks") or []):
            if name_key(filer_name(display)) == key and src.get("adsh"):
                filings.append((src.get("file_date") or "", cik.lstrip("0"), src["adsh"]))
    if not filings:
        return []
    filings.sort(reverse=True)
    date, cik, adsh = filings[0]
    lines = [f"It filed {len(filings)} Form D notice{'s' if len(filings) != 1 else ''} of a private offering, "
             f"the latest in {date[:4]}."]
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/primary_doc.xml"

    async def call():
        async with client() as c:
            r = await c.get(url, headers=sec_headers())
            r.raise_for_status()
            return r.text
    try:
        xml = await fetch("sec", url, call)
        people = related_persons(xml)
    except (Busy, Failed, ET.ParseError):
        people = []
    if people:
        lines.append("The latest Form D names these related persons: " + "; ".join(people[:10]) + ".")
    return lines


def related_persons(xml):
    root = ET.fromstring(xml)
    out = []
    for p in root.iter():
        if not p.tag.endswith("relatedPersonInfo"):
            continue
        first = last = ""
        roles = []
        for x in p.iter():
            t = x.tag.rsplit("}", 1)[-1]
            if t == "firstName":
                first = (x.text or "").strip()
            elif t == "lastName":
                last = (x.text or "").strip()
            elif t == "relationship":
                roles.append((x.text or "").strip())
        who = " ".join(w for w in (first, last) if w)
        if who:
            out.append(f"{who} ({', '.join(r for r in roles if r) or 'related person'})")
    return out


# ---------- who else files with the SEC from its tax-bill address ----------

def address_query(street):
    """The street line as SEC filings are likely to write it: number and street name, without the street type,
    direction or suite (1801 PAGE MILL RD STE 100 -> 1801 PAGE MILL). None for a box, a care-of line, an agent's
    office, or a street without a number, which would match too much."""
    if not street or is_agent_address(street):
        return None
    words = street_key(street).split()
    if not words or not words[0].isdigit() or "BOX" in words:
        return None
    while len(words) > 2 and words[-1] in STREET_TYPES:
        words.pop()
    if len(words) < 2 or all(w.isdigit() for w in words[1:]):
        return None
    return " ".join(words)


async def efts_address(q):
    async def call():
        async with client() as c:
            try:
                return await get_json(c, "sec:address", EFTS_URL, {"q": f'"{q}"'}, headers=sec_headers())
            except Exception as e:
                r = getattr(e, "response", None)
                if r is not None and r.status_code == 403:
                    block("sec:address")   # turned away: do not knock again for an hour
                raise
    return await fetch("sec:address", q, call)


def address_filers(data, state, own_name):
    """Organisations that file from the address, commonest first, and whether the owner itself does.
    People are left out, and so are filers whose business address is in another state."""
    key = name_key(own_name)
    counts, own = {}, False
    for src in hits_of(data):
        names = src.get("display_names") or []
        states = src.get("biz_states") or []
        for i, display in enumerate(names):
            if state and len(states) == len(names) and state_code(states[i]) not in (None, state):
                continue
            n = filer_name(display)
            if not n:
                continue
            if name_key(n) == key:
                own = True
            elif is_org(owner_kind(n)):
                counts[n] = counts.get(n, 0) + 1
    ranked = sorted(counts, key=lambda n: -counts[n])   # stable: ties keep the order the SEC gave
    return ranked, own


def address_lines(names, own):
    lines = []
    if names:
        shown = names[:3]
        rest = len(names) - len(shown)
        who = ", ".join(shown) + (f" and {rest} other{'s' if rest != 1 else ''}" if rest else "")
        line = f"The tax-bill address is also used in SEC filings by {who}."
        if len(names) >= MAIL_DROP:
            line += (" It is probably an accounting firm, law office or manager that handles mail for many "
                     "clients, so a shared address in the land list is weaker evidence.")
        else:
            line += " A guess: it may manage this company's affairs or handle its mail."
        lines.append(line)
    if own:
        lines.append("It files with the SEC from its tax-bill address itself.")
    return lines


async def sec_address(o, mail_state, notes):
    addr = await mail_address_of(o)
    q = address_query(addr[0]) if addr else None
    if not q:
        return []
    try:
        data = await efts_address(q)
    except Busy:
        notes.append(f"SEC full-text search: {BUSY_LINE}")
        return []
    except Failed as e:
        r = getattr(e.__cause__, "response", None)
        notes.append(SEC_REFUSED_LINE if r is not None and r.status_code == 403
                     else "SEC full-text search did not answer.")
        return []
    return address_lines(*address_filers(data, mail_state, o.name))


# ---------- UCC filings where it is a debtor ----------

def org_names(names):
    out = []
    for n in names:
        n = " ".join(str(n or "").split())
        if n and is_org(owner_kind(n)) and n not in out:
            out.append(n)
    return out


async def ucc_colorado(name):
    key = name_key(name)
    rows = await socrata("https://data.colorado.gov/resource/8upq-58vz.json",
                         f"upper(organizationname)={soql_text(name.upper())}", "fileid,organizationname,recordstatus", 100)
    files = [r["fileid"] for r in rows if name_key(r.get("organizationname")) == key and str(r.get("fileid", "")).isdigit()]
    if not files:
        return []
    rows = await socrata("https://data.colorado.gov/resource/ap62-sav4.json",
                         "fileid in (" + ",".join(soql_text(f) for f in files[:50]) + ")", "fileid,organizationname", 200)
    return org_names(r.get("organizationname") for r in rows)


async def ucc_connecticut(name):
    rows = await socrata("https://data.ct.gov/resource/xfev-8smz.json",
                         f"upper(debtor_nm_bus)={soql_text(name.upper())}", "debtor_nm_bus,sec_party_nm_bus,lien_status", 200)
    key = name_key(name)
    return org_names(r.get("sec_party_nm_bus") for r in rows if name_key(r.get("debtor_nm_bus")) == key)


async def ucc_oregon(name):
    url = "https://data.oregon.gov/resource/snfi-f79b.json"
    rows = await socrata(url, f"party_type='DB' AND upper(entity)={soql_text(name.upper())}", "original_file_number,entity", 100)
    files = [r["original_file_number"] for r in rows if r.get("original_file_number")
             and re.fullmatch(r"[\w-]+", r["original_file_number"])]
    if not files:
        return []
    rows = await socrata(url, "party_type='SP' AND original_file_number in (" +
                         ",".join(soql_text(f) for f in files[:50]) + ")", "original_file_number,entity", 200)
    return org_names(r.get("entity") for r in rows)


UCC = [("CO", ucc_colorado), ("CT", ucc_connecticut), ("OR", ucc_oregon)]


# ---------- other registered organisations at the same address ----------

async def same_registry_address(m, own_name):
    if not m or not m.address or m.registry not in ADDRESS_SEARCH or not m.address[0]:
        return [], None
    street, city = m.address
    if is_agent_address(street):
        return [], None
    url, name_col, street_col, city_col = ADDRESS_SEARCH[m.registry]
    where = f"upper({street_col})={soql_text(street.upper())}"
    if city:
        where += f" AND upper({city_col})={soql_text(city.upper())}"
    rows = await socrata(url, where, name_col, MAX_SHARED_NAMES + 10)
    names = list(dict.fromkeys(" ".join(str(r.get(name_col) or "").split()) for r in rows))
    names = [n for n in names if n]
    if len(names) > MAX_SHARED_NAMES or any(AGENT_NAMES.search(name_key(n)) for n in names):
        return [], None
    key = name_key(own_name)
    return [n for n in org_names(names) if name_key(n) != key], STATES[m.registry]


# ---------- ICIJ Offshore Leaks ----------

async def icij(name):
    async def call():
        async with client() as c:
            r = await c.post(ICIJ_URL, json={"queries": {"q0": {"query": name}}})
            r.raise_for_status()
            return r.json()
    data = await fetch("icij", name, call)
    key = name_key(name)
    for hit in ((data or {}).get("q0") or {}).get("result") or []:
        types = {t.get("name") for t in hit.get("types") or []}
        if "Entity" in types and name_key(hit.get("name")) == key and re.fullmatch(r"\d+", str(hit.get("id", ""))):
            return f"https://offshoreleaks.icij.org/nodes/{hit['id']}"
    return None


# ---------- the section ----------

async def guarded(label, coro, lines):
    """Runs one source. Its failure or busy line goes into lines, and the others carry on."""
    try:
        return await coro
    except Busy:
        lines.append(f"{label}: {BUSY_LINE}")
    except Failed:
        lines.append(f"{label} did not answer.")
    return None


async def behind_section(o):
    from .owner import make_section
    name = o.name
    mail_state = await mail_state_of(o)
    lines, notes, links, sources = [], [], [], []
    found = False
    reg = await guarded("The state registries", registry_match(name, mail_state), notes)
    m = reg[0] if reg else None
    if reg:
        from .owner_registry import failure_line
        notes += [failure_line(code, how) for code, how in reg[2]]
    possible = []
    g = await guarded("GLEIF", gleif_match(name, mail_state), notes)
    if g and g["strong"]:
        got = await guarded("GLEIF", gleif_parents(g["lei"]), notes)
        if got:
            plines, plinks, _ = got
            lines += plines
            links += plinks
            sources.append("GLEIF")
            found = found or any(line.startswith(("Direct parent", "Ultimate parent")) for line in plines)
        w = await guarded("Wikidata", wikidata(lei=g["lei"]), notes)
        if w:
            for label, key in (("parent organisation", "parents"), ("owner", "owners")):
                if w[key]:
                    lines.append(f"Wikidata, through the LEI, lists as its {label}: {', '.join(w[key][:5])}.")
                    found = True
                    sources.append("Wikidata")
    if sec_contact():
        subs = await guarded("SEC full-text search", sec_subsidiary_of(name), notes)
        forms = await guarded("SEC full-text search", form_d_people(name), notes)
        if subs or forms:
            lines += (subs or []) + (forms or [])
            sources.append("SEC EDGAR")
            found = True
    else:
        notes.append(SEC_OFF_LINE)
    addr_lines = await sec_address(o, mail_state, notes) if sec_contact() else []
    if addr_lines:
        lines += addr_lines
        sources.append("SEC EDGAR full-text search")
    ucc_any = False
    for code, ask in UCC:
        lenders = await guarded(f"The {STATES[code]} UCC file", ask(name), notes)
        if lenders:
            line = f"UCC filings in {STATES[code]} list it as a debtor to: {', '.join(lenders[:8])}."
            if mail_state == code:
                lines.append(line)
                sources.append(f"{STATES[code]} UCC filings")
                ucc_any = found = True
            else:   # the same name in another state may be another company
                possible.append(line + " The name matches, but the roll's mailing state is not " + STATES[code] + ".")
    if ucc_any:
        lines.append(UCC_NOTE)
    shared = await guarded("The registry address search", same_registry_address(m, name), notes)
    if shared and shared[0]:
        names, where = shared
        lines.append(f"{len(names)} other organisation{'s' if len(names) != 1 else ''} in the {where} registry "
                     f"give{'s' if len(names) == 1 else ''} the same principal address: {', '.join(names[:12])}.")
        sources.append(f"{where} registry")
        found = True
    leak = await guarded("ICIJ Offshore Leaks", icij(name), notes)
    if leak:
        lines.append("A name like this appears in the ICIJ Offshore Leaks database.")
        links.append({"label": "ICIJ Offshore Leaks record", "url": leak})
        sources.append("ICIJ Offshore Leaks")
    if not found:
        formed = state_code(m.formed_in) if m and m.formed_in else (state_code(g["jurisdiction"]) if g else None)
        lines.append("No public source named a parent, an owner or a lender.")
        if formed in NO_MEMBERS_STATES:
            lines.append(f"{STATES[formed]} does not ask a company to name its members or owners.")
        lines.append(FINCEN_LINE)
    return make_section("behind", lines + notes, "; ".join(dict.fromkeys(sources)) or "GLEIF; state UCC files; ICIJ",
                        "ok" if found else "empty", links=links, possible=possible)
