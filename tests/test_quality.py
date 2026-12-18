"""Quality rules (Phase 6), each on small invented records, rows and citations."""

import csv
import gzip
import re
from datetime import date
from pathlib import Path

import pytest

from sanctions_lag import arrival, quality

ROOT = Path(__file__).resolve().parents[1]


def cite(number, published=None, in_force=None, url=""):
    return {"number": number, "published": published, "in_force": in_force, "url": url}


def record(names, numbers=(), births=(), programme="UKR", kind="person", day=None):
    spelled = {w for n in names for w in arrival.spellings(n)}
    return {"names": spelled, "numbers": set(numbers), "births": set(births),
            "programme": programme, "kind": kind, "date": day}  # fmt: skip


def test_named_and_linked_acts():
    assert quality.named("2026/2292 (OJ L202602292)") == ["2026/2292"]
    assert quality.named("881/2002 (OJ L139)") == ["2002/881"]
    assert quality.named("2016/1984 (OJ L305)") == ["2016/1984", "1984/2016"]
    assert quality.named("2024//1172 (OJ L19042024)") == ["2024/1172"]
    assert quality.named("UNSC 20260225") == []
    url = "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri="
    assert quality.linked(cite("x", url=url + "CELEX:32022R1529")) == "2022/1529"
    assert quality.linked(cite("x", url=url + "OJ:L_202601845")) == "2026/1845"
    assert quality.linked(cite("2026/12 (OJ L202600012)", url="https://x/OJ:L:2026:12:1:2")) == (
        "2026/12"
    )
    assert quality.linked(cite("2023/1 corr", url=url + "OJ:L_202390164")) is None  # correction
    assert quality.linked(cite("2014/269 (OJ L78)", url="https://x/OJ:L:2014:078:0006")) is None


def test_reference_names_another_act():
    url = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=OJ:L_202500611"
    assert quality.references([cite("2005/611 (OJ L202500611)", url=url)]) == {
        "2005/611": "cited as 2005/611, its link names 2025/611"
    }
    assert quality.references([cite("2025/611 (OJ L202500611)", url=url)]) == {}
    celex = "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32016R1984"
    assert quality.references([cite("2016/1984 (OJ L305)", url=celex)]) == {}
    # A link to an issue and page names no act: no hit, whatever the number.
    assert quality.references([cite("2016/1984", url="https://x/OJ:L:2016:305:0001")]) == {}


def test_act_date_differs_from_the_official_journal():
    journal = {"2026/2292": (date(2026, 10, 12), date(2026, 10, 12))}
    wrong = [cite("2026/2292 (OJ L202602292)", "2026-06-15", "2026-06-15")]
    assert quality.act_dates(wrong, journal) == {
        "2026/2292": "list: published 2026-06-15, in force 2026-06-15; Official Journal: "
        "published 2026-10-12, in force 2026-10-12"
    }
    right = [cite("2026/2292 (OJ L202602292)", "2026-10-12", "2026-10-12")]
    # A summary that leaves out the entry into force isn't wrong.
    assert (
        quality.act_dates([*right, cite("2026/2292 (OJ L202602292)", "2026-10-12")], journal) == {}
    )
    # An act we don't track: only a date before the year of its number is a hit.
    early = cite("2018/1231 (OJ L231/11)", "2017-09-14", url="x?uri=CELEX:32018R1231")
    assert quality.act_dates([early], journal) == {
        "2018/1231": "list: published 2017-09-14, before the year of its number"
    }
    assert quality.act_dates([cite("2018/1231 (OJ L231)", "2018-09-17")], journal) == {}
    # "2018/2005" is number 2018 of 2005 in the old form; it can't be placed, so no hit.
    assert quality.act_dates([cite("2018/2005 (OJ L320)", "2005-12-10")], journal) == {}


