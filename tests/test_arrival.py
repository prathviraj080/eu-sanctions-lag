"""Arrivals and the status of acts (Phase 4), on small invented lists and acts."""

import csv
import gzip
import re
from datetime import date
from pathlib import Path

import duckdb
import pytest

from sanctions_lag import arrival, database

ROOT = Path(__file__).resolve().parents[1]


def make_db(versions, acts, rows, days=None):
    """An invented database.

    `versions`: (generated, [(eu_id, programme, date, cites, names, numbers)]), oldest first.
    `acts`: (act, published, twin). `rows`: (act, number, names, numbers, moved_from).
    """
    con = duckdb.connect()
    con.execute(database.SCHEMA)
    con.execute("INSERT INTO annex_feed VALUES ('32014R0269', 'I', 'UKR', true, false, 'x')")
    contents = {}
    for n, (generated, records) in enumerate(versions):
        version = f"v{n}"
        con.execute("INSERT INTO list_version VALUES (?, ?, ?)", [version, generated, len(records)])
        for eu_id, programme, day, cites, names, numbers in records:
            cid = f"{eu_id}-{programme}-{day}-{cites}-{names}-{numbers}"
            con.execute("INSERT INTO list_record VALUES (?, ?, ?)", [version, eu_id, cid])
            if cid in contents:
                continue
            contents[cid] = True
            con.execute(
                "INSERT INTO record_content VALUES (?, ?, 'person', ?, ?, ?, NULL)",
                [cid, eu_id, programme, cites, day],
            )
            fields = [("regulation", "1", 1, "numberTitle", f"{cites} (OJ L)")]
            fields += [("nameAlias", f"n{i}", 1, "wholeName", v) for i, v in enumerate(names)]
            fields += [("identification", f"i{i}", 1, "number", v) for i, v in enumerate(numbers)]
            con.executemany(
                "INSERT INTO record_field VALUES (?, ?, ?, ?, ?, ?)", [(cid, *f) for f in fields]
            )
    for day, version in days or [
        (g[:10], f"v{n}") for n, (g, _) in enumerate(versions)
    ]:  # fmt: skip
        con.execute("INSERT INTO list_day VALUES (?, ?, 'eu_fsf')", [day, version])
    for act, published, twin in acts:
        con.execute(
            "INSERT INTO act VALUES (?, 'x', '32014R0269', NULL, ?, NULL, 'x', 'new listings',"
            " NULL, false, NULL, NULL, NULL)",
            [act, published],
        )
        if twin:
            con.execute(
                "INSERT INTO act_decision VALUES (?, ?, true, 'x')",
                [act, f"3{twin[:4]}D{int(twin[5:]):04d}"],
            )
    for act, number, names, numbers, moved in rows:
        row_id = f"{act} I person {number}"
        con.execute(
            "INSERT INTO annex_row VALUES (?, ?, 'I', 'person', 'added', ?, ?, NULL, NULL, ?)",
            [row_id, act, number, number, moved],
        )
        fields = [("name", i + 1, v) for i, v in enumerate(names)]
        fields += [("number", i + 1, v) for i, v in enumerate(numbers)]
        con.executemany(
            "INSERT INTO annex_field VALUES (?, ?, ?, ?, ?)",
            [(row_id, f, p, act, v) for f, p, v in fields],
        )
    return con


def run(con, tmp_path, as_of=date(2026, 7, 1)):
    rows, records, history, found, listed = arrival.measure(con, tmp_path)
    table = {a["act"]: a for a in arrival.acts(con, rows, found, listed, as_of)}
    return found, listed, table


OLD = ("EU.1", "UKR", None, "2025/1", ["Old Person Listed"], ["1111111111", "2222222222"])


def test_spellings_take_out_labels_and_split_aliases():
    names = arrival.spellings("Ivan Invented (Russian: Иван Инвентед) a.k.a. Vanya Invented")
    assert frozenset({"vanya", "invented"}) in names
    assert any({"ivan", "иван"} <= n and "russian" not in n for n in names) is False
    assert frozenset({"ivan", "invented", "russian", "иван", "инвентед"}) in names
    assert arrival.spellings("Russian: Иван Инвентед")[0] == frozenset({"иван", "инвентед"})
    assert arrival.spellings("A. K.") == []  # only single characters
    assert arrival.spellings("1 Invented") == [frozenset({"1", "invented"})]
    assert arrival.spellings("CODE123(45)") == [frozenset({"code123", "45"})]


