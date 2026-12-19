"""Is October an exception? Look for the new names of every EU sanctions act since 1 April 2026.

A first look, not the full measurement: src/sanctions_lag/arrival.py does that with written
definitions. For each act it

1. reads the annex rows that stand under an instruction to add entries,
2. compares that number with the one in the act's own recitals, where the recitals give one,
3. looks for each name and each tax or registration number in every record of every saved list
   version, whatever date or act the record cites, because the list often cites a parallel decision.

A row counts as found when its record first appeared after the act. The rest were there before, so
they are older listings or namesakes: "listed" counts those with the same number, which can't be
namesakes. If several new records fit, the one dated like the act goes first, because the others
belong to another act. Prints act numbers, counts and cited acts, never names.
"""

import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date

from october_official import annex_html, list_records, text, tokens, versions

from sanctions_lag.archive import DATA

QUERY = """
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?celex ?date WHERE {
  ?act cdm:resource_legal_id_celex ?celex ; cdm:work_date_document ?date .
  FILTER(?date >= "2026-04-01"^^xsd:date && REGEX(STR(?celex), "^32026R[0-9]+$"))
  ?text cdm:expression_belongs_to_work ?act ; cdm:expression_title ?title ;
    cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> .
  FILTER(REGEX(STR(?title), "restrictive measures|Al-Qaida|Taliban|freezing", "i"))
} ORDER BY ?date ?celex"""
WORDS = """one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
sixteen seventeen eighteen nineteen twenty""".split()  # noqa: SIM905
NUMBERS = {word: number for number, word in enumerate(WORDS, 1)}
# The list's name for each base regulation, taken from the records that cite its amending acts.
PROGRAMME = {
    "269/2014": "UKR", "2024/2642": "RUSDA", "2024/386": "HAM", "2023/888": "MDA",
    "2024/1485": "RUS", "2018/1542": "CHEM", "2019/796": "CYB", "2020/1998": "HR",
    "359/2011": "IRN", "2017/1509": "PRK", "1183/2005": "COD",
}  # fmt: skip
NO_ASSET_FREEZE = "833/2014"  # trade restrictions, so its names don't belong in this list
COUNTED = re.compile(
    r"\b(\w+) (?:(?:further|additional|new|other|more) )*"
    r"(?:natural |legal )?(?:persons?|individuals?|entit\w+|bod\w+|groups?)\b"
)
INNERMOST = re.compile(r"<tr\b(?:(?!<tr\b).)*?</tr>|<p\b[^>]*>(?:(?!</p>).)*</p>", re.S)
VERB = re.compile(r"\b(added|inserted|replaced|deleted|removed)\b")