def test_duplicates_need_the_evidence_of_already_listed():
    two = ["1111111111", "2222222222"]
    newest = {"EU.1": "c1", "EU.2": "c2", "EU.3": "c3", "EU.4": "c4", "EU.5": "c5", "EU.6": "c6"}
    records = {
        "c1": record(["Invented Trading Company"], two),
        "c2": record(["Other Name Entirely"], two),  # two shared numbers: a hit
        "c3": record(["Ivan Invented"], births=["1970-01-02"]),
        "c4": record(["Ivan Invented"], births=["1970-01-02"]),  # equal name and birth date: a hit
        "c5": record(["Ivan Invented"], births=["1980-03-04"]),  # equal name only: "possibly"
        "c6": record(["Invented Trading Company"], two[:1], programme="RUS"),  # other programme
        "c7": record(["Ivan Owner"], two),  # a person whose record names the company: other kind
    }
    for c in ("c1", "c2", "c6"):
        records[c]["kind"] = "enterprise"
    newest["EU.7"] = "c7"
    found = quality.duplicates(newest, records)
    assert [(a, b) for a, b, _ in found] == [("EU.1", "EU.2"), ("EU.3", "EU.4")]
    assert found[0][2] == (2, 0, 0) and found[1][2] == (0, 1, 1)
    # One shared number and nothing else is only "possibly": no hit.
    records["c2"] = record(["Other Name Entirely"], two[:1])
    assert [(a, b) for a, b, _ in quality.duplicates(newest, records)] == [("EU.3", "EU.4")]


def test_kind_and_listing_date_of_arrived_rows():
    rows = {"r1": {"section": "entity"}, "r2": {"section": "person"}, "r3": {"section": "entity"}}
    day = date(2026, 12, 7)
    found = {
        "r1": {"kind": "person", "day": day, "version": "v", "eu_id": "EU.1", "seen_before": False},
        "r2": {"kind": "person", "day": day, "version": "v", "eu_id": "EU.2", "seen_before": False},
        "r3": {"kind": "enterprise", "day": day, "version": "v", "eu_id": "EU.3",
               "seen_before": True},
    }  # fmt: skip
    assert quality.kinds(rows, found) == {
        "r1": "a row of the section entity arrived as person on 2026-12-07"
    }
    records = {
        "c1": record(["A B"], day=date(2026, 6, 9)),
        "c2": record(["C D"], day=date(2026, 7, 23)),
        "c3": record(["E F"], day=date(2026, 3, 26)),
    }
    history = [("v", day, {"EU.1": "c1", "EU.2": "c2", "EU.3": "c3"})]
    listed = {r: {date(2026, 7, 23)} for r in rows}
    # r2 agrees; r3 was in the list before the act, as UN listings can be: no hit.
    assert quality.listing_dates(found, records, history, listed) == {
        "r1": "designation date 2026-06-09; the row's date of listing 2026-07-23"
    }
    assert quality.listing_dates(found, records, history, {}) == {}


def test_later_follows_reissued_and_split_ids():
    links = {"EU.1": ["EU.2"], "EU.2": ["EU.3", "EU.4"]}
    assert quality.later(links, "EU.1") == {"EU.1", "EU.2", "EU.3", "EU.4"}
    newest = {"EU.3": "c3", "EU.4": "c4"}
    records = {"c3": record(["A B"], kind="enterprise"), "c4": record(["A B"], kind="enterprise")}
    assert quality.now({"EU.1", "EU.3", "EU.4"}, newest, records) == (
        "enterprise as EU.3, enterprise as EU.4 now"
    )
    assert quality.now({"EU.1"}, newest, records) == "not in the newest version"


