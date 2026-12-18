"""Money: SEC company facts for listed companies (only when ALLODIUM_SEC_CONTACT is set), the latest 990 from
ProPublica's Nonprofit Explorer for nonprofits, federal money from USAspending, and always the roll value of the
land listed in this file. A match on name alone is only a possible match and never counted."""

from datetime import date

from .owner_kind import name_key
from .owner_net import BUSY_LINE, Busy, Failed, client, fetch, get_json, post_json, sec_contact
from .owner_registry import gleif_get, gleif_match, mail_state_of, state_code, wikidata

PRIVATE_LINE = "No public figures found. Only companies listed on a stock exchange and nonprofits publish their accounts."
SEC_OFF_LINE = "Filed accounts need the SEC lookup, which this site has not turned on."
PP_SEARCH = "https://projects.propublica.org/nonprofits/api/v2/search.json"
PP_ORG = "https://projects.propublica.org/nonprofits/api/v2/organizations/{ein}.json"
USA = "https://api.usaspending.gov/api/v2"
SINCE_FY = 2018
REVENUE = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet")


def sec_enabled():
    return bool(sec_contact())


def big(v):
    if v is None:
        return None
    a = abs(v)
    if a >= 1e9:
        return f"${v / 1e9:.2f}B"
    if a >= 1e6:
        return f"${v / 1e6:.1f}M"
    if a >= 1e3:
        return f"${v / 1e3:.0f}k"
    return f"${v:,.0f}"


# ---------- SEC company facts ----------

def sec_headers():
    return {"User-Agent": f"allodium/0.1 (land briefing, owner page; contact {sec_contact()})"}


async def companyfacts(cik):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{str(cik).zfill(10)}.json"

    async def call():
        async with client() as c:
            return await get_json(c, "sec", url, headers=sec_headers())
    return await fetch("sec", url, call)


