"""What it does: EPA ECHO facilities, inspections and penalties; federal lobbying from lda.gov; political
donations by the organisation or its committee (FEC); court cases that name it (CourtListener, with a token); and
for a public body, FEMA public assistance. A line appears only on a strong match: the exact name, and the same
state where the source gives one. Court cases have no state to check, so they are always possible matches."""

import re
from datetime import date

from . import owner_court, owner_fec
from .owner_kind import name_key
from .owner_net import BUSY_LINE, Busy, Failed, block, client, fetch, get_json
from .owner_registry import STATES, mail_state_of, state_code

ECHO_URL = "https://echodata.epa.gov/echo/echo_rest_services.get_facilities"
LDA_URL = "https://lda.gov/api/v1/filings/"
FEMA_APPLICANTS = "https://www.fema.gov/api/open/v1/PublicAssistanceApplicants"
FEMA_PROJECTS = "https://www.fema.gov/api/open/v2/PublicAssistanceFundedProjectsDetails"
GENERIC = {"COUNTY", "CITY", "OF", "THE", "STATE", "TOWN", "VILLAGE", "DEPARTMENT", "DEPT", "BOARD", "DISTRICT",
           "SCHOOL", "PUBLIC", "AND", "&", "COMMISSIONERS", "COMMISSION", "AUTHORITY", "TOWNSHIP", "BOROUGH"}


def lda_year():
    """The last full year of lobbying reports."""
    return date.today().year - 1


def big(v):
    from .owner_money import big as b
    return b(v)