def facts(names, numbers=(), births=()):
    """Row or record facts as `row_facts` and `record_facts` give them."""
    lines = {p for n in names for p in arrival.parts(n) if arrival.name(p)}
    spelled = {w for n in names for w in arrival.spellings(n)}
    return {"names": spelled, "lines": lines, "numbers": set(numbers), "births": set(births)}


def test_matching_steps_in_order():
    row = facts(["Ivan Petrovich Invented a.k.a. Vanya Invented"], ["1234567890"], ["1970-01-02"])
    assert arrival.step(row, facts(["Vanya Invented"])) == ("exact", 1.0)
    assert arrival.step(row, facts(["INVENTED, Ivan Petrovich"])) == ("normalised", 1.0)
    # One word spelled another way: similar only with a shared birth date or number.
    other = ["Ivan Petrovitch Invented"]
    assert arrival.step(row, facts(other)) is None
    assert arrival.step(row, facts(other, births=["1970-01-02"]))[0] == "similar"
    assert arrival.step(row, facts(other, numbers=["1234567890"]))[0] == "similar"
    # Another name: two shared numbers make the step "number", one doesn't (decision 36).
    two = {"numbers": {"1234567890", "9876543210"}}
    assert (
        arrival.step({**row, **two}, facts(["Quite Different Name"], two["numbers"]))[0] == "number"
    )
    assert arrival.step(row, facts(["Quite Different Name"], ["1234567890"])) is None
    assert arrival.step(row, facts(["Ivan Other"], births=["1970-01-02"])) is None


def test_similarity():
    a, b = frozenset({"ivan", "invented"}), frozenset({"ivan", "petrovich", "invented"})
    assert arrival.similarity(a, a) == 1.0
    assert arrival.similarity(a, b) == arrival.similarity(b, a) == 0.8
    spelled = frozenset({"ivan", "invented1"})
    assert arrival.similarity(a, spelled) > 0.9
    assert arrival.similarity(a, frozenset({"zzz", "qqq"})) == 0.0


def test_assign_moves_a_row_to_give_every_row_a_record():
    assert arrival.assign({"a": ["r1", "r2"], "b": ["r1"]}) == {"a": "r2", "b": "r1"}
    assert arrival.assign({"a": ["r1"], "b": ["r1"]}) in ({"a": "r1"}, {"b": "r1"})


TWO = ["3333333333", "4444444444"]  # two long numbers: enough for the step "number"


def test_first_version_that_fits_one_record_per_row(tmp_path):
    con = make_db(
        versions=[
            ("2026-05-01T10:00:00+02:00", [OLD]),
            # Same name, but cites another act we track, and of another programme.
            (
                "2026-05-12T10:00:00+02:00",
                [
                    OLD,
                    ("EU.2", "UKR", "2026-05-10", "2026/200", ["Invented Person Two"], []),
                    ("EU.3", "RUS", "2026-05-10", "2026/101", ["Invented Person One"], []),
                ],
            ),
            # Cites the twin, by number. And a record with only the act's date.
            (
                "2026-05-20T10:00:00+02:00",
                [
                    OLD,
                    ("EU.4", "UKR", "2026-05-10", "2026/102", ["Other Spelling"], TWO),
                    ("EU.5", "UKR", "2026-05-10", "2025/9", ["Invented Person Two"], []),
                ],
            ),
        ],
        acts=[("2026/101", "2026-05-10", "2026/102"), ("2026/200", "2026-06-01", None)],
        rows=[
            ("2026/101", "1", ["Invented Person One"], TWO, None),
            ("2026/101", "2", ["Invented Person Two"], [], None),
            ("2026/101", "3", ["Invented Person Two"], [], None),  # the same name twice
        ],
    )
    found, listed, table = run(con, tmp_path)
    one, two, three = (found.get(f"2026/101 I person {n}") for n in (1, 2, 3))
    assert one["eu_id"] == "EU.4" and one["day"] == date(2026, 5, 20)
    assert one["how"] == "cites twin, number"
    assert (two or three)["eu_id"] == "EU.5" and (two or three)["how"] == "cites date, exact"
    assert not (two and three)  # one record answers one row
    act = table["2026/101"]
    assert (act["awaited"], act["arrived"], act["status"]) == (3, 2, "part arrived")
    assert act["at_least"] == (date(2026, 7, 1) - date(2026, 5, 10)).days


