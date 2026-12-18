"""What changed between two list versions, and what the list held on a day (Phase 3).

`changes` names every added, removed, changed and reissued record, and for the last two each
field with its old and new value (P3.1). `noise` tells real changes from moved items, spelling
and word order (P3.2). `check` applies the changes to each version and must get the next one
exactly. `lookup` says whether a record ID was in the list on a day, with the file (P3.4).

    python -m sanctions_lag.changes check
    python -m sanctions_lag.changes lookup EU.123.45 2026-10-20

Values hold names, so nothing here prints one: only counts, record IDs, fields and dates.
"""

import argparse
import re
import sys
from collections import Counter, defaultdict
from datetime import date

import duckdb

from sanctions_lag.database import DB, name_key

RECORDS = """
WITH a AS (SELECT eu_id, content_id FROM list_record WHERE version = $a),
    b AS (SELECT eu_id, content_id FROM list_record WHERE version = $b),
    gone AS (SELECT * FROM a ANTI JOIN b USING (eu_id)),
    new AS (SELECT * FROM b ANTI JOIN a USING (eu_id)),
    reissued AS (
        SELECT g.eu_id AS old_id, n.eu_id AS new_id, g.content_id AS old_c, n.content_id AS new_c
        FROM gone g JOIN listing lg ON lg.eu_id = g.eu_id
        JOIN listing ln ON ln.listing_id = lg.listing_id JOIN new n ON n.eu_id = ln.eu_id)
SELECT 'added', eu_id, NULL, NULL, content_id FROM new
    WHERE eu_id NOT IN (SELECT new_id FROM reissued)
UNION ALL SELECT 'removed', eu_id, NULL, content_id, NULL FROM gone
    WHERE eu_id NOT IN (SELECT old_id FROM reissued)
UNION ALL SELECT 'changed', eu_id, NULL, a.content_id, b.content_id FROM a JOIN b USING (eu_id)
    WHERE a.content_id <> b.content_id
UNION ALL SELECT 'reissued', old_id, new_id, old_c, new_c FROM reissued
"""

FIELDS = """
SELECT element, item_id, place, field, o.value, n.value
FROM (SELECT * FROM record_field WHERE content_id = $old) o
FULL JOIN (SELECT * FROM record_field WHERE content_id = $new) n
    USING (element, item_id, place, field)
WHERE o.value IS DISTINCT FROM n.value
ORDER BY element, item_id, place, field
"""