def test_details_of_an_annex_row_as_published():
    """P6.4: a full birth date, an alias and a tax or registration number, from invented rows."""
    row = [
        ("name", "Ivan Inventov"),
        ("name", "Russian: Иван Инвентов"),  # another script is no alias
        ("details", "DOB: 1970"),  # a year is no full birth date
        ("details", "Passport number: 1234567890"),  # a passport is no tax number
        ("details", "Function: director of Invented LLC (a.k.a. Other Invented)"),  # not his
    ]
    assert quality.row_details(row) == set()
    assert quality.row_details([*row, ("birth", "1970-01-02")]) == {"birth date"}
    assert quality.row_details([*row, ("details", "D.O.B.: 2.1.1970")]) == {"birth date"}
    assert quality.row_details([("name", "Ivan Inventov a.k.a. Jan Inventov")]) == {"alias"}
    assert quality.row_details([("name", "Ivan INVENTOV"), ("name", "INVENTOV, Ivan")]) == set()
    assert quality.row_details([("details", "Alias: “Inventor”")]) == {"alias"}
    assert quality.row_details([("text", "Ivan Inventov (alias: Jan), born 1970")]) == {"alias"}
    for line in ("Tax Identification Number: 123456789012", "INN: 1234567890",
                 "Registration number (OGRN): 1234567890123", "Taxpayer number: 12345",
                 "State registration number: 1234567"):  # fmt: skip
        assert quality.row_details([("details", line)]) == {"tax or registration number"}, line
    for line in ("Place of registration: Invented City, 123456", "Registration number: 9876543 "
                 "(IMO-number)", "Date of registration: 1.2.2003", "INN: not known"):  # fmt: skip
        assert quality.row_details([("details", line)]) == set(), line


def test_details_of_a_list_record():
    def name(item, whole, language=None):
        found = [("nameAlias", item, "wholeName", whole)]
        return found + ([("nameAlias", item, "nameLanguage", language)] if language else [])

    def ident(item, code, remark=None):
        found = [("identification", item, "identificationTypeCode", code)]
        return found + ([("identification/remark", item, "text", remark)] if remark else [])

    one = name("1", "Invented Trading Company", "EN") + name("2", "Изобретённая", "RU")
    translated = name("3", "Societate Invented Trading", "RO")  # the legal form translated
    assert quality.record_details(one + translated) == set()
    assert quality.record_details(one + name("4", "Invented Trade House")) == {"alias"}
    assert quality.record_details(one + name("5", "Invented Trading", "RU")) == {"alias"}
    born = [("birthdate", "7", "birthdate", "1970-01-02")]
    assert quality.record_details(born + [("birthdate", "8", "year", "1971")]) == {"birth date"}
    assert quality.record_details([("birthdate", "8", "year", "1971")]) == set()
    tax = {"tax or registration number"}
    assert quality.record_details(ident("9", "taxid")) == tax
    assert quality.record_details(ident("9", "regnumber")) == tax
    assert quality.record_details(ident("9", "other", "OGRN")) == tax
    assert quality.record_details(ident("9", "other", "Tax Identification Number")) == tax
    assert quality.record_details(ident("9", "other", "ID number") + ident("10", "passport")) == (
        set()
    )


def test_an_arrived_birth_date_is_compared_by_value():
    """B6: a record whose full birth date isn't the act's differs, even though both give one."""
    row = [("birth", "1970-01-02"), ("details", "Passport number: 1234567890")]
    dotted = [("details", "D.O.B.: 2.1.1970")]  # the same date, written as the reader misses it
    assert quality.row_births(row) == quality.row_births(dotted) == {"1970-01-02"}

    def record(*days):
        return [("birthdate", str(n), "birthdate", day) for n, day in enumerate(days)]

    assert not quality.differs(row, record("1970-01-02"))
    assert not quality.differs(dotted, record("1970-01-02", "1971-01-02"))  # one in common
    assert quality.differs(row, record("1990-01-02"))  # another decade
    assert quality.differs(dotted, record("1970-02-01"))  # day and month swapped
    assert not quality.differs(row, [("birthdate", "1", "year", "1990")])  # a year: not full
    assert not quality.differs([("details", "DOB: 1970")], record("1990-01-02"))
    assert not quality.differs(row, [])  # lost, not different


