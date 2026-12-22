"""The dataset: the published CSV files, packaged to be cited and reused.

    python -m sanctions_lag.dataset          # write site/dataset/ and CITATION.cff
    python -m sanctions_lag.dataset check    # are they current, and does every column have a description?

`site/dataset/` holds the latest copy of each CSV file under a stable name, `columns.csv` (every column
described), `datapackage.json` (the same in the Data Package format, with a checksum per file), a small
`index.html`, and one dated copy of everything per month (`site/dataset/2026-12-14/`) that is never
overwritten, so a citation can name a version. Everything in it is a number, a date, an ID or a fixed
word; the files are those of `data/`, copied byte for byte, plus `listings.csv`, one row per record
ID with the day we first saw it, which `sanctions_lag.compare` uses on someone's own computer.
"""

import argparse
import csv
import hashlib
import io
import json
import sys
from html import escape
from pathlib import Path

import duckdb

from sanctions_lag.archive import DATA
from sanctions_lag.database import DB
from sanctions_lag.page import version_day
from sanctions_lag.render import CREDIT, PAGES, PROGRAMMES, REPO, head, layout, table

ROOT = Path(__file__).resolve().parents[2]
LICENCE = {"name": "CC-BY-4.0", "path": "https://creativecommons.org/licenses/by/4.0/",
           "title": "Creative Commons Attribution 4.0"}  # fmt: skip
SITE = ROOT / "site"
OUT = SITE / "dataset"
TITLE = "Delay of new EU sanctions in the consolidated list"
AS_OF = ("as_of", "date", "the last day on which we checked which list version was current")
ACT = ("act", "string", "the EU regulation, such as 2026/2281")
EU_ID = ("eu_id", "string", "the record's EU reference, such as EU.123.45")
ROW = ("row_id", "string", "the added row: act, annex, section and the row number first printed")
DESCRIBED = {
    "arrivals": ("one row per act: published, arrived, days late and status", [
        ACT,
        ("celex", "string", "its EUR-Lex number, such as 32026R2281"),
        ("programme", "string", "the list's code for the programme of its base regulation"),
        ("un", "boolean", "true if the act repeats UN listings; these are never in the headline"),
        ("published", "date", "the day of the Official Journal"),
        ("reading", "string", "new listings, nothing new, not in scope or cannot tell"),
        ("new_listings", "integer", "rows the act adds to an annex that feeds the list, less rows it only moves"),
        ("already_listed", "integer", "of those, rows whose party was already on the same base regulation and got no new record"),
        ("awaited", "integer", "new_listings minus already_listed"),
        ("arrived", "integer", "awaited rows with a record in the list"),
        ("possibly_listed", "integer", "awaited rows not arrived that share a name or one number with an earlier party: a note only"),
        ("listed_elsewhere", "integer", "awaited rows not arrived whose party is in the newest version under another programme: a note only"),
        ("in_list_before", "integer", "arrived rows whose record ID was in the list before the act"),
        ("first_arrived", "date", "the day of the version with the first arrival"),
        ("last_arrived", "date", "the day of the version with the last arrival"),
        ("days", "integer", "complete acts: last_arrived minus published, in calendar days; the same day is 0"),
        ("days_from", "integer", "the lower end if a version may have come out unseen on an unsaved day; empty means exact"),
        ("at_least", "integer", "part arrived and not arrived acts: as_of minus published; the lag is at least this"),
        ("status", "string", "complete, part arrived, not arrived, nothing new or cannot tell"),
        ("stalled", "boolean", "true for an act not complete at 180 days or more; it says nothing about the cause"),
        ("age", "integer", "as_of minus published, in days"),
        AS_OF,
    ]),
    "gaps": ("one row per awaited row that has not arrived on time, with the reason", [
        ROW,
        ("act", "string", "the act of the row"),
        ("published", "date", "the act's day in the Official Journal"),
        ("reason", "string", "removed again, not an asset freeze, late, other spelling, not 30 days old or unexplained"),
        ("eu_id", "string", "for late rows: the record"),
        ("day", "date", "for late rows: the day it arrived"),
        ("days", "integer", "for late rows: the days after publication"),
        ("at_least", "integer", "for rows not arrived: as_of minus published"),
        ("evidence", "string", "one fixed sentence per reason, with IDs, dates and counts only"),
        ("note", "string", "for rows whose party is in the list under another programme: where; empty otherwise"),
        AS_OF,
    ]),
    "quality": ("one row per record that arrived with a difference from its act or the list's own rules", [
        ("rule", "string", "act date, listing date, kind, duplicate or reference"),
        ("act", "string", "the act the hit is about: cited act, act of the row, or for a duplicate the act the first record cites"),
        ROW[:2] + ("the annex row the record answered, if any",),
        ("eu_id", "string", "the record; for a duplicate the first of the pair, the other is in the evidence"),
        ("evidence", "string", "one fixed sentence per rule, with dates, IDs and counts"),
        ("checked", "string", "no (possibly wrong), or the verdict against the official act: real or not real"),
        AS_OF,
    ]),
    "quality-check": ("one row per quality hit drawn and checked against the official act", [
        ("rule", "string", "the hit's rule, as in quality.csv"),
        ACT,
        ROW[:2] + ("the annex row, if any",),
        EU_ID,
        ("verdict", "string", "real, not real or cannot tell"),
        ("facts", "string", "what the check found: counts of citations, dates, the section, shared numbers"),
    ]),
    "quality-history": ("one row per saved list version and quality rule", [
        ("version", "string", "the SHA-1 of the saved list version"),
        ("day", "date", "the day it was generated, in Brussels"),
        ("rule", "string", "one of the five quality rules"),
        ("hits", "integer", "its hits in that version, with the arrivals up to it"),
        ("new", "integer", "hits that were not there in the version before"),
        ("gone", "integer", "hits of the version before that are no longer there"),
        ("standing", "integer", "hits whose record still shows the problem in that version"),
        AS_OF,
    ]),
    "details": ("one row per act and identifying detail: published, arrived, lost and gained", [
        ACT,
        ("detail", "string", "birth date, alias, or tax or registration number"),
        ("listings", "integer", "the act's awaited new listings; for a birth date only its people"),
        ("published", "integer", "of those, how many give the detail in the act"),
        ("arrived_listings", "integer", "of listings, how many arrived"),
        ("arrived", "integer", "of those, how many give the detail in the record they arrived as"),
        ("lost", "integer", "arrived listings that give it in the act and not in the record"),
        ("gained", "integer", "arrived listings that give it in the record and not in the act"),
        ("differs", "integer", "birth date only: act and record both give a full birth date, none in common"),
        AS_OF,
    ]),
    "listings": ("one row per record ID in any saved list version, with the day we first saw it", [
        EU_ID,
        ("first_seen", "date", "the day of the first list version with this record; empty if it was in the first saved version, so older"),
        ("gone", "date", "the day of the first list version without it; empty if still listed"),
        ("act", "string", "the act whose new listing arrived as this record; empty if it arrived for no act we follow"),
        ("published", "date", "the day of that act in the Official Journal"),
        AS_OF,
    ]),
}  # fmt: skip
CSV_FILES = tuple(DESCRIBED)