def versions(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Every version, oldest first, in the order that database.build uses."""
    order = con.execute("SELECT version FROM list_version ORDER BY generated_at, 1").fetchall()
    return [v for (v,) in order]


def changes(con: duckdb.DuckDBPyConnection, a: str, b: str) -> list[tuple]:
    """Every change from version a to version b, one row per field.

    A row is (kind, eu_id, new_id, element, item_id, place, field, old, new, label). Kind is
    added, removed, changed or reissued. An added or removed record has one row without a field;
    `new_id` is filled for a reissued record only. `label` is "real" or the kind of noise.
    """
    found = []
    records = con.execute(RECORDS, {"a": a, "b": b}).fetchall()
    for kind, eu_id, new_id, old_c, new_c in sorted(records, key=lambda r: (r[1], r[0])):
        if kind in ("added", "removed"):
            found.append((kind, eu_id, None, None, None, None, None, None, None, "real"))
            continue
        rows = con.execute(FIELDS, {"old": old_c, "new": new_c}).fetchall()
        found += [
            (kind, eu_id, new_id, *r, label) for r, label in zip(rows, noise(rows), strict=True)
        ]
        if not rows:  # a reissued record whose fields are all the same
            found.append((kind, eu_id, new_id, None, None, None, None, None, None, "real"))
    return found


# --- noise (P3.2) -------------------------------------------------------------------------------


def spelling(value: str) -> str:
    """The value without case, spaces or punctuation."""
    return re.sub(r"[\W_]", "", value.casefold())


def words(value: str) -> str | None:
    """The words of a value in sorted order, or None for a single word."""
    return name_key(value)


LEVELS = (("moved", lambda v: v), ("spelling", spelling), ("word order", words))


def noise(rows: list[tuple]) -> list[str]:
    """For the changed fields of one record, which are noise and which are real.

    Each row is (element, item_id, place, field, old, new). Its old value is something gone and
    its new value something new. A gone value that comes back in another place under the same
    element and field is "moved": the EU renumbered or reordered the items. If it comes back only
    once case, spaces and punctuation are ignored, that is "spelling"; with its words in another
    order, "word order". A row is noise if all its parts are, and then gets the weakest match.
    """
    parts = [
        (i, side, element, field, value)
        for i, (element, _, _, field, old, new) in enumerate(rows)
        for side, value in (("gone", old), ("new", new))
        if value is not None
    ]
    level = {}
    for name, normal in LEVELS:
        pools = defaultdict(lambda: {"gone": [], "new": []})
        for i, side, element, field, value in parts:
            if (i, side) not in level and (key := normal(value)) is not None:
                pools[element, field, key][side].append(i)
        for pool in pools.values():
            for g, n in zip(pool["gone"], pool["new"], strict=False):
                level[g, "gone"] = level[n, "new"] = name
    labels = []
    for i in range(len(rows)):
        mine = [level.get((j, side)) for j, side, *_ in parts if j == i]
        if None in mine:
            labels.append("real")
        else:
            labels.append(max(mine, key=[n for n, _ in LEVELS].index))
    return labels


def summary(found: list[tuple]) -> dict[str, int]:
    """Records per kind, with changed records split into real and noise only."""
    labels = defaultdict(set)
    for kind, eu_id, *_, label in found:
        labels[kind, eu_id].add(label)
    counts = Counter()
    for (kind, _), seen in labels.items():
        if kind == "changed":
            kind = "changed" if "real" in seen else "noise only"
        counts[kind] += 1
    return counts


# --- applying the changes -----------------------------------------------------------------------


def state(con: duckdb.DuckDBPyConnection, version: str, cache: dict) -> dict[str, dict]:
    """Each record of a version with its fields: {(element, item_id, place, field): value}."""
    records = con.execute(
        "SELECT eu_id, content_id FROM list_record WHERE version = $v", {"v": version}
    ).fetchall()
    missing = {c for _, c in records} - set(cache)
    if missing:
        rows = con.execute(
            "SELECT content_id, element, item_id, place, field, value FROM record_field "
            "WHERE content_id IN (SELECT unnest($c))",
            {"c": sorted(missing)},
        ).fetchall()
        for content in missing:
            cache[content] = {}
        for content, *key, value in rows:
            cache[content][tuple(key)] = value
    return {eu_id: cache[c] for eu_id, c in records}


def apply(before: dict[str, dict], found: list[tuple], after: dict[str, dict]) -> list[str]:
    """Apply the changes to `before`. Problems, if the result isn't `after` exactly.

    Added records take their fields from `after`: the changes only name them. Every other field
    comes from `before` and the changes.
    """
    result, problems = dict(before), []
    touched = set()
    for kind, eu_id, new_id, element, item_id, place, field, old, new, _ in found:
        if kind == "removed":
            if result.pop(eu_id, None) is None:
                problems.append(f"{eu_id}: removed, but it wasn't there")
            continue
        if kind == "added":
            result[eu_id] = after.get(eu_id, {})
            continue
        target = new_id if kind == "reissued" else eu_id
        if target not in touched:
            result[target] = dict(result.pop(eu_id, {}))
            touched.add(target)
        if element is None:
            continue
        key = (element, item_id, place, field)
        if result[target].get(key) != old:
            problems.append(f"{eu_id}: {element} {field} wasn't the old value")
        if new is None:
            result[target].pop(key, None)
        else:
            result[target][key] = new
    wrong = sorted(i for i in set(result) | set(after) if result.get(i) != after.get(i))
    if wrong:
        problems.append(f"{len(wrong)} records differ, the first {wrong[0]}")
    return problems


def check(con: duckdb.DuckDBPyConnection) -> tuple[list[str], list[str]]:
    """Apply the changes of every pair of versions in a row, and of the first to the last."""
    order = versions(con)
    dates = dict(con.execute("SELECT version, generated_at[:10] FROM list_version").fetchall())
    pairs = list(zip(order, order[1:], strict=False)) + [(order[0], order[-1])]
    lines, problems, cache = [], [], {}
    for a, b in pairs:
        found = changes(con, a, b)
        trouble = apply(state(con, a, cache), found, state(con, b, cache))
        problems += [f"{dates[a]} to {dates[b]}: {t}" for t in trouble]
        counts = summary(found)
        fields = Counter(label for k, *_, e, _, _, _, _, label in found if e and k == "changed")
        lines.append(
            f"{dates[a]} to {dates[b]}: "
            + ", ".join(f"{counts[k]} {k}" for k in ("added", "removed", "reissued", "changed"))
            + f", {counts['noise only']} noise only"
            + ("; fields " if fields else "")
            + ", ".join(f"{n} {label}" for label, n in sorted(fields.items()))
        )
    return lines, problems


# --- lookup (P3.4) ------------------------------------------------------------------------------


def lookup(con: duckdb.DuckDBPyConnection, eu_id: str, day: date) -> list[str]:
    """Was this record ID in the list on this day? With the file's checksum and generation time."""
    known = con.execute("SELECT count(*) FROM list_record WHERE eu_id = $i", {"i": eu_id})
    lines = []
    if not known.fetchone()[0]:
        lines.append(f"{eu_id} is in none of the saved versions.")
    saved = con.execute(
        "SELECT d.version, v.generated_at, d.source FROM list_day d JOIN list_version v "
        "USING (version) WHERE day = $d",
        {"d": day},
    ).fetchone()
    if saved is None:
        near = con.execute(
            "SELECT max(day) FILTER (day < $d), min(day) FILTER (day > $d) FROM list_day",
            {"d": day},
        ).fetchone()
        lines.append(
            f"No version was saved for {day}, so we cannot tell what the list held that day."
        )
        for label, other in zip(("before", "after"), near, strict=True):
            if other:
                lines.append(f"The nearest saved day {label} it is {other}:")
                lines += [f"  {line}" for line in on_day(con, eu_id, other)]
        return lines + links(con, eu_id)
    return lines + on_day(con, eu_id, day) + links(con, eu_id)


def on_day(con: duckdb.DuckDBPyConnection, eu_id: str, day: date) -> list[str]:
    version, generated, source = con.execute(
        "SELECT d.version, v.generated_at, d.source FROM list_day d JOIN list_version v "
        "USING (version) WHERE day = $d",
        {"d": day},
    ).fetchone()
    there = con.execute(
        "SELECT count(*) FROM list_record WHERE version = $v AND eu_id = $i",
        {"v": version, "i": eu_id},
    ).fetchone()[0]
    lines = [
        f"{eu_id} {'was' if there else 'was not'} in the list on {day}.",
        f"File: SHA-1 {version}, generated {generated}, saved from {source}.",
    ]
    if not there:
        others = con.execute(
            "SELECT r.eu_id FROM listing l JOIN listing m USING (listing_id) "
            "JOIN list_record r ON r.eu_id = m.eu_id AND r.version = $v WHERE l.eu_id = $i",
            {"v": version, "i": eu_id},
        ).fetchall()
        lines += [f"Its listing was there under another ID: {o}." for (o,) in others]
    return lines


def links(con: duckdb.DuckDBPyConnection, eu_id: str) -> list[str]:
    rows = con.execute(
        "SELECT old_id, new_id, type, evidence, generated_at[:10] FROM record_link "
        "JOIN list_version USING (version) WHERE $i IN (old_id, new_id) ORDER BY generated_at",
        {"i": eu_id},
    ).fetchall()
    return [
        f"{old} became {new} ({kind}, on {evidence}) in the version of {when}."
        for old, new, kind, evidence, when in rows
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    find = sub.add_parser("lookup")
    find.add_argument("eu_id")
    find.add_argument("day", type=date.fromisoformat)
    args = parser.parse_args()
    with duckdb.connect(str(DB), read_only=True) as con:
        if args.command == "lookup":
            print("\n".join(lookup(con, args.eu_id, args.day)))
            return 0
        lines, problems = check(con)
    print("\n".join(lines + problems))
    if not problems:
        print(
            f"applying the changes to each version gives the next, for all {len(lines) - 1} pairs "
            "in a row, and the first gives the last"
        )
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
