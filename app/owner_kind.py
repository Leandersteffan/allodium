"""Who an owner of record is: a government, a company, a nonprofit, a trust that names no person, or a person.
Unsure means person. A family trust, or any trust that names a person, counts as a person.

Also the two name keys the owner page matches on. name_key is the exact match: upper case, punctuation and
THE dropped, and the spellings of one company form folded (L.L.C. and LLC, COMPANY and CO). loose_key also
drops the company form and anything in parentheses, for "probably the same owner" only."""

import re

from .brief import is_public_owner

KINDS = ("government", "company", "nonprofit", "trust", "person")

FOLD = {
    "COMPANY": "CO", "CORPORATION": "CORP", "INCORPORATED": "INC", "LIMITED": "LTD",
    "L.L.C.": "LLC", "L.P.": "LP", "L.L.P.": "LLP",
}
FORM_WORDS = {"LLC", "INC", "CORP", "CO", "LP", "LLP", "LTD", "PLLC", "LLLP"}
COMPANY_WORDS = FORM_WORDS | {
    "PARTNERSHIP", "PARTNERS", "FUND", "FUNDS", "HOLDINGS", "HOLDING", "PROPERTIES", "INVESTMENTS", "INVESTMENT",
    "REIT", "ENTERPRISES", "VENTURES", "REALTY", "BANK", "BANCORP", "CAPITAL", "TIMBERLANDS", "TIMBER", "LUMBER",
    "DEVELOPMENT", "DEVELOPERS", "INDUSTRIES", "GROUP", "ASSOCIATES", "AG", "GMBH", "PLC", "NA",
    "CREDIT", "FINANCIAL", "LENDING", "MORTGAGE", "ACA", "FLCA", "COOPERATIVE", "COOP",
}
NONPROFIT_WORDS = {
    "CONSERVANCY", "FOUNDATION", "CHURCH", "DIOCESE", "MINISTRIES", "MINISTRY", "SOCIETY", "NONPROFIT",
    "AUDUBON", "ASSOCIATION", "ASSN", "UNIVERSITY", "COLLEGE", "HOSPITAL", "RELIANCE", "CONGREGATION",
}
NONPROFIT_PHRASES = ("NON PROFIT", "LAND TRUST", "TRUST FOR PUBLIC LAND", "LAND RELIANCE")
TRUST_WORDS = {"TRUST", "TRUSTS", "TRUSTEE", "TRUSTEES", "TR", "TRS", "TRST", "TTEE", "TTEES"}
PERSON_TRUST_CUES = {
    "REVOCABLE", "IRREVOCABLE", "LIVING", "FAMILY", "RESTATEMENT", "RESTATED", "REV", "LIV", "IRREV",
    "TRUSTEE", "TRUSTEES", "TTEE", "TTEES", "SURVIVORS", "MARITAL", "BYPASS",
}
TRUST_ORG_WORDS = {
    "FIRST", "AMERICAN", "NATIONAL", "TITLE", "LAND", "LANDS", "COMMUNITY", "INVESTMENT", "INVESTMENTS", "REALTY",
    "REAL", "TIMBER", "TIMBERLAND", "TIMBERLANDS", "FOREST", "FORESTS", "CONSERVATION", "HERITAGE", "CAPITAL",
    "EQUITY", "PROPERTY", "PROPERTIES", "MUTUAL", "SECURITY", "FIDELITY", "UNITED", "PACIFIC", "NORTHERN",
    "WESTERN", "SOUTHERN", "EASTERN", "MIDWEST", "CORPORATE", "BUSINESS", "INCOME", "GROWTH", "RESOURCE",
    "RESOURCES", "WATER", "RANCHLAND", "AGRICULTURAL", "FARMLAND", "PENSION", "RETIREMENT", "BUSINESS",
}
PERSON_PHRASES = ("ESTATE OF", "LIFE ESTATE", "ET AL", "ETAL", "ET UX", "ETUX", "ET VIR", "ETVIR")
# Common first names. Words that are also place or business words (MAY, GRANT, KING, ROYAL) are left out.
FIRST_NAMES = set("""
JAMES JOHN ROBERT MICHAEL WILLIAM DAVID RICHARD JOSEPH THOMAS CHARLES CHRISTOPHER DANIEL MATTHEW ANTHONY
DONALD MARK PAUL STEVEN ANDREW KENNETH JOSHUA KEVIN BRIAN GEORGE EDWARD RONALD TIMOTHY JASON JEFFREY RYAN JACOB
GARY NICHOLAS ERIC JONATHAN STEPHEN LARRY JUSTIN SCOTT BRANDON BENJAMIN SAMUEL FRANK GREGORY RAYMOND ALEXANDER
PATRICK JACK DENNIS JERRY TYLER AARON JOSE HENRY ADAM DOUGLAS NATHAN PETER ZACHARY KYLE WALTER HAROLD JEREMY
ETHAN CARL KEITH ROGER GERALD CHRISTIAN TERRY SEAN ARTHUR AUSTIN NOAH LAWRENCE JESSE JOE BRYAN BILLY JORDAN
ALBERT DYLAN BRUCE WILLIE GABRIEL ALAN JUAN LOGAN WAYNE RALPH ROY EUGENE RANDY VINCENT RUSSELL LOUIS PHILIP
BOBBY JOHNNY BRADLEY MARY PATRICIA JENNIFER LINDA ELIZABETH BARBARA SUSAN JESSICA SARAH KAREN NANCY LISA BETTY
MARGARET SANDRA ASHLEY KIMBERLY EMILY DONNA MICHELLE DOROTHY CAROL AMANDA MELISSA DEBORAH STEPHANIE REBECCA
SHARON LAURA CYNTHIA KATHLEEN AMY SHIRLEY ANGELA HELEN ANNA BRENDA PAMELA NICOLE EMMA SAMANTHA KATHERINE
CHRISTINE DEBRA RACHEL CATHERINE CAROLYN JANET RUTH MARIA HEATHER DIANE VIRGINIA JULIE JOYCE VICTORIA OLIVIA
KELLY CHRISTINA LAUREN JOAN EVELYN JUDITH MEGAN CHERYL ANDREA HANNAH MARTHA JACQUELINE FRANCES GLORIA ANN
TERESA KATHRYN SARA JANICE JEAN ALICE MADISON DORIS ABIGAIL JULIA JUDY GRACE DENISE AMBER MARILYN BEVERLY
DANIELLE THERESA SOPHIA MARIE DIANA BRITTANY NATALIE ISABELLA CHARLOTTE ROSE ALEXIS KAYLA JANE JIM BOB BILL
TOM MIKE DAN DAVE STEVE JON KATHY SUE PEGGY
""".split())


