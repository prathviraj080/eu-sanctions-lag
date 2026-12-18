"""Reproduce the finding that started this project, from the local archive.

On 12 October 2026 the EU published 1,653 new asset freezes. How many are in each later version
of the consolidated list? Two independent checks, printing counts only, never names:

- by date: records whose own designationDate is 2026-10-12 (no matching involved)
- by match: Journal entries found by shared OpenSanctions ID or by the same normalised name
"""

import gzip
import json
import re
import unicodedata
from collections import Counter

from sanctions_lag.archive import DATA, read_manifest

DAY = "2026-10-12"
ELECTION = re.compile(r"Duma|election")


def group_of(listing):
    """Sort by programme first: some North Korean listings also mention the arms industry."""
    if "EU-PRK" in listing["programId"]:
        return "North Korea"
    return "election" if ELECTION.search(" ".join(listing.get("reason", []))) else "industry"


def entities(path):
    with gzip.open(DATA / path, "rt", encoding="utf-8") as handle:
        for line in handle:
            yield json.loads(line)


def file_path(row, name):
    return next(f["path"] for f in row["files"] if f["name"] == name)


def normalise(name):
    folded = unicodedata.normalize("NFKD", name).casefold()
    return " ".join(sorted(re.findall(r"\w+", folded)))


def names(entity):
    props = entity["properties"]
    return {normalise(v) for key in ("name", "alias", "weakAlias") for v in props.get(key, [])}


def main():
    rows = sorted(read_manifest(DATA), key=lambda r: r["day"])
    journal = [r for r in rows if r["dataset"] == "eu_journal_sanctions"][-1]
    everything = list(entities(file_path(journal, "entities.ftm.json")))
    groups = {"industry": set(), "election": set(), "North Korea": set()}
    listings = Counter()
    for item in everything:
        if item["schema"] == "Sanction" and DAY in item["properties"].get("startDate", []):
            group = group_of(item["properties"])
            listings[group] += 1
            groups[group].update(item["properties"]["entity"])
    published = set().union(*groups.values())
    journal_names = {e["id"]: names(e) for e in everything if e["id"] in published}
    print(f"Journal version {journal['day']}: {listings.total()} listings published on {DAY}")
    for name, members in groups.items():
        print(f"  {name}: {listings[name]} listings, {len(members)} distinct records")
    print("\nlist version  dated 12 Oct  matched: " + "  ".join(groups))
    for row in rows:
        if row["dataset"] != "eu_fsf" or not row["changed"] or row["day"] < "2026-10-01":
            continue
        with gzip.open(DATA / file_path(row, "source.xml"), "rt", encoding="utf-8") as handle:
            dated = len(re.findall(rf'<sanctionEntity [^>]*designationDate="{DAY}"', handle.read()))
        ids, known = set(), set()
        for item in entities(file_path(row, "entities.ftm.json")):
            if item["schema"] not in ("Sanction", "Address", "Identification"):
                ids.add(item["id"])
                known |= names(item)
        found = {i for i in published if i in ids or journal_names[i] & known}
        counts = "  ".join(f"{len(found & ids_):>{len(name)}}" for name, ids_ in groups.items())
        print(f"{row['day']}    {dated:>12}            {counts}")


if __name__ == "__main__":
    main()
