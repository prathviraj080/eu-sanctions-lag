"""Build the DuckDB database of docs/tables.md from the saved files, and check it.

`build` deletes the database and loads every list version and every act again. Nothing in it is
edited by hand. It holds names, so it lives in data/work/, which Git ignores. `check` runs the
database checks, including a second build that must give the same tables. Both print counts and
checksums, never names.

    python -m sanctions_lag.database build
    python -m sanctions_lag.database check
"""

import argparse
import csv
import gzip
import hashlib
import re
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from xml.etree import ElementTree

import duckdb

from sanctions_lag.acts import bases, read_register, saved_text
from sanctions_lag.annexes import HEADING, feeds, key, lines, read_all, sections, text
from sanctions_lag.archive import DATA, FIRST_DAY, read_manifest

NS = "{http://eu.europa.ec/fpi/fsd/export}"
SOURCES = ("eu_commission", "eu_fsf")  # on a day that has both, the first wins
LONG_NUMBER = re.compile(r"(?<!\d)\d{10,15}(?!\d)")
NO_NUMBERS = ("regulation", "publicationUrl", "regulationSummary")  # links and act numbers

SCHEMA = """
CREATE TABLE list_version (
    version VARCHAR PRIMARY KEY, generated_at VARCHAR NOT NULL, records INTEGER NOT NULL);
CREATE TABLE list_day (
    day DATE PRIMARY KEY, version VARCHAR NOT NULL, source VARCHAR NOT NULL);
CREATE TABLE record_content (
    content_id VARCHAR PRIMARY KEY, eu_id VARCHAR NOT NULL, kind VARCHAR, programme VARCHAR,
    act VARCHAR, designation_date DATE, un_id VARCHAR);
CREATE TABLE list_record (
    version VARCHAR, eu_id VARCHAR, content_id VARCHAR NOT NULL, PRIMARY KEY (version, eu_id));
CREATE TABLE record_field (
    content_id VARCHAR, element VARCHAR, item_id VARCHAR, place INTEGER, field VARCHAR,
    value VARCHAR NOT NULL, PRIMARY KEY (content_id, element, item_id, place, field));
CREATE TABLE record_link (
    old_id VARCHAR, new_id VARCHAR, type VARCHAR NOT NULL, evidence VARCHAR NOT NULL,
    version VARCHAR NOT NULL, PRIMARY KEY (old_id, new_id));
CREATE TABLE act (
    act VARCHAR PRIMARY KEY, celex VARCHAR NOT NULL, base VARCHAR, signed DATE, published DATE,
    in_force DATE, checksum VARCHAR NOT NULL, result VARCHAR NOT NULL, reason VARCHAR,
    un BOOLEAN NOT NULL, recital_person INTEGER, recital_entity INTEGER, recital_entry INTEGER);
CREATE TABLE act_decision (
    act VARCHAR, decision VARCHAR, chosen BOOLEAN NOT NULL, how VARCHAR,
    PRIMARY KEY (act, decision));
CREATE TABLE annex_feed (
    base VARCHAR, annex VARCHAR, programme VARCHAR, feeds BOOLEAN NOT NULL, un BOOLEAN NOT NULL,
    evidence VARCHAR NOT NULL, PRIMARY KEY (base, annex));
CREATE TABLE corrigendum (
    corrigendum VARCHAR PRIMARY KEY, act VARCHAR NOT NULL, published DATE, english BOOLEAN NOT NULL,
    changes VARCHAR, applied BOOLEAN NOT NULL);
CREATE TABLE annex_row (
    row_id VARCHAR PRIMARY KEY, act VARCHAR NOT NULL, annex VARCHAR, section VARCHAR NOT NULL,
    action VARCHAR NOT NULL, row_printed VARCHAR NOT NULL, row_now VARCHAR NOT NULL,
    repeat_of VARCHAR, deleted_on DATE, moved_from VARCHAR);
CREATE TABLE annex_field (
    row_id VARCHAR, field VARCHAR, position INTEGER, source VARCHAR, value VARCHAR NOT NULL,
    PRIMARY KEY (row_id, field, position, source));

CREATE VIEW listing AS
WITH RECURSIVE chain(eu_id, listing_id) AS (
    SELECT DISTINCT eu_id, eu_id FROM list_record
    WHERE eu_id NOT IN (SELECT new_id FROM record_link WHERE type = 'reissued')
    UNION ALL
    SELECT link.new_id, chain.listing_id FROM chain
    JOIN record_link link ON link.old_id = chain.eu_id AND link.type = 'reissued')
SELECT eu_id, listing_id FROM chain;

CREATE VIEW record_history AS
WITH days AS (
    SELECT version, min(day) AS first_day, max(day) AS last_day FROM list_day GROUP BY ALL),
seen AS (
    SELECT r.eu_id, r.content_id, d.first_day, d.last_day,
        lag(r.content_id) OVER (PARTITION BY r.eu_id ORDER BY v.generated_at, v.version) AS before
    FROM list_record r JOIN list_version v USING (version) JOIN days d USING (version)),
spans AS (
    SELECT eu_id, min(first_day) AS first_seen,
        max(first_day) FILTER (before <> content_id) AS last_changed, max(last_day) AS last_seen,
        count(*) AS versions, count(DISTINCT content_id) AS contents
    FROM seen GROUP BY ALL)
SELECT s.eu_id, l.listing_id, s.first_seen, s.last_changed, s.last_seen,
    (SELECT min(day) FROM list_day WHERE day > s.last_seen) AS gone, s.versions, s.contents,
    s.versions < (SELECT count(DISTINCT version) FROM list_day
        WHERE day BETWEEN s.first_seen AND s.last_seen) AS absent_between
FROM spans s JOIN listing l USING (eu_id);

CREATE VIEW record_name AS
SELECT content_id, item_id, place,
    max(value) FILTER (field = 'wholeName') AS whole_name,
    max(value) FILTER (field = 'firstName') AS first_name,
    max(value) FILTER (field = 'middleName') AS middle_name,
    max(value) FILTER (field = 'lastName') AS last_name,
    max(value) FILTER (field = 'nameLanguage') AS language,
    max(value) FILTER (field = 'strong') AS strong
FROM record_field WHERE element = 'nameAlias' GROUP BY ALL;

CREATE VIEW record_birth AS
SELECT content_id, item_id, place,
    max(value) FILTER (field = 'birthdate') AS birthdate,
    max(value) FILTER (field = 'year') AS year,
    max(value) FILTER (field = 'circa') AS circa,
    max(value) FILTER (field = 'countryIso2Code') AS country
FROM record_field WHERE element = 'birthdate' GROUP BY ALL;

CREATE VIEW record_number AS
SELECT content_id, item_id, place,
    max(value) FILTER (field = 'number') AS number,
    max(value) FILTER (field = 'latinNumber') AS latin_number,
    max(value) FILTER (field = 'identificationTypeCode') AS type,
    max(value) FILTER (field = 'countryIso2Code') AS country
FROM record_field WHERE element = 'identification' GROUP BY ALL;
"""

