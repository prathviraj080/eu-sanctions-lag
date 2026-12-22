"""Check the October gap with official files only: EUR-Lex annexes against the Commission's list.

1. Count the people and entities in the annexes of the three acts of 12 October 2026, and of one
   older act with many companies.
2. Look for every annex row in every saved list version since then, in three ways:
   exact name (Latin or Cyrillic), loose spelling, and tax or registration number.
3. Compare company names again without words such as "joint stock company".
4. Draw 20 missing rows with a fixed seed and look for the nearest record in the whole list.

Two acts did arrive, so they are the controls: a search that can't find the 77 people of 2026/2292
and the companies of 2026/1361 is broken.

Prints annex row numbers, the EU's record IDs and counts, never names. The same sample with names
goes to data/work/phase-1/sample.csv, which Git ignores.
"""

import csv
import gzip
import hashlib
import random
import re
import unicodedata
import urllib.request
from collections import Counter
from difflib import SequenceMatcher
from html import unescape
from xml.etree import ElementTree

from sanctions_lag.archive import DATA, read_manifest

ACTS = {
    "2026/2278": "North Korea",
    "2026/2281": "arms industry",
    "2026/2292": "elections",
    "2026/1361": "older act with companies",
}
MISSING = ("2026/2278", "2026/2281")
DAY = "2026-10-12"
SEED = 20261012
DRAW = {"2026/2281": 15, "2026/2278": 5}
NS = "{http://eu.europa.ec/fpi/fsd/export}"
CYRILLIC = dict(
    zip(
        "абвгдежзийклмнопрстуфхцчшщъыьэюяіїєґ",
        [
            "a",
            "b",
            "v",
            "g",
            "d",
            "e",
            "zh",
            "z",
            "i",
            "i",
            "k",
            "l",
            "m",
            "n",
            "o",
            "p",
            "r",
            "s",
            "t",
            "u",
            "f",
            "kh",
            "ts",
            "ch",
            "sh",
            "shch",
            "",
            "y",
            "",
            "e",
            "yu",
            "ya",
            "i",
            "i",
            "e",
            "g",
        ],
        strict=True,
    )
)
# Spellings of the same Russian sound that differ between transliteration systems, in this order.
LOOSE = (
    ("shch", "sh"), ("sch", "sh"), ("kh", "h"), ("ts", "c"), ("tz", "c"), ("cz", "c"),
    ("x", "ks"), ("yu", "u"), ("ju", "u"), ("iu", "u"), ("ya", "a"), ("ja", "a"), ("ia", "a"),
    ("ye", "e"), ("je", "e"), ("ie", "e"), ("yo", "e"), ("jo", "e"), ("io", "e"),
    ("y", "i"), ("j", "i"), ("w", "v"),
)  # fmt: skip

# Words that say what kind of company it is, in the same loose spelling.
LEGAL_FORM = """joint stock company public limited liability open closed private federal state
unitary enterprise scientific production ao oao pao ooo zao jsc llc ojsc pjsc cjsc fgup the of and
i s aktsionernoe obschestvo publichnoe ogranichennoi otvetstvennostyu otkrytoe zakrytoe federalnoe
gosudarstvennoe unitarnoe predpriyatie nauchno proizvodstvennoe"""


def versions(since=""):
    """Day and official XML of every saved list version, oldest first."""
    for version in sorted(read_manifest(DATA), key=lambda r: r["day"]):
        if version["dataset"] == "eu_fsf" and version["changed"] and version["day"] >= since:
            path = next(f["path"] for f in version["files"] if f["name"] == "source.xml")
            yield version["day"], gzip.decompress((DATA / path).read_bytes())