def listings(con: duckdb.DuckDBPyConnection, as_of: str) -> str:
    """The text of listings.csv, built from the database: IDs and days only."""
    (first_day,) = con.execute("SELECT min(day) FROM list_day").fetchone()
    # A version can be saved days after it was made. It counts from the day it was made, as arrivals do.
    made = {
        saved: version_day(generated, first_day)
        for saved, generated in con.execute(
            "SELECT min(day), generated_at FROM list_day JOIN list_version USING (version) "
            "GROUP BY version, generated_at ORDER BY generated_at"
        ).fetchall()
    }
    rows = con.execute(
        """SELECT h.eu_id, h.first_seen, h.gone, r.act, act.published FROM record_history h
        LEFT JOIN arrival a ON a.eu_id = h.eu_id AND a.result = 'arrived'
        LEFT JOIN annex_row r USING (row_id) LEFT JOIN act ON act.act = r.act
        ORDER BY h.eu_id"""
    ).fetchall()
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([c[0] for c in DESCRIBED["listings"][1]])
    for eu_id, first, gone, act, published in rows:
        since = "" if first == first_day else made[first]
        left = made.get(gone, gone) if gone else ""
        writer.writerow([eu_id, since, left, act or "", published or "", as_of])
    return out.getvalue()


def problems_of(texts: dict[str, str]) -> list[str]:
    """Every CSV must have exactly the described columns, in order, and one row at least."""
    found = []
    for name in CSV_FILES:
        if name not in texts:
            found.append(f"{name}.csv is missing")
            continue
        rows = list(csv.reader(io.StringIO(texts[name])))
        want = [c[0] for c in DESCRIBED[name][1]]
        if not rows or rows[0] != want:
            found.append(f"{name}.csv columns differ from their description")
        elif len(rows) < 2:
            found.append(f"{name}.csv has no rows")
    return found


def read_texts(data: Path, listing_text: str) -> dict[str, str]:
    texts = {}
    for name in CSV_FILES:
        if name != "listings" and (data / f"{name}.csv").exists():
            texts[name] = (data / f"{name}.csv").read_text()
    texts["listings"] = listing_text
    return texts


