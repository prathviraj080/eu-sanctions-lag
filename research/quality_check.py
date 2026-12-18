"""P6.3: check the hits drawn from each quality rule against the official act, record by record.

    uv run python research/quality_check.py

It doesn't use the rules of `sanctions_lag.quality`, only its draw (seed 20261218). It reads the
saved list XML of the newest version (and of the arrival day for "kind" and "listing date"), the
saved official texts in data/raw/eurlex/, and for acts we don't hold, EUR-Lex's own metadata. Per
drawn hit it prints the rule, act, row, EU ID, the facts it found and a verdict: real, not real or
cannot tell. Only IDs, dates, counts and fixed words, never a name or a number of a party. It
writes data/quality-check.csv, whose verdicts `python -m sanctions_lag.quality` puts in the column
`checked` of data/quality.csv.
"""

import csv
import gzip
import re
import sys
import unicodedata
from datetime import date, timedelta
from functools import cache
from xml.etree import ElementTree

import duckdb

from sanctions_lag import quality
from sanctions_lag.acts import ask_about
from sanctions_lag.archive import DATA, fetch
from sanctions_lag.database import DB

DAY = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
LONG = re.compile(r"(?<!\d)\d{10,15}(?!\d)")


def tag(element):
    return element.tag.split("}")[-1]


def text(element):
    return " ".join("".join(element.itertext()).split())


def words(value):
    folded = unicodedata.normalize("NFKD", value).casefold()
    return frozenset(re.findall(r"\w+", "".join(c for c in folded if not unicodedata.combining(c))))


def to_date(match):
    return date(int(match[3]), int(match[2]), int(match[1]))


# --- the list, from the saved XML -----------------------------------------------------------------


@cache
def records(day: str) -> dict[str, ElementTree.Element]:
    """EU ID: sanctionEntity, from the saved file of that day (the Commission's own if saved)."""
    paths = sorted((DATA / "raw").glob(f"eu_*/{day}*/source.xml.gz"))
    paths = [p for p in paths if "eu_commission" in str(p)] or paths
    root = ElementTree.fromstring(gzip.decompress(paths[0].read_bytes()))
    return {e.get("euReferenceNumber"): e for e in root.iter() if tag(e) == "sanctionEntity"}


def arrival_file(eu_id: str, day: date) -> dict:
    """The records of the first saved file from the arrival day on that holds the EU ID."""
    folders = sorted({p.parent.name[:10] for p in (DATA / "raw").glob("eu_*/*/source.xml.gz")})
    for folder in folders:
        if folder >= str(day) and eu_id in records(folder):
            return records(folder)
    raise LookupError(eu_id)


def cites(entity, act: str) -> list[tuple[str, str, str]]:
    """(numberTitle, publicationDate, entryIntoForceDate, link) of each citation of an act."""
    found = []
    for e in entity.iter():
        if tag(e) in ("regulation", "regulationSummary") and re.match(
            rf"\s*{re.escape(act)}\b", e.get("numberTitle", "")
        ):
            link = e.get("publicationUrl") or "".join(
                text(u) for u in e if tag(u) == "publicationUrl"
            )
            found.append((e.get("publicationDate"), e.get("entryIntoForceDate"), link))
    return found


def kind(entity) -> str:
    return next(e.get("code") for e in entity.iter() if tag(e) == "subjectType")


def names(entity) -> set[frozenset]:
    return {
        words(e.get("wholeName"))
        for e in entity.iter()
        if tag(e) == "nameAlias" and e.get("wholeName")
    }


def numbers(entity) -> set[str]:
    found = set()
    for e in entity.iter():
        if tag(e) in ("identification",):
            found |= set(LONG.findall(" ".join(v for v in e.attrib.values())))
        if tag(e) == "remark":
            found |= set(LONG.findall(text(e)))
    for e in entity.iter():
        if tag(e) == "address":
            found |= set(LONG.findall(" ".join(e.attrib.values())))
    return found


def births(entity) -> set[str]:
    return {
        e.get("birthdate") for e in entity.iter() if tag(e) == "birthdate" and e.get("birthdate")
    }


# --- the official texts ---------------------------------------------------------------------------


@cache
def page(celex: str):
    path = DATA / "raw" / "eurlex" / f"{celex}.html"
    return ElementTree.fromstring(path.read_bytes()) if path.exists() else None


def celex(act: str) -> str:
    year, number = act.split("/")
    return f"3{year}R{int(number):04d}"


