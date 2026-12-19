"""Quality rules: records that arrive, but arrive wrong.

Each rule reports hits and never changes or merges a record. A hit is "possibly wrong" until it is
checked against the official act (`data/quality-check.csv`). The rules, in plain words, are
in RULES and in docs/definitions.md, "Quality rules". It writes `data/quality.csv` (the hits of
the newest version), `data/details.csv` (birth dates, aliases and tax or registration numbers per
act) and `data/quality-history.csv` (each rule in every saved version).

    python -m sanctions_lag.quality            # write the three files below, print a summary
    python -m sanctions_lag.quality check      # are they current?
    python -m sanctions_lag.quality sample     # the hits drawn for checking by hand, IDs only

Values hold names, so nothing here prints one: only rules, act numbers, row IDs, EU IDs, dates and
counts. Shared numbers are counted, never shown.
"""

import argparse
import csv
import random
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date
from itertools import combinations
from pathlib import Path

import duckdb

from sanctions_lag import arrival
from sanctions_lag.archive import DATA
from sanctions_lag.database import DB

CSV = DATA / "quality.csv"
CHECKED = DATA / "quality-check.csv"
DETAILS_CSV = DATA / "details.csv"  # identifying details per act
HISTORY = DATA / "quality-history.csv"  # each rule in every saved version
SEED = 20261218  # the draw of hits checked by hand
SAMPLE = 20

RULES = {  # rule: what a hit means, in plain words
    "act date": "The list gives an act we track another publication or entry-into-force date "
    "than the Official Journal, or any act a publication date before the year in its number.",
    "listing date": "A record that answered an annex row has another designation date than the "
    "date of listing printed in that row.",
    "kind": "An annex row of entities arrived as a person, or a row of people as an entity.",
    "duplicate": "Two records of one programme and one kind in the same version are the same "
    "party by the evidence of 'Already listed': two shared long numbers, one shared number "
    "and an equal name, or an equal name and birth date.",
    "reference": "A record cites one act, but the link or Official Journal reference next to it "
    "names another.",
}
COLUMNS = ("rule", "act", "row_id", "eu_id", "evidence", "checked", "as_of")
SECTION = {"entity": "enterprise", "person": "person"}  # annex section: the list's subjectType


# --- citations of acts --------------------------------------------------------------------------


def citations(con: duckdb.DuckDBPyConnection, version: str) -> dict[str, list[dict]]:
    """EU ID: each act its record cites in a version, as the list gives it (the `regulation`
    element and every `regulationSummary`): number, published, in force and link."""
    found = defaultdict(dict)
    for eu_id, element, item, field, value in con.execute(
        """SELECT l.eu_id, f.element, f.item_id, f.field, f.value
        FROM list_record l JOIN record_field f USING (content_id)
        WHERE l.version = ? AND (f.element IN ('regulation', 'regulation/publicationUrl')
            OR f.element LIKE '%/regulationSummary')""",
        [version],
    ).fetchall():
        key = eu_id, element.split("/")[0], item
        if element == "regulation/publicationUrl" or field == "publicationUrl":
            found[key]["url"] = value
        elif field in ("numberTitle", "publicationDate", "entryIntoForceDate"):
            found[key][field] = value
    result = defaultdict(list)
    for (eu_id, _, _), cite in sorted(found.items()):
        result[eu_id].append(
            {
                "number": cite.get("numberTitle", ""),
                "published": cite.get("publicationDate"),
                "in_force": cite.get("entryIntoForceDate"),
                "url": cite.get("url", ""),
            }
        )
    return result


def named(number: str) -> list[str]:
    """The acts a cited number may mean, written year/number: 2026/2292. "881/2002" is the old
    form, number/year, and "2016/1984" may be either, so it gives both."""
    match = re.match(r"\s*(\d+)\s*/+\s*(\d+)", number)
    if not match:
        return []
    a, b = match[1], match[2]
    found = [f"{a}/{int(b)}"] if year(a) else []
    return found + ([f"{b}/{int(a)}"] if year(b) and f"{b}/{int(a)}" not in found else [])


