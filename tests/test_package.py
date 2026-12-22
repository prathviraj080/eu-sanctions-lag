"""The dataset, the feed and the comparison, on invented data."""

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import duckdb
import pytest
from test_page import list_names

from sanctions_lag import compare, dataset, feed, rebuild

ROOT = Path(__file__).resolve().parents[1]
ATOM = "{http://www.w3.org/2005/Atom}"


def invented_texts() -> dict[str, str]:
    """A tiny text for every file, with exactly the described columns."""
    texts = {}
    for name in dataset.CSV_FILES:
        header = [c[0] for c in dataset.DESCRIBED[name][1]]
        row = ["2026-12-14" if c == "as_of" else "1" for c in header]
        texts[name] = ",".join(header) + "\n" + ",".join(row) + "\n"
    return texts


def test_every_real_file_has_exactly_its_described_columns():
    for name in dataset.CSV_FILES:
        if name == "listings":
            continue
        path = ROOT / "data" / f"{name}.csv"
        header = next(csv.reader(path.open()))
        assert header == [c[0] for c in dataset.DESCRIBED[name][1]], name


def test_a_changed_column_is_a_problem():
    texts = invented_texts()
    assert dataset.problems_of(texts) == []
    texts["gaps"] = texts["gaps"].replace("reason", "cause", 1)
    texts.pop("details")
    assert sorted(dataset.problems_of(texts)) == [
        "details.csv is missing",
        "gaps.csv columns differ from their description",
    ]


def test_the_package_lists_every_file_with_a_checksum_and_every_column():
    texts = invented_texts()
    package = json.loads(dataset.datapackage(texts, "2026-12-14"))
    assert package["version"] == "2026-12-14"
    assert [r["name"] for r in package["resources"]] == list(dataset.CSV_FILES)
    for r in package["resources"]:
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", r["hash"])
        assert all(f["description"] for f in r["schema"]["fields"])
    rows = list(csv.DictReader(io.StringIO(dataset.columns_csv())))
    assert len(rows) == sum(len(c) for _, c in dataset.DESCRIBED.values())


def test_a_dated_copy_is_kept_once_a_month_and_never_overwritten(tmp_path):
    out, root = tmp_path / "dataset", tmp_path
    texts = invented_texts()
    dataset.write(texts, out, root)
    assert (out / "2026-12-14" / "arrivals.csv").exists()
    assert not (out / "2026-12-14" / "index.html").exists()
    assert dataset.stale(texts, out, root) == []
    later = {n: t.replace("2026-12-14", "2026-12-15") for n, t in texts.items()}
    dataset.write(later, out, root)
    assert not (out / "2026-12-15").exists()  # December already has its copy
    assert "2026-12-15" in (out / "arrivals.csv").read_text()
    assert (out / "2026-12-14" / "arrivals.csv").read_text() == texts["arrivals"]
    january = {n: t.replace("2026-12-14", "2027-01-02") for n, t in texts.items()}
    dataset.write(january, out, root)
    assert (out / "2027-01-02" / "arrivals.csv").exists()
    assert 'version: "2027-01-02"' in (root / "CITATION.cff").read_text()


def test_a_dated_copy_must_have_credit_and_its_own_checksums(tmp_path):
    """The dated copy is what a citation names, and `write` never rewrites it."""
    texts = invented_texts()
    dataset.write(texts, tmp_path / "d", tmp_path)
    assert dataset.stale(texts, tmp_path / "d", tmp_path) == []
    dated = tmp_path / "d" / "2026-12-14"
    package = json.loads((dated / "datapackage.json").read_text())
    assert package["sources"] and package["credit"]
    for key in ("sources", "credit"):  # an older dated copy: the latest copy is current
        old = {k: v for k, v in package.items() if k != key}
        (dated / "datapackage.json").write_text(json.dumps(old))
        assert any(
            "no sources or credit" in p for p in dataset.stale(texts, tmp_path / "d", tmp_path)
        )
    (dated / "datapackage.json").write_text(json.dumps(package))
    (dated / "gaps.csv").write_text("changed\n")
    assert dataset.dated_problems(tmp_path / "d") == [
        "dataset/2026-12-14/gaps.csv: checksum differs"
    ]


