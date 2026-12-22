"""The database of docs/tables.md, built from invented list versions and one invented act."""

import gzip
import hashlib
import json
from xml.etree import ElementTree

import duckdb
import pytest
from test_annexes import ADDED, HEAD, p, page, person, table

from sanctions_lag import database

EXPORT = (
    '<export xmlns="http://eu.europa.ec/fpi/fsd/export" generationDate="{when}">{body}</export>'
)


def record(eu_id, logical, name, number="", act="2026/1", date="2026-05-01", kind="person"):
    parts = [
        f'<sanctionEntity euReferenceNumber="{eu_id}" logicalId="{logical}"',
        f' designationDate="{date}" unitedNationId=" ">',
        f'<regulation logicalId="{logical}1" programme="UKR" numberTitle="{act} (OJ L)"/>',
        f'<subjectType code="{kind}"/><nameAlias logicalId="{logical}2" wholeName="{name}"/>',
        f'<identification logicalId="{logical}9" number="{number}"/>' if number else "",
        "</sanctionEntity>",
    ]
    return "".join(parts)


def entity(xml):
    return ElementTree.fromstring(EXPORT.format(when="x", body=xml))[0]


# --- fields and content -------------------------------------------------------------------------


def test_order_and_spaces_do_not_change_the_content():
    one = entity(
        '<sanctionEntity euReferenceNumber="EU.1" logicalId="1"><remark>b</remark>'
        '<remark>a  </remark><nameAlias logicalId="5" wholeName="Invented  Name"/></sanctionEntity>'
    )
    two = entity(
        '<sanctionEntity logicalId="1" euReferenceNumber="EU.1"><nameAlias wholeName=" Invented'
        ' Name" logicalId="5"/><remark>a</remark><remark>b</remark></sanctionEntity>'
    )
    found = database.fields(one)
    assert found == database.fields(two)
    assert database.content_id(found) == database.content_id(database.fields(two))
    assert ("remark", "1", 1, "text", "a") in found and ("remark", "1", 2, "text", "b") in found
    assert ("nameAlias", "5", 1, "wholeName", "Invented Name") in found


def test_a_detail_keeps_the_item_it_belongs_to_and_empty_values_are_left_out():
    found = database.fields(
        entity(
            '<sanctionEntity logicalId="1"><address logicalId="7" city="">'
            '<contactInfo key="PHONE" value="2"/><contactInfo key="EMAIL" value="1"/>'
            "</address></sanctionEntity>"
        )
    )
    assert ("address/contactInfo", "7", 1, "key", "EMAIL") in found
    assert ("address/contactInfo", "7", 2, "value", "2") in found
    assert not any(f == "city" for _, _, _, f, _ in found)


# --- reissued IDs -------------------------------------------------------------------------------


def facts(names, numbers=(), date="2026-05-01", act="2026/1", births=(), programme="UKR"):
    return {
        "programme": programme, "act": act, "date": date, "names": set(names),
        "numbers": set(numbers), "births": set(births),
    }  # fmt: skip


A = facts({"invented one"}, {"1234567890"})


def test_a_new_id_with_the_same_number_continues_the_listing():
    links = database.link([("v1", {"EU.1": A}), ("v2", {"EU.2": A | {"date": None}})])
    assert links == [("EU.1", "EU.2", "reissued", "number", "v2")]


def test_without_a_number_the_name_needs_its_date_or_act_and_a_single_candidate():
    old = facts({"invented one"})
    same_day = facts({"invented one"}, act="2026/9")
    other = facts({"invented one"}, date="2026-06-01", act="2026/9")
    assert database.link([("v1", {"EU.1": old}), ("v2", {"EU.2": same_day})]) == [
        ("EU.1", "EU.2", "reissued", "name and date", "v2")
    ]
    assert database.link([("v1", {"EU.1": old}), ("v2", {"EU.2": other})]) == [
        ("EU.1", "EU.2", "unclear", "nothing else agrees", "v2")
    ]
    two = database.link([("v1", {"EU.1": old}), ("v2", {"EU.2": old, "EU.3": old})])
    assert [t for *_, t, _, _ in two] == ["unclear", "unclear"]


def test_a_birth_date_that_differs_or_another_programme_is_never_the_same_listing():
    old = facts({"invented one"}, births={"1970-01-01"})
    born = facts({"invented one"}, births={"1971-01-01"})
    assert database.link([("v1", {"EU.1": old}), ("v2", {"EU.2": born})])[0][2] == "unclear"
    elsewhere = facts({"invented one"}, programme="IRN")
    assert database.link([("v1", {"EU.1": old}), ("v2", {"EU.2": elsewhere})]) == []


def test_one_record_split_in_two_and_one_coming_back_later():
    versions = [("v1", {"EU.1": A}), ("v2", {}), ("v3", {"EU.2": A, "EU.3": A})]
    assert database.link(versions) == [
        ("EU.1", "EU.2", "reissued", "number", "v3"),
        ("EU.1", "EU.3", "split", "number", "v3"),
    ]
    assert database.link([("v1", {"EU.1": A}), ("v2", {}), ("v3", {"EU.1": A})]) == []


