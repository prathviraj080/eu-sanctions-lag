"""The daily job, on invented rows and records."""

import json
from datetime import date
from pathlib import Path

from sanctions_lag import acts, daily

D1, D2, D3 = date(2026, 5, 1), date(2026, 5, 2), date(2026, 5, 3)


def row(act: str, number: int, name: str, published: date = D1) -> dict:
    return {
        "act": act, "annex": "I", "section": "person", "row_now": number, "moved": None,
        "published": published, "base": "B", "result": "new listings", "programme": "BLR",
        "feeds": True, "un": False, "twin": None, "names": [frozenset(name.split())],
        "lines": {name}, "numbers": set(), "births": set(),
    }  # fmt: skip


def record(eu_id: str, name: str, cites: str = "2026/1") -> dict:
    return {
        "eu_id": eu_id, "kind": "person", "programme": "BLR", "date": D1, "cites": {cites},
        "names": {frozenset(name.split())}, "lines": {name}, "numbers": set(), "births": set(),
    }  # fmt: skip


def day(state, rows, records, version, when, present, first, as_of=None):
    history = [(version, when, present)]
    return daily.advance(state, rows, records, {"2026/1", "2026/2"}, history, first, as_of=as_of)


def test_a_row_arrives_when_its_record_does_and_then_stays():
    rows = {"r1": row("2026/1", 1, "aa bb"), "r2": row("2026/1", 2, "cc dd")}
    records = {"c1": record("EU.1.1", "aa bb"), "c2": record("EU.2.2", "cc dd")}
    first: dict = {}
    s1 = day({}, rows, records, "v1", D1, {}, first)
    assert {s["status"] for s in s1.values()} == {"awaited"}
    s2 = day(s1, rows, records, "v2", D2, {"EU.1.1": "c1"}, first)
    assert (s2["r1"]["status"], s2["r1"]["record_id"], s2["r1"]["first_seen"]) == (
        "arrived", "EU.1.1", D2)  # fmt: skip
    assert s2["r2"]["status"] == "awaited"
    s3 = day(s2, rows, records, "v3", D3, {"EU.1.1": "c1", "EU.2.2": "c2"}, first)
    assert s3["r1"] == s2["r1"] | {}  # the arrival is kept as it was
    assert (s3["r2"]["record_id"], s3["r2"]["list_checksum"]) == ("EU.2.2", "v3")


def test_one_record_answers_one_row():
    rows = {"r1": row("2026/1", 1, "aa bb"), "r2": row("2026/1", 2, "aa bb")}
    records = {"c1": record("EU.1.1", "aa bb")}
    state = day({}, rows, records, "v1", D1, {"EU.1.1": "c1"}, {})
    assert sorted(s["status"] for s in state.values()) == ["arrived", "awaited"]
    again = day(state, rows, records, "v2", D2, {"EU.1.1": "c1"}, {})
    assert sorted(s["status"] for s in again.values()) == ["arrived", "awaited"]


def test_a_row_enters_once_its_act_is_out_on_the_day_of_the_check():
    rows = {"r1": row("2026/1", 1, "aa bb", published=D3)}
    assert day({}, rows, {}, "v1", D1, {}, {}) == {}
    assert "r1" in day({}, rows, {}, "v1", D1, {}, {}, as_of=D3)


def test_the_state_files_round_trip(tmp_path: Path):
    rows = {"r1": row("2026/1", 1, "aa bb")}
    records = {"c1": record("EU.1.1", "aa bb")}
    state = day({}, rows, records, "v1", D1, {"EU.1.1": "c1"}, {})
    (tmp_path / "rows.csv").write_text(daily.rows_text(state, D1))
    read = daily.read_state(tmp_path)["rows"]
    assert read["r1"]["status"] == "arrived" and read["r1"]["first_seen"] == D1
    assert daily.rows_text(read, D1) == daily.rows_text(state, D1)
    assert daily.answers(read)[0]["r1"]["eu_id"] == "EU.1.1"