def num(v):
    try:
        return float(str(v).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return 0.0


# ---------- EPA ECHO ----------

async def echo(name, state=None):
    params = {"output": "JSON", "p_fn": name}
    if state:
        params["p_st"] = state

    async def call():
        async with client() as c:
            data = await get_json(c, "echo", ECHO_URL, params)
        res = (data or {}).get("Results") or {}
        err = (res.get("Error") or {}).get("ErrorMessage")
        if err:
            if re.search(r"exceed|throttl", err, re.I):
                block("echo")
                raise Busy("echo")
            raise ValueError(err)
        return res
    return await fetch("echo", f"{name}|{state}", call)


def echo_line(res):
    n = int(num(res.get("QueryRows")))
    if not n:
        return None
    insp = int(num(res.get("INSPRows")))
    pen = num(res.get("TotalPenalties"))
    parts = [f"{n} facilit{'y' if n == 1 else 'ies'} on EPA records under this name"]
    if insp:
        parts.append(f"{insp} inspected in the last five years")
    parts.append(f"{big(pen)} in penalties" if pen else "no penalties on record")
    return ", ".join(parts) + "."


# ---------- lobbying ----------

async def lda(name, year):
    async def call():
        async with client() as c:
            return await get_json(c, "lda", LDA_URL, {"client_name": name, "filing_year": year})
    return await fetch("lda", f"{name}|{year}", call)


def lda_lines(data, name, mail_state, year):
    key = name_key(name)
    rows = [r for r in (data or {}).get("results") or []
            if name_key((r.get("client") or {}).get("name")) == key
            and (mail_state is None or state_code((r.get("client") or {}).get("state")) == mail_state)]
    if not rows:
        return None
    latest = {}
    for r in rows:
        k = (((r.get("registrant") or {}).get("id")), r.get("filing_period"))
        if k not in latest or (r.get("dt_posted") or "") > (latest[k].get("dt_posted") or ""):
            latest[k] = r
    own, firms = 0.0, {}
    for r in latest.values():
        reg = (r.get("registrant") or {}).get("name") or ""
        if name_key(reg) == key:
            own += num(r.get("expenses"))
        else:
            firms[reg] = firms.get(reg, 0.0) + num(r.get("income"))
    total = own + sum(firms.values())
    if not total:
        return [f"Lobbying reports were filed for it in {year}, with no spending above the reporting threshold."]
    line = f"Lobbying in {year}: about {big(total)}"
    if own and not firms:
        line += ", filed by itself."
    elif firms:
        names = ", ".join(sorted(firms)[:5])
        line += f", including {big(sum(firms.values()))} paid to outside firms: {names}."
    else:
        line += "."
    return [line]


# ---------- FEMA public assistance, for a public body ----------

def gov_tokens(name):
    return sorted(set(re.sub(r"[^A-Z0-9 ]", " ", (name or "").upper()).split()) - {"OF", "THE"})


def core_word(name):
    words = [w for w in re.sub(r"[^A-Z0-9 ]", " ", name.upper()).split() if w not in GENERIC and len(w) > 2]
    return max(words, key=len) if words else None


async def fema(name, state):
    word = core_word(name)
    if not word or state not in STATES:
        return None
    flt = f"state eq '{STATES[state]}' and contains(applicantName,'{word.title()}')"

    async def applicants():
        async with client() as c:
            return await get_json(c, "fema", FEMA_APPLICANTS, {"$filter": flt, "$top": 1000,
                                                               "$select": "disasterNumber,applicantId,applicantName,state"})
    data = await fetch("fema", flt, applicants)
    want = gov_tokens(name)
    ids = sorted({r["applicantId"] for r in data.get("PublicAssistanceApplicants") or []
                  if gov_tokens(r.get("applicantName")) == want and re.fullmatch(r"[\w-]+", r.get("applicantId") or "")})
    if not ids:
        return None
    total, disasters = 0.0, set()
    for aid in ids[:5]:
        pf = f"applicantId eq '{aid}' and stateAbbreviation eq '{state}'"

        async def projects(pf=pf):
            async with client() as c:
                return await get_json(c, "fema", FEMA_PROJECTS, {"$filter": pf, "$top": 1000,
                                                                 "$select": "disasterNumber,federalShareObligated"})
        for r in (await fetch("fema", pf, projects)).get("PublicAssistanceFundedProjectsDetails") or []:
            total += num(r.get("federalShareObligated"))
            disasters.add(r.get("disasterNumber"))
    if not disasters:
        return None
    n = len(disasters)
    return f"FEMA public assistance: {big(total)} in federal share, over {n} disaster declaration{'s' if n != 1 else ''}."


def owner_state(o, mail_state):
    if mail_state:
        return mail_state
    return state_code(o.service.get("name"))


# ---------- the section ----------

async def activity_section(o):
    from .owner import make_section
    mail_state = await mail_state_of(o)
    lines, notes, sources, possible, links, info = [], [], [], [], [], []

    async def guarded(label, coro):
        try:
            return await coro
        except Busy:
            notes.append(f"{label}: {BUSY_LINE}")
        except Failed:
            notes.append(f"{label} did not answer.")
        return None

    if o.kind == "government":
        line = await guarded("OpenFEMA", fema(o.name, owner_state(o, mail_state)))
        if line:
            lines.append(line)
            sources.append("OpenFEMA public assistance")
    else:
        # without a mailing state to check, a name match is only possible
        res = await guarded("EPA ECHO", echo(o.name, mail_state))
        line = echo_line(res) if res else None
        if line and mail_state:
            lines.append(line.replace("under this name", f"under this name in {STATES.get(mail_state, mail_state)}"))
            sources.append("EPA ECHO")
        elif line:
            possible.append(line)
        year = lda_year()
        data = await guarded("Lobbying filings (lda.gov)", lda(o.name, year))
        got = lda_lines(data, o.name, mail_state, year) if data else None
        if got and mail_state:
            lines += got
            sources.append("Senate and House lobbying disclosures, lda.gov")
        elif got:
            possible += got
        data = await guarded("Political donations (FEC)", owner_fec.receipts(o.name))
        if data:
            got, maybe, fec_links = owner_fec.fec_lines(data, o.name, mail_state)
            lines += got
            possible += maybe
            links += fec_links
            if got:
                sources.append("Federal Election Commission")
        if owner_court.token():
            results = []
            for kind in owner_court.TYPES:
                results += await guarded("Court cases (CourtListener)", owner_court.search(o.name, kind)) or []
            found, total = owner_court.cases(results, o.name)
            if found:
                info += owner_court.court_lines(found, total)
                possible += found
        else:
            info.append(owner_court.NO_TOKEN_LINE)
    notes = list(dict.fromkeys(notes))
    if not lines and not notes:
        lines.append("No source connected here lists it by this exact name and state.")
    return make_section("activity", lines + info + notes, "; ".join(sources) or
                        ("OpenFEMA" if o.kind == "government" else "EPA ECHO; lda.gov; FEC"),
                        "ok" if sources else "empty", possible=possible, links=links)