def latest_annual(facts, concepts, duration=True):
    best = None
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    for concept in concepts:
        for row in ((gaap.get(concept) or {}).get("units") or {}).get("USD") or []:
            if row.get("form") != "10-K" or row.get("fp") != "FY":
                continue
            if duration:
                try:
                    days = (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days
                except (KeyError, ValueError):
                    continue
                if not 350 <= days <= 380:
                    continue
            if best is None or row["end"] > best["end"]:
                best = row
    return best


def facts_line(facts, whose):
    rev = latest_annual(facts, REVENUE)
    assets = latest_annual(facts, ("Assets",), duration=False)
    parts = []
    if rev:
        parts.append(f"Revenue {rev['end'][:4]}: {big(rev['val'])}.")
    if assets:
        parts.append(f"Assets: {big(assets['val'])}.")
    if not parts:
        return None
    parts.append("These are the parent's figures, from its SEC filings." if whose == "parent"
                 else "From its SEC filings.")
    return " ".join(parts)


async def sec_money(o, mail_state):
    """Own CIK through the LEI and Wikidata, else the GLEIF parent's."""
    g = await gleif_match(o.name, mail_state)
    if not g or not g["strong"]:
        return None, None
    w = await wikidata(lei=g["lei"])
    if w and w.get("cik"):
        return w["cik"], "own"
    parent = await gleif_get(f"/{g['lei']}/direct-parent")
    plei = ((parent or {}).get("data") or {}).get("id")
    if plei:
        pw = await wikidata(lei=plei)
        if pw and pw.get("cik"):
            return pw["cik"], "parent"
    return None, None


# ---------- ProPublica Nonprofit Explorer ----------

async def propublica(name, mail_state):
    async def search():
        async with client() as c:
            return await get_json(c, "propublica", PP_SEARCH, {"q": f'"{name_key(name).lower()}"'})
    data = await fetch("propublica", "search|" + name, search)
    key = name_key(name)
    orgs = [x for x in data.get("organizations") or [] if name_key(x.get("name")) == key]
    strong = [x for x in orgs if mail_state and (x.get("state") or "").upper() == mail_state]
    if len(strong) != 1:
        return None, [f"Nonprofit Explorer: {x.get('name')} in {x.get('state')}, EIN {x.get('strein') or x.get('ein')}."
                      for x in orgs[:5]] + ([] if not strong else
                                           [f"{len(strong)} nonprofits with this name in {mail_state}; none is picked."])
    ein = strong[0]["ein"]

    async def org():
        async with client() as c:
            return await get_json(c, "propublica", PP_ORG.format(ein=ein))
    detail = await fetch("propublica", f"org|{ein}", org)
    filings = detail.get("filings_with_data") or []
    if not filings:
        return {"ein": ein, "line": None}, []
    f = max(filings, key=lambda x: x.get("tax_prd") or 0)
    parts = [f"Latest 990 ({f.get('tax_prd_yr')}): revenue {big(f.get('totrevenue'))}, assets {big(f.get('totassetsend'))}."]
    if f.get("compnsatncurrofcr"):
        parts.append(f"Officer pay in total: {big(f['compnsatncurrofcr'])}.")
    return {"ein": ein, "line": " ".join(parts)}, []


# ---------- USAspending ----------

async def usa_recipients(name):
    async def call():
        async with client() as c:
            return await post_json(c, "usaspending", USA + "/recipient/",
                                   {"keyword": name, "award_type": "all", "limit": 50})
    return await fetch("usaspending", "recipients|" + name, call)


async def usa_profile(rid):
    async def call():
        async with client() as c:
            return await get_json(c, "usaspending", f"{USA}/recipient/{rid}/", {"year": "all"})
    return await fetch("usaspending", "profile|" + rid, call)


async def usa_over_time(rid):
    async def call():
        async with client() as c:
            return await post_json(c, "usaspending", USA + "/search/spending_over_time/", {
                "group": "fiscal_year",
                "filters": {"recipient_id": rid,
                            "time_period": [{"start_date": f"{SINCE_FY - 1}-10-01",
                                             "end_date": f"{date.today().year}-09-30"}]}})
    return await fetch("usaspending", "time|" + rid, call)


async def usaspending(name, mail_state):
    data = await usa_recipients(name)
    key = name_key(name)
    cands = [r for r in data.get("results") or [] if name_key(r.get("name")) == key and r.get("recipient_level") in ("R", "P")]
    seen, profiles = set(), []
    for r in sorted(cands, key=lambda x: x.get("recipient_level") != "R"):
        # one recipient appears once per level (-R, -P, -C); its UEI, or its id without the level, is the recipient
        who = r.get("uei") or r["id"].rsplit("-", 1)[0]
        if who in seen or len(profiles) >= 6:
            continue
        seen.add(who)
        p = await usa_profile(r["id"])
        profiles.append((r, p))
    if not profiles:
        return None, []
    strong = [(r, p) for r, p in profiles
              if mail_state and state_code(((p.get("location") or {}).get("state_code"))) == mail_state]
    if not strong:
        return None, [f"USAspending recipient {p.get('name')} in {(p.get('location') or {}).get('state_code') or 'no state'}"
                      f", UEI {p.get('uei') or 'none'}." for _, p in profiles[:5]]
    strong.sort(key=lambda rp: rp[1].get("total_transaction_amount") or 0, reverse=True)
    r, p = strong[0]
    rows = (await usa_over_time(r["id"])).get("results") or []
    sums = {"contracts": 0.0, "grants": 0.0, "loans": 0.0, "other": 0.0}
    for row in rows:
        sums["contracts"] += (row.get("Contract_Obligations") or 0) + (row.get("Idv_Obligations") or 0)
        sums["grants"] += row.get("Grant_Obligations") or 0
        sums["loans"] += row.get("Loan_Obligations") or 0
        sums["other"] += (row.get("Other_Obligations") or 0) + (row.get("Direct_Obligations") or 0)
    parts = [f"{k} {big(v)}" for k, v in sums.items() if v]
    if parts:
        line = f"Federal money obligated since fiscal {SINCE_FY}: " + ", ".join(parts) + "."
    else:
        line = f"No federal contracts, grants or loans since fiscal {SINCE_FY}."
    lines = [line, f"Matched on USAspending as {p.get('name')} in {(p.get('location') or {}).get('state_code')}."]
    if len(strong) > 1:
        n = len(strong) - 1
        lines.append(f"{n} other recipient{'s' if n > 1 else ''} with the same name and state "
                     f"{'are' if n > 1 else 'is'} not added in.")
    ids = {"uei": {"value": p["uei"], "url": f"https://www.usaspending.gov/recipient/{r['id']}/latest"}} if p.get("uei") else {}
    return {"lines": lines, "ids": ids}, []


# ---------- the section ----------

async def money_section(o):
    from .owner import land_data, make_section
    from .owner_land import short_money
    mail_state = await mail_state_of(o)
    lines, notes, possible, sources, ids = [], [], [], [], {}
    figures = False

    async def guarded(label, coro):
        try:
            return await coro
        except Busy:
            notes.append(f"{label}: {BUSY_LINE}")
        except Failed:
            notes.append(f"{label} did not answer.")
        return None

    if o.kind in ("company", "trust"):
        if sec_enabled():
            got = await guarded("SEC", sec_money(o, mail_state))
            if got and got[0]:
                cik, whose = got
                facts = await guarded("SEC", companyfacts(cik))
                line = facts_line(facts, whose) if facts else None
                if line:
                    lines.append(line)
                    sources.append("SEC EDGAR company facts")
                    figures = True
                    if whose == "own":
                        ids["cik"] = {"value": cik,
                                      "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"}
            if not figures:
                lines.append(PRIVATE_LINE)
        else:
            lines.append(PRIVATE_LINE)
            notes.append(SEC_OFF_LINE)
    if o.kind == "nonprofit":
        got = await guarded("ProPublica Nonprofit Explorer", propublica(o.name, mail_state))
        if got:
            hit, maybe = got
            possible += maybe
            if hit:
                ids["ein"] = {"value": str(hit["ein"]),
                              "url": f"https://projects.propublica.org/nonprofits/organizations/{hit['ein']}"}
                if hit["line"]:
                    lines.append(hit["line"] + " From its IRS Form 990, via ProPublica.")
                    sources.append("ProPublica Nonprofit Explorer")
                    figures = True
        if not figures:
            lines.append("No 990 was matched by name and state.")
    got = await guarded("USAspending", usaspending(o.name, mail_state))
    if got:
        hit, maybe = got
        possible += maybe
        if hit:
            lines += hit["lines"]
            ids.update(hit["ids"])
            sources.append("USAspending")
    try:
        h = await land_data(o)
    except (Busy, Failed):
        h = None
    if h and h.get("value"):
        lines.append(f"The land listed in this file: {short_money(h['value'])} on the roll. "
                     "A roll value is the assessor's figure, not a sale price.")
        sources.append(o.service["source"])
    return make_section("money", lines + notes, "; ".join(dict.fromkeys(sources)) or "USAspending",
                        "ok" if lines else "empty", possible=possible, ids=ids)
