"""Changes between list versions, noise, history and lookup, on small invented lists."""

import json
from datetime import date

import duckdb
import pytest
from test_database import EXPORT, save

from sanctions_lag import changes, database


def person(eu_id, logical, names, number="", act="2026/1", extra=""):
    """An invented record. `names` is a list of (logicalId, name)."""
    aliases = "".join(f'<nameAlias logicalId="{i}" wholeName="{n}"/>' for i, n in names)
    number = f'<identification logicalId="{logical}9" number="{number}"/>' if number else ""
    return (
        f'<sanctionEntity euReferenceNumber="{eu_id}" logicalId="{logical}" '
        f'designationDate="2026-05-01"><regulation logicalId="{logical}1" programme="UKR" '
        f'numberTitle="{act} (OJ L)"/><subjectType code="person"/>{aliases}{number}{extra}'
        "</sanctionEntity>"
    )


FIRST = [
    person("EU.1", "10", [("11", "Invented Person One"), ("12", "Other Alias")], "1234567890"),
    person("EU.2", "20", [("21", "Invented Person Two")]),
    person("EU.3", "30", [("31", "Invented Person Three")], "5555555555"),
    person("EU.4", "40", [("41", "Invented Person Four")]),
]
SECOND = [
    # The same names under new logicalIds and in another order: noise only.
    person("EU.1", "10", [("13", "Other Alias"), ("14", "Invented Person One")], "1234567890"),
    # A real change, and a change of case and punctuation only.
    person("EU.2", "20", [("21", "Invented Person Too")], extra="<remark>x</remark>"),
    # EU.3 comes back under a new ID with the same number.
    person("EU.7", "70", [("71", "Invented Person Three")], "5555555555"),
    person("EU.5", "50", [("51", "Invented Person Five")]),
]
THIRD = [
    *SECOND[:3],
    person("EU.5", "50", [("51", "INVENTED person-five")]),
    person("EU.6", "60", [("61", "Five Person Invented")]),
]
DAYS = {"2026-05-02": FIRST, "2026-05-03": FIRST, "2026-05-09": SECOND, "2026-05-11": THIRD}


