"""Political donations by the organisation, from the FEC (api.open.fec.gov). Only giving by organisations and
committees is read: rows the FEC marks as an individual are dropped before the answer is kept, so no person who
gives is ever named. A committee whose name is the organisation's name plus PAC counts as its committee.

A match is a fact when the contributor's state agrees with the roll's mailing state, or when another row of the
same FEC committee ID does. Everything else that matches by name is a possible match."""

import os
from datetime import date
from urllib.parse import urlencode

from .owner_kind import loose_key, name_key
from .owner_net import client, fetch, get_json

FEC_URL = "https://api.open.fec.gov/v1/schedules/schedule_a/"
PAGE = 100
KEEP = {"ORG", "COM", "PAC", "PTY", "CCM"}   # IND (a person) and CAN (a candidate) are dropped
PAC_CUES = ("PAC", "P A C", "POLITICAL ACTION COMMITTEE")
PAC_WORDS = {"PAC", "P", "A", "C", "POLITICAL", "ACTION", "COMMITTEE", "FEDERAL", "EMPLOYEES", "EMPLOYEE"}
TOP = 3


def api_key():
    return (os.environ.get("ALLODIUM_FEC_KEY") or "").strip() or "DEMO_KEY"


def fec_cycles():
    """The last two two-year periods: 2024 and 2026 in 2025 or 2026."""
    y = date.today().year
    c = y if y % 2 == 0 else y + 1
    return [c - 2, c]


def money(v):
    from .owner_money import big
    return big(v)


def query_name(name):
    return loose_key(name)


async def receipts(name):
    """Contributions whose contributor name contains these words, by organisations and committees only."""
    q = query_name(name)
    cycles = fec_cycles()

    async def call():
        params = {"api_key": api_key(), "contributor_name": q, "is_individual": "false",
                  "two_year_transaction_period": cycles, "per_page": PAGE, "sort": "-contribution_receipt_amount"}
        async with client() as c:
            data = await get_json(c, "fec", FEC_URL, params)
        rows = [r for r in data.get("results") or []
                if r.get("entity_type") in KEEP and r.get("memo_code") != "X"]
        total = (data.get("pagination") or {}).get("count")
        return {"rows": rows, "total": total if isinstance(total, int) else len(rows)}
    return await fetch("fec", f"{q}|{cycles}", call)


def pac_base(contributor):
    """WEYERHAEUSER COMPANY PAC -> WEYERHAEUSER CO; None when the name does not read as a PAC."""
    k = name_key(contributor)
    if not any(f" {cue} " in f" {k} " for cue in PAC_CUES):
        return None
    words = k.split()
    while words and words[-1] in PAC_WORDS:
        words.pop()
    return " ".join(words) or None


def how_matched(contributor, name):
    """'own' for its own name, 'committee' for a PAC named after it, else None."""
    keys = {name_key(name), loose_key(name)}
    if name_key(contributor) == name_key(name):
        return "own"
    base = pac_base(contributor)
    if base and (base in keys or loose_key(base) in keys):
        return "committee"
    return None


def groups(rows, name):
    """Matching rows grouped by FEC committee ID, or by name when a row has none. A row under another spelling
    counts when it carries the ID of a committee named after the organisation."""
    out = {}
    ids = {r.get("contributor_id") for r in rows
           if r.get("contributor_id") and how_matched(r.get("contributor_name"), name) == "committee"}
    for r in rows:
        how = how_matched(r.get("contributor_name"), name)
        if r.get("contributor_id") in ids:
            how = "committee"   # the same FEC committee, under a shorter spelling
        if not how:
            continue
        cid = r.get("contributor_id") if how == "committee" else None
        key = cid or name_key(r.get("contributor_name"))
        g = out.setdefault(key, {"how": how, "id": cid, "rows": [], "names": {}})
        g["rows"].append(r)
        n = " ".join(str(r.get("contributor_name") or "").split())
        g["names"][n] = g["names"].get(n, 0) + 1
    return list(out.values())


def years(cycles):
    return f"from {cycles[0] - 1} to {cycles[-1]}"


def group_line(g, cycles):
    by = {}
    for r in g["rows"]:
        rec = (r.get("committee") or {}).get("name") or "an unnamed committee"
        by[rec] = by.get(rec, 0.0) + float(r.get("contribution_receipt_amount") or 0)
    total = sum(by.values())
    n, k = len(g["rows"]), len(by)
    top = sorted(by.items(), key=lambda x: (-x[1], x[0]))[:TOP]
    if g["how"] == "own":
        who = "under its own name"
    else:
        label = max(g["names"], key=g["names"].get)
        who = f"by its committee {label}" + (f" (FEC {g['id']})" if g["id"] else "")
    return (f"Federal political giving {years(cycles)} {who}: {money(total)} in {n} contribution{'s' if n != 1 else ''} "
            f"to {k} committee{'s' if k != 1 else ''}. Largest: "
            + ", ".join(f"{rec} ({money(v)})" for rec, v in top) + ".")


def is_fact(g, mail_state):
    if not mail_state:
        return False
    return any((r.get("contributor_state") or "").upper() == mail_state for r in g["rows"])


def receipts_link(name, cycles):
    q = [("contributor_name", query_name(name)), ("is_individual", "false")]
    q += [("two_year_transaction_period", c) for c in cycles]
    return "https://www.fec.gov/data/receipts/?" + urlencode(q)


def fec_lines(data, name, mail_state):
    """(lines, possible, links)."""
    cycles = fec_cycles()
    lines, possible, links = [], [], []
    for g in groups(data["rows"], name):
        line = group_line(g, cycles)
        if is_fact(g, mail_state):
            lines.append(line)
            if g["id"]:
                label = max(g["names"], key=g["names"].get)
                links.append({"label": f"FEC page of {label}", "url": f"https://www.fec.gov/data/committee/{g['id']}/"})
        else:
            possible.append(line + " The name matches, but not the roll's mailing state.")
    if (lines or possible) and data["total"] > PAGE:
        note = (f"The FEC sent its {PAGE} largest records for this name, so these sums can be low. "
                "The FEC pages have the full lists.")
        (lines if lines else possible).append(note)
    if lines or possible:
        links.append({"label": "FEC records under this name", "url": receipts_link(name, cycles)})
    return lines, possible, links
