"""Reading a person's name from an owner line: which word is the first name, and whether words are a person's
name at all. It weighs how common each word is as a first name against how common it is as a family name in the
US (app/data/names.tsv, from Census Bureau lists; see scripts/build_names.py), and how the county file itself
usually writes names (its habit, learned from the file by owner_land.name_habit)."""

import math
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "names.tsv"
# Most county files write the family name first (DOE JOHN A). A file's own habit replaces this when known.
DEFAULT_HABIT = 0.75
SURE = math.log(4)   # one reading must be four times as likely as the other to call the order clear


@lru_cache(maxsize=1)
def table():
    out = {}
    for line in DATA.read_text().splitlines():
        if line.startswith("#"):
            continue
        name, first, family = line.split("\t")
        out[name] = (float(first), float(family))
    return out


def counts(word):
    """(first-name share, family-name share) per 100,000 people; (0, 0) for a word on neither list."""
    return table().get(str(word).upper(), (0.0, 0.0))


def firstness(word):
    """How much more likely the word is a first name than a family name, as a log ratio. A word on neither
    list is a rare name and leans to a family name: rare first names are far fewer than rare family names."""
    if len(word) == 1:
        return 3.0  # an initial
    first, family = counts(word)
    return math.log((first + 0.05) / (family + 0.2))


def is_first_name(word):
    return counts(word)[0] >= 1.0 and firstness(word) > 0


# Place and landscape words that are also rare family names (HARBOR, MEADOWS): a trust named PEARL HARBOR or
# SUNSET RIDGE is named after a place, not a person.
PLACE_WORDS = set("""
HARBOR HARBOUR BAY BAYS LAKE LAKES RIVER RIVERS CREEK CREEKS HILL HILLS VALLEY VALLEYS VIEW VIEWS VISTA PARK
PARKS RIDGE RIDGES MOUNTAIN MOUNTAINS MEADOW MEADOWS SPRING SPRINGS BEACH BEACHES POINT POINTE ISLAND ISLANDS
GROVE GROVES OAK OAKS PINE PINES CEDAR CEDARS WILLOW WILLOWS ELM ELMS MAPLE MAPLES BIRCH ASPEN SPRUCE CANYON
MESA SUMMIT PEAK PEAKS FOREST WOOD WOODS FIELD FIELDS FARM FARMS RANCH RANCHES ORCHARD ACRES GARDEN GARDENS
HAVEN HARBORVIEW SHORE SHORES COVE COVES BLUFF BLUFFS GLEN GLENS HOLLOW PRAIRIE PLAINS DESERT SUNSET SUNRISE
STAR STARS SKY MOON SUN RAINBOW EAGLE EAGLES HAWK FALCON BEAR WOLF FOX DEER ELK BUFFALO HORSE PONY
NORTH SOUTH EAST WEST NORTHERN SOUTHERN EASTERN WESTERN UPPER LOWER GOLDEN SILVER BLUE GREEN RED WHITE BLACK
""".split())


def is_family_name(word):
    """A family name, or a word on neither list (a rare name), but not a place or landscape word."""
    if str(word).upper() in PLACE_WORDS:
        return False
    first, family = counts(word)
    return family > 0 or first == 0


def order(words, habit=None):
    """A name with no comma in First Middle Last order, and whether that order is clear.
    JURY DOYLE A -> DOYLE A JURY; JOHN A DOE stays; DOE JOHN ALAN -> JOHN ALAN DOE."""
    words = [w.upper() for w in words]
    if len(words) < 2:
        return words, True
    if len(words) >= 3 and len(words[-1]) == 1 and len(words[0]) > 1:
        return words[1:] + words[:1], True   # a middle initial at the end: family name first
    if len(words) >= 3 and len(words[0]) > 1 and len(words[-1]) > 1 and any(len(w) == 1 for w in words[1:-1]):
        return words, True                    # a middle initial in the middle: first name first
    p = DEFAULT_HABIT if habit is None else min(max(habit, 0.02), 0.98)
    as_written = firstness(words[0]) - firstness(words[-1])          # first ... family
    family_first = firstness(words[1]) - firstness(words[0])         # family first ...
    score = family_first - as_written + math.log(p / (1 - p))
    if score >= 0:
        return words[1:] + words[:1], score >= SURE
    return words, -score >= SURE


def looks_like_person(words):
    """Whether words (no trust words, no AND) read as a person's name: two to five words, a first name among
    them (or a middle initial), and a family name. Sunrise Meadows and Pearl Harbor do not."""
    if not 2 <= len(words) <= 5 or any(not w.isalpha() for w in words):
        return False
    long_words = [w for w in words if len(w) > 1]
    if len(long_words) < 2:
        return False
    initial = any(len(w) == 1 for w in words[1:])
    return any((is_first_name(a) or initial) and is_family_name(b)
               for i, a in enumerate(long_words) for j, b in enumerate(long_words) if i != j)