def year(part: str) -> bool:
    return len(part) == 4 and 1950 <= int(part) <= 2099


LINKS = (
    r"CELEX(?::|%3A)3(\d{4})[RD](\d{4})",
    r"OJ(?::|%3A)L_(\d{4})(\d{5})",
    r"/eli/\w+/(\d{4})/(\d+)/",
)


def linked(cite: dict) -> str | None:
    """The act that the link names (CELEX, Official Journal number since 2023, or ELI), or else
    the Official Journal reference in the number, such as (OJ L202602292). None if neither names
    an act, as links to an issue and page don't. Corrections (numbers from 90000) are left out."""
    for pattern in LINKS:
        if match := re.search(pattern, cite["url"]):
            break
    else:
        match = re.search(r"\(OJ L ?(\d{4})(\d{5})\)", cite["number"])
    if not match or int(match[2]) >= 90000:
        return None
    return f"{match[1]}/{int(match[2])}"


def act_dates(cites: list[dict], journal: dict[str, tuple[date, date]]) -> dict[str, str]:
    """Act: evidence, for each cited act whose dates differ from the Official Journal (`journal`
    gives act: published, in force), or that the list dates before the year in its number."""
    given = defaultdict(lambda: (set(), set()))
    for cite in cites:
        acts = named(cite["number"])
        link = linked(cite)
        act = link if link in acts else acts[0] if len(acts) == 1 else None
        if act:  # a date the list leaves out, as summaries do for entry into force, isn't wrong
            given[act][0].update({cite["published"]} - {None})
            given[act][1].update({cite["in_force"]} - {None})
    found = {}
    for act, (published, in_force) in sorted(given.items()):
        if act in journal:
            official = tuple(str(d) for d in journal[act])
            if published - {official[0]} or in_force - {official[1]}:
                found[act] = (
                    f"list: published {' '.join(sorted(published)) or 'not given'}, in force "
                    f"{' '.join(sorted(in_force)) or 'not given'}; Official Journal: published "
                    f"{official[0]}, in force {official[1]}"
                )
        elif early := sorted(d for d in published if d[:4] < act[:4]):
            found[act] = f"list: published {' '.join(early)}, before the year of its number"
    return found


def references(cites: list[dict]) -> dict[str, str]:
    """Cited number: evidence, where the link or Official Journal reference names another act."""
    found = {}
    for cite in cites:
        acts, link = named(cite["number"]), linked(cite)
        if acts and link and link not in acts:
            found["/".join(re.match(r"\s*(\d+)\s*/+\s*(\d+)", cite["number"]).groups())] = (
                f"cited as {' or '.join(acts)}, its link names {link}"
            )
    return found


# --- records and rows ---------------------------------------------------------------------------


def duplicates(present: dict[str, str], records: dict) -> list[tuple[str, str, tuple]]:
    """Pairs of EU IDs in one version, of one programme and kind, that are the same party by the
    evidence of "Already listed" (`arrival.evidence` gives "listed"), with its strength: shared
    long numbers, equal names, equal birth dates. A name or one number alone ("possibly") is no
    hit. The kind must be equal because a person's record often names a company it controls,
    with the company's numbers; a wrong kind is the rule "kind"."""
    shared = defaultdict(set)
    for eu_id, cid in present.items():
        record = records[cid]
        for key in record["numbers"] | record["names"]:
            shared[record["programme"], record["kind"], key].add(eu_id)
    pairs = {pair for ids in shared.values() for pair in combinations(sorted(ids), 2)}
    found = []
    for a, b in sorted(pairs):
        why = arrival.evidence(records[present[a]], records[present[b]])
        if why and why[0] == "listed":
            found.append((a, b, why[1]))
    return found