def _clean(name):
    n = (name or "").upper()
    n = n.replace("L.L.C.", " LLC ").replace("L.L.P.", " LLP ").replace("L.P.", " LP ")
    n = re.sub(r"[^A-Z0-9&]+", " ", n)
    n = re.sub(r"\bL L C\b", "LLC", n)
    n = re.sub(r"\bL L P\b", "LLP", n)
    # CO TR, CO TRS, CO TTEE: a co-trustee (Los Angeles writes it this way), not a company
    n = re.sub(r"\bCO (TR|TRS|TTEE|TTEES|TRUSTEE|TRUSTEES)\b", r"COTRUSTEE \1", n)
    # a long owner line cut off by the file: ... TRUST & CO (for & CO TR), ... TRUST & C, ... TRUST &
    if re.search(r"\b(TRUST|TRUSTS|TR|TRS)\b", n):
        n = re.sub(r"\s&\s*(CO?)?\s*$", " ", n)
    return n.split()


def name_key(name):
    words = [FOLD.get(w, w) for w in _clean(name)]
    while words and words[0] == "THE":
        words.pop(0)
    while words and words[-1] == "THE":
        words.pop()
    return " ".join(words)


def loose_key(name):
    words = name_key(re.sub(r"\([^)]*\)", " ", name or "")).split()
    while len(words) > 1 and words[-1] in FORM_WORDS:
        words.pop()
    return " ".join(words)


def _has_phrase(text, phrases):
    return any(re.search(r"\b" + p + r"\b", text) for p in phrases)


def owner_kind(name):
    if not name or not str(name).strip():
        return "person"
    words = _clean(name)
    text = " ".join(words)
    tokens = set(words)
    # held for a named person: USA IN TRUST FOR (an allotment), a bank FBO someone's IRA
    if _has_phrase(text, ("IN TRUST FOR", "ITF", "FBO", "F B O", "FOR THE BENEFIT OF")):
        return "person"
    if is_public_owner(name):
        return "government"
    if tokens & TRUST_WORDS:
        if _has_phrase(text, NONPROFIT_PHRASES) or tokens & NONPROFIT_WORDS:
            return "nonprofit"
        # a business form wins: FARM USA TRUST LLLP is a partnership with TRUST in its name
        if tokens & FORM_WORDS:
            return "company"
        # a person cue wins over a bank: US BANK NA TRUSTEE SMITH JOHN REV TRUST is a family trust
        if tokens & PERSON_TRUST_CUES or tokens & FIRST_NAMES or any(len(w) == 1 and w.isalpha() for w in words) \
                or _has_phrase(text, ("TR FOR", "TRUSTEE FOR", "TRUSTEES FOR")):
            return "person"
        if "BANK" in tokens or re.search(r"\bTRUST (CO|COMPANY)\b", text):
            return "company"
        # a trust is an organisation only when its name says so; HENDERSON TRUST is a family's
        if tokens & TRUST_ORG_WORDS:
            return "trust"
        return "person"
    if _has_phrase(text, PERSON_PHRASES):
        return "person"
    if _has_phrase(text, NONPROFIT_PHRASES) or tokens & NONPROFIT_WORDS:
        return "nonprofit"
    if tokens & COMPANY_WORDS or "COMPANY" in tokens or "CORPORATION" in tokens or "INCORPORATED" in tokens \
            or "LIMITED" in tokens:
        return "company"
    return "person"


def is_org(kind):
    return kind in KINDS and kind != "person"


def page_owner(name):
    """The kind of page a name gets and the name its records are looked up under. A joint owner of trusts and an
    organisation, such as SMITH JOHN TRUST & DOE JANE TRUST & EXAMPLE LLP, gets the page of its organisation part.
    Names like SMITH & WESSON INC or SMITH JONES & BROWN LLP are one firm and are left whole: a name is split only
    when every part has two words or more and another part is a trust."""
    kind = owner_kind(name)
    text = " ".join((name or "").split())
    parts = [p for p in re.split(r"\s*&\s*|\s+AND\s+", text, flags=re.I) if p]
    if len(parts) < 2 or any(len(_clean(p)) < 2 for p in parts):
        return kind, name
    for i, part in enumerate(parts):
        k = owner_kind(part)
        others = parts[:i] + parts[i + 1:]
        if is_org(k) and k != "government" and not set(_clean(part)) & TRUST_WORDS \
                and any(set(_clean(o)) & TRUST_WORDS for o in others):
            return k, part
    return kind, name
