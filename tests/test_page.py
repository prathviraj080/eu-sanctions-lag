"""The page: the JSON schema, no list name in the site, and parts without their data."""

import gzip
import json
import re
from datetime import date
from html import unescape
from pathlib import Path

import duckdb
import pytest

from sanctions_lag import page, render

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = "data/work/sanctions.duckdb"


def invented_act(**changes) -> dict:
    act = {
        "act": "2026/1", "celex": "32026R0001", "programme": "UKR", "un": False,
        "published": "2026-01-02", "reading": "new listings", "status": "part arrived",
        "stalled": False, "age": 40, "new_listings": 3, "already_listed": 0, "awaited": 3,
        "arrived": 2, "possibly_listed": 0, "listed_elsewhere": 0, "in_list_before": 0,
        "first_arrived": "2026-01-05", "last_arrived": "2026-01-20", "days": None,
        "at_least": 40, "arrivals": [{"day": "2026-01-05", "arrived": 1},
                                     {"day": "2026-01-20", "arrived": 2}],
        "gaps": [{"reason": "late", "rows": 0}, {"reason": "unexplained", "rows": 1}],
        "quality": [{"rule": "kind", "eu_id": "EU.12.3", "row_id": "2026/1 I entity 2",
                     "checked": "real", "standing": False}],
        "details": [{"detail": "alias", "listings": 3, "published": 1, "arrived_listings": 2,
                     "arrived": 1, "lost": 0, "gained": 0, "differs": None}],
    }  # fmt: skip
    return act | changes


def test_the_schema_takes_only_numbers_dates_ids_and_fixed_words():
    assert page.valid([invented_act()], page.SCHEMA["acts"]) == []
    for bad in (
        invented_act(programme="Invented Person"),  # a name where a code belongs
        invented_act(status="arrived, mostly"),  # not one of the fixed words
        invented_act(age=True),  # a boolean is no count
        invented_act(note="free text"),  # a key the schema doesn't know
        invented_act(
            quality=[
                {
                    "rule": "kind",
                    "eu_id": "Invented Company Ltd",
                    "row_id": None,
                    "checked": "real",
                    "standing": True,
                }
            ]
        ),  # fmt: skip
        invented_act(arrivals=[{"day": "5 January", "arrived": 1}]),
    ):
        assert page.valid([bad], page.SCHEMA["acts"]), "the schema let an unexpected value pass"
    problems = page.valid({"x": "Invented Person"}, {"x": "act"}, "f")
    assert problems == ["f.x: not a act"] and "Invented" not in problems[0]


def test_the_exported_files_pass_the_schema():
    if not (page.SITE / "data" / "summary.json").exists():
        pytest.skip("no exported files here")
    files, problems = page.load()
    assert problems == [] and set(files) == set(page.FILES)


def list_names() -> set[str]:
    """Every full name of every saved list version, and every name of the annex rows (the names
    of an act that no list holds yet)."""
    raw = sorted((ROOT / "data" / "raw").glob("eu_*/*/source.xml.gz"))
    if not raw:
        pytest.skip("no saved list here")
    names = set()
    for path in raw:
        xml = gzip.decompress(path.read_bytes()).decode()
        names |= {n.casefold() for n in re.findall(r'wholeName="([^"]{4,})"', xml)}
    if (ROOT / DB_PATH).exists():
        con = duckdb.connect(str(ROOT / DB_PATH), read_only=True)
        names |= {v.casefold() for (v,) in con.execute(
            "SELECT DISTINCT value FROM annex_field WHERE field = 'name'").fetchall()
            if len(v) >= 4}  # fmt: skip
    return names


def test_the_site_holds_no_list_name():
    """Every full name of the saved lists and annexes: anywhere in the JSON files, and as whole
    words in the HTML (names of two words or more, as an English word can equal a one-word name)."""
    if not (page.SITE / "index.html").exists():
        pytest.skip("no site built here")
    names = list_names()
    for path in sorted((page.SITE / "data").glob("*.json")):
        text = path.read_text().casefold()
        assert not [n for n in names if n in text], path.name
    long = [n for n in names if " " in n]
    for path in sorted(page.SITE.rglob("*.html")):
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", path.read_text())).casefold().split())
        found = [n for n in long if n in text and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)]
        assert not found, path.name