def test_already_listed_and_status(tmp_path):
    con = make_db(
        versions=[
            ("2026-01-01T10:00:00+01:00", [OLD]),
            (
                "2026-01-05T10:00:00+01:00",
                [
                    OLD,
                    ("EU.6", "UKR", "2026-01-02", "2026/1", ["Invented Six"], []),
                ],
            ),
        ],
        acts=[("2026/1", "2026-01-02", None), ("2026/2", "2026-01-03", None)],
        rows=[
            ("2026/1", "1", ["Invented Six"], [], None),
            ("2026/2", "2", ["Someone Else"], ["1111111111", "2222222222"], None),  # two numbers
            ("2026/2", "3", ["Old Person Listed"], [], None),  # the name only
            ("2026/2", "4", ["Invented Six"], [], "2026/2 I person 9"),  # moved, never awaited
        ],
    )
    found, listed, table = run(con, tmp_path, as_of=date(2026, 7, 2))
    assert table["2026/1"]["status"] == "complete" and table["2026/1"]["days"] == 3
    assert listed["2026/2 I person 2"] == ("listed", "in the list before the act as EU.1")
    assert listed["2026/2 I person 3"][0] == "possibly"
    act = table["2026/2"]
    assert (act["new_listings"], act["already_listed"], act["awaited"]) == (2, 1, 1)
    assert (act["possibly_listed"], act["status"], act["stalled"]) == (1, "not arrived", True)
    assert act["at_least"] == 180


def test_a_day_without_a_saved_version_gives_a_range(tmp_path):
    versions = [
        ("2026-03-01T10:00:00+01:00", [OLD]),
        ("2026-03-04T10:00:00+01:00", [OLD, ("EU.7", "UKR", None, "2026/3", ["New One"], [])]),
    ]
    acts, rows = [("2026/3", "2026-03-01", None)], [("2026/3", "1", ["New One"], [], None)]
    days = [("2026-03-01", "v0"), ("2026-03-02", "v0"), ("2026-03-04", "v1")]
    found, _, table = run(make_db(versions, acts, rows, days), tmp_path)
    assert (table["2026/3"]["days_from"], table["2026/3"]["days"]) == (2, 3)
    days.insert(2, ("2026-03-03", "v0"))
    found, _, table = run(make_db(versions, acts, rows, days), tmp_path)
    assert (table["2026/3"]["days_from"], table["2026/3"]["days"]) == (None, 3)


def test_headline_counts_old_eu_acts_with_awaited_rows():
    act = {"un": False, "reading": "new listings", "published": date(2026, 1, 1), "days": 10}
    table = [
        act | {"status": "complete"},
        act | {"status": "complete", "days": 40},
        act | {"status": "not arrived"},
        act | {"status": "not arrived", "published": date(2026, 1, 20)},  # younger
        act | {"status": "nothing new"},
        act | {"status": "complete", "un": True},
    ]
    numbers = arrival.headline(table, date(2026, 2, 1))
    assert (numbers["acts"], numbers["complete"], numbers["not arrived"]) == (3, 2, 1)
    assert (numbers["complete within 30 days"], numbers["younger"]) == (1, 1)
    assert numbers["nothing new"] == 1