def kinds(rows: dict, found: dict) -> dict[str, str]:
    """Row ID: evidence, for each row that arrived with the other kind than its annex section."""
    wrong = {}
    for r, got in sorted(found.items()):
        section = rows[r]["section"]
        if section in SECTION and got["kind"] != SECTION[section]:
            wrong[r] = f"a row of the section {section} arrived as {got['kind']} on {got['day']}"
    return wrong


def listing_dates(found: dict, records: dict, history: list, listed: dict) -> dict[str, str]:
    """Row ID: evidence, for each arrived row whose record has another designation date than the
    date of listing in the row (`listed`: row ID: dates). Rows without a printed date, records
    without a designation date, and records that were in the list before the act are left out."""
    contents = {version: present for version, _, present in history}
    wrong = {}
    for r, got in sorted(found.items()):
        day = records[contents[got["version"]][got["eu_id"]]]["date"]
        if got["seen_before"] or not listed.get(r) or day is None or day in listed[r]:
            continue
        printed = " ".join(str(d) for d in sorted(listed[r]))
        wrong[r] = f"designation date {day}; the row's date of listing {printed}"
    return wrong


def printed_dates(con: duckdb.DuckDBPyConnection) -> dict[str, set[date]]:
    """Row ID: the dates of listing printed in the row (dd.mm.yyyy), by the act or a correction."""
    dates = defaultdict(set)
    for row_id, value in con.execute(
        "SELECT row_id, value FROM annex_field WHERE field = 'listed'"
    ).fetchall():
        for d, m, y in re.findall(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", value):
            dates[row_id].add(date(int(y), int(m), int(d)))
    return dates


def later(links: dict[str, list[str]], eu_id: str) -> set[str]:
    """An EU ID and every ID that replaced it, through "reissued" and "split" links."""
    ids, seen = [eu_id], set()
    while ids:
        current = ids.pop()
        if current not in seen:
            seen.add(current)
            ids += links.get(current, [])
    return seen


def now(ids: set[str], newest: dict, records: dict) -> str:
    """How a record and those that replaced it (`later`) stand in the newest version."""
    there = sorted(ids & newest.keys())
    if not there:
        return "not in the newest version"
    return ", ".join(f"{records[newest[e]]['kind']} as {e}" for e in there) + " now"


def replaced(con: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """EU ID: the IDs that replaced it ("reissued" and "split" links), for `later`."""
    links = defaultdict(list)
    for old, new in con.execute(
        "SELECT old_id, new_id FROM record_link WHERE type IN ('reissued', 'split')"
    ).fetchall():
        links[old].append(new)
    return links


# --- all rules ----------------------------------------------------------------------------------


def hits(
    con: duckdb.DuckDBPyConnection, measured: tuple | None = None, version: str | None = None
) -> list[dict]:
    """Every hit of every rule in a version, the newest by default, and the arrivals up to it,
    sorted. A duplicate also gives the other record of the pair (`other`)."""
    rows, records, history, found, _ = measured or arrival.measure(con)
    place = [v for v, _, _ in history].index(version) if version else len(history) - 1
    version, _, newest = history[place]
    order = {v: n for n, (v, _, _) in enumerate(history)}
    found = {r: got for r, got in found.items() if order[got["version"]] <= place}
    journal = {
        a: (p, f) for a, p, f in con.execute("SELECT act, published, in_force FROM act").fetchall()
    }
    contents = dict(con.execute("SELECT content_id, act FROM record_content").fetchall())
    links = replaced(con)
    answered = {e: r for r, got in found.items() for e in later(links, got["eu_id"])}
    table = []

    def hit(rule, act, row_id, eu_id, evidence, other=None):
        table.append({"rule": rule, "act": act, "row_id": row_id, "eu_id": eu_id,
                      "evidence": evidence, "other": other})  # fmt: skip

    for eu_id, cites in citations(con, version).items():
        for act, why in act_dates(cites, journal).items():
            hit("act date", act, answered.get(eu_id), eu_id, why)
        for number, why in references(cites).items():
            hit("reference", number, answered.get(eu_id), eu_id, why)
    for r, why in listing_dates(found, records, history, printed_dates(con)).items():
        hit("listing date", rows[r]["act"], r, found[r]["eu_id"], why)
    for r, why in kinds(rows, found).items():
        eu_id = found[r]["eu_id"]
        hit("kind", rows[r]["act"], r, eu_id, f"{why}; {now(later(links, eu_id), newest, records)}")
    for a, b, (numbers, names, births) in duplicates(newest, records):
        why = (
            f"may be the same party as {b}: {numbers} shared long numbers, {names} equal names, "
            f"{births} equal birth dates"
        )
        hit("duplicate", contents[newest[a]], answered.get(a) or answered.get(b), a, why, b)
    order = list(RULES)
    return sorted(
        table, key=lambda h: (order.index(h["rule"]), h["act"] or "", h["row_id"] or "", h["eu_id"])
    )


# --- identifying details per act ----------------------------------------------------------------

DETAILS = ("birth date", "alias", "tax or registration number")
DETAIL_COLUMNS = (
    "act", "detail", "listings", "published", "arrived_listings", "arrived", "lost", "gained",
    "differs", "as_of",
)  # fmt: skip
TAX_IDS = ("regnumber", "fiscalcode", "taxid", "euvat")  # the list's identificationTypeCode
LABEL = re.compile(
    r"\btax(?:payer)?\b|\bfiscal\b|\bregist\w*\W+(?:\w+\W+){0,3}?(?:number|no\b|code)", re.I
)
ACRONYM = re.compile(r"\b(?:TIN|INN|VAT|OGRN|OGRNIP|BIN|CR)\b")
DOTTED = re.compile(r"\bD\.\s?O\.\s?B\b\.?\D{0,15}(\d{1,2})\.(\d{1,2})\.(\d{4})")  # annexes only
ALIAS = re.compile(r"\ba\.k\.a\b|\balias(?:es)?\b|\balso known as\b", re.I)
ALIAS_LINE = re.compile(rf"^\W*(?:{ALIAS.pattern}|formerly\b|other names?\b)", re.I)
TRANSLATED = {  # the EU's languages but English: the list translates a company's legal form
    *("BG", "CS", "DA", "DE", "EL", "ES", "ET", "FI", "FR", "GA", "HR", "HU"),
    *("IT", "LT", "LV", "MT", "NL", "PL", "PT", "RO", "SK", "SL", "SV"),
}


def latin(name: str) -> bool:
    """A name written in Latin letters only: another script is the same name, not an alias."""
    return all("LATIN" in unicodedata.name(c, "") for c in name if c.isalpha())


def numbered(line: str) -> bool:
    """A line of an annex row that labels a tax or registration number, with a digit after it.
    A line that names an IMO number is about a ship, whatever its label."""
    if re.search(r"\bIMO\b", line):
        return False
    labels = [*LABEL.finditer(line), *ACRONYM.finditer(line)]
    return any(re.search(r"\d", line[m.end() :]) for m in labels)


def row_births(fields: list[tuple[str, str]]) -> set[str]:
    """The full birth dates an annex row gives (YYYY-MM-DD), as the reader found them or written
    D.O.B., which the reader misses."""
    found = {value for field, value in fields if field == "birth"}
    for field, value in fields:
        if field in ("details", "text"):
            found |= {f"{y}-{int(m):02d}-{int(d):02d}" for d, m, y in DOTTED.findall(value)}
    return found


def record_births(fields: list[tuple[str, str, str, str]]) -> set[str]:
    """The full birth dates of a list record, from its fields (element, item, field, value)."""
    return {value for element, _, field, value in fields if element == field == "birthdate"}


def row_details(fields: list[tuple[str, str]]) -> set[str]:
    """The DETAILS an annex row gives as published, from its fields (field, value).

    A full birth date (day, month and year), as the reader found it or written D.O.B.; an alias:
    two Latin names with other words, or a line of details that opens with an alias label
    (ALIAS; in a table without columns, the label anywhere), since a line about a company the
    party runs may give that company's a.k.a.; a tax or registration number: a line of details
    that labels one (LABEL, ACRONYM) and gives digits after the label.
    """
    names = {
        arrival.words(part)
        for field, value in fields
        if field == "name"
        for part in arrival.parts(value)
        if latin(part) and arrival.words(part)
    }
    lines = [value for field, value in fields if field in ("details", "text")]
    found = {"birth date"} if row_births(fields) else set()
    texts = [value for field, value in fields if field == "text"]
    labelled = any(ALIAS_LINE.search(line) for line in lines) or any(ALIAS.search(t) for t in texts)
    if len(names) > 1 or labelled:
        found.add("alias")
    if any(numbered(line) for line in lines):
        found.add("tax or registration number")
    return found


def record_details(fields: list[tuple[str, str, str, str]]) -> set[str]:
    """The DETAILS a list record gives, from its fields (element, item, field, value).

    A full birth date; an alias: two Latin names with other words, leaving out names in another
    EU language than English (TRANSLATED); a tax or registration number: an identification of a
    type in TAX_IDS, or of any type with a remark that labels one (LABEL, ACRONYM).
    """
    items = defaultdict(dict)
    for element, item, field, value in fields:
        items[element, item][field] = value
    names = {
        arrival.words(item["wholeName"])
        for (element, _), item in items.items()
        if element == "nameAlias" and item.get("nameLanguage") not in TRANSLATED
        and latin(item["wholeName"]) and arrival.words(item["wholeName"])
    }  # fmt: skip
    found = {"birth date"} if record_births(fields) else set()
    if len(names) > 1:
        found.add("alias")
    remarks = defaultdict(str)
    for element, item, _, value in fields:
        if element == "identification/remark":
            remarks[item] += " " + value
    if any(
        element == "identification"
        and (item.get("identificationTypeCode") in TAX_IDS or LABEL.search(remarks[i])
             or ACRONYM.search(remarks[i]))
        for (element, i), item in items.items()
    ):  # fmt: skip
        found.add("tax or registration number")
    return found


def details(con: duckdb.DuckDBPyConnection, measured: tuple) -> list[dict]:
    """Per act and detail: the awaited new listings (people only, for a birth date), how many
    give it as published, how many arrived and give it as arrived, and how many of those lost
    it on the way or gained it. For a birth date, `differs` counts the arrived listings whose
    act and record both give one, but no date in common; other details aren't compared by
    value (None). Awaited rows are those of `arrival.acts`."""
    rows, _, history, found, listed = measured
    awaited = [
        r for r, row in rows.items()
        if arrival.new_listing(row) and (r in found or listed.get(r, ("",))[0] != "listed")
    ]  # fmt: skip
    annex = defaultdict(list)
    for r, field, value in con.execute("SELECT row_id, field, value FROM annex_field").fetchall():
        annex[r].append((field, value))
    contents = {version: present for version, _, present in history}
    at_arrival = {
        r: contents[found[r]["version"]][found[r]["eu_id"]] for r in awaited if r in found
    }
    record = defaultdict(list)
    for cid, *field in con.execute(
        """SELECT content_id, element, item_id, field, value FROM record_field
        WHERE (element, field) IN (('nameAlias', 'wholeName'), ('nameAlias', 'nameLanguage'),
            ('birthdate', 'birthdate'), ('identification', 'identificationTypeCode'),
            ('identification/remark', 'text'))"""
    ).fetchall():
        record[cid].append(tuple(field))
    day = {rows[r]["act"]: rows[r]["published"] for r in awaited}
    table = []
    for act in sorted(day, key=lambda a: (day[a], a)):
        mine = [r for r in awaited if rows[r]["act"] == act]
        given = {r: row_details(annex[r]) for r in mine}
        got = {r: record_details(record[at_arrival[r]]) for r in mine if r in at_arrival}
        for detail in DETAILS:
            these = [r for r in mine if detail != "birth date" or rows[r]["section"] == "person"]
            came = [r for r in these if r in got]
            table.append({
                "act": act, "detail": detail, "listings": len(these),
                "published": sum(detail in given[r] for r in these),
                "arrived_listings": len(came), "arrived": sum(detail in got[r] for r in came),
                "lost": sum(detail in given[r] and detail not in got[r] for r in came),
                "gained": sum(detail in got[r] and detail not in given[r] for r in came),
                "differs": sum(
                    differs(annex[r], record[at_arrival[r]]) for r in came
                ) if detail == "birth date" else None,
            })  # fmt: skip
    return table


def differs(row: list[tuple[str, str]], record: list[tuple[str, str, str, str]]) -> bool:
    """Do an annex row and a list record both give a full birth date, but none in common?"""
    given, got = row_births(row), record_births(record)
    return bool(given and got and not given & got)


# --- each rule across all saved versions --------------------------------------------------------

HISTORY_COLUMNS = ("version", "day", "rule", "hits", "new", "gone", "standing", "as_of")


def ident(hit: dict) -> tuple[str, str, str, str]:
    """A hit across versions: the rule, the act (none for a pair), the record and the other."""
    act = "" if hit["rule"] == "duplicate" else hit["act"] or ""
    return hit["rule"], act, hit["eu_id"], hit.get("other") or ""


def standing(hit: dict, present: dict, measured: tuple, links: dict, printed: dict) -> bool:
    """Does the hit still stand in a version (`present`: EU ID: content)? A hit on the version's
    own records (act date, reference, duplicate) always does. A hit on an arrival (kind, listing
    date) does while its record, or an ID that replaced it, has that kind or date there."""
    rows, records = measured[0], measured[1]
    if hit["rule"] not in ("kind", "listing date"):
        return True
    there = [records[present[e]] for e in sorted(later(links, hit["eu_id"]) & present.keys())]
    row = rows[hit["row_id"]]
    if hit["rule"] == "kind":
        return any(record["kind"] != SECTION[row["section"]] for record in there)
    return any(r["date"] is not None and r["date"] not in printed[hit["row_id"]] for r in there)


def history(con: duckdb.DuckDBPyConnection, measured: tuple) -> list[dict]:
    """Per saved version and rule: its hits (`hits` for that version), those new since the
    version before, those gone since, and how many still stand in it (`standing`)."""
    links, printed = replaced(con), printed_dates(con)
    table, before = [], set()
    for version, day, present in measured[2]:
        mine = hits(con, measured, version)
        for rule in RULES:
            now_ = {ident(h) for h in mine if h["rule"] == rule}
            then = {k for k in before if k[0] == rule}
            table.append({
                "version": version, "day": day, "rule": rule, "hits": len(now_),
                "new": len(now_ - then), "gone": len(then - now_),
                "standing": sum(
                    standing(h, present, measured, links, printed)
                    for h in mine if h["rule"] == rule
                ),
            })  # fmt: skip
        before = {ident(h) for h in mine}
    return table


def standing_now(con: duckdb.DuckDBPyConnection, measured: tuple | None = None) -> set:
    """The hits of the newest version that still stand in it, as `key`s (the page shows what
    stands apart from what arrived wrong)."""
    measured = measured or arrival.measure(con)
    present, links, printed = measured[2][-1][2], replaced(con), printed_dates(con)
    return {key(h) for h in hits(con, measured) if standing(h, present, measured, links, printed)}


def key(hit: dict) -> tuple[str, str, str]:
    return hit["rule"], hit["act"] or "", hit["eu_id"]


def sample(table: list[dict], seed: int = SEED) -> list[dict]:
    """Per rule, SAMPLE hits to check by hand, drawn with a fixed seed, or all if fewer."""
    drawn = []
    for rule in RULES:
        mine = [h for h in table if h["rule"] == rule]
        drawn += sorted(
            random.Random(f"{seed} {rule}").sample(mine, min(SAMPLE, len(mine))), key=key
        )
    return drawn


def checked(path: Path = CHECKED) -> dict[tuple[str, str, str], str]:
    """The verdicts of the check by hand: (rule, act, EU ID): real or not real."""
    if not path.exists():
        return {}
    with path.open() as handle:
        return {(c["rule"], c["act"], c["eu_id"]): c["verdict"] for c in csv.DictReader(handle)}


def write(table: list[dict], as_of: date, path: Path = CSV, verdicts: dict | None = None) -> None:
    """One line per hit: fixed words, act numbers, row IDs, EU IDs, dates and counts. `checked` is
    the verdict by hand for a drawn hit, or "no": then the hit is only possibly wrong."""
    verdicts = checked() if verdicts is None else verdicts
    lines = [h | {"checked": verdicts.get(key(h), "no")} for h in table]
    write_table(lines, COLUMNS, as_of, path)


def write_table(table: list[dict], columns: tuple, as_of: date, path: Path) -> None:
    """One line per dict, the columns in order, with `as_of`; None is written empty."""
    with path.open("w", newline="") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(columns)
        for line in table:
            line = line | {"as_of": as_of}
            out.writerow(["" if line[c] is None else line[c] for c in columns])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=("build", "check", "sample"), default="build")
    args = parser.parse_args()
    with duckdb.connect(str(DB), read_only=True) as con:
        measured, as_of = arrival.measure(con), arrival.last_day(con)
        table = hits(con, measured)
        if args.command != "sample":
            per_act, per_version = details(con, measured), history(con, measured)
    if args.command == "sample":
        for h in sample(table):
            print(h["rule"], h["act"], h["row_id"] or "-", h["eu_id"], sep=" | ")
        return 0
    files = (
        (CSV, lambda path: write(table, as_of, path)),
        (DETAILS_CSV, lambda path: write_table(per_act, DETAIL_COLUMNS, as_of, path)),
        (HISTORY, lambda path: write_table(per_version, HISTORY_COLUMNS, as_of, path)),
    )
    if args.command == "check":
        stale = []
        for path, writer in files:
            fresh = path.with_suffix(".new.csv")
            writer(fresh)
            if not path.exists() or fresh.read_text() != path.read_text():
                stale.append(path.name)
            fresh.unlink()
        print(f"out of date: {', '.join(stale)}" if stale else "the quality files are current")
        return 1 if stale else 0
    for path, writer in files:
        writer(path)
    for rule in RULES:
        mine = [h for h in table if h["rule"] == rule]
        print(f"{rule}: {len(mine)} hits, {len({h['act'] for h in mine})} acts")
    for detail in DETAILS:
        mine = [d for d in per_act if d["detail"] == detail]
        total = {c: sum(d[c] for d in mine) for c in ("listings", "published", "arrived_listings",
                                                       "arrived", "lost", "gained")}  # fmt: skip
        compared = [d["differs"] for d in mine if d["differs"] is not None]
        differ = sum(compared) if compared else "not compared"
        print(f"{detail}: published {total['published']} of {total['listings']}, arrived "
              f"{total['arrived']} of {total['arrived_listings']}, lost {total['lost']}, "
              f"gained {total['gained']}, differs {differ}")  # fmt: skip
    print(f"versions: {len(per_version) // len(RULES)}, hits gone along the way: "
          f"{sum(v['gone'] for v in per_version)}")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
