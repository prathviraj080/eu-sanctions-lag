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
        "published": "2026-01-02", "in_force": "2026-01-03",
        "reading": "new listings", "status": "part arrived",
        "stalled": False, "age": 40, "new_listings": 3, "already_listed": 0, "awaited": 3,
        "arrived": 2, "possibly_listed": 0, "listed_elsewhere": 0, "in_list_before": 0,
        "first_arrived": "2026-01-05", "last_arrived": "2026-01-20", "days": None,
        "at_least": 40, "arrivals": [{"day": "2026-01-05", "arrived": 1},
                                     {"day": "2026-01-20", "arrived": 2}],
        "gaps": [{"reason": "late", "rows": 0}, {"reason": "unexplained", "rows": 1}],
        "quality": [{"rule": "kind", "eu_id": "EU.12.3", "row_id": "2026/1 I entity 2",
                     "checked": "real", "standing": False, "list_date": None, "act_date": None}],
        "missing": ["2026/1 I entity 3"],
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
                    "list_date": None,
                    "act_date": None,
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
        "october": [], "stalled": [], "waiting": [],
    }  # fmt: skip
    assert page.valid(summary, page.SCHEMA["summary"]) == []
    empty = render.pages({})
    articles = {f"articles/{a.slug}.html" for a in render.ARTICLES}
    assert set(empty) == articles | {
        "index.html",
        "acts.html",
        "register.html",
        "check.html",
        "method.html",
        "corrections.html",
        "dashboard.html",
        "feed.html",
        "articles/index.html",
        "october.html",
    }
    assert empty["index.html"].count('class="missing"') == 2  # the figures and the open acts
    assert 'class="figures"' not in empty["index.html"]
    assert empty["acts.html"].count('class="missing"') == 1
    assert "{{" not in "".join(empty.values()), "a template has a word that nothing fills in"
    only_acts = render.pages({"acts": [act]})
    assert "acts/2026-1.html" in only_acts and "2 of 3" in only_acts["acts.html"]
    assert only_acts["index.html"].count('class="missing"') == 1  # the summary
    one = render.pages({"acts": [act], "summary": summary})["acts/2026-1.html"]
    assert "2 of 3 new listings had arrived on 11 February 2026" in one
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
    text = render.rules_table({"quality": quality})
    assert (
        '<td class="num" data-label="Records">5</td>'
        '<td class="num" data-label="Still in the newest list">0</td>' in text
    )
    assert "1 of 4 differ from the act; 3 repeat what the act itself holds" in text
    assert "2 of 2 differ from the act" in text
    page_of_act = render.act_page(invented_act(), None)
    assert "No, replaced" in page_of_act and "it no longer is in the newest version" in page_of_act


def test_both_dates_of_a_hit_come_from_its_evidence():
    hit = {"rule": "act date", "evidence": "list: published 2026-06-15, in force 2026-06-16; "
           "Official Journal: published 2026-06-15, in force 2026-10-12"}  # fmt: skip
    assert page.two_dates(hit) == ("2026-06-16", "2026-10-12")
    hit = {"rule": "listing date", "evidence": "designation date 2026-06-09; the row's date of "
           "listing 2026-07-23"}  # fmt: skip
    assert page.two_dates(hit) == ("2026-06-09", "2026-07-23")
    assert page.two_dates({"rule": "kind", "evidence": "arrived 2026-06-09"}) == (None, None)


def test_an_act_newer_than_the_list_is_not_called_late():
    act = invented_act(status="not arrived", arrived=0, arrivals=[], age=5, published="2026-02-06")
    s = {"as_of": "2026-02-11", "version_day": "2026-02-01"}
    assert "newer than the newest version" in render.verdict(act, s)
    assert not render.newer(act, s | {"version_day": "2026-02-06"})


def test_what_has_no_text_yet_is_named_with_a_link():
    act = {"act": "2026/2", "celex": "32026R0002", "published": "2026-02-01"}
    fix = {"act": "2026/1", "celex": "32026R0001R(01)", "published": "2026-02-02"}
    assert render.not_included(None) == render.not_included({"waiting": []}) == ""
    text = render.not_included({"waiting": [act]})
    assert "1 act not included yet" in text and "CELEX:32026R0002" in text
    text = render.not_included({"waiting": [act, fix]})
    assert "2 official texts not included yet" in text and "a correction of 2026/1" in text


def test_an_act_s_timeline_is_in_order_and_ends_at_what_is_so():
    act = invented_act()
    text = render.timeline(act, {"as_of": "2026-02-11"})
    days = ["published in", "1 listing in the list, day 3", "day 18", "30 days", "still waiting"]
    assert [text.index(d) for d in days] == sorted(text.index(d) for d in days)
    done = invented_act(status="complete", arrived=3, days=30, last_arrived="2026-02-01",
                        arrivals=[{"day": "2026-02-01", "arrived": 3}])  # fmt: skip
    text = render.timeline(done, None)
    assert "still waiting" not in text and "Not complete" not in text


def test_every_link_and_file_inside_the_site_exists():
    """Links, scripts and style sheets of every page, and the parts of a page they name."""
    if not (page.SITE / "index.html").exists():
        pytest.skip("no site built here")
    texts = {p: p.read_text() for p in page.SITE.rglob("*.html") if "vendor" not in p.parts}
    for path, text in texts.items():
        for target in re.findall(r'(?:href|src)="([^"]+)"', text):
            if re.match(r"[a-z]+:", target):
                continue
            file, _, part = target.partition("#")
            other = (path.parent / file).resolve() if file else path
            other = other / "index.html" if other.is_dir() else other
            assert other.exists(), f"{path.name}: {target}"
            if part and other in texts:
                assert f'id="{part}"' in texts[other], f"{path.name}: {target}"


def test_every_page_has_the_same_shell():
    """One app: every page, the dashboard and the dataset page included, has the same header."""
    from sanctions_lag import dataset

    def header(html: str) -> str:
        part = html[html.index('<header class="site-header') : html.index("</header>")]
        return re.sub(r' aria-current="page"|(\.\./)+', "", part)

    built = render.pages({"acts": [invented_act()]})
    pages = {k: v for k, v in built.items() if k.endswith(".html") and k != "october.html"}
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