def test_each_gap_gets_one_reason_with_evidence(tmp_path):
    six = ("EU.6", "UKR", "2026-01-02", "2026/1", ["Invented Six"], [])
    nine = ("EU.9", "UKR", "2026-01-02", "2026/1", ["Totally Different Words"], [])
    con = make_db(
        versions=[
            ("2026-01-01T10:00:00+01:00", [OLD]),
            ("2026-01-05T10:00:00+01:00", [OLD, six, nine]),  # 3 days: no gap
            (
                "2026-03-01T10:00:00+01:00",
                [
                    OLD,
                    six,
                    nine,
                    ("EU.7", "UKR", "2026-01-02", "2026/1", ["Invented Seven"], []),
                ],
            ),  # 58 days: late
        ],  # fmt: skip
        acts=[
            ("2026/1", "2026-01-02", None),
            ("2026/2", "2026-01-03", None),
            ("2026/3", "2026-02-01", None),
        ],  # fmt: skip
        rows=[
            ("2026/1", "1", ["Invented Six"], [], None),
            ("2026/1", "2", ["Invented Seven"], [], None),
            ("2026/1", "3", ["Invented Eight"], [], None),  # EU.9 cites the act, answers no row
            ("2026/1", "4", ["Invented Nine"], [], None),  # deleted by 2026/3
            ("2026/2", "5", ["Someone Else"], [], None),  # nothing at all
            ("2026/2", "6", ["Another One"], ["1111111111", "2222222222"], None),  # already listed
        ],
    )
    con.execute(
        "INSERT INTO annex_row VALUES ('2026/3 I person 4', '2026/3', 'I', 'person', 'deleted',"
        " '4', '4', NULL, NULL, NULL)"
    )
    as_of = date(2026, 3, 10)
    measured = arrival.measure(con, tmp_path)
    gaps = {g["row_id"].split()[-1]: g for g in arrival.gap_table(con, measured, as_of)}
    assert {n: g["reason"] for n, g in gaps.items()} == {
        "2": "late", "3": "other spelling", "4": "removed again", "5": "unexplained",
    }  # fmt: skip
    assert gaps["2"]["days"] == 58 and gaps["2"]["evidence"] == "arrived on 2026-03-01 as EU.7"
    assert gaps["3"]["evidence"].endswith("answered no row: EU.9")
    assert gaps["4"]["evidence"] == "deleted by 2026/3 of 2026-02-01"
    assert gaps["5"]["evidence"].startswith("no listing left that meets condition 3; 0 answered")
    assert gaps["5"]["at_least"] == (as_of - date(2026, 1, 3)).days
    for day, reason in ((date(2026, 2, 1), "not 30 days old"), (date(2026, 2, 2), "unexplained")):
        young = {g["row_id"]: g for g in arrival.gap_table(con, measured, day)}
        assert young["2026/2 I person 5"]["reason"] == reason  # 29 days old, then 30
        act = {"un": False, "reading": "new listings", "status": "not arrived",
               "published": date(2026, 1, 3), "days": None}  # fmt: skip
        counted = arrival.headline([act], day)["acts"]
        assert counted == (reason == "unexplained")  # one boundary for gaps and headline
    assert {g["reason"] for g in gaps.values()} <= set(arrival.REASONS)
    path = tmp_path / "gaps.csv"
    arrival.write_gaps(list(gaps.values()), path)
    assert path.read_text().splitlines()[0] == ",".join(arrival.GAP_COLUMNS)


def test_gaps_csv_holds_fixed_words_ids_dates_and_counts():
    """The published gaps: every reason one of REASONS, every evidence one of its templates."""
    path = ROOT / "data" / "gaps.csv"
    if not path.exists():
        pytest.skip("no data/gaps.csv yet")
    eu = r"EU\.\d+(?:\.\d+)?"
    row = r"\d{4}/\d+ [IVXa-z]+ (?:person|entity|entry) \d+[a-z]?"
    day = r"\d{4}-\d\d-\d\d"
    evidence = {
        "late": rf"arrived on {day} as {eu}",
        "removed again": rf"deleted by \d{{4}}/\d+ of {day}",
        "not an asset freeze": r"annex [IVXa-z]+ of 3\d{4}R\d{4} doesn't feed the list",
        "other spelling": rf"\d+ listings meet condition 3 and answered no row:( {eu})+",
        "unexplained": r"no listing left that meets condition 3; \d+ answered other rows"
        rf"(; possibly listed before: (in the list before the act as {eu}|repeats row {row}))?",
    }
    evidence["not 30 days old"] = evidence["unexplained"]
    moved = rf"(, an entry that \d{{4}}/\d+ deleted on {day})?"
    note = rf"|in the list under [A-Z]{{2,5}} as {eu}{moved}"
    allowed = {"row_id": row, "act": r"\d{4}/\d+", "eu_id": rf"|{eu}", "reason": None,
               "evidence": None, "note": note}  # fmt: skip
    with path.open() as handle:
        table = list(csv.DictReader(handle))
    assert table and tuple(table[0]) == arrival.GAP_COLUMNS
    for line in table:
        assert line["reason"] in arrival.REASONS
        assert re.fullmatch(evidence[line["reason"]], line["evidence"]), "unexpected evidence"
        for column, value in line.items():
            if column in ("reason", "evidence"):
                continue
            pattern = allowed.get(column, rf"|\d+|{day}")
            assert re.fullmatch(pattern, value), f"{column} holds an unexpected value"