def as_of_of(texts: dict[str, str]) -> str:
    return next(csv.DictReader(io.StringIO(texts["arrivals"])))["as_of"]


def columns_csv() -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["file", "column", "type", "description"])
    for name, (_, columns) in DESCRIBED.items():
        writer.writerows([f"{name}.csv", *column] for column in columns)
    return out.getvalue()


def datapackage(texts: dict[str, str], as_of: str) -> str:
    resources = []
    for name, (about, columns) in DESCRIBED.items():
        text = texts[name]
        resources.append({
            "name": name, "path": f"{name}.csv", "format": "csv", "mediatype": "text/csv",
            "description": about, "bytes": len(text.encode()),
            "hash": "sha256:" + hashlib.sha256(text.encode()).hexdigest(),
            "rows": text.count("\n") - 1,
            "schema": {"fields": [
                {"name": c[0], "type": c[1], "description": c[2]} for c in columns]},
        })  # fmt: skip
    package = {
        "name": "sanctions-lag",
        "title": TITLE,
        "version": as_of,
        "homepage": PAGES,
        "licenses": [LICENCE],
        "description": (
            "When the EU adds a listing in an act of the Official Journal, how long until it is in "
            "the consolidated list that banks load, and what arrives different. Research data, not a "
            "screening tool. Only numbers, dates, record IDs and fixed words: no names."
        ),
        "sources": [
            {
                "title": "Consolidated list of persons, groups and entities subject to EU financial "
                "sanctions",
                "path": "https://webgate.ec.europa.eu/fsd/fsf",
                "licenses": [{"name": "CC-BY-4.0"}],
                "note": "European Commission, decision 2011/833/EU",
            },
            {
                "title": "EUR-Lex, Official Journal of the European Union",
                "path": "https://eur-lex.europa.eu",
            },
            {
                "title": "OpenSanctions, archive of the Commission's file before 12 December 2026",
                "path": "https://www.opensanctions.org",
            },
        ],
        "credit": CREDIT,
        "resources": resources,
    }
    return json.dumps(package, indent=1) + "\n"


def citation(as_of: str) -> str:
    return f"""cff-version: 1.2.0
message: "If you use this dataset, please cite it as below. It is research data, not a screening tool."
title: "{TITLE}"
type: dataset
version: "{as_of}"
date-released: "{as_of}"
license: CC-BY-4.0
url: "{PAGES}"
repository-code: "{REPO}"
abstract: "How long a new EU sanction takes to reach the consolidated list, act by act, and what arrives
  different. Numbers, dates, record IDs and fixed words only."
authors:
  - name: "sanctions-lag project"
references:
  - type: data
    title: "Consolidated list of persons, groups and entities subject to EU financial sanctions"
    authors:
      - name: "European Commission"
    notes: "Reused under CC BY 4.0, decision 2011/833/EU. All numbers here are ours."
  - type: data
    title: "EUR-Lex: acts of the Official Journal of the European Union"
    authors:
      - name: "Publications Office of the European Union"
  - type: data
    title: "OpenSanctions: archive of the Commission's file before 12 December 2026"
    authors:
      - name: "OpenSanctions"
keywords:
  - sanctions
  - European Union
  - consolidated list
  - data quality
"""


USES = (  # what a reader wants to know, and the file that answers it
    ("How long did each act take?", "arrivals"),
    ("Which listings were late or missing, and why?", "gaps"),
    ("When did a record enter or leave the list?", "listings"),
    ("Which records differ from their act?", "quality"),
    ("Which differences were compared with the act?", "quality-check"),
    ("How did the differences change over time?", "quality-history"),
    ("Do listings have a birth date, alias or number?", "details"),
)