def test_a_hit_stands_while_its_record_keeps_the_wrong_kind_or_date():
    """P6.5: a hit on an arrival stands in a version while the record, or an ID that replaced
    it, still has the kind or date the hit describes."""
    rows = {"r1": {"section": "entity"}, "r2": {"section": "person"}}
    records = {
        "c1": record(["A B"], kind="person"),
        "c2": record(["A B"], kind="enterprise"),
        "c3": record(["C D"], day=date(2026, 6, 9)),
        "c4": record(["C D"], day=None),
    }
    measured = (rows, records)
    links = {"EU.1": ["EU.2"]}
    printed = {"r2": {date(2026, 7, 23)}}
    kind = {"rule": "kind", "row_id": "r1", "eu_id": "EU.1"}
    assert quality.standing(kind, {"EU.1": "c1"}, measured, links, printed)
    assert not quality.standing(kind, {"EU.2": "c2"}, measured, links, printed)  # fixed
    assert not quality.standing(kind, {}, measured, links, printed)  # gone
    day = {"rule": "listing date", "row_id": "r2", "eu_id": "EU.3"}
    assert quality.standing(day, {"EU.3": "c3"}, measured, links, printed)
    assert not quality.standing(day, {"EU.3": "c4"}, measured, links, printed)  # no date now
    cite = {"rule": "act date", "row_id": None, "eu_id": "EU.9"}
    assert quality.standing(cite, {}, measured, links, printed)  # a version's own records
    pair = {"rule": "duplicate", "act": "2026/1", "eu_id": "EU.1", "other": "EU.2"}
    assert quality.ident(pair) == quality.ident(pair | {"act": "2026/2"})  # the pair, not its act


def test_sample_is_fixed_and_takes_all_when_fewer():
    table = [{"rule": "kind", "act": "2026/1", "eu_id": f"EU.{n}"} for n in range(30)]
    table += [{"rule": "reference", "act": "2005/611", "eu_id": "EU.99"}]
    drawn = quality.sample(table)
    assert drawn == quality.sample(table)
    assert sum(h["rule"] == "kind" for h in drawn) == 20
    assert [h["eu_id"] for h in drawn if h["rule"] == "reference"] == ["EU.99"]
    assert drawn != quality.sample(table, seed=1)


def test_quality_csv_holds_fixed_words_ids_dates_and_counts(tmp_path):
    """The published hits: only rules, act numbers, row IDs, EU IDs, verdicts, dates and the
    evidence templates. Shared numbers are counted, never shown."""
    path = ROOT / "data" / "quality.csv"
    if not path.exists():
        pytest.skip("no data/quality.csv yet")
    eu = r"EU\.\d+(?:\.\d+)?"
    day = r"\d{4}-\d\d-\d\d"
    act = r"\d+/\d+"
    days = rf"(?:{day}(?: {day})*|not given)"
    evidence = {
        "act date": rf"list: published {days}, in force {days}; Official Journal: published "
        rf"{day}, in force {day}|list: published {day}(?: {day})*, before the year of its number",
        "listing date": rf"designation date {day}; the row's date of listing {day}(?: {day})*",
        "kind": rf"a row of the section (?:entity|person) arrived as (?:person|enterprise) on "
        rf"{day}; (?:not in the newest version|(?:(?:person|enterprise) as {eu}(?:, )?)+ now)",
        "duplicate": rf"may be the same party as {eu}: \d+ shared long numbers, \d+ equal names, "
        r"\d+ equal birth dates",
        "reference": rf"cited as {act}(?: or {act})?, its link names {act}",
    }
    allowed = {"rule": "|".join(quality.RULES), "act": act, "eu_id": eu,
               "row_id": r"|\d{4}/\d+ [IVXa-z]+ (?:person|entity|entry) \d+[a-z]?",
               "checked": "no|real|not real", "as_of": day}  # fmt: skip
    with path.open() as handle:
        table = list(csv.DictReader(handle))
    assert table and tuple(table[0]) == quality.COLUMNS
    for line in table:
        assert re.fullmatch(evidence[line["rule"]], line["evidence"]), "unexpected evidence"
        for column, pattern in allowed.items():
            assert re.fullmatch(pattern, line[column]), f"{column} holds an unexpected value"
    # A planted value fails the same checks.
    assert not re.fullmatch(evidence["kind"], "a row of the section entity arrived as Ivan")