# Each table with its key, sorted by which the checksum of a table is taken.
KEYS = {
    "list_version": ("version",),
    "list_day": ("day",),
    "record_content": ("content_id",),
    "list_record": ("version", "eu_id"),
    "record_field": ("content_id", "element", "item_id", "place", "field"),
    "record_link": ("old_id", "new_id"),
    "act": ("act",),
    "act_decision": ("act", "decision"),
    "annex_feed": ("base", "annex"),
    "corrigendum": ("corrigendum",),
    "annex_row": ("row_id",),
    "annex_field": ("row_id", "field", "position", "source"),
}


# --- the list -----------------------------------------------------------------------------------


def tag(element: ElementTree.Element) -> str:
    return element.tag.split("}")[-1]


def clean(value: str | None) -> str:
    return " ".join((value or "").split())


def canonical(element: ElementTree.Element) -> tuple:
    """The same for the same content, whatever the order of elements and the spaces."""
    attributes = tuple(sorted((k, clean(v)) for k, v in element.attrib.items()))
    children = tuple(sorted(canonical(c) for c in element))
    return tag(element), attributes, clean(element.text), children


def fields(entity: ElementTree.Element) -> list[tuple[str, str, int, str, str]]:
    """Every filled-in field of a record: element, item_id, place, field and value.

    `item_id` is the EU's logicalId of the element or its nearest parent that has one. `place`
    numbers elements of the same kind under the same item, after sorting them by content.
    """
    found = []

    def walk(element: ElementTree.Element, path: str, item: str, place: int) -> None:
        item = element.get("logicalId") or item
        for name, value in element.attrib.items():
            if name != "logicalId" and clean(value):
                found.append((path, item, place, name, clean(value)))
        if clean(element.text):
            found.append((path, item, place, "text", clean(element.text)))
        groups = defaultdict(list)
        for child in element:
            groups[tag(child), child.get("logicalId") or item].append(child)
        for (name, _), children in groups.items():
            inner = name if path == "sanctionEntity" else f"{path}/{name}"
            for number, child in enumerate(sorted(children, key=canonical), 1):
                walk(child, inner, item, number)

    walk(entity, "sanctionEntity", "", 1)
    return sorted(found)