def index_html(texts: dict[str, str], as_of: str) -> str:
    rows = [
        (question, f'<a href="{name}.csv">{name}.csv</a>',
         f"{escape(DESCRIBED[name][0][0].upper() + DESCRIBED[name][0][1:])}",
         f"{texts[name].count(chr(10)) - 1:,}")
        for question, name in USES
    ]  # fmt: skip
    codes = [(code, escape(name)) for code, name in PROGRAMMES.items()]
    cite = f"EU sanctions lag: {TITLE[0].lower() + TITLE[1:]}. Version {as_of}. {PAGES}dataset/ (CC BY 4.0)"
    code = (
        "import pandas as pd\n\n"
        f'acts = pd.read_csv("{PAGES}dataset/arrivals.csv")\n'
        'eu = acts[~acts["un"] & (acts["awaited"] > 0)]\n'
        'print(eu[["act", "published", "status", "days", "at_least"]])'
    )
    body = f"""{head("Data", "Everything behind this site as CSV files, free to reuse. They hold counts, dates and record IDs, and no names.")}
<section aria-labelledby="files"><h2 id="files">Find the right file</h2>
{table(("Question", "File", "What a row is", "Rows"), rows, "Files", (3,))}
<p><a href="columns.csv">columns.csv</a> explains every column. <a href="datapackage.json">datapackage.json</a> has the same for
software, with a checksum per file.</p>
<details><summary>What the programme codes mean</summary>{table(("Code", "Programme"), codes, "Programme codes")}</details></section>
<section aria-labelledby="start"><h2 id="start">Start in Python</h2>
<div class="code"><pre id="code"><code>{escape(code)}</code></pre>
<button type="button" class="btn btn-sm" data-copy="#code">Copy</button></div>
<p>In Excel, choose Data, then From Web, and paste the address of a file.</p></section>
<section aria-labelledby="cite-h"><h2 id="cite-h">Cite it</h2>
<p class="cite" id="cite">{escape(cite)}</p>
<p><button type="button" class="btn btn-sm" data-copy="#cite">Copy</button></p>
<p>The files on this page change twice a day. For a fixed version, use a dated copy: one is kept each month in a folder named after
its day. <a href="{REPO}/tree/main/site/dataset">See the dated copies</a></p></section>
<section aria-labelledby="terms"><h2 id="terms">Terms</h2>
<p>The data is under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>: use it for anything and name the source. It is research
data. Don't use it to screen people or companies.</p></section>"""
    return layout("Data", body, depth=1, as_of=as_of, current="dataset/index.html", path="dataset/",
                  description="The data behind EU sanctions lag as CSV files: per act, per listing and "
                  "per record. No names.")  # fmt: skip


def files_of(texts: dict[str, str]) -> dict[str, str]:
    """Every file of site/dataset/ by name, for these CSV texts."""
    as_of = as_of_of(texts)
    result = {f"{n}.csv": texts[n] for n in CSV_FILES}
    result["columns.csv"] = columns_csv()
    result["datapackage.json"] = datapackage(texts, as_of)
    result["index.html"] = index_html(texts, as_of)
    return result


def write(texts: dict[str, str], out: Path = OUT, root: Path = ROOT) -> list[str]:
    """Write the latest copy, and the dated copy if this month has none. Returns the files written."""
    as_of = as_of_of(texts)
    files = files_of(texts)
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_text(text)
    (root / "CITATION.cff").write_text(citation(as_of))
    if not any(out.glob(f"{as_of[:7]}-??")):
        snapshot = out / as_of
        snapshot.mkdir()
        for name, text in files.items():
            if name != "index.html":
                (snapshot / name).write_text(text)
    return sorted(files)


def stale(texts: dict[str, str], out: Path = OUT, root: Path = ROOT) -> list[str]:
    files = files_of(texts)
    found = [f"dataset/{n} is out of date" for n, t in files.items() if _read(out / n) != t]
    if _read(root / "CITATION.cff") != citation(as_of_of(texts)):
        found.append("CITATION.cff is out of date")
    return found + dated_problems(out)


def dated_problems(out: Path = OUT) -> list[str]:
    """Each dated copy is what a citation names: it must hold `sources` and `credit` and
    each of its files must have the checksum its own datapackage.json gives."""
    found = []
    for folder in sorted(out.glob("????-??-??")):
        try:
            package = json.loads((folder / "datapackage.json").read_text())
        except (OSError, ValueError):
            found.append(f"dataset/{folder.name}: no readable datapackage.json")
            continue
        if not package.get("sources") or not package.get("credit"):
            found.append(f"dataset/{folder.name}: datapackage.json has no sources or credit")
        for resource in package.get("resources", []):
            path = folder / resource["path"]
            ok = (
                path.exists()
                and "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() == (resource["hash"])
            )
            if not ok:
                found.append(f"dataset/{folder.name}/{resource['path']}: checksum differs")
    return found


def _read(path: Path) -> str | None:
    return path.read_text() if path.exists() else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=("build", "check"), default="build")
    args = parser.parse_args()
    with duckdb.connect(str(DB), read_only=True) as con:
        probe = read_texts(DATA, "")
        texts = read_texts(DATA, listings(con, as_of_of(probe)))
    found = problems_of(texts)
    if not found and args.command == "check":
        found = stale(texts)
    if found:
        print("\n".join(found))
        return 1
    if args.command == "build":
        names = write(texts)
        print(f"wrote {len(names)} files to site/dataset/, as of {as_of_of(texts)}")
    else:
        print("the dataset is current and every column is described")
    return 0


if __name__ == "__main__":
    sys.exit(main())
