"""Compare our annex rows with the Official Journal data of OpenSanctions. A check only.

Nothing here is published or saved. The Journal data is for non-commercial use, and our numbers come
from EUR-Lex alone. Prints act numbers, row numbers and counts, never names.
"""

import gzip
import json
import re
import unicodedata
from collections import Counter

from sanctions_lag import acts, annexes
from sanctions_lag.archive import DATA, read_manifest


def journal():
    """Entity by ID, and every sanction, in the newest saved version."""
    version = max(
        (r for r in read_manifest(DATA) if r["dataset"] == "eu_journal_sanctions"),
        key=lambda r: r["day"],
    )
    entities, sanctions = {}, []
    with gzip.open(DATA / version["files"][0]["path"], "rt") as handle:
        for line in handle:
            item = json.loads(line)
            if item["schema"] == "Sanction":
                sanctions.append(item["properties"])
            else:
                entities[item["id"]] = item
    return version["day"], entities, sanctions


def words(names):
    folded = unicodedata.normalize("NFKD", " ".join(names)).casefold()
    return set(re.findall(r"\w{2,}", "".join(c for c in folded if not unicodedata.combining(c))))


def values(row, *wanted):
    return [value for name, _, value, _ in row["fields"] if name in wanted]


def likeness(entity, mine):
    """The share of words of their best fitting name that our row has too."""
    names = [words([n]) for k in ("name", "alias") for n in entity["properties"].get(k, [])]
    return max((len(n & mine) / len(n) for n in names if n), default=0)


def dates(texts):
    """Every date in our text, as 2026-05-01."""
    whole, months = " ".join(texts), annexes.MONTHS.split()
    found = re.findall(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", whole)
    written = re.findall(rf"(\d{{1,2}}) ({'|'.join(months)}) (\d{{4}})", whole, re.I)
    found += [(d, months.index(m.casefold()) + 1, y) for d, m, y in written]
    return {f"{y}-{int(m):02d}-{int(d):02d}" for d, m, y in found}


def main():
    register = acts.read_register(DATA)
    ours = annexes.read_all(register, lambda c: acts.saved_text(DATA, register["texts"], c))
    day, entities, sanctions = journal()
    print(f"Journal data of {day}: {len(entities)} entities, {len(sanctions)} sanctions")

    # A sanction names its base regulation or the act itself, and the row number in the annex.
    theirs = {}
    for item in sanctions:
        if "Asset freeze" not in item["provisions"]:
            continue
        entity = entities[item["entity"][0]]
        kind = "person" if entity["schema"] == "Person" else "entity"
        source = re.findall(r"CELEX:(\w+)", " ".join(item["sourceUrl"]))
        for celex in source:
            act = register["acts"].get(acts.short(celex), {})
            base = act["base"][0] if act and act["celex"] == celex else celex
            for number in item.get("recordId", ["none"]):
                place = (base, kind, re.sub(r"\D.*", "", number) or number)
                theirs.setdefault(place, []).append((item, entity))

    used, total, first_number = set(), Counter(), Counter()
    print("\nact         rows there  date  name   not there (our row numbers)")
    for name, result in ours.items():
        base = register["acts"][name]["base"][0]
        rows = [r for r in result["rows"] if r["action"] == "added"]
        count, absent = Counter(), []
        for row in rows:
            # The Journal data may use the first number or the corrected one. Rows from UN lists can
            # have no number there. So a row counts as found only if most of a name fits as well.
            numbers = dict.fromkeys((row["row_now"], row["row_printed"], "none"))
            mine = words(values(row, "name", "text"))
            found = [(likeness(f[1], mine), n, f) for n in numbers for f in
                     theirs.get((base, row["section"], n), [])]  # fmt: skip
            best = max((score for score, _, _ in found), default=0)
            if best <= 0.5:
                absent.append(f"{row['annex']} {row['section']} {row['row_printed']}")
                continue
            number = next(n for score, n, _ in found if score == best)
            same = [f for score, _, f in found if score == best]
            first_number[name] += number == row["row_printed"] != row["row_now"]
            used.update(id(f[0]) for f in same)
            count["there"] += 1
            act = register["acts"][name]
            listed = {act["signed"], act["published"], *dates(values(row, "listed", "text"))}
            count["date"] += any(listed & set(f[0].get("startDate", [])) for f in same)
            count["name"] += any(likeness(f[1], mine) == 1 for f in same)
        if rows:
            total.update(count, rows=len(rows))
            numbers = [len(rows), count["there"], count["date"], count["name"]]
            print(f"{name:10}", *(f"{n:>5}" for n in numbers), "  ", ", ".join(absent[:6]))
    print("total     ", *(f"{total[k]:>5}" for k in ("rows", "there", "date", "name")))
    print("rows under the number from before a correction:", dict(+first_number))

    # The other way round: freezes that start in our period and that no act of ours explains.
    first = min(a["signed"] for a in register["acts"].values())
    extra, undated = 0, Counter()
    for (base, kind, number), found in sorted(theirs.items()):
        for item, _ in found:
            start = max(item.get("startDate", [""]))
            if not start and id(item) not in used:
                undated[acts.bases().get(base, {}).get("regulation", base)] += 1
            if start >= first and id(item) not in used:
                extra += 1
                print(f"  only in the Journal data: {base} {kind} {number}, from {start}")
    print(f"{extra} freezes since {first} are only in the Journal data")
    print(f"{undated.total()} more have no date, so they can't be checked: {dict(undated)}")


if __name__ == "__main__":
    main()
