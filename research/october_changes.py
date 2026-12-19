"""Explain the 1,158 changes between 16 and 23 October 2026.

The figure came from comparing two OpenSanctions exports. This compares the official XML files
of the same weeks (15 and 23 October; the 16th had the same file as the 15th), then shows which
of OpenSanctions' changes each official change explains. OpenSanctions is a check only: the
numbers we stand by are those of the official files.

Prints counts, record IDs and field names only, never a value.

    uv run python research/october_changes.py
"""

import gzip
import json
from collections import Counter, defaultdict
from xml.etree import ElementTree

import duckdb

from sanctions_lag.archive import DATA, read_manifest
from sanctions_lag.changes import changes
from sanctions_lag.database import DB, NS, content_id, fields

BEFORE, AFTER = "2026-10-15", "2026-10-23"


def saved(day: str) -> dict[str, str]:
    row = next(r for r in read_manifest(DATA) if r["dataset"] == "eu_fsf" and r["day"] == day)
    return {f["name"]: f["path"] for f in row["files"]}


def records(day: str) -> dict[str, ElementTree.Element]:
    root = ElementTree.fromstring(gzip.decompress((DATA / saved(day)["source.xml"]).read_bytes()))
    return {e.get("euReferenceNumber"): e for e in root.findall(f"{NS}sanctionEntity")}


def official() -> tuple[set, set]:
    """Records in both files whose bytes differ, and those whose content differs."""
    a, b = records(BEFORE), records(AFTER)
    both = set(a) & set(b)
    raw = {i for i in both if ElementTree.tostring(a[i]) != ElementTree.tostring(b[i])}
    real = {i for i in raw if content_id(fields(a[i])) != content_id(fields(b[i]))}
    print(
        f"Official XML, {BEFORE} to {AFTER}: {len(a):,} and {len(b):,} records, "
        f"{len(both):,} in both"
    )
    print(f"  {len(raw):,} records differ byte for byte")
    print(f"  {len(raw - real):,} of them only in the order of their elements (same content)")
    print(f"  {len(real):,} with a different content")
    return raw - real, real


def fields_changed() -> tuple[set, list]:
    """The changes between the two versions, per sanctions_lag.changes, counted per field."""
    with duckdb.connect(str(DB), read_only=True) as con:
        v = dict(
            con.execute(
                "SELECT day::VARCHAR, version FROM list_day WHERE day IN ($a, $b)",
                {"a": BEFORE, "b": AFTER},
            ).fetchall()
        )
        found = changes(con, v[BEFORE], v[AFTER])
        acts = con.execute(
            "SELECT b.act, a.programme, count(*) FROM list_record x "
            "JOIN list_record y USING (eu_id) "
            "JOIN record_content a ON a.content_id = x.content_id "
            "JOIN record_content b ON b.content_id = y.content_id "
            "WHERE x.version = $a AND y.version = $b AND x.content_id <> y.content_id "
            "GROUP BY ALL ORDER BY ALL",
            {"a": v[BEFORE], "b": v[AFTER]},
        ).fetchall()
    kinds = Counter()
    for kind, *_ in {r[:3]: r for r in found}.values():
        kinds[kind] += 1
    print(
        "sanctions_lag.changes on the same versions: "
        + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))
    )
    print("  the changed records now cite: " + ", ".join(f"{act} ({p}) {n}" for act, p, n in acts))

    per_element = defaultdict(set)
    labels = Counter()
    for kind, eu_id, _, element, _, _, field, _, _, label in found:
        if kind != "changed" or element is None:
            continue
        labels[label] += 1
        if label != "real":
            continue
        top = element.split("/")[0]
        name = f"citation of the act in {top}" if "regulationSummary" in element else top
        if top == "regulation":
            name = "the act it cites (regulation)"
        if element == "sanctionEntity":
            name = f"sanctionEntity {field}"
        per_element[name].add(eu_id)
    print("  changed fields: " + ", ".join(f"{n:,} {k}" for k, n in sorted(labels.items())))
    print("  records with a real change, per part of the record:")
    for name, ids in sorted(per_element.items(), key=lambda x: (-len(x[1]), x[0])):
        print(f"    {len(ids):>3} {name}")
    reissued = [(r[1], r[2]) for r in found if r[0] == "reissued"]
    return {r[1] for r in found if r[0] == "changed"}, sorted(set(reissued))


def entities(day: str) -> tuple[dict, dict]:
    """OpenSanctions' targets, and the EU IDs behind each through its Sanction entities."""
    found, eu = {}, defaultdict(set)
    with gzip.open(DATA / saved(day)["entities.ftm.json"], "rt") as handle:
        for line in handle:
            e = json.loads(line)
            if e.get("target"):
                found[e["id"]] = e
            if e["schema"] == "Sanction":
                for target in e["properties"].get("entity", []):
                    eu[target] |= set(e["properties"].get("authorityId", []))
    return found, eu


def opensanctions(reordered: set, changed: set, reissued: list) -> None:
    a, eu_a = entities(BEFORE)
    b, eu_b = entities(AFTER)

    def values(e):
        return {p: sorted(v) for p, v in e["properties"].items()}

    groups = Counter()
    caption_checks = Counter()
    for i in sorted(set(a) & set(b)):
        x, y = a[i], b[i]
        caption, props = x["caption"] != y["caption"], values(x) != values(y)
        if not (caption or props):
            continue
        groups["changed"] += 1
        ids_a, ids_b = eu_a.get(i, set()), eu_b.get(i, set())
        if props and ids_b & changed:
            groups["  a record whose official content changed"] += 1
        elif props and any(o in ids_a and n in ids_b for o, n in reissued):
            groups["  a record reissued under a new EU ID"] += 1
        elif not props:
            groups["  only the display name (caption), nothing else"] += 1
            names = set(x["properties"].get("name", []) + x["properties"].get("weakAlias", []))
            caption_checks["the new display name is one of its old names"] += y["caption"] in names
            if not ids_b:
                caption_checks["no EU ID found for it"] += 1
            elif ids_b & reordered:
                caption_checks["an EU record of it only changed the order of its elements"] += 1
            else:
                caption_checks["its EU records are byte for byte the same"] += 1
        else:
            groups["  something else"] += 1
    print(f"\nOpenSanctions, the same weeks (a check only): {len(a):,} and {len(b):,} targets")
    print(f"  {len(set(b) - set(a))} added and {len(set(a) - set(b))} removed targets")
    for name, n in groups.items():
        print(f"  {n:,} {name}")
    for name, n in caption_checks.items():
        print(f"      {n:,} {name}")


def main() -> None:
    reordered, real = official()
    changed, reissued = fields_changed()
    assert changed == real, "sanctions_lag.changes and the XML disagree on which records changed"
    print("  reissued: " + ", ".join(f"{o} became {n}" for o, n in reissued))
    opensanctions(reordered, changed, reissued)


if __name__ == "__main__":
    main()