def content_id(found: list[tuple]) -> str:
    return hashlib.sha1(repr(found).encode()).hexdigest()[:16]


def describe(entity: ElementTree.Element, cid: str) -> tuple:
    """The row of record_content."""
    regulation = entity.find(f"{NS}regulation")
    act = (regulation.get("numberTitle") or "").split(" ")[0] if regulation is not None else ""
    subject = entity.find(f"{NS}subjectType")
    return (
        cid,
        entity.get("euReferenceNumber"),
        subject.get("code") if subject is not None else None,
        regulation.get("programme") if regulation is not None else None,
        act or None,
        entity.get("designationDate") or None,
        clean(entity.get("unitedNationId")) or None,
    )


def name_key(name: str) -> str | None:
    """A name with its accents, case, punctuation and word order taken out. Needs two words."""
    folded = unicodedata.normalize("NFKD", name).casefold()
    words = re.findall(r"\w+", "".join(c for c in folded if not unicodedata.combining(c)))
    return " ".join(sorted(words)) if len(words) > 1 else None


def facts(found: list[tuple], row: tuple) -> dict:
    """What linking a reissued ID needs: programme, names, long numbers, births, date and act."""
    names = {name_key(v) for e, _, _, f, v in found if e == "nameAlias" and f == "wholeName"}
    numbers = {
        n
        for e, _, _, f, v in found
        if not any(part in NO_NUMBERS for part in e.split("/")) and f not in NO_NUMBERS
        for n in LONG_NUMBER.findall(v)
    }
    births = {v for e, _, _, f, v in found if e == "birthdate" and f == "birthdate"}
    return {
        "programme": row[3], "act": row[4], "date": row[5],
        "names": names - {None}, "numbers": numbers, "births": births,
    }  # fmt: skip


def evidence(old: dict, new: dict) -> str | None:
    """Why two records of one programme that share a name are one listing, or None if they aren't.

    A long number confirms it. Otherwise they need the same designation date or cited act, and no
    birth date or number may differ.
    """
    if old["numbers"] & new["numbers"]:
        return "number"
    for kind in ("births", "numbers"):
        if old[kind] and new[kind]:
            return None
    same = [w for w, k in (("date", "date"), ("act", "act")) if old[k] and old[k] == new[k]]
    return "name and " + " and ".join(same) if same else None