def test_a_stale_dataset_is_found(tmp_path):
    texts = invented_texts()
    dataset.write(texts, tmp_path / "d", tmp_path)
    (tmp_path / "d" / "gaps.csv").write_text("changed\n")
    assert dataset.stale(texts, tmp_path / "d", tmp_path) == ["dataset/gaps.csv is out of date"]


def acts() -> list[dict]:
    def act(number, published, reading="new listings", stalled="false", **more):
        return {
            "act": number, "published": published, "reading": reading, "stalled": stalled,
            "programme": "UKR", "new_listings": "4", "already_listed": "0",
            "as_of": "2026-12-14",
            "status": "not arrived", **more,
        }  # fmt: skip

    return [
        act("2026/1", "2026-01-02", stalled="true"),
        act("2026/2", "2026-03-01", "nothing new"),
        act("2026/3", "2026-12-01"),
    ]


def test_the_feed_has_a_new_entry_per_act_with_listings_and_one_per_stalled_act():
    found = feed.entries(acts())
    assert [e["id"].split(":", 2)[2] for e in found] == [
        "new:2026-3",
        "stalled:2026-1",
        "new:2026-1",
    ]
    assert found[1]["day"] == date(2026, 7, 1)  # 2 January and 180 days
    root = ET.fromstring(feed.atom(acts(), "2026-12-14", "https://x.example/"))
    entries = root.findall(f"{ATOM}entry")
    assert len(entries) == 3
    assert entries[0].find(f"{ATOM}link").get("href") == "https://x.example/acts/2026-3.html"
    assert root.find(f"{ATOM}updated").text == "2026-12-14T00:00:00Z"


def test_the_feed_says_when_an_act_is_in_the_list_and_when_it_could_not_be_read():
    done = acts()[2] | {
        "status": "complete",
        "awaited": "1",
        "days": "9",
        "last_arrived": "2026-12-10",
    }
    unread = acts()[2] | {"act": "2026/4", "reading": "cannot tell", "status": "cannot tell"}
    found = {e["id"].split(":", 2)[2]: e for e in feed.entries([done, unread])}
    assert set(found) == {"new:2026-3", "complete:2026-3", "unread:2026-4"}
    assert found["complete:2026-3"]["day"] == date(2026, 12, 10)
    assert "act 2026/3" in found["complete:2026-3"]["text"]


def test_the_feed_does_not_change_when_only_the_day_of_the_data_moves():
    first = [e["text"] for e in feed.entries(acts())]
    moved = [a | {"as_of": "2027-01-01"} for a in acts()]
    assert first == [e["text"] for e in feed.entries(moved)]


IDS = (
    "eu_id,first_seen,gone,as_of\nEU.1,,,2026-12-14\nEU.2.3,2026-05-01,,2026-12-14\n"
    "EU.4.5,2026-06-01,2026-07-01,2026-12-14\nEU.6.7,2026-12-01,,2026-12-14\n"
)