def journal(act: str) -> tuple[date, date | None, str]:
    """From the official text: the Official Journal date in its header, and the day it enters
    into force by its last article, with the words that say so."""
    body = " ".join(text(page(celex(act))).split())
    head = re.search(r"L series\s*" + re.escape(act) + r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", body)
    head = head or re.search(
        r"(\d{1,2})\.(\d{1,2})\.(\d{4})[^.]{0,80}?L series\s*" + re.escape(act), body
    )
    published = to_date(head)
    rule = re.search(r"shall enter into force on ([^.]{0,90})", body)
    words_ = rule[1] if rule else ""
    if re.match(r"the (day|date) of its publication", words_):
        force = published
    elif re.match(r"the (first )?day following (that of )?its publication", words_):
        force = published + timedelta(1)
    elif re.match(r"the twentieth day following", words_):
        force = published + timedelta(20)
    else:
        force = None
    return published, force, " ".join(words_.split()[:8])


PERSONS = re.compile(r"(?:[A-Z]\.\s*)?(?:natural )?persons:?", re.I)
ENTITIES = re.compile(r"(?:[A-Z]\.\s*)?(?:legal persons,? )?entities(?:,? and bodies)?:?", re.I)


@cache
def annex_rows(act: str) -> dict[tuple[str, str], dict]:
    """(section, number): the words and long numbers of the row's cells and its printed dates.
    The section is the last heading before the row that is only "Persons" or "Entities", or
    "A. Natural persons" or "B. Legal persons, entities and bodies", or an instruction that adds
    rows "under the heading" A or B. A row number may open with a quotation mark."""
    section, found = None, {}
    for element in page(celex(act)).iter():
        line = text(element) if tag(element) == "p" else ""
        if PERSONS.fullmatch(line) or re.search(r"heading\W*A\. Natural persons", line):
            section = "person"
        elif ENTITIES.fullmatch(line) or re.search(r"heading\W*B\. Legal persons", line):
            section = "entity"
        if tag(element) != "tr":
            continue
        cells = [c for c in element if tag(c) == "td"]
        number = text(cells[0]).lstrip("‘'\"").rstrip(".")
        if len(cells) < 3 or not number.isdigit():
            continue
        found.setdefault((section, number), {
            "words": words(" ".join(text(c) for c in cells[1:-1])),
            "numbers": set(LONG.findall(" ".join(text(c) for c in cells[1:-1]))),
            "dates": {to_date(m) for m in DAY.finditer(text(cells[-1]))},
        })  # fmt: skip
    return found


def same_party(row: dict, entity) -> str:
    """Does the record answer the row? A name of the record whose words are all in the row, and
    the long numbers they share."""
    named = any(n and n <= row["words"] for n in names(entity))
    return f"a name in the row {named}, {len(row['numbers'] & numbers(entity))} shared numbers"


# --- per rule -------------------------------------------------------------------------------------


def check_act_date(hit, newest):
    entity = newest[hit["eu_id"]]
    given = cites(entity, hit["act"])
    if page(celex(hit["act"])) is not None:
        published, force, words_ = journal(hit["act"])
        wrong = [
            g for g in given if g[0] != str(published) or (g[1] and force and g[1] != str(force))
        ]
        facts = (
            f"{len(given)} citations, {len(wrong)} differ; text: published {published}, "
            f"in force {force} ({words_})"
        )
        return ("real" if wrong else "not real"), facts
    rows = ask_about(
        [celex(hit["act"])],
        "OPTIONAL { ?a cdm:official-journal-act_date_publication ?published } "
        "OPTIONAL { ?a cdm:work_date_document ?signed }",
        fetch,
    )
    dates = sorted({r.get("published", "") for r in rows} | {r.get("signed", "") for r in rows})
    early = [g for g in given if g[0] and g[0][:4] < hit["act"][:4]]
    facts = (
        f"{len(given)} citations, {len(early)} dated before {hit['act'][:4]}; EUR-Lex dates {dates}"
    )
    return ("real" if early and rows else "cannot tell"), facts


def check_listing_date(hit, arrived):
    entity = arrived[hit["eu_id"]]
    section, number = hit["row_id"].split()[-2:]
    row = annex_rows(hit["act"]).get((section, number))
    if not row:
        return "cannot tell", "row not found in the text"
    given = entity.get("designationDate")
    printed = sorted(map(str, row["dates"]))
    facts = f"text: date of listing {printed}; list: {given}; {same_party(row, entity)}"
    return ("real" if given and given not in printed else "not real"), facts


def check_kind(hit, arrived):
    entity = arrived[hit["eu_id"]]
    section, number = hit["row_id"].split()[-2:]
    row = annex_rows(hit["act"]).get((section, number))
    if not row:
        return "cannot tell", "row not found in the text"
    facts = f"text: row under {section}; list: {kind(entity)}; {same_party(row, entity)}"
    expected = "enterprise" if section == "entity" else "person"
    return ("real" if kind(entity) != expected else "not real"), facts


def check_reference(hit, newest):
    entity = newest[hit["eu_id"]]
    given = cites(entity, hit["act"])
    links = {quality.linked({"number": "", "url": g[2]}) for g in given}
    named = [celex(a) for a in quality.named(hit["act"])]
    linked_ = [celex(a) for a in links if a]
    rows = ask_about(
        named + linked_,
        "OPTIONAL { ?a cdm:official-journal-act_date_publication ?published } "
        "?e cdm:expression_belongs_to_work ?a ; cdm:expression_title ?title ; "
        "cdm:expression_uses_language lang:ENG .",
        fetch,
    )
    known = {r["celex"]: (r.get("published", ""), bool(quality_title(r["title"]))) for r in rows}
    facts = f"{len(given)} citations, links {sorted(links)}; EUR-Lex: " + ", ".join(
        f"{c} {known.get(c, ('none', False))}" for c in named + linked_
    )
    real = all(c in known for c in linked_) and not any(c in linked_ for c in named)
    return ("real" if real else "cannot tell"), facts


CONSOLIDATED = {"UKR": "02014R0269-20261116", "PRK": "02017R1509-20261012"}


@cache
def entries(text_id: str) -> list[tuple[str, frozenset, set, set]]:
    """Every numbered row of a consolidated text: number, words, long numbers, dates."""
    found = []
    for element in page(text_id).iter():
        cells = [c for c in element if tag(c) == "td"] if tag(element) == "tr" else []
        number = text(cells[0]).strip("‘'\". ") if cells else ""
        if len(cells) >= 3 and number.isdigit():
            body = " ".join(text(c) for c in cells[1:])
            dates = {str(to_date(m)) for m in DAY.finditer(body)}
            found.append((number, words(body), set(LONG.findall(body)), dates))
    return found


def check_duplicate(hit, newest):
    """Both records in the saved XML: kind, and what they share. Then the consolidated text of
    their base regulation: how many entries hold all they share (the numbers, or a name and the
    birth date). Real if the kind is the same and an entry holds it: one entry means the list
    has two records for one entry, two that the act itself names the party twice."""
    a, b = hit["eu_id"], re.search(r"as (EU\.[\d.]+)", hit["evidence"])[1]
    ea, eb = newest[a], newest[b]
    shared = numbers(ea) & numbers(eb)
    named, born = names(ea) & names(eb), births(ea) & births(eb)
    programme = next(e.get("programme") for e in ea.iter() if tag(e) == "regulation")
    facts = (
        f"list: {kind(ea)} and {kind(eb)}, {len(shared)} shared numbers, {len(named)} equal "
        f"names, {len(born)} equal births"
    )
    if kind(ea) != kind(eb):
        return "not real", facts + "; a person and a company"
    if programme not in CONSOLIDATED:
        return "cannot tell", facts + "; no consolidated text saved"
    holding = [
        n
        for n, w, nums, dates in entries(CONSOLIDATED[programme])
        if (shared and shared <= nums) or (any(x <= w for x in named) and born & dates)
    ]
    facts += f"; consolidated text: {len(holding)} entries hold it"
    return ("real" if holding else "cannot tell"), facts


def quality_title(title: str) -> bool:
    return bool(re.search(r"restrictive measures|Al-Qaida|freezing", title, re.I))


def main() -> int:
    with duckdb.connect(str(DB), read_only=True) as con:
        table = quality.hits(con)
        days = dict(con.execute("SELECT row_id, day FROM arrival WHERE day IS NOT NULL").fetchall())
    drawn = quality.sample(table)
    newest = records("2026-12-10")
    lines = []
    for hit in drawn:
        if hit["rule"] == "act date":
            verdict, facts = check_act_date(hit, newest)
        elif hit["rule"] == "reference":
            verdict, facts = check_reference(hit, newest)
        elif hit["rule"] in ("kind", "listing date"):
            check = check_kind if hit["rule"] == "kind" else check_listing_date
            verdict, facts = check(hit, arrival_file(hit["eu_id"], days[hit["row_id"]]))
        else:
            verdict, facts = check_duplicate(hit, newest)
        lines.append((hit["rule"], hit["act"], hit["row_id"] or "-", hit["eu_id"], verdict, facts))
        print(" | ".join(lines[-1]))
    with quality.CHECKED.open("w", newline="") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(("rule", "act", "row_id", "eu_id", "verdict", "facts"))
        out.writerows((r, a, "" if row == "-" else row, e, v, f) for r, a, row, e, v, f in lines)
    real = {
        rule: sum(line[4] == "real" for line in lines if line[0] == rule) for rule in quality.RULES
    }
    drawn_ = {rule: sum(line[0] == rule for line in lines) for rule in quality.RULES}
    print(", ".join(f"{rule}: {real[rule]} of {drawn_[rule]} real" for rule in quality.RULES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