def test_needed_acts():
    acts = {
        "a": {"base": ["B1"], "published": "2026-01-01"},
        "b": {"base": ["B1"], "published": "2026-02-01"},
        "c": {"base": ["B2"], "published": "2026-03-01"},
        "d": {"base": ["B3"], "published": "2026-03-01"},
        "e": {"base": ["B4"], "published": "2026-04-01"},
    }
    saved = {
        r: {"act": a, "status": s}
        for r, a, s in (
            ("1", "a", "arrived"),
            ("2", "b", "awaited"),
            ("3", "c", "arrived"),
            ("4", "d", "arrived"),
            ("5", "e", "arrived"),
        )  # fmt: skip
    }
    # b is open, so its base (a) is read too; e is finished; c and d are finished but d
    # is not on the day or base of an open act. A new act (not saved) is always read.
    assert daily.needed({"acts": acts}, saved) == {"a", "b"}
    more = {"acts": acts | {"f": {"base": ["B9"], "published": "2026-03-01"}}}
    assert daily.needed(more, saved) == {"a", "b", "c", "d", "f"}


PLANT = "Zxqv Plantedname"


def good_texts(as_of: date = D3) -> dict[str, str]:
    """All eight files the job writes, invented, each in its shape."""
    sha = "a" * 40
    rows = {
        "r": {
            "row_id": "2026/1 I person 1",
            "act": "2026/1",
            "annex": "I",
            "section": "person",
            "row_number": "1",
            "status": "arrived",
            "first_seen": D2,
            "record_id": "EU.1.2",
            "list_checksum": sha,
            "how": "cites act, exact, number",
            "kind": "person",
            "note": "in the list before the act as EU.1.2, its number in 02001R2580-20260227",
        },
        "s": {
            "row_id": "2026/1 I person p1",
            "act": "2026/1",
            "annex": "Ia",
            "section": "entity",
            "row_number": "p1",
            "status": "already listed",
            "first_seen": None,
            "record_id": "",
            "list_checksum": "",
            "how": "",
            "kind": "",
            "note": "repeats row 2026/1 I person 1",
        },
    }
    arrival_row = {
        "act": "2026/1", "celex": "32026R0001", "programme": "BLR", "un": "false",
        "published": "2026-05-01", "reading": "new listings", "new_listings": "2",
        "already_listed": "1", "awaited": "0", "arrived": "1", "possibly_listed": "0",
        "listed_elsewhere": "0", "in_list_before": "1", "first_arrived": "2026-05-02",
        "last_arrived": "2026-05-02", "days": "1", "days_from": "", "at_least": "",
        "status": "complete", "stalled": "false", "age": "2", "as_of": as_of.isoformat(),
    }  # fmt: skip
    register = {
        "checked": as_of.isoformat(),
        "acts": {"2026/1": {
            "celex": "32026R0001", "signed": "2026-04-30", "published": "2026-05-01",
            "in_force": ["2026-05-02"], "base": ["32006R0765"],
            "corrections": {"32026R0001R(01)": {"published": "2026-05-03", "languages": ["DEU"]}},
            "decisions": ["32026D0002"], "decision": "32026D0002", "decision_how": "same annex",
        }},
        "texts": {"32026R0001": sha, "02001R2580-20260227": sha},
        "waiting": [{"act": "2026/2", "celex": "32026R0002", "published": "2026-05-02"}],
    }  # fmt: skip
    arrivals = daily.csv_text(
        daily.arrival.COLUMNS, [tuple(arrival_row[c] for c in daily.arrival.COLUMNS)]
    )
    return {
        "data/rows.csv": daily.rows_text(rows, as_of),
        "data/days.csv": daily.csv_text(("day", "version", "source"), [(D1, sha, "eu_fsf")]),
        "data/versions.csv": daily.csv_text(
            ("version", "generated_at", "records"), [(sha, "2026-05-01T10:49:40.633+02:00", 7)]
        ),
        "data/first-seen.csv": daily.csv_text(("record_id", "first_seen"), [("EU.1.2", D1)]),
        "data/arrivals.csv": arrivals,
        "data/last-updated.txt": "2026-05-03T10:00:00Z\n",
        "site/feed.xml": daily.feed.atom([arrival_row], as_of.isoformat(), ""),
        "data/acts.json": acts.register_text(register),
    }