def test_csv_holds_no_names_or_other_values(tmp_path):
    """The published CSV: only act numbers, dates, counts, statuses and booleans."""
    path = ROOT / "data" / "arrivals.csv"
    if not path.exists():
        pytest.skip("no data/arrivals.csv yet")
    allowed = {
        "act": r"\d{4}/\d+", "celex": r"3\d{4}R\d{4}", "programme": r"[A-Z]{2,5}|",
        "reading": r"new listings|nothing new|not in scope|cannot tell",
        "status": r"complete|part arrived|not arrived|nothing new|cannot tell",
        "un": r"true|false", "stalled": r"true|false",
    }  # fmt: skip
    with path.open() as handle:
        table = list(csv.DictReader(handle))
    assert tuple(table[0]) == arrival.COLUMNS
    for row in table:
        for column, value in row.items():
            pattern = allowed.get(column, r"|\d+|\d{4}-\d\d-\d\d")
            assert re.fullmatch(pattern, value), f"{column} holds an unexpected value"


def test_csv_holds_no_list_name():
    """Every full name in the newest saved list, searched in the published CSV."""
    raw = sorted((ROOT / "data" / "raw").glob("eu_*/*/source.xml.gz"), key=lambda p: p.parent.name)
    paths = [ROOT / "data" / "arrivals.csv", ROOT / "data" / "gaps.csv"]
    if not raw or not all(p.exists() for p in paths):
        pytest.skip("no saved list or no CSV here")
    xml = gzip.decompress(raw[-1].read_bytes()).decode()
    names = {n.casefold() for n in re.findall(r'wholeName="([^"]{4,})"', xml)}
    for path in paths:
        content = path.read_text().casefold()
        assert names and not [n for n in names if n in content], path.name


def test_a_party_in_the_list_under_another_programme_gets_a_note():
    """B7: an awaited row that didn't arrive gets a note if its party is in the newest version
    under another programme, by a similar name with a shared number or birth date, or by a move
    that two acts of one day make. Its status doesn't change."""

    def row(act, names, numbers=(), births=()):
        return {"act": act, "programme": "SDN", "feeds": True, "moved": None,
                "result": "new listings", "names": [arrival.words(n) for n in names],
                "numbers": set(numbers), "births": set(births)}  # fmt: skip

    def record(programme, names, numbers=(), births=()):
        return {"programme": programme, "names": {arrival.words(n) for n in names},
                "numbers": set(numbers), "births": set(births)}  # fmt: skip

    rows = {
        "a": row("2026/1", ["Invented Trading Company Limited"], ["1234567890"]),
        "b": row("2026/1", ["INVENTOV, Ivan Petrovich"], births=["1970-01-02"]),
        "c": row("2026/1", ["Invented Trading Company"], ["1234567890"]),  # arrived
        "d": row("2026/1", ["Quite Another Name"], ["1234567890"]),  # a number alone
        "e": row("2026/2", ["Inventow Iwan Petrowitsch"]),  # moved by two acts
        "f": row("2026/3", ["Someone Invented"], ["5555555555"]),  # same programme only
    }
    records = {
        "c1": record("UKR", ["Invented Trading Company Ltd"], ["1234567890"]),
        "c2": record("SDNZ", ["Ivan Inventov"], births=["1970-01-02"]),  # 0.8 alike
        "c3": record("SDNZ", ["Inventov Ivan Petrovich"], births=["1971-01-02"]),
        "c4": record("SDN", ["Someone Invented"], ["5555555555"]),
    }
    newest = {"EU.1": "c1", "EU.2": "c2", "EU.3": "c3", "EU.4": "c4"}
    moved = [{"act": "2026/2", "by": "2026/9", "day": date(2026, 6, 22), "programme": "SDNZ",
              "names": [arrival.words("Inventov Ivan Petrovich")]}]  # fmt: skip
    notes = arrival.elsewhere(rows, records, newest, {"c": {}}, {}, moved)
    assert notes == {
        "a": "in the list under UKR as EU.1",
        "b": "in the list under SDNZ as EU.2",
        "e": "in the list under SDNZ as EU.3, an entry that 2026/9 deleted on 2026-06-22",
    }
    unanswered = arrival.elsewhere(rows, records, newest, {}, {}, [])
    assert unanswered["c"] == "in the list under UKR as EU.1"
    assert "e" not in arrival.elsewhere(rows, records, newest, {}, {}, [])  # one act: no move
    other_act = [m | {"act": "2026/5"} for m in moved]  # deleted on the day of another act
    assert "e" not in arrival.elsewhere(rows, records, newest, {}, {}, other_act)
    unlike = [m | {"names": [arrival.words("Someone Quite Different")]} for m in moved]
    assert "e" not in arrival.elsewhere(rows, records, newest, {}, {}, unlike)