@pytest.fixture
def db(tmp_path):
    manifest = []
    for number, (day, records) in enumerate(DAYS.items()):
        when = (
            f"{day}T10:00:{number:02d}+02:00"
            if records is not FIRST
            else "2026-05-02T10:00:00+02:00"
        )
        save(tmp_path, day, "eu_fsf", EXPORT.format(when=when, body="".join(records)), manifest)
    (tmp_path / "manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in manifest))
    (tmp_path / "acts.json").write_text(json.dumps({"checked": "x", "acts": {}, "texts": {}}))
    path = tmp_path / "work" / "test.duckdb"
    database.build(path, tmp_path)
    with duckdb.connect(str(path), read_only=True) as con:
        yield con


def records(found):
    return sorted({(kind, eu_id, new_id) for kind, eu_id, new_id, *_ in found})


# --- noise (P3.2) -------------------------------------------------------------------------------


def test_moved_items_spelling_and_word_order_are_noise_and_the_rest_is_real():
    rows = [
        ("nameAlias", "11", 1, "wholeName", "Invented One", None),
        ("nameAlias", "14", 1, "wholeName", None, "Invented One"),
        ("nameAlias", "12", 1, "wholeName", "Second Alias", "SECOND-alias"),
        ("nameAlias", "15", 1, "wholeName", "Third Invented Name", "Name Third Invented"),
        ("remark", "1", 1, "text", "old remark", "new remark"),
        ("address", "16", 1, "city", None, "Invented One"),  # same value, another element
    ]
    assert changes.noise(rows) == ["moved", "moved", "spelling", "word order", "real", "real"]


def test_a_row_is_noise_only_if_both_its_values_are_found_again():
    rows = [
        ("nameAlias", "11", 1, "wholeName", "Invented One", "Invented Two"),
        ("nameAlias", "12", 1, "wholeName", None, "Invented One"),
    ]
    assert changes.noise(rows) == ["real", "moved"]


def test_a_single_word_never_counts_as_word_order():
    rows = [("remark", "1", 1, "text", "abc", None), ("remark", "2", 1, "text", None, "cab")]
    assert changes.noise(rows) == ["real", "real"]


# --- changes (P3.1) and the check ---------------------------------------------------------------


def test_changes_name_every_record_and_field(db):
    one, two, three = changes.versions(db)
    found = changes.changes(db, one, two)
    assert records(found) == [
        ("added", "EU.5", None),
        ("changed", "EU.1", None),
        ("changed", "EU.2", None),
        ("reissued", "EU.3", "EU.7"),
        ("removed", "EU.4", None),
    ]
    by_record = {}
    for _, eu_id, _, element, _, _, field, old, new, label in found:
        by_record.setdefault(eu_id, []).append((element, field, old, new, label))
    assert {label for *_, label in by_record["EU.1"]} == {"moved"}
    assert (
        "nameAlias",
        "wholeName",
        "Invented Person Two",
        "Invented Person Too",
        "real",
    ) in by_record["EU.2"]
    assert ("remark", "text", None, "x", "real") in by_record["EU.2"]
    assert changes.summary(found) == {
        "added": 1, "removed": 1, "reissued": 1, "changed": 1, "noise only": 1
    }  # fmt: skip
    later = changes.changes(db, two, three)
    assert {label for k, i, *_, label in later if i == "EU.5"} == {"spelling"}
    assert records(later) == [("added", "EU.6", None), ("changed", "EU.5", None)]


def test_applying_the_changes_gives_the_next_version(db):
    lines, problems = changes.check(db)
    assert problems == [] and len(lines) == 3


def test_the_check_fails_when_a_change_is_missing_or_wrong(db, monkeypatch):
    one, two, _ = changes.versions(db)
    cache = {}
    before, after = changes.state(db, one, cache), changes.state(db, two, cache)
    found = changes.changes(db, one, two)
    assert changes.apply(before, found, after) == []
    lost = [r for r in found if not (r[1] == "EU.2" and r[3] == "remark")]
    assert any("records differ" in p for p in changes.apply(before, lost, after))
    wrong = [(*r[:7], "not the old value", *r[8:]) if r[3] == "remark" else r for r in found]
    assert any("wasn't the old value" in p for p in changes.apply(before, wrong, after))
    without_removed = [r for r in found if r[0] != "removed"]
    assert changes.apply(before, without_removed, after) == ["1 records differ, the first EU.4"]
    monkeypatch.setattr(changes, "FIELDS", changes.FIELDS.replace("IS DISTINCT FROM", "<>"))
    assert changes.check(db)[1]  # a query that misses fields that appear or go is caught


# --- history (P3.3) and lookup (P3.4) -----------------------------------------------------------


def test_history_gives_first_seen_last_changed_and_gone(db):
    rows = db.execute(
        "SELECT eu_id, listing_id, first_seen::VARCHAR, last_changed::VARCHAR, last_seen::VARCHAR, "
        "gone::VARCHAR, contents FROM record_history ORDER BY eu_id"
    ).fetchall()
    assert rows == [
        ("EU.1", "EU.1", "2026-05-02", "2026-05-09", "2026-05-11", None, 2),
        ("EU.2", "EU.2", "2026-05-02", "2026-05-09", "2026-05-11", None, 2),
        ("EU.3", "EU.3", "2026-05-02", None, "2026-05-03", "2026-05-09", 1),
        ("EU.4", "EU.4", "2026-05-02", None, "2026-05-03", "2026-05-09", 1),
        ("EU.5", "EU.5", "2026-05-09", "2026-05-11", "2026-05-11", None, 2),
        ("EU.6", "EU.6", "2026-05-11", None, "2026-05-11", None, 1),
        ("EU.7", "EU.3", "2026-05-09", None, "2026-05-11", None, 1),
    ]


def test_lookup_gives_the_file_and_says_when_no_version_was_saved(db):
    found = changes.lookup(db, "EU.3", date(2026, 5, 3))
    assert found[0] == "EU.3 was in the list on 2026-05-03."
    assert found[1].startswith("File: SHA-1 ") and "generated 2026-05-02T10:00:00+02:00" in found[1]
    assert found[-1].startswith(
        "EU.3 became EU.7 (reissued, on number) in the version of 2026-05-09"
    )
    later = changes.lookup(db, "EU.3", date(2026, 5, 9))
    assert later[0] == "EU.3 was not in the list on 2026-05-09."
    assert "Its listing was there under another ID: EU.7." in later
    gap = changes.lookup(db, "EU.6", date(2026, 5, 10))
    assert (
        gap[0]
        == "No version was saved for 2026-05-10, so we cannot tell what the list held that day."
    )
    assert "  EU.6 was not in the list on 2026-05-09." in gap
    assert "  EU.6 was in the list on 2026-05-11." in gap
    assert (
        changes.lookup(db, "EU.99", date(2026, 5, 9))[0]
        == "EU.99 is in none of the saved versions."
    )
    outside = changes.lookup(db, "EU.1", date(2026, 4, 1))
    assert outside[0].startswith("No version was saved for 2026-04-01")
    assert not any("Invented" in line for line in found + later + gap + outside)