def planted(texts: dict[str, str]):
    """Every way to put PLANT into one value of one file: (file, what, changed texts)."""
    import csv
    import io
    import json

    for file, text in texts.items():
        if file.endswith(".csv"):
            rows = list(csv.reader(io.StringIO(text)))
            for c, column in enumerate(rows[0]):
                for r in range(1, len(rows)):
                    new = [list(x) for x in rows]
                    new[r][c] = PLANT
                    out = io.StringIO(newline="")
                    csv.writer(out, lineterminator="\n").writerows(new)
                    yield file, column, texts | {file: out.getvalue()}
                    new[r][c] = rows[r][c] + " " + PLANT  # appended to a good value
                    out = io.StringIO(newline="")
                    csv.writer(out, lineterminator="\n").writerows(new)
                    yield file, column + " appended", texts | {file: out.getvalue()}
        elif file.endswith(".json"):

            def walk(node, path=()):
                if isinstance(node, dict):
                    for k in node:
                        yield from walk(node[k], (*path, k))
                elif isinstance(node, list):
                    for i, v in enumerate(node):
                        yield from walk(v, (*path, i))
                else:
                    yield path

            data = json.loads(text)
            for path in list(walk(data)):
                new = json.loads(text)
                node = new
                for step in path[:-1]:
                    node = node[step]
                node[path[-1]] = PLANT
                yield file, "/".join(map(str, path)), texts | {file: json.dumps(new, indent=1)}
            new = json.loads(text)
            new["acts"][PLANT] = new["acts"].pop("2026/1")  # a key, not a value
            yield file, "a key", texts | {file: json.dumps(new, indent=1)}
            new = json.loads(text)
            new["acts"]["2026/1"]["corrections"][PLANT] = {}
            yield file, "a correction key", texts | {file: json.dumps(new, indent=1)}
        else:
            yield file, "the whole file", texts | {file: PLANT}
            yield file, "appended", texts | {file: text + PLANT}


def test_a_good_set_of_files_has_no_problems_and_every_allowed_file_has_a_check():
    texts = good_texts()
    assert set(texts) == set(daily.ALLOWED)
    assert daily.guard(texts, {"some name"}, D3) == []
    short = {k.rsplit("/", 1)[1] for k in texts if k.endswith(".csv")}
    assert short == set(daily.SHAPE)  # a CSV of ALLOWED without a shape would fail closed
    assert daily.check({k: v for k, v in texts.items() if k != "site/feed.xml"}, D3)  # missing
    assert daily.check(texts | {"data/other.csv": "x"}, D3)  # no shape for it


def test_a_value_planted_in_any_column_of_any_file_is_refused_and_never_printed():
    """The name of a deleted entry, an ID number or a one-word name is not in any name list,
    so only the shape of each column can stop it, and no problem quotes it."""
    texts = good_texts()
    seen = set()
    for file, what, changed in planted(texts):
        problems = daily.guard(changed, set(), D3)  # no names known at all
        assert problems, f"{file} {what}: a planted value passed"
        assert not any(w.lower() in " ".join(problems).lower() for w in PLANT.split()), (file, what)
        seen.add(file)
    assert seen == set(daily.ALLOWED)


def test_the_guard_reports_file_column_and_row_id_only():
    texts = good_texts()
    bad = texts["data/rows.csv"].replace(",arrived,", f",{PLANT},")
    assert daily.guard(texts | {"data/rows.csv": bad}, set(), D3) == [
        "data/rows.csv: status: 2026/1 I person 1"]  # fmt: skip
    odd_id = texts["data/rows.csv"].replace("2026/1 I person 1,", f"{PLANT},", 1)
    problems = daily.guard(texts | {"data/rows.csv": odd_id}, set(), D3)
    assert problems and PLANT not in str(problems) and "line 2" in problems[0]