def text(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def tokens(name):
    folded = unicodedata.normalize("NFKD", name).casefold()
    return re.findall(r"\w+", "".join(c for c in folded if not unicodedata.combining(c)))


def exact(name):
    return " ".join(sorted(tokens(name)))


def loose(name):
    """The same key for most spellings of one name, so it finds too much rather than too little."""
    result = []
    for token in tokens(name):
        token = "".join(CYRILLIC.get(c, c) for c in token)
        for old, new in LOOSE:
            token = token.replace(old, new)
        result.append(re.sub(r"(.)\1+", r"\1", token))
    return " ".join(sorted(t for t in result if t))


def core(name):
    """The loose key without the words for the legal form, or nothing if hardly any name is left."""
    key = " ".join(t for t in loose(name).split() if t not in LEGAL_FORM_LOOSE)
    return {key} if len(key) > 3 else set()


LEGAL_FORM_LOOSE = set(loose(LEGAL_FORM).split())


def eurlex(celex):
    """One official text in English. Saved on first use."""
    path = DATA / "raw" / "eurlex" / f"{celex}.html"
    if not path.exists():
        request = urllib.request.Request(
            f"http://publications.europa.eu/resource/celex/{celex}",
            headers={
                "Accept": "application/xhtml+xml",
                "Accept-Language": "eng",
                "User-Agent": "sanctions-lag-archiver/0.1",
            },
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            body = response.read()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return path.read_text(encoding="utf-8")


def annex_html(act, whole=False):
    """The annex, or the whole act."""
    html = eurlex(f"3{act[:4]}R{int(act[5:]):04d}")
    start = re.search(r">\s*ANNEX\b", html)
    return html if whole else html[start.start() :] if start else ""


def births(details):
    """Full birth dates as the list writes them: 1970-02-01."""
    found = re.findall(r"(?:DOB|birth)\D{0,15}(\d{1,2})\.(\d{1,2})\.(\d{4})", details, re.I)
    return {f"{year}-{int(month):02d}-{int(day):02d}" for day, month, year in found}


def annex_rows(act):
    """Every numbered row, as a person or an entity according to the heading above it."""
    rows, kind = [], None
    innermost_row = r"<tr\b(?:(?!<tr\b).)*?</tr>"
    for part in re.finditer(rf"{innermost_row}|<p\b[^>]*>.*?</p>", annex_html(act), re.S):
        cells = re.findall(r"<td\b.*?</td>", part[0], re.S)
        number = re.fullmatch(r"‘?(\d+)\.", text(cells[0])) if cells else None
        if len(cells) < 5 or not number:
            heading = text(part[0])
            if heading == "Persons" or "Natural persons" in heading:
                kind = "person"
            elif heading == "Entities" or "Legal persons, entities and bodies" in heading:
                kind = "entity"
            continue
        # Name cells hold one spelling per line. Act 2278 has a separate column for aliases.
        lines = re.findall(
            r"<p\b.*?</p>", "".join(cells[1:3] if len(cells) > 5 else cells[1:2]), re.S
        )
        spellings = [
            s
            for line in lines
            for s in re.split(r"\ba\.?k\.?a\.?:?|;", re.sub(r"^\w+:", "", text(line)), flags=re.I)
        ]
        details = text(cells[2 if len(cells) == 5 else 3])
        rows.append(
            {
                "act": act,
                "kind": kind,
                "row": int(number[1]),
                "names": [s.strip(" ()") for s in spellings if tokens(s)],
                "numbers": set(re.findall(r"(?<!\d)\d{10,15}(?!\d)", details)),
                "born": births(details),
                "listed": next(
                    (d for d in map(text, cells) if re.fullmatch(r"\d+\.\d+\.\d{4}’?", d)),
                    "no date",
                ).strip("’"),
            }
        )
    return rows


def list_records(xml):
    """One entry per record: ID, dates, names and every long number written anywhere in it."""
    for item in ElementTree.fromstring(xml).iter(f"{NS}sanctionEntity"):
        aliases = [a.attrib for a in item.iter(f"{NS}nameAlias")]
        parts = ("firstName", "middleName", "lastName")
        whole = {a["wholeName"] for a in aliases} | {" ".join(a[p] for p in parts) for a in aliases}
        values = " ".join(
            v for e in item.iter() for k, v in e.attrib.items() if "ogicalId" not in k
        )
        remarks = " ".join(e.text or "" for e in item.iter())
        yield {
            "id": item.get("euReferenceNumber"),
            "logical": item.get("logicalId"),
            "date": item.get("designationDate"),
            "act": item.find(f"{NS}regulation").get("numberTitle").split(" ")[0],
            "programme": item.find(f"{NS}regulation").get("programme"),
            "names": [n for n in whole if tokens(n)],
            "numbers": set(re.findall(r"(?<!\d)\d{10,15}(?!\d)", f"{values} {remarks}")),
            "born": {b.get("birthdate") for b in item.iter(f"{NS}birthdate")} - {None, ""},
        }


def index(records, keys):
    found = {}
    for record in records:
        for key in keys(record):
            found.setdefault(key, []).append(record)
    return found


METHODS = {
    "exact name": lambda r: {exact(n) for n in r["names"]},
    "loose spelling": lambda r: {loose(n) for n in r["names"]},
    "number": lambda r: r["numbers"],
}


def search(rows, records):
    """For each annex row, the list records found by each method."""
    indexes = {name: index(records, keys) for name, keys in METHODS.items()}
    return {
        (row["act"], row["kind"], row["row"]): {
            name: {r["id"]: r for key in keys(row) for r in indexes[name].get(key, [])}
            for name, keys in METHODS.items()
        }
        for row in rows
    }


def nearest(row, records):
    """The most similar name in the whole list, after removing spelling differences."""
    best = (0.0, None, "", "")
    matcher = SequenceMatcher(autojunk=False)
    for ours in row["names"]:
        matcher.set_seq2(loose(ours))
        for record in records:
            for theirs in record["names"]:
                matcher.set_seq1(loose(theirs))
                if matcher.real_quick_ratio() > best[0] and matcher.quick_ratio() > best[0]:
                    score = matcher.ratio()
                    if score > best[0]:
                        best = (score, record, ours, theirs)
    return best


def main():
    rows = [row for act in ACTS for row in annex_rows(act)]
    print("1. Annex rows on EUR-Lex")
    for act, label in ACTS.items():
        mine = [r for r in rows if r["act"] == act]
        kinds = Counter(r["kind"] for r in mine)
        unique = len({(r["kind"], r["row"]) for r in mine})
        numbered = sum(bool(r["numbers"]) for r in mine)
        print(f"  {act} {label}: {kinds['person']} people, {kinds['entity']} entities, ", end="")
        print(
            f"{unique} different row numbers, {numbered} with a tax or registration number, ",
            end="",
        )
        print(f"{sum(bool(r['born']) for r in mine)} with a full birth date, ", end="")
        print(f"dated {dict(Counter(r['listed'] for r in mine))}")
        for kind, count in kinds.items():
            numbers = [r["row"] for r in mine if r["kind"] == kind]
            if max(numbers) - min(numbers) + 1 == count:
                print(f"    {kind} rows run from {min(numbers)} to {max(numbers)} without a gap")

    print("\n2. Annex rows found in each list version, by exact name / loose spelling / number")
    first = {}
    for day, xml in versions(since=DAY):
        records = list(list_records(xml))
        for record in records:
            first.setdefault(record["id"], day)
        found = search(rows, records)
        line = [f"  {day} {len(records)} records"]
        for act in ACTS:
            counts = [sum(bool(v[m]) for k, v in found.items() if k[0] == act) for m in METHODS]
            line.append(f"{act}: {counts[0]:>2} / {counts[1]:>2} / {counts[2]:>2}")
        print("   ".join(line))
    print(f"  last version: SHA-1 {hashlib.sha1(xml).hexdigest()}")

    # No matching at all: there simply aren't enough new records to hold the missing rows.
    new = [r for r in records if first[r["id"]] > DAY]
    other = sum(r["act"] != "2026/2292" for r in new)
    expected = sum(r["act"] in MISSING for r in rows)
    print(f"\n   Records with an ID that wasn't there on 12 October: {len(new)}, of which {other}")
    print(f"   don't cite 2026/2292. The first two acts have {expected} rows.")
    if expected > other:
        print(f"   So at least {expected - other} have no new record, whatever their spelling or date.")

    print("\n   Rows of the first two acts found in the last version, by any method")
    for key, hits in found.items():
        if key[0] in MISSING and any(hits.values()):
            how = ", ".join(m for m in METHODS if hits[m])
            for i, record in {i: r for method in hits.values() for i, r in method.items()}.items():
                seen = f"first seen {first[i]}" if first[i] > DAY else f"in the list on {DAY}"
                print(f"  {key[0]} {key[1]} {key[2]}: {i} of {record['date']}, {seen}, by {how}")

    print("\n3. Other companies with the same name apart from the legal form")
    cores = index(records, lambda r: {key for n in r["names"] for key in core(n)})
    for row in rows:
        place = (row["act"], row["kind"], row["row"])
        if row["act"] not in MISSING or row["kind"] != "entity" or any(found[place].values()):
            continue
        same = {r["id"]: r for n in row["names"] for key in core(n) for r in cores.get(key, [])}
        if same:
            ids = ", ".join(f"{i} of {r['date']}" for i, r in same.items())
            number = "other number" if all(r["numbers"] for r in same.values()) else "no number"
            print(f"  {row['act']} {row['row']}: {ids}, {number} in the list")

    print(f"\n4. 20 rows not found by any method, drawn with seed {SEED}")
    draw, sample = random.Random(SEED), []
    for act, size in DRAW.items():
        missing = [r for r in rows if r["act"] == act and not any(
            found[(act, r["kind"], r["row"])].values())]  # fmt: skip
        print(f"  {act}: {len(missing)} missing, {size} drawn")
        sample += draw.sample(missing, size)
    out = DATA / "work" / "phase-1" / "sample.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["act", "kind", "row", "names", "numbers", "nearest", "theirs", "id", "date"]
        )
        for row in sample:
            score, record, ours, theirs = nearest(row, records)
            shared = len(set(loose(ours).split()) & set(loose(theirs).split()))
            numbers = "different numbers" if row["numbers"] and record["numbers"] else "no numbers"
            born = sum(bool(row["born"] & r["born"]) for r in records)
            print(
                f"  {row['act']} {row['kind']:6} {row['row']:>4}: nearest {record['id']:11} of "
                f"{record['date']}, similarity {score:.2f}, {shared} of {len(tokens(ours))} words, "
                f"{numbers}" + (f", {born} records with the same birth date" if row["born"] else "")
            )
            writer.writerow([row["act"], row["kind"], row["row"], " | ".join(row["names"]),
                " ".join(sorted(row["numbers"])), f"{score:.2f}", theirs, record["id"],
                record["date"]])  # fmt: skip


if __name__ == "__main__":
    main()
