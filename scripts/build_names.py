"""Builds app/data/names.tsv: how common each word is as a first name and as a family name in the US, per
100,000 people. Run once by hand; the app only reads the file it writes, and never calls these sources.

Sources (both US Census Bureau, public domain):
  first names:  https://www2.census.gov/topics/genealogy/1990surnames/dist.female.first and dist.male.first
                (1990 census; each list gives the share of women or men with that first name)
  family names: https://www2.census.gov/topics/genealogy/2010surnames/names.zip (2010 census, Names_2010Census.csv)

Usage: python -I scripts/build_names.py <folder with dist.female.first, dist.male.first> <Names_2010Census.csv>"""

import csv
import sys
from pathlib import Path

MIN_FAMILY = 0.3   # family names held by at least 0.3 in 100,000 people (about 900 people): 27,600 names


def main(first_dir, family_csv, out):
    first, family = {}, {}
    for name in ("dist.female.first", "dist.male.first"):
        for line in open(Path(first_dir) / name):
            parts = line.split()
            if len(parts) >= 2 and parts[0].isalpha():
                # percent of women (or men) -> per 100,000 people, half the population each
                first[parts[0]] = first.get(parts[0], 0) + float(parts[1]) * 1000 / 2
    for row in csv.DictReader(open(family_csv)):
        try:
            share = float(row["prop100k"])
        except (KeyError, ValueError):
            continue
        if share >= MIN_FAMILY and row["name"].isalpha():
            family[row["name"]] = share
    with open(out, "w") as f:
        f.write("# name\tfirst_per_100k\tfamily_per_100k\t(US Census Bureau 1990 first names, 2010 family names;"
                " public domain; built by scripts/build_names.py)\n")
        for name in sorted(set(first) | set(family)):
            f.write(f"{name}\t{first.get(name, 0):.2f}\t{family.get(name, 0):.2f}\n")
    print(len(first), "first names,", len(family), "family names ->", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], Path(__file__).resolve().parent.parent / "app" / "data" / "names.tsv")