def test_quality_files_hold_no_list_name():
    """Every full name in the newest saved list, searched in the published hits and verdicts."""
    raw = sorted((ROOT / "data" / "raw").glob("eu_*/*/source.xml.gz"), key=lambda p: p.parent.name)
    files = (quality.CSV, quality.CHECKED, quality.DETAILS_CSV, quality.HISTORY)
    paths = [p for p in files if p.exists()]
    if not raw or not paths:
        pytest.skip("no saved list or no quality file here")
    xml = gzip.decompress(raw[-1].read_bytes()).decode()
    names = {n.casefold() for n in re.findall(r'wholeName="([^"]{4,})"', xml)}
    for path in paths:
        content = path.read_text().casefold()
        assert names and not [n for n in names if n in content], path.name


def test_details_and_history_hold_acts_versions_fixed_words_and_counts():
    """P6.4 and P6.5 files: act numbers, SHA-1s, days, fixed words and counts, nothing else."""
    day, count = r"\d{4}-\d\d-\d\d", r"\d+"
    allowed = {
        quality.DETAILS_CSV: {
            "act": r"\d{4}/\d+",
            "detail": "|".join(quality.DETAILS),
            "differs": r"\d*",
        },
        quality.HISTORY: {"version": "[0-9a-f]{40}", "day": day, "rule": "|".join(quality.RULES)},
    }
    for path, patterns in allowed.items():
        if not path.exists():
            continue
        with path.open() as handle:
            table = list(csv.DictReader(handle))
        columns = quality.DETAIL_COLUMNS if path == quality.DETAILS_CSV else quality.HISTORY_COLUMNS
        assert table and tuple(table[0]) == columns
        for line in table:
            for column in columns:
                pattern = patterns.get(column, day if column == "as_of" else count)
                assert re.fullmatch(pattern, line[column]), f"{path.name} {column}"
            if path == quality.DETAILS_CSV:
                assert int(line["published"]) <= int(line["listings"])
                assert (
                    int(line["arrived"]) <= int(line["arrived_listings"]) <= int(line["listings"])
                )
                assert (line["differs"] != "") == (line["detail"] == "birth date")
            else:
                assert int(line["standing"]) <= int(line["hits"])


def test_quality_check_csv_holds_verdicts_ids_and_counts():
    """The P6.3 verdicts: one per drawn hit, with facts in fixed words, IDs, dates and counts."""
    if not quality.CHECKED.exists():
        pytest.skip("no data/quality-check.csv yet")
    with quality.CHECKED.open() as handle:
        table = list(csv.DictReader(handle))
    assert table and tuple(table[0]) == ("rule", "act", "row_id", "eu_id", "verdict", "facts")
    for line in table:
        assert line["rule"] in quality.RULES and line["verdict"] in (
            "real",
            "not real",
            "cannot tell",
        )
        assert re.fullmatch(r"EU\.\d+(?:\.\d+)?", line["eu_id"])
        assert set(re.findall(r"[^\W\d_]+", line["facts"])) <= FACT_WORDS, "unexpected facts"
    assert not set(re.findall(r"[^\W\d_]+", "text: row under entity; list: Ivan")) <= FACT_WORDS


FACT_WORDS = set(
    [
        "EUR",
        "Lex",
        "Official",
        "R",
        "True",
        "False",
        "a",
        "and",
        "births",
        "citations",
        "consolidated",
        "date",
        "dated",
        "day",
        "differ",
        "enterprise",
        "entity",
        "entries",
        "equal",
        "following",
        "force",
        "hold",
        "in",
        "it",
        "its",
        "links",
        "list",
        "listing",
        "name",
        "names",
        "none",
        "numbers",
        "of",
        "person",
        "publication",
        "published",
        "row",
        "shared",
        "text",
        "that",
        "the",
        "under",
        "before",
        "not",
        "found",
        "saved",
        "no",
        "company",
        "cannot",
        "tell",
    ]
)  # the words of the templates in research/quality_check.py; "R" is from a CELEX number
