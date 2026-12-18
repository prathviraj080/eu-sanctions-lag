"""Look for an innocent explanation for the October gap, using official sources only.

1. Repealed or corrected since? Ask EUR-Lex, and look in the EU's own consolidated regulations.
2. In another official file? Compare the other formats and the EU Sanctions Map.
3. Held back? Look for unused numbers in the EU's record IDs.

The consolidated regulations are searched by name and by tax or registration number. A shared name
can be a namesake, a shared number can't.

Prints counts, act numbers and record IDs, never names.
"""

import csv
import json
import re
import urllib.parse
import urllib.request

from october_official import ACTS, annex_rows, eurlex, list_records, text, tokens, versions

from sanctions_lag.archive import DATA

# The regulations as EUR-Lex printed them, before and after 12 October.
CONSOLIDATED = {
    "02014R0269-20260928": ("2026/2281", "2026/2292"),
    "02014R0269-20261116": ("2026/2281", "2026/2292"),
    "02017R1509-20261012": ("2026/2278",),
}
# Both parallel decisions are included. The last two acts were corrected, so they test the query.
CORRECTED = ("R2281", "R2278", "R2292", "D2279", "D2283", "D2291", "R2574", "R1362")
OFFICIAL = DATA / "raw" / "eu_official" / "2026-12-10"
MAP = {"36": ("2026/2281", "2026/2292"), "20": ("2026/2278",)}


def corrections():
    values = " ".join(f'"32026{a}R(0{i})"^^xsd:string' for a in CORRECTED for i in (1, 2, 3))
    query = f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
    PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
    SELECT DISTINCT ?c WHERE {{ VALUES ?c {{ {values} }} ?a cdm:resource_legal_id_celex ?c }}"""
    url = "https://publications.europa.eu/webapi/rdf/sparql?"
    request = urllib.request.Request(
        url + urllib.parse.urlencode({"query": query}),
        headers={"Accept": "application/sparql-results+json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        found = json.load(response)["results"]["bindings"]
    return sorted(f["c"]["value"] for f in found)


def words(document):
    return f" {' '.join(tokens(document))} "


def present(rows, document):
    """Rows with any of their names in the text, as whole words in the same order."""
    return sum(any(f" {' '.join(tokens(n))} " in document for n in r["names"]) for r in rows)


def numbered(rows, document):
    """Rows with one of their tax or registration numbers in the text."""
    known = set(re.findall(r"(?<!\d)\d{10,15}(?!\d)", document))
    return [f"{r['kind']} {r['row']}" for r in rows if r["numbers"] & known]


def sanctions_map(regime):
    path = DATA / "raw" / "sanctionsmap" / f"regime-{regime}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://www.sanctionsmap.eu/api/v1/regime/{regime}"
        with urllib.request.urlopen(url, timeout=180) as response:
            path.write_bytes(response.read())
    data = json.loads(path.read_text())["data"]
    linked = " ".join(a["number"] for a in data["legal_acts"]["data"])
    members = [
        m
        for measure in data["measures"]["data"]
        if measure["type"]["data"]["title"].startswith("Asset freeze")
        for part in measure["lists"]["data"]
        for m in part["members"]["data"]
    ]
    return linked, members


def main():
    rows = {act: annex_rows(act) for act in ACTS}

    print("1. Corrections on EUR-Lex, where R2574 and R1362 should appear:", corrections())
    for celex, acts in CONSOLIDATED.items():
        document = text(eurlex(celex))
        for act in acts:
            mine = rows[act]
            by_name, by_number = present(mine, words(document)), numbered(mine, document)
            print(
                f"   {act} in {celex}: {by_name} of {len(mine)} rows by name, "
                f"{len(by_number)} of {sum(bool(r['numbers']) for r in mine)} by number"
                + (f": {', '.join(by_number)}" if 0 < len(by_number) < 5 else "")
            )

    print("\n2. Other official formats of the same version")
    for path in sorted(OFFICIAL.glob("list-*")):
        body = path.read_text(encoding="utf-8-sig")
        cited = {act: body.count(act) for act in ACTS}
        if path.suffix == ".csv":  # one line per name or detail, with the record in column 2
            lines = csv.reader(body.splitlines(keepends=True), delimiter=";")
            size = len({line[1] for line in lines if line}) - 1
        else:
            size = body.count("<sanctionEntity ")
        print(f"   {path.name}: {size} records, times each act is cited {cited}")
    ids, numbers, short = {}, set(), set()  # ids: the EU's internal IDs per version and programme
    for day, xml in versions():
        ids[day] = {}
        for record in list_records(xml):
            ids[day].setdefault(record["programme"], set()).add(record["logical"])
            number, *check = record["id"].split(".")[1:]
            numbers.add(int(number))
            if not check:
                short.add(int(number))
    for regime, acts in MAP.items():
        linked, members = sanctions_map(regime)
        shown = {str(m["data"]["FSD_ID"]) for m in members}
        programme = members[0]["data"]["programme"]
        same = [day for day in ids if ids[day][programme] == shown]
        print(f"   Sanctions Map, regime {regime}: {len(members)} names under the asset freeze,")
        print(
            f"     the same record IDs as {len(same)} of our list versions, the last of {same[-1:]}"
        )
        for act in acts:
            found = present(rows[act], words(json.dumps(members, ensure_ascii=False)))
            print(f"     {act}: {found} rows found, act linked: {act in linked}")

    print("\n3. Longest runs of unused record numbers, over all saved versions")
    ordered = sorted(numbers)
    gaps = [(b - a - 1, a, b) for a, b in zip(ordered, ordered[1:], strict=False)]
    for size, after, until in sorted(gaps, reverse=True)[:5]:
        print(f"   {size:>5} unused between EU.{after} and EU.{until}")
    last_long = max(n for n in numbers if n < min(short))
    print(
        f"   IDs have a last part up to EU.{last_long}.x, none from EU.{min(short)}, and later both"
    )


if __name__ == "__main__":
    main()