def test_dates_stay_between_the_floor_and_the_as_of_day():
    """A birth date has the shape of a date but is older than the floor."""
    texts = good_texts()
    for file, old, bad in (
        ("data/rows.csv", ",2026-05-02,", ",1970-05-02,"),  # first_seen
        ("data/rows.csv", ",2026-05-02,", ",2026-05-04,"),  # after the as-of day
        ("data/days.csv", "2026-05-01,", "2026-02-28,"),
        ("data/first-seen.csv", ",2026-05-01", ",1999-12-31"),
        ("data/versions.csv", "2026-05-01T", "2026-02-01T"),
        ("data/arrivals.csv", ",2026-05-01,", ",2026-02-30,"),  # not a day
        ("data/acts.json", '"2026-04-30"', '"1980-01-01"'),
        ("data/acts.json", '"2026-05-02"', '"2026-05-04"'),
    ):
        assert old in texts[file], (file, old)
        assert daily.guard(texts | {file: texts[file].replace(old, bad)}, set(), D3), (file, bad)
    assert not daily.out_of_range("2026-03-01", D3)
    assert daily.out_of_range("2026-02-28", D3)


def test_the_programme_must_be_in_the_reference_file():
    texts = good_texts()
    bad = texts["data/arrivals.csv"].replace(",BLR,", ",QQQ,")
    assert bad != texts["data/arrivals.csv"]
    assert daily.guard(texts | {"data/arrivals.csv": bad}, set(), D3)


def test_the_register_must_be_the_text_that_register_text_writes():
    texts = good_texts()
    text = texts["data/acts.json"]
    for other in (
        text.replace('\n "texts"', '\n  "texts"', 1),
        text.replace("\n", "\n\n", 1),
        text.rstrip("\n"),
    ):
        assert other != text and json.loads(other) == json.loads(text)
        assert daily.check(texts | {"data/acts.json": other}, D3)  # the same object, other text
    assert daily.check(texts, D3) == []


def test_full_width_digits_are_not_digits_in_a_shape():
    from sanctions_lag import schema

    assert schema.valid("2026-05-01", "date") == []
    assert schema.valid("２０２６-05-01", "date")


def test_an_allowed_file_without_a_shape_is_a_problem(monkeypatch):
    texts = good_texts()
    monkeypatch.setattr(daily, "ALLOWED", (*daily.ALLOWED, "data/extra.csv"))
    assert daily.check(texts | {"data/extra.csv": "x"}, D3) == [
        "data/extra.csv: no shape for this file"
    ]


def test_the_feed_must_be_the_feed_of_arrivals():
    texts = good_texts()
    assert daily.guard(texts | {"site/feed.xml": texts["site/feed.xml"] + " "}, set(), D3)
    assert daily.guard(texts, set(), date(2026, 5, 4))  # the feed's day is today's


def test_the_second_check_finds_whole_names_and_prints_counts():
    texts = good_texts()
    names = {"zxqv plantedname"}
    problems = daily.guard(texts | {"site/feed.xml": texts["site/feed.xml"] + PLANT}, names, D3)
    assert any("1 names of the list" in p for p in problems)
    assert not any("zxqv" in p.lower() for p in problems)


def test_the_names_of_the_list_and_of_awaited_rows_are_looked_for():
    """A name of an awaited row is not in the list, but must not reach any file."""
    rows = {"r1": row("2026/1", 1, "Zxqv Awaited")}
    records = {"c1": record("EU.1.1", "Müller Gruppe")}
    names = daily.whole_names(records, rows)
    assert names == {"zxqv awaited", "müller gruppe"}
    assert daily.whole_names(records) == {"müller gruppe"}


def test_a_new_act_whose_title_names_a_listed_party_is_published_without_its_title():
    """Titles are used to find acts, never kept, so the job neither stops nor leaks."""
    title = "Regulation concerning measures against John Smith and others"
    entry = acts.entry(
        "32026R0009", {"title": title, "signed": "2026-05-01", "published": "2026-05-02"}
    )
    assert "title" not in entry
    assert "john" not in acts.register_text({"acts": {"2026/9": entry}, "texts": {}}).lower()