def test_a_record_counts_from_the_day_its_list_version_was_made_not_from_the_day_we_saved_it():
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE list_version AS SELECT * FROM (VALUES
            ('a', '2025-12-30T10:00:00+01:00'), ('b', '2026-01-16T17:00:00+01:00'))
            t(version, generated_at);
        CREATE TABLE list_day AS SELECT * FROM (VALUES
            ('a', DATE '2026-01-01'), ('a', DATE '2026-01-10'), ('b', DATE '2026-01-22'))
            t(version, day);
        CREATE TABLE record_history AS SELECT * FROM (VALUES
            ('EU.1.1', DATE '2026-01-01', NULL), ('EU.1.2', DATE '2026-01-01', DATE '2026-01-22'),
            ('EU.1.3', DATE '2026-01-22', NULL)) t(eu_id, first_seen, gone);
        CREATE TABLE arrival AS SELECT 'r' AS row_id, 'arrived' AS result, 'EU.1.3' AS eu_id;
        CREATE TABLE annex_row AS SELECT 'r' AS row_id, '2026/1' AS act;
        CREATE TABLE act AS SELECT '2026/1' AS act, DATE '2026-01-05' AS published;
    """)
    assert dataset.listings(con, "2026-01-22").splitlines()[1:] == [
        "EU.1.1,,,,,2026-01-22",
        "EU.1.2,,2026-01-16,,,2026-01-22",
        "EU.1.3,2026-01-16,,2026/1,2026-01-05,2026-01-22",
    ]


def test_every_day_in_the_published_listings_is_the_day_of_a_list_version():
    listings = ROOT / "site" / "dataset" / "listings.csv"
    versions = ROOT / "site" / "data" / "versions.json"
    if not (listings.exists() and versions.exists()):
        pytest.skip("not built here")
    days = {v["day"] for v in json.loads(versions.read_text())}
    rows = list(csv.DictReader(listings.read_text().splitlines()))
    assert {r[k] for r in rows for k in ("first_seen", "gone")} - {""} <= days


def test_a_missing_record_is_found_and_only_ids_are_reported():
    yours, unreadable = compare.read_yours(
        "eu_id,label,added\nEU.2.3,Some Name Ltd,2026-05-04\nEU.4.5,x,2026-06-02\nEU.9.9,y,\n"
    )
    assert unreadable == 0
    result = compare.compare(yours, compare.read_ours(IDS), date(2026, 12, 14))
    assert result["missing"] == ["EU.1", "EU.6.7"]
    assert result["unknown"] == ["EU.9.9"]
    assert result["removed"] == ["EU.4.5"]
    assert result["lags"] == [3, 1]  # EU.4.5 is gone, yet its day is known
    text = "\n".join(compare.report(result, len(yours), unreadable, date(2026, 12, 14)))
    assert "Some Name" not in text and "Missing from yours: 2 of 3" in text


def test_the_day_decides_what_ours_held_and_unreadable_days_are_counted():
    ours = compare.read_ours(IDS)
    result = compare.compare({"EU.4.5": None}, ours, date(2026, 6, 15))
    assert result["missing"] == ["EU.1", "EU.2.3"]  # EU.6.7 was not yet in the list
    yours, unreadable = compare.read_yours("id;added\nEU.2.3;yesterday\n")
    assert yours == {"EU.2.3": None} and unreadable == 1


def test_the_comparison_prints_no_other_value_of_the_file(tmp_path, capsys, monkeypatch):
    mine = tmp_path / "yours.csv"
    mine.write_text("eu_id,name,added\nEU.2.3,Zzyzx Qwerty,2026-05-02\n")
    ours = tmp_path / "ours.csv"
    ours.write_text(IDS)
    argv = ["compare", str(mine), "--ours", str(ours), "--out", str(tmp_path / "o.csv")]
    monkeypatch.setattr("sys.argv", argv)
    assert compare.main() == 0
    assert "Zzyzx" not in capsys.readouterr().out + (tmp_path / "o.csv").read_text()


def test_the_published_files_hold_no_list_name():
    site = ROOT / "site"
    if not (site / "feed.xml").exists():
        pytest.skip("not built here")
    names = list_names()
    paths = [site / "feed.xml", ROOT / "CITATION.cff", *(site / "dataset").glob("*.*")]
    for path in paths:
        if path.suffix == ".html":  # prose: a short name can stand inside a longer word
            assert not rebuild.names_in(path.read_text(), names), path.name
            continue
        text = path.read_text().casefold()
        assert not [n for n in names if n in text], path.name


def test_the_site_files_are_current():
    if not (ROOT / "site" / "feed.xml").exists():
        pytest.skip("not built here")
    assert feed.FEED.read_text() == feed.build()