def test_a_copy_that_disappears_is_merged_into_the_record_that_stays():
    versions = [("v1", {"EU.1": A}), ("v2", {"EU.1": A, "EU.2": A}), ("v3", {"EU.1": A})]
    assert database.link(versions) == [("EU.2", "EU.1", "merged", "number", "v3")]


# --- building and checking ----------------------------------------------------------------------


def save(data, day, source, xml, manifest):
    body = xml.encode()
    sha1 = hashlib.sha1(body).hexdigest()
    path = f"raw/{source}/{day}/source.xml.gz"
    (data / path).parent.mkdir(parents=True, exist_ok=True)
    (data / path).write_bytes(gzip.compress(body))
    file = {"name": "source.xml", "sha1": sha1, "path": path}
    manifest.append({"dataset": source, "day": day, "change_key": sha1, "files": [file]})


@pytest.fixture
def data(tmp_path):
    manifest = []
    one = record("EU.1", "10", "Invented Person One", "1234567890")
    two = record("EU.2", "20", "Invented Person Two")
    first = EXPORT.format(when="2026-05-02T10:00:00+02:00", body=one)
    second = EXPORT.format(when="2026-05-09T10:00:00+02:00", body=two + one)
    save(tmp_path, "2026-05-02", "eu_fsf", first, manifest)
    save(tmp_path, "2026-05-03", "eu_fsf", first, manifest)
    save(tmp_path, "2026-05-09", "eu_fsf", first, manifest)
    save(tmp_path, "2026-05-09", "eu_commission", second, manifest)
    (tmp_path / "manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in manifest))

    html = page(
        "Two persons should be added to the list.",
        p(ADDED, "Persons"),
        table(HEAD, person(7, name="Invented Person One"), person(8, name="Invented Person Two")),
    )
    (tmp_path / "raw" / "eurlex").mkdir(parents=True)
    (tmp_path / "raw" / "eurlex" / "32026R0001.html").write_text(html)
    act = {
        "celex": "32026R0001", "title": "x", "signed": "2026-04-30", "published": "2026-05-01",
        "in_force": ["2026-05-01"], "base": ["32014R0269"], "corrections": {},
        "decisions": ["32026D0001"], "decision": "32026D0001", "decision_how": "named in the act",
    }  # fmt: skip
    register = {"checked": "2026-05-09", "acts": {"2026/1": act}, "texts": {}}
    (tmp_path / "acts.json").write_text(json.dumps(register))
    return tmp_path


def query(path, sql):
    with duckdb.connect(str(path), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_build_loads_every_day_version_record_and_row(data):
    path = data / "work" / "test.duckdb"
    database.build(path, data)
    days = query(path, "SELECT day::VARCHAR, source FROM list_day ORDER BY day")
    assert days == [
        ("2026-05-02", "eu_fsf"), ("2026-05-03", "eu_fsf"), ("2026-05-09", "eu_commission")
    ]  # fmt: skip
    assert query(path, "SELECT records FROM list_version ORDER BY generated_at") == [(1,), (2,)]
    # EU.1 is the same in both versions, so it has one content.
    assert query(path, "SELECT count(*), count(DISTINCT content_id) FROM list_record") == [(3, 2)]
    rows = query(path, "SELECT row_id, act, section FROM annex_row ORDER BY row_id")
    assert rows == [
        ("2026/1 I person 7", "2026/1", "person"),
        ("2026/1 I person 8", "2026/1", "person"),
    ]
    assert query(path, "SELECT result, recital_person, checksum IS NOT NULL FROM act") == [
        ("new listings", 2, True)
    ]
    assert database.check(path, data) == []


def test_check_finds_a_broken_table(data):
    path = data / "work" / "test.duckdb"
    database.build(path, data)
    with duckdb.connect(str(path)) as con:
        con.execute("DELETE FROM record_field WHERE field = 'wholeName' AND value LIKE '%Two'")
        con.execute("DELETE FROM annex_field WHERE row_id = '2026/1 I person 8'")
        con.execute("UPDATE act SET recital_person = 3")
    problems = database.check(path, data)
    assert any("records and 1 added rows have no name" in x for x in problems)
    assert any("the names differ from the file" in x for x in problems)
    assert any("rows and fields" in x for x in problems)
    assert any("differ from the recitals" in x for x in problems)
    assert any("second build gives other contents" in x for x in problems)
    assert not any("Invented" in x for x in problems)  # problems never quote a value


def test_rows_with_the_same_name_that_the_act_deletes_elsewhere_are_moved():
    def row(row_id, action, name):
        return {"row_id": row_id, "action": action, "fields": [("name", 1, name, "2026/1")]}

    rows = [
        row("2026/1 Ia person 3 deleted", "deleted", "Invented One"),
        row("2026/1 I person 9", "added", "INVENTED  one"),
        row("2026/1 I person 10", "added", "Invented Two"),
    ]
    assert database.moves(rows) == {"2026/1 I person 9": "2026/1 Ia person 3 deleted"}


def test_a_number_given_up_by_a_correction_is_not_a_missing_act():
    # one act printed 2 to 4, its correction made that 1 to 3, and the next act starts at 5
    assert database.holes_in([1, 2, 3, 5, 6], {2, 3, 4, 5, 6}) == set()
    assert database.holes_in([1, 2, 3, 6], {2, 3, 4, 6}) == {5}
    assert database.holes_in([1, 3], {1, 3}) == {2}