def link(versions: list[tuple[str, dict[str, dict]]]) -> list[tuple[str, str, str, str, str]]:
    """Pairs of EU IDs that belong together: old, new, type, evidence and the version.

    `versions` gives each version, oldest first, with the facts of each record. A record that
    disappears waits until a new record of the same programme shares a full name with it. See
    "Record IDs that change" in docs/definitions.md.
    """
    links, waiting, continued = [], {}, set()
    seen = set(versions[0][1]) if versions else set()
    for (_, before), (version, now) in zip(versions, versions[1:], strict=False):
        new = sorted(set(now) - seen)
        seen |= set(new)
        gone_now = set(before) - set(now)
        waiting |= {i: before[i] for i in gone_now}
        for old_id in sorted(waiting):
            old = waiting[old_id]
            if old_id in now:  # back under its own ID
                del waiting[old_id]
                continue
            share = [
                i for i in new if now[i]["programme"] == old["programme"]
                and old["names"] & now[i]["names"]
            ]  # fmt: skip
            if not share:
                if old_id in gone_now:  # two became one: an older record with the same number
                    into = [
                        i for i in sorted(set(now) - set(new))
                        if now[i]["programme"] == old["programme"]
                        and old["names"] & now[i]["names"] and old["numbers"] & now[i]["numbers"]
                    ]  # fmt: skip
                    if len(into) == 1:
                        links.append((old_id, into[0], "merged", "number", version))
                        del waiting[old_id]
                continue
            why = {i: evidence(old, now[i]) for i in share}
            fits = [i for i in share if why[i] == "number" or (why[i] and len(share) == 1)]
            del waiting[old_id]
            if not fits:
                reason = "several candidates" if len(share) > 1 else "nothing else agrees"
                links += [(old_id, i, "unclear", reason, version) for i in share]
                continue

            score = {
                i: (-len(old["numbers"] & now[i]["numbers"]), -len(old["names"] & now[i]["names"]))
                for i in fits
            }
            first, *others = sorted(fits, key=lambda i: (score[i], i))
            kind = "merged" if first in continued else "reissued"
            continued.add(first)
            links.append((old_id, first, kind, why[first], version))
            links += [(old_id, i, "split", why[i], version) for i in others]
    return sorted(links)


def official_days(data: Path) -> dict[str, tuple[str, str, str]]:
    """Day: version (SHA-1), source and path of the official XML. The last row of a day wins."""
    days = {}
    for source in reversed(SOURCES):
        for row in read_manifest(data):
            if row["dataset"] == source:
                file = next(f for f in row["files"] if f["name"] == "source.xml")
                days[row["day"]] = (file["sha1"], source, file["path"])
    return days


def read_versions(data: Path, days: dict) -> list[tuple[str, ElementTree.Element]]:
    """Each different file once, oldest generationDate first."""
    paths = {}
    for version, _, path in days.values():
        paths.setdefault(version, path)
    roots = [
        (v, ElementTree.fromstring(gzip.decompress((data / p).read_bytes())))
        for v, p in paths.items()
    ]
    return sorted(roots, key=lambda r: (r[1].get("generationDate"), r[0]))


def list_tables(data: Path) -> dict[str, list[tuple]]:
    days = official_days(data)
    tables = defaultdict(list)
    tables["list_day"] = [(d, v, s) for d, (v, s, _) in sorted(days.items())]
    contents, history = {}, []
    for version, root in read_versions(data, days):
        entities = root.findall(f"{NS}sanctionEntity")
        tables["list_version"].append((version, root.get("generationDate"), len(entities)))
        now = {}
        for entity in entities:
            found = fields(entity)
            cid = content_id(found)
            if cid not in contents:
                row = describe(entity, cid)
                contents[cid] = facts(found, row)
                tables["record_content"].append(row)
                tables["record_field"] += [(cid, *f) for f in found]
            eu_id = entity.get("euReferenceNumber")
            tables["list_record"].append((version, eu_id, cid))
            now[eu_id] = contents[cid]
        history.append((version, now))
    tables["record_link"] = link(history)
    return tables


# --- the acts -----------------------------------------------------------------------------------


def moves(rows: list[dict]) -> dict[str, str]:
    """Added rows that the same act deletes elsewhere under the same name: row_id of each."""

    def names(row: dict) -> set[str]:
        return {key(v) for f, _, v, _ in row["fields"] if f == "name"} - {""}

    deleted = [r for r in rows if r["action"] == "deleted" and names(r)]
    found = {}
    for row in rows:
        if row["action"] == "added":
            same = [d["row_id"] for d in deleted if names(d) & names(row)]
            if len(same) == 1:
                found[row["row_id"]] = same[0]
    return found