def test_a_day_may_not_lose_rows_undo_an_arrival_or_shrink_the_list():
    arrived = {"status": "arrived", "record_id": "E1", "list_checksum": "v1", "first_seen": D1}
    old = {"2026/1 I person 1": arrived, "r2": {"status": "awaited"}}
    assert daily.compare(old, old, {"v1"}, 100, 100) == []
    assert daily.compare(old, {"2026/1 I person 1": arrived}, {"v1"}, 100, 100) == [
        "1 rows are gone"
    ]
    moved = old | {"2026/1 I person 1": arrived | {"record_id": "E2"}}
    assert daily.compare(old, moved, {"v1"}, 100, 100) == ["2026/1 I person 1: an arrival changed"]
    odd = {PLANT: arrived, "r2": {"status": "awaited"}}  # an ID that is not an ID is not quoted
    assert daily.compare(odd, odd | {PLANT: arrived | {"record_id": "E2"}}, {"v1"}, 100, 100) == [
        "?: an arrival changed"]  # fmt: skip
    assert daily.compare(old, old, {"v1"}, 100, 50) == ["the list fell from 100 to 50 records"]
    assert daily.compare(old, old, set(), 100, 100) == [
        "1 arrivals name a list that versions.csv doesn't have"]  # fmt: skip


def test_replaying_every_saved_version_gives_the_database():
    """On a computer that holds the archive: the daily steps equal a full rebuild."""
    import duckdb
    import pytest

    from sanctions_lag.database import DB

    if not DB.exists():
        pytest.skip("no database here: run make db")
    with duckdb.connect(str(DB), read_only=True) as con:
        assert daily.replay(con) == []
        assert daily.replay(con, live=True) == []


def run_on_an_invented_day(tmp_path: Path, monkeypatch, plant=None, xml=None):
    """`run` with the network and the database stubbed: an invented list of one awaited row and
    one record. `plant(texts)` changes what `outputs` returns, as a deployed bug would."""
    import duckdb

    seen_feed: list = []
    data = tmp_path / "data"
    data.mkdir(parents=True)
    register = {"checked": "2026-05-02", "acts": {}, "texts": {}, "waiting": []}
    (data / "acts.json").write_text(acts.register_text(register))
    sha = "b" * 40

    def build(path: Path, folder: Path) -> None:
        with duckdb.connect(str(path)) as con:
            con.execute("CREATE TABLE list_version (version TEXT, generated_at TEXT, records INT)")
            con.execute("CREATE TABLE list_day (day TEXT, version TEXT, source TEXT)")
            con.execute(f"INSERT INTO list_version VALUES ('{sha}', '2026-05-03T10:00:00Z', 1)")

    monkeypatch.setattr(daily.acts_module, "sync", lambda *a, **k: register)
    monkeypatch.setattr(daily.archive, "sync_official", lambda *a, **k: seen_feed.append(1))
    monkeypatch.setattr(daily.database, "build", build)
    arrival = daily.arrival
    monkeypatch.setattr(
        arrival, "row_facts", lambda con: {"2026/1 I person 1": row("2026/1", 1, "Zxqv Awaited")}
    )
    monkeypatch.setattr(arrival, "record_facts", lambda con: {"c1": record("EU.1.1", "Other One")})
    monkeypatch.setattr(arrival, "versions", lambda con: [(sha, D3, {"EU.1.1": "c1"})])
    monkeypatch.setattr(arrival, "moves", lambda con: {})
    monkeypatch.setattr(arrival, "elsewhere", lambda *a: {})
    monkeypatch.setattr(arrival, "acts", lambda *a: [])
    monkeypatch.setattr(daily, "tracked", lambda register: {"2026/1"})
    monkeypatch.setattr(daily, "needed", lambda *a: set())
    if plant:
        real = daily.outputs
        monkeypatch.setattr(daily, "outputs", lambda *a: plant(real(*a)))
    code = daily.run(data, D3, get=lambda *a, **k: None, xml=xml)
    assert bool(seen_feed) == (xml is None)  # the feed is asked only without a list by hand
    return data, code