def test_each_part_without_its_data_says_so_and_shows_no_number():
    act = invented_act()
    counts = dict.fromkeys(page.COUNTS, 0)
    summary = {
        "as_of": "2026-02-11", "version": "a" * 40, "version_day": "2026-01-20", "versions": 3,
        "first_day": "2026-01-01", "headline_days": 30, "stalled_days": 180,
        "headline": counts, "headline_un": counts,
        "listings": {"new_listings": 3, "already_listed": 0, "awaited": 3, "arrived": 2},
        "gaps": [], "listed_elsewhere": 0, "quality": [], "latest": "2026/1",
        "october": [], "stalled": [],
    }  # fmt: skip
    assert page.valid(summary, page.SCHEMA["summary"]) == []
    empty = render.pages({})
    assert set(empty) == {
        "index.html",
        "method.html",
        "corrections.html",
        "dashboard.html",
        "feed.html",
        "october.html",
        "style.css",
        "shell.css",
    }
    assert empty["index.html"].count('class="missing"') == 3
    assert 'class="lead"' not in empty["index.html"]
    only_acts = render.pages({"acts": [act]})
    assert "acts/2026-1.html" in only_acts and "2 of 3" in only_acts["index.html"]
    assert only_acts["index.html"].count('class="missing"') == 2  # summary and versions
    one = render.pages({"acts": [act], "summary": summary})["acts/2026-1.html"]
    assert "2 of 3 awaited listings had arrived on 11 February 2026" in one
    assert "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32026R0001" in one
    assert "EU.12.3" in one and "not a screening tool" in one


def test_the_headline_of_the_page_is_that_of_the_method():
    acts = [invented_act(), invented_act(act="2026/2", status="complete", days=10, arrived=3),
            invented_act(act="2026/3", published="2026-02-01", status="not arrived"),
            invented_act(act="2026/4", un=True, status="not arrived")]  # fmt: skip
    counts = page.headline(acts, page.date(2026, 2, 11), un=False)
    assert counts == {"acts": 2, "complete": 1, "part_arrived": 1, "not_arrived": 0,
                      "complete_within_30_days": 1, "younger": 1, "nothing_new": 0,
                      "cannot_tell": 0}  # fmt: skip
    assert page.headline(acts, page.date(2026, 2, 11), un=True)["not_arrived"] == 1
    assert json.dumps(counts)


def test_what_stands_is_shown_apart_from_what_arrived_wrong():
    """A hit that was replaced is not counted as standing, and a duplicate that the act
    itself holds is not called a difference between the list and the act."""
    quality = [
        {"rule": "kind", "hits": 5, "standing": 0, "acts": 1, "drawn": 2, "real": 2, "repeats": 0},
        {"rule": "duplicate", "hits": 4, "standing": 4, "acts": 4, "drawn": 4, "real": 1,
         "repeats": 3},
    ]  # fmt: skip

    def version(day, kind):
        return {"day": day, "quality": [{"rule": "kind", "standing": kind},
                                        {"rule": "duplicate", "standing": 4}]}  # fmt: skip

    versions = [version("2026-01-01", 0), version("2026-01-05", 5), version("2026-01-09", 0)]
    s = {"version_day": "2026-01-09", "quality": quality}
    text = render.rules_part(s, versions)
    assert "5 hits arrived, 0 stand in the version of 9 January 2026" in text
    assert "in use from 5 January 2026 (5 stood)" in text
    assert "1 of 4 drawn differ from the act; 3 repeat what the act itself holds" in text
    assert "2 of 2 drawn differ from the act" in text
    assert "Duplicate" not in text and "Same in the act" not in text
    assert "no, replaced" in render.act_page(invented_act(), None)


def test_every_page_has_the_same_shell():
    """One app: every page, the dashboard and the dataset page included, has the same header."""
    from sanctions_lag import dataset

    def header(html: str) -> str:
        part = html[html.index('<header class="Header') : html.index("</header>")]
        return re.sub(r' aria-current="page"|(\.\./)+', "", part)

    built = render.pages({"acts": [invented_act()]})
    pages = {k: v for k, v in built.items() if k.endswith(".html")}
    empty = dict.fromkeys(dataset.CSV_FILES, "a\n")
    pages["dataset/index.html"] = dataset.index_html(empty, "2026-02-11")
    shells = {header(html) for html in pages.values()}
    assert len(shells) == 1, sorted(pages)
    for path, html in pages.items():
        assert html.count('aria-current="page"') <= 1, path
        assert 'href="' + "../" * path.count("/") + 'vendor/primer-21.5.1.css"' in html, path


def test_a_version_counts_from_the_day_it_was_made_not_saved():
    start = date(2026, 4, 1)
    assert page.version_day("2026-12-16T17:36:34.526+01:00", start) == date(2026, 12, 16)
    assert page.version_day("2026-03-31T15:00:00.000+02:00", start) == start