def act_tables(data: Path) -> dict[str, list[tuple]]:
    register = read_register(data)
    results = read_all(register, lambda c: saved_text(data, register["texts"], c))
    tables = defaultdict(list)
    for (base, annex), row in sorted(feeds().items()):
        tables["annex_feed"].append(
            (base, annex, None, row["feeds"] == "yes", row["un"] == "yes", row["evidence"])
        )
    for name, act in sorted(register["acts"].items()):
        result = results[name]
        said = result["said"] or {}
        tables["act"].append((
            name, act["celex"], act["base"][0] if len(act["base"]) == 1 else None, act["signed"],
            act["published"], min(act["in_force"], default=None), register["texts"][act["celex"]],
            result["result"], result["reason"], result["un"],
            said.get("person"), said.get("entity"), said.get("entry"),
        ))  # fmt: skip
        for decision in act["decisions"]:
            chosen = decision == act["decision"]
            tables["act_decision"].append(
                (name, decision, chosen, act["decision_how"] if chosen else None)
            )
        for celex, correction in act["corrections"].items():
            changes = result["corrections"].get(celex)
            english = "ENG" in correction["languages"]
            applied = changes not in (None, "no entries")
            tables["corrigendum"].append(
                (celex, name, correction["published"], english, changes, applied)
            )
        moved = moves(result["rows"])
        for row in result["rows"]:
            tables["annex_row"].append((
                row["row_id"], name, row["annex"], row["section"], row["action"],
                row["row_printed"], row["row_now"], None, None, moved.get(row["row_id"]),
            ))  # fmt: skip
            tables["annex_field"] += [
                (row["row_id"], f, position, source, value)
                for f, position, value, source in row["fields"]
            ]
    return tables


# --- building -----------------------------------------------------------------------------------


def load(con: duckdb.DuckDBPyConnection, table: str, rows: list[tuple], folder: Path) -> None:
    """Bulk load through a CSV file. None becomes NULL, and an empty text stays empty."""
    if not rows:
        return
    path = folder / f"{table}.csv"
    with path.open("w", newline="") as handle:
        csv.writer(handle, quoting=csv.QUOTE_NONNUMERIC).writerows(sorted(rows, key=repr))
    try:
        con.execute(f"COPY {table} FROM '{path}' (HEADER false, QUOTE '\"', ESCAPE '\"')")
    except duckdb.Error as error:  # its message can quote a value, and values hold names
        raise RuntimeError(f"{table}: {type(error).__name__}, a key or type is broken") from None
    path.unlink()


def build(path: Path, data: Path = DATA) -> None:
    """Delete the database and build it again from the saved files."""
    tables = list_tables(data) | act_tables(data)
    programmes = {b: r["programme"] for b, r in bases().items()}
    tables["annex_feed"] = [
        (b, a, programmes.get(b), *rest) for b, a, _, *rest in tables["annex_feed"]
    ]
    path.unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        partial = Path(folder) / path.name
        with duckdb.connect(str(partial)) as con:
            con.execute(SCHEMA)
            for table in KEYS:
                load(con, table, tables.get(table, []), Path(folder))
        partial.replace(path)