def test_run_writes_nothing_and_prints_no_value_when_a_file_holds_a_planted_value(
    tmp_path: Path, monkeypatch, capsys
):
    """The checks sit inside `run`. For each file it writes, a planted value (not a
    name of the list, so only its shape can stop it) gives exit 1, no file, and no value in the
    output."""
    data, code = run_on_an_invented_day(tmp_path / "ok", monkeypatch)
    assert code == 0
    written = {p.relative_to(data.parent).as_posix() for p in data.parent.rglob("*") if p.is_file()}
    assert written == set(daily.ALLOWED)  # the whole set, and nothing else
    capsys.readouterr()
    for n, file in enumerate(sorted(daily.ALLOWED)):
        if file == "data/acts.json":
            continue  # `run` adds it after `outputs`: planted below
        folder = tmp_path / f"bad{n}"
        folder.mkdir()
        _, code = run_on_an_invented_day(
            folder, monkeypatch, lambda t, f=file: t | {f: t[f] + PLANT}
        )
        shown = capsys.readouterr()
        assert code == 1, file
        assert "refused" in shown.out and PLANT not in shown.out + shown.err, file
        assert not list(folder.rglob("*.csv")) and not (folder / "site").exists(), file


def test_run_checks_the_register_it_writes(tmp_path: Path, monkeypatch, capsys):
    bad = {"checked": PLANT, "acts": {}, "texts": {}, "waiting": []}
    monkeypatch.setattr(daily, "register_text", lambda register: acts.register_text(bad))
    _, code = run_on_an_invented_day(tmp_path, monkeypatch)
    shown = capsys.readouterr()
    assert code == 1 and "refused" in shown.out and PLANT not in shown.out + shown.err
    assert not (tmp_path / "data" / "rows.csv").exists()


def test_update_checks_the_file_first_and_saves_it_only_after_run_and_the_allowlist(
    tmp_path: Path, monkeypatch, capsys
):
    """`make update`: a web page is refused before anything runs; a good file
    is given to `run`, and goes into the archive only if `run` and `changed` both pass."""
    from sanctions_lag import archive

    data = tmp_path / "data"
    data.mkdir()
    page = tmp_path / "page.xml"
    page.write_text("<html>" + "x" * 5000 + "</html>")
    good = tmp_path / "list.xml"
    good.write_text(
        '<export xmlns="http://eu.europa.ec/fpi/fsd/export" '
        'generationDate="2026-05-03T10:00:00+00:00">'
        + "<sanctionEntity/>" * 1000
        + f"<!--{'x' * 1_000_000}--></export>"
    )
    calls: list = []
    monkeypatch.setattr(daily, "run", lambda *a, **k: calls.append(("run", k["xml"])) or 0)
    monkeypatch.setattr(daily, "changed", lambda: calls.append("changed") or 0)
    monkeypatch.setattr(archive, "save_official", lambda *a, **k: calls.append("saved"))
    assert daily.update(page, data, D3) == 1
    assert daily.update(tmp_path / "missing.xml", data, D3) == 1
    assert calls == []
    assert "web page" in capsys.readouterr().out
    assert daily.update(good, data, D3) == 0
    assert calls == [("run", good.read_bytes()), "changed", "saved"]
    calls.clear()
    monkeypatch.setattr(daily, "changed", lambda: 1)  # a file outside the allowlist
    assert daily.update(good, data, D3) == 1
    assert calls == [("run", good.read_bytes())]  # not saved


def test_run_gives_a_list_saved_by_hand_to_the_archive_and_never_asks_the_feed(
    tmp_path: Path, monkeypatch
):
    seen: list = []
    monkeypatch.setattr(daily.archive, "save_official", lambda stage, day, body: seen.append(body))
    data, code = run_on_an_invented_day(tmp_path, monkeypatch, xml=b"by hand")
    assert code == 0 and seen == [b"by hand"]