def acts():
    """Act number and date, saved on first use so that a rerun gives the same result."""
    path = DATA / "raw" / "eurlex" / "acts.json"
    if not path.exists():
        url = "https://publications.europa.eu/webapi/rdf/sparql?"
        request = urllib.request.Request(
            url + urllib.parse.urlencode({"query": QUERY}),
            headers={"Accept": "application/sparql-results+json"},
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            path.write_bytes(response.read())
    for item in json.loads(path.read_text())["results"]["bindings"]:
        yield f"2026/{int(item['celex']['value'][6:])}", item["date"]["value"][:10]


def promised(html):
    """How many people and entities the recitals say are added, or None if they don't say."""
    recitals = text(html).split("HAS ADOPTED THIS")[0]
    found = re.search(r"that ([^.]{0,200}?) should be (?:added|included)", recitals)
    if not found:
        return None
    words = COUNTED.findall(found[1])
    numbers = [int(w) if w.isdigit() else NUMBERS.get(w.lower()) for w in words]
    return sum(numbers) if numbers and all(numbers) else None


def added_rows(annex):
    """Name cell and long numbers of each numbered row below an instruction to add entries."""
    adding, rows = False, []
    for part in INNERMOST.finditer(annex):
        cells = [text(c) for c in re.findall(r"<td\b.*?</td>", part[0], re.S)]
        if len(cells) >= 4 and re.fullmatch(r"\W*\d+[a-z]?\W*", cells[0]):
            if adding:
                name = cells[1] if len(cells) == 5 else f"{cells[1]} {cells[2]}"
                details = cells[2] if len(cells) <= 5 else cells[3]
                rows.append((name, set(re.findall(r"(?<!\d)\d{10,15}(?!\d)", details))))
            continue
        words = text(part[0])
        verbs = VERB.findall(words) if len(words) < 500 else []
        if verbs:
            adding = verbs[-1] in ("added", "inserted")
    return rows


def main():
    first, records = {}, {}
    for last_day, xml in versions():
        for record in list_records(xml):
            first.setdefault(record["id"], last_day)
            records[record["id"]] = record
    # Only the last version, because a record with a reissued ID would count twice.
    dated = Counter((r["programme"], r["date"]) for r in list_records(xml))
    by_token, by_number = {}, {}
    for record in records.values():
        for number in record["numbers"]:
            by_number.setdefault(number, set()).add(record["id"])
        for name in {frozenset(tokens(n)) for n in record["names"]}:
            if len(name) > 1:
                by_token.setdefault(min(name), []).append((name, record["id"]))

    print("'dated' counts records of the same programme and date in the last version, not names.\n")
    print("act       programme date       recital rows known listed  new dated  ", end="")
    print("new records first seen")
    totals, delays, ages = Counter(), {}, {}
    for act, day in acts():
        html, annex = annex_html(act, whole=True), annex_html(act)
        title = text(html).split("THE COUNCIL OF THE")[0].split("THE EUROPEAN COMMISSION")[0]
        bases = [b for b in re.findall(r"\d+/\d+", title) if b != act]
        if NO_ASSET_FREEZE in bases:
            totals["trade restrictions, left out"] += 1
            continue
        rows, said = added_rows(annex), promised(html)
        if not rows:
            maybe = said or re.search(r"\b(added|inserted)\b", text(annex))
            totals["may add names, but we can't read them yet" if maybe else "adds no names"] += 1
            continue
        hits, listed, seen, cites = 0, 0, Counter(), Counter()
        for name, numbers in rows:
            words = set(tokens(name))
            same_number = {i for n in numbers for i in by_number.get(n, ())}
            ids = {i for w in words for known, i in by_token.get(w, ()) if known <= words}
            ids |= same_number
            hits += bool(ids)
            listed += any(first[i] < day for i in same_number)
            new = [i for i in ids if first[i] >= day]
            if new:
                best = min(new, key=lambda i: (records[i]["date"] != day, first[i]))
                seen[first[best]] += 1
                cites[records[best]["act"]] += 1
        arrived = sum(seen.values())
        age = (date.fromisoformat(last_day) - date.fromisoformat(day)).days
        if said is not None and said != len(rows):
            kind = "count differs from the recitals"
        elif age < 7:
            kind = "published in the last week"
        elif arrived == len(rows):
            kind = "all found"
            delays[act] = (date.fromisoformat(max(seen)) - date.fromisoformat(day)).days
        elif arrived <= len(rows) / 100:
            kind = "under 1% found"
            ages[act] = age
        else:
            kind = "part found"
        totals[kind] += 1
        programme = next((PROGRAMME[b] for b in bases if b in PROGRAMME), "-")
        same_day = dated[programme, day] if programme != "-" else "-"
        when = ", ".join(f"{d[5:]}: {n}" for d, n in sorted(seen.items()))
        cited = ", ".join(a for a, _ in cites.most_common(2))
        print(
            f"{act:9} {programme:9} {day} {said or '-':>7} {len(rows):>4} {hits:>5} {listed:>6} "
            f"{arrived:>4} {same_day:>5}  {kind}, "
            + (f"{when}, citing {cited}" if seen else f"{age} days old")
        )
    print()
    for kind, number in totals.most_common():
        print(f"{number:>3} acts: {kind}")
    print("\nDays from the act until its last name was in the list, for the acts found in full:")
    print("  " + ", ".join(f"{a[5:]}: {d}" for a, d in sorted(delays.items(), key=lambda x: x[1])))
    print(f"Days since the acts that weren't found, up to the last version of {last_day}:")
    print("  " + ", ".join(f"{a[5:]}: {d}" for a, d in sorted(ages.items(), key=lambda x: x[1])))


if __name__ == "__main__":
    main()