def checksums(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """One SHA-1 per table over all its rows, sorted by key."""
    found = {}
    for table, columns in KEYS.items():
        digest = hashlib.sha1()
        for row in con.execute(f"SELECT * FROM {table} ORDER BY {', '.join(columns)}").fetchall():
            digest.update(repr(row).encode())
        found[table] = digest.hexdigest()
    return found


# --- checking -----------------------------------------------------------------------------------

ORPHANS = {  # rows that must find their parent: child table and column, parent table and column
    "list_day.version": ("list_day", "version", "list_version", "version"),
    "list_record.version": ("list_record", "version", "list_version", "version"),
    "list_record.content_id": ("list_record", "content_id", "record_content", "content_id"),
    "record_content without version": ("record_content", "content_id", "list_record", "content_id"),
    "record_field.content_id": ("record_field", "content_id", "record_content", "content_id"),
    "record_link.old_id": ("record_link", "old_id", "list_record", "eu_id"),
    "record_link.new_id": ("record_link", "new_id", "list_record", "eu_id"),
    "act_decision.act": ("act_decision", "act", "act", "act"),
    "corrigendum.act": ("corrigendum", "act", "act", "act"),
    "annex_row.act": ("annex_row", "act", "act", "act"),
    "annex_row.moved_from": ("annex_row", "moved_from", "annex_row", "row_id"),
    "annex_field.row_id": ("annex_field", "row_id", "annex_row", "row_id"),
}


def check_keys(con: duckdb.DuckDBPyConnection) -> list[str]:
    problems = []
    unique = dict(KEYS) | {"annex_row": ("act", "annex", "section", "action", "row_printed")}
    for table, columns in [*KEYS.items(), ("annex_row", unique["annex_row"])]:
        cols = ", ".join(columns)
        twice = con.execute(
            f"SELECT count(*) FROM (SELECT {cols} FROM {table} GROUP BY ALL HAVING count(*) > 1)"
        ).fetchone()[0]
        empty = con.execute(
            f"SELECT count(*) FROM {table} WHERE "
            + " OR ".join(f"{c} IS NULL" for c in columns if c != "annex")
        ).fetchone()[0]
        if twice or empty:
            problems.append(f"{table}: {twice} keys used twice, {empty} with an empty key part")
    for side in ("old_id", "new_id"):
        twice = con.execute(
            f"SELECT count(*) FROM (SELECT {side} FROM record_link WHERE type = 'reissued' "
            "GROUP BY ALL HAVING count(*) > 1)"
        ).fetchone()[0]
        if twice:
            problems.append(f"record_link: {twice} IDs reissued twice as {side}")
    for name, (child, column, parent, target) in ORPHANS.items():
        lost = con.execute(
            f"SELECT count(*) FROM {child} WHERE {column} IS NOT NULL AND {column} NOT IN "
            f"(SELECT {target} FROM {parent})"
        ).fetchone()[0]
        if lost:
            problems.append(f"{name}: {lost} rows without their parent")
    lost = con.execute(
        "SELECT count(*) FROM annex_row r JOIN act a USING (act) WHERE a.result <> 'cannot tell' "
        "AND (a.base, r.annex) NOT IN (SELECT (base, annex) FROM annex_feed)"
    ).fetchone()[0]
    if lost:
        problems.append(f"annex_row: {lost} rows on an annex that isn't in annex_feed")
    nameless = con.execute(
        "SELECT count(*) FROM record_content WHERE content_id NOT IN "
        "(SELECT content_id FROM record_name WHERE whole_name IS NOT NULL)"
    ).fetchone()[0]
    nameless_rows = con.execute(
        "SELECT count(*) FROM annex_row WHERE action = 'added' AND row_id NOT IN "
        "(SELECT row_id FROM annex_field WHERE field = 'name')"
    ).fetchone()[0]
    if nameless or nameless_rows:
        problems.append(f"{nameless} records and {nameless_rows} added rows have no name")
    return problems


def check_list(con: duckdb.DuckDBPyConnection, data: Path) -> list[str]:
    """Each version has as many records as its file, the same generation time and the same names."""
    problems = []
    days = official_days(data)
    if con.execute("SELECT count(*) FROM list_day").fetchone()[0] != len(days):
        problems.append("list_day: not one row per day in the manifest")
    paths = {v: p for v, _, p in days.values()}
    if con.execute("SELECT count(*) FROM list_version").fetchone()[0] != len(paths):
        problems.append("list_version: not one row per different file")
    stored = dict(
        con.execute(
            "SELECT version, list(whole_name) FROM list_record JOIN record_name USING (content_id) "
            "WHERE whole_name IS NOT NULL GROUP BY version"
        ).fetchall()
    )
    for version, path in sorted(paths.items()):
        body = gzip.decompress((data / path).read_bytes())
        if hashlib.sha1(body).hexdigest() != version:
            problems.append(f"{version[:8]}: the file doesn't match its checksum")
        records = body.count(b"<sanctionEntity ")
        generated = re.search(rb'generationDate="([^"]+)"', body)[1].decode()
        row = con.execute(
            "SELECT records, generated_at, (SELECT count(*) FROM list_record WHERE version = $v) "
            "FROM list_version WHERE version = $v",
            {"v": version},
        ).fetchone()
        if row != (records, generated, records):
            problems.append(f"{version[:8]}: {records} records in the file, the database has {row}")
        names = Counter(
            clean(a.get("wholeName"))
            for a in ElementTree.fromstring(body).iter(f"{NS}nameAlias")
            if clean(a.get("wholeName"))
        )
        if names != Counter(stored.get(version, [])):
            problems.append(f"{version[:8]}: the names differ from the file")
    return problems


def check_acts(con: duckdb.DuckDBPyConnection, data: Path) -> list[str]:
    """Counts per act equal to the reader and the register, and added rows equal to the recitals."""
    problems = []
    register = read_register(data)
    results = read_all(register, lambda c: saved_text(data, register["texts"], c))
    stored = dict(
        con.execute(
            "SELECT act, (count(DISTINCT row_id), count(f.row_id)) "
            "FROM annex_row LEFT JOIN annex_field f USING (row_id) GROUP BY act"
        ).fetchall()
    )
    for name, result in results.items():
        rows = result["rows"]
        expected = (len(rows), sum(len(r["fields"]) for r in rows))
        if stored.get(name, (0, 0)) != expected:
            problems.append(f"{name}: the database has {stored.get(name)} rows and fields")
    corrections = sum(len(a["corrections"]) for a in register["acts"].values())
    counts = con.execute("SELECT (SELECT count(*) FROM act), (SELECT count(*) FROM corrigendum)")
    if counts.fetchone() != (len(register["acts"]), corrections):
        problems.append("act or corrigendum: not one row per act and correction in the register")
    for celex, checksum in con.execute("SELECT celex, checksum FROM act").fetchall():
        path = data / "raw" / "eurlex" / f"{celex}.html"
        if hashlib.sha1(path.read_bytes()).hexdigest() != checksum:
            problems.append(f"{celex}: the saved text doesn't match its checksum")

    # Added rows against the recitals: per section if they name one, else in total.
    wrong = con.execute("""
        WITH added AS (
            SELECT act, count(*) FILTER (section = 'person') AS person,
                count(*) FILTER (section = 'entity') AS entity, count(*) AS total
            FROM annex_row WHERE action = 'added' GROUP BY act)
        SELECT a.act, a.result FROM act a LEFT JOIN added d USING (act)
        WHERE a.result = 'new listings' AND (
            CASE WHEN a.recital_entry IS NOT NULL OR (a.recital_person IS NULL
                AND a.recital_entity IS NULL) THEN false
            ELSE coalesce(d.person, 0) <> coalesce(a.recital_person, 0)
                OR coalesce(d.entity, 0) <> coalesce(a.recital_entity, 0) END
            OR (a.recital_entry IS NOT NULL AND coalesce(d.total, 0) <>
                coalesce(a.recital_person, 0) + coalesce(a.recital_entity, 0) + a.recital_entry))
        OR (a.result IN ('nothing new', 'not in scope') AND coalesce(d.total, 0) > 0)
        OR (a.result = 'new listings' AND coalesce(d.total, 0) = 0)
        ORDER BY a.act""").fetchall()
    problems += [
        f"{act}: {result}, but the added rows differ from the recitals" for act, result in wrong
    ]
    problems += check_chain(con, data, register)
    return problems


def holes_in(numbers: list[int], printed: set[int]) -> set[int]:
    """The numbers missing between the rows of one annex section. One that an act printed and that
    no row has now was given up by a correction (2026/2574 printed 1846 to 1946, and its correction
    made that 1845 to 1945; the next act starts at 1947), so no act is missing there."""
    numbers = sorted(numbers)
    holes = {n for a, b in zip(numbers, numbers[1:], strict=False) for n in range(a + 1, b)}
    return holes - printed


def check_chain(con: duckdb.DuckDBPyConnection, data: Path, register: dict) -> list[str]:
    """Row numbers on each annex run on from act to act, so that no act seems to be missing.

    A hole is fine only if a saved consolidated text of the regulation holds those rows with a
    listing date before 1 April 2026, so that they come from an act before our period, or if a
    correction gave the number up (`holes_in`).
    """
    problems = []
    rows = con.execute("""
        SELECT a.base, r.annex, r.section, list(r.row_now::INTEGER ORDER BY r.row_now::INTEGER),
            list(TRY_CAST(r.row_printed AS INTEGER))
        FROM annex_row r JOIN act a USING (act)
        WHERE r.action = 'added' AND regexp_full_match(r.row_now, '\\d+') GROUP BY ALL
        """).fetchall()
    for base, annex, section, numbers, printed in sorted(rows, key=lambda r: r[:3]):
        if len(set(numbers)) != len(numbers):
            problems.append(f"{base} {annex} {section}: a row number is used twice")
        holes = holes_in(numbers, set(printed))
        if holes and not older(data, register, base, section, holes):
            problems.append(f"{base} {annex} {section}: {len(holes)} row numbers are missing")
    return problems


def older(data: Path, register: dict, base: str, section: str, holes: set[int]) -> bool:
    """Do the saved consolidated texts of this regulation date all these rows before our period?"""
    dates = defaultdict(set)
    for celex in sorted(register["texts"]):
        if celex[0] != "0" or celex[1:10] != base[1:]:
            continue
        page = ElementTree.fromstring(saved_text(data, register["texts"], celex).encode())
        now = None
        for element in page.iter():
            name = tag(element)
            if name == "p" and len(text(element)) < 80 and HEADING.match(text(element)):
                found = sections(text(element))
                now = found.pop() if len(found) == 1 else now
            elif name == "tr" and now == section:
                cells = [c for c in element if tag(c) == "td"]
                number = re.fullmatch(r"(\d+)\.?", text(cells[0])) if cells else None
                if number and int(number[1]) in holes:
                    for cell in cells:
                        for line in lines(cell):
                            if day := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", line):
                                d, m, y = map(int, day.groups())
                                dates[int(number[1])].add(f"{y}-{m:02d}-{d:02d}")
    first = FIRST_DAY.isoformat()
    return all(dates.get(n) and max(dates[n]) < first for n in holes)


def check(path: Path, data: Path = DATA) -> list[str]:
    """All database checks. The last one builds a second copy and compares every table."""
    with duckdb.connect(str(path), read_only=True) as con:
        problems = check_keys(con) + check_list(con, data) + check_acts(con, data)
        first = checksums(con)
    second = path.with_name(path.stem + "-again.duckdb")
    try:
        build(second, data)
        with duckdb.connect(str(second), read_only=True) as con:
            again = checksums(con)
    finally:
        second.unlink(missing_ok=True)
    problems += [f"{t}: a second build gives other contents" for t in KEYS if first[t] != again[t]]
    return problems


def summary(path: Path) -> str:
    with duckdb.connect(str(path), read_only=True) as con:
        lines = [
            f"{table:15} {con.execute(f'SELECT count(*) FROM {table}').fetchone()[0]:>8} rows  "
            f"{sha1[:12]}"
            for table, sha1 in checksums(con).items()
        ]
        kinds = con.execute(
            "SELECT type, count(*) FROM record_link GROUP BY ALL ORDER BY ALL"
        ).fetchall()
        results = con.execute("SELECT result, count(*) FROM act GROUP BY ALL ORDER BY ALL")
        lines.append("links: " + ", ".join(f"{n} {t}" for t, n in kinds))
        lines.append("acts: " + ", ".join(f"{n} {r}" for r, n in results.fetchall()))
    return "\n".join(lines)


DB = DATA / "work" / "sanctions.duckdb"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("build", "check"))
    args = parser.parse_args()
    if args.command == "build":
        build(DB)
        print(summary(DB))
        return 0
    problems = check(DB)
    print("\n".join(problems) or "every check passes, and a second build gives the same tables")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
