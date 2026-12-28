"""The page: small JSON files that hold only numbers, and a static site built from them.

    python -m sanctions_lag.page           # export site/data/*.json, check them, build site/
    python -m sanctions_lag.page build     # build site/ from site/data/ alone
    python -m sanctions_lag.page check     # are the JSON files current and valid, the site built?

The JSON files take their numbers from the published CSV files (`data/arrivals.csv`, `gaps.csv`,
`quality.csv`, `details.csv`, `quality-history.csv`) and from the database only what those don't
hold: the day each listing arrived, and the changes from one list version to the next. Every
string in them must be an act number, CELEX number, date, record ID, row ID, programme code,
version checksum or one of the fixed words below (`SCHEMA`, `valid`). The site is plain HTML and
CSS without scripts, so the numbers are in the page itself and nothing loads after it.
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import duckdb

from sanctions_lag import arrival, changes, quality
from sanctions_lag import schema as schema_module
from sanctions_lag.acts import read_register
from sanctions_lag.archive import DATA
from sanctions_lag.database import DB

SITE = Path(__file__).resolve().parents[2] / "site"
FILES = ("summary", "acts", "versions")
OCTOBER = date(2026, 10, 12)  # the worked example of the page, not of the method

# --- the schema ----------------------------------------------------------------------------------

STATUS, READING = schema_module.STATUS, schema_module.READING
LEAVES = schema_module.LEAVES | {
    "status": "|".join(STATUS),
    "reading": "|".join(READING),
    "reason": "|".join(arrival.REASONS),
    "rule": "|".join(quality.RULES),
    "detail": "|".join(quality.DETAILS),
    "checked": r"real|act repeats|not real|no",
    "correction": r"3\d{4}R\d{4}R\(\d\d\)",
}
COUNTS = ("acts", "complete", "part_arrived", "not_arrived", "complete_within_30_days", "younger",
          "nothing_new", "cannot_tell")  # fmt: skip
ACT = {
    "act": "act", "celex": "celex", "programme": ("programme", None), "un": bool,
    "published": "date", "in_force": ("date", None),
    "reading": "reading", "status": "status", "stalled": bool, "age": int,
    "new_listings": int, "already_listed": int, "awaited": int, "arrived": int,
    "possibly_listed": int, "listed_elsewhere": int, "in_list_before": int,
    "first_arrived": ("date", None), "last_arrived": ("date", None), "days": (int, None),
    "at_least": (int, None),
    "arrivals": [{"day": "date", "arrived": int}],
    "gaps": [{"reason": "reason", "rows": int}], "missing": ["row_id"],
    "quality": [{"rule": "rule", "eu_id": "eu_id", "row_id": ("row_id", None),
                 "checked": "checked", "standing": bool, "list_date": ("date", None),
                 "act_date": ("date", None)}],
    "details": [{"detail": "detail", "listings": int, "published": int, "arrived_listings": int,
                 "arrived": int, "lost": int, "gained": int, "differs": (int, None)}],
}  # fmt: skip
SCHEMA = {
    "summary": {
        "as_of": "date", "version": "version", "version_day": "date", "versions": int,
        "first_day": "date", "headline_days": int, "stalled_days": int,
        "headline": dict.fromkeys(COUNTS, int), "headline_un": dict.fromkeys(COUNTS, int),
        "listings": {"new_listings": int, "already_listed": int, "awaited": int, "arrived": int},
        "gaps": [{"reason": "reason", "rows": int}], "listed_elsewhere": int,
        "quality": [{"rule": "rule", "hits": int, "standing": int, "acts": int, "drawn": int,
                     "real": int, "repeats": int}],
        "latest": ("act", None), "october": ["act"], "stalled": ["act"],
        "waiting": [{"act": "act", "celex": ("celex", "correction"), "published": "date"}],
    },
    "acts": [ACT],
    "versions": [{
        "version": "version", "day": "date", "records": int, "added": (int, None),
        "removed": (int, None), "reissued": (int, None), "changed": (int, None),
        "arrived": int,
        "quality": [{"rule": "rule", "hits": int, "standing": int, "new": int, "gone": int}],
    }],
}  # fmt: skip


def valid(value, schema, where: str = "") -> list[str]:
    """`schema.valid` with the leaves of the page."""
    return schema_module.valid(value, schema, where, LEAVES)


# --- the export ---------------------------------------------------------------------------------


def read(path: Path) -> list[dict]:
    with path.open() as handle:
        return list(csv.DictReader(handle))


def number(value: str) -> int | None:
    return int(value) if value != "" else None


def two_dates(hit: dict) -> tuple[str | None, str | None]:
    """The date in the list and the one in the act, for a hit that is about a date."""
    a_day = r"(\d{4}-\d\d-\d\d)"
    if hit["rule"] == "listing date":
        found = [
            re.search(
                rf"designation date {a_day}; the row's date of listing {a_day}", hit["evidence"]
            )
        ]
        pairs = [m.groups() for m in found if m]
    elif hit["rule"] == "act date":
        ours, _, theirs = hit["evidence"].partition("Official Journal:")
        pairs = [
            (a.group(1), b.group(1))
            for word in ("published", "in force")
            if (a := re.search(rf"{word} {a_day}", ours))
            and (b := re.search(rf"{word} {a_day}", theirs))
        ]
    else:
        pairs = []
    return next(((a, b) for a, b in pairs if a != b), (None, None))


def headline(acts: list[dict], as_of: date, un: bool) -> dict[str, int]:
    table = [
        a | {"published": date.fromisoformat(a["published"])} for a in acts if a["un"] == un
    ]  # fmt: skip
    counts = arrival.headline(table, as_of, un)
    return {k.replace(" ", "_"): counts[k.replace("_", " ")] for k in COUNTS}


def export(con: duckdb.DuckDBPyConnection, data: Path = DATA) -> dict[str, object]:
    """The three JSON files. Fails loudly if the CSV files and the database disagree."""
    rows = read(data / "arrivals.csv")
    as_of = date.fromisoformat(rows[0]["as_of"])
    gap_rows = read(data / "gaps.csv")
    gaps = Counter((g["act"], g["reason"]) for g in gap_rows)
    absent = defaultdict(list)  # the annex rows that aren't in the list
    for g in gap_rows:
        if g["reason"] != "late":
            absent[g["act"]].append(g["row_id"])
    hits = read(data / "quality.csv")
    still = quality.standing_now(con)
    # a drawn duplicate that the act itself names twice: the list follows the act
    repeats = {
        (c["rule"], c["act"], c["eu_id"])
        for c in read(data / "quality-check.csv")
        if c["rule"] == "duplicate" and "consolidated text: 2 entries" in c["facts"]
    }
    for h in hits:
        if h["checked"] == "real" and quality.key(h) in repeats:
            h["checked"] = "act repeats"
        h["standing"] = quality.key(h) in still
        h["list_date"], h["act_date"] = two_dates(h)
    details = defaultdict(list)
    for d in read(data / "details.csv"):
        details[d["act"]].append({
            "detail": d["detail"], **{k: int(d[k]) for k in (
                "listings", "published", "arrived_listings", "arrived", "lost", "gained")},
            "differs": number(d["differs"]),
        })  # fmt: skip
    per_day = defaultdict(Counter)
    in_force = dict(con.execute("SELECT act, in_force FROM act").fetchall())
    for act, day, n in con.execute("""
            SELECT r.act, a.day, count(*) FROM arrival a JOIN annex_row r USING (row_id)
            WHERE a.result = 'arrived' GROUP BY ALL""").fetchall():  # fmt: skip
        per_day[act][day] = n
    acts = []
    for a in rows:
        ints = {k: int(a[k]) for k in ("age", "new_listings", "already_listed", "awaited",
                                         "arrived", "possibly_listed", "listed_elsewhere",
                                         "in_list_before")}  # fmt: skip
        running, arrivals = 0, []
        for day in sorted(per_day[a["act"]]):
            running += per_day[a["act"]][day]
            arrivals.append({"day": day.isoformat(), "arrived": running})
        if running != ints["arrived"] or (arrivals and arrivals[-1]["day"] != a["last_arrived"]):
            raise ValueError(f"{a['act']}: the database and arrivals.csv disagree")
        acts.append({
            "act": a["act"], "celex": a["celex"], "programme": a["programme"] or None,
            "un": a["un"] == "true", "published": a["published"],
            "in_force": in_force[a["act"]].isoformat() if in_force.get(a["act"]) else None,
            "reading": a["reading"],
            "status": a["status"], "stalled": a["stalled"] == "true", **ints,
            "first_arrived": a["first_arrived"] or None, "last_arrived": a["last_arrived"] or None,
            "days": number(a["days"]), "at_least": number(a["at_least"]), "arrivals": arrivals,
            "gaps": [{"reason": r, "rows": gaps[a["act"], r]} for r in arrival.REASONS
                     if gaps[a["act"], r]],
            "missing": absent[a["act"]],
            "quality": [{"rule": h["rule"], "eu_id": h["eu_id"], "row_id": h["row_id"] or None,
                         **{k: h[k] for k in ("checked", "standing", "list_date", "act_date")}}
                        for h in hits if h["act"] == a["act"]],
            "details": details[a["act"]],
        })  # fmt: skip
    # hits on acts we don't track (older acts, wrong references) count only in the summary
    summary = {
        "as_of": as_of.isoformat(), "headline_days": arrival.HEADLINE_AGE,
        "stalled_days": arrival.STALLED,
        "headline": headline(acts, as_of, False), "headline_un": headline(acts, as_of, True),
        "listings": {k: sum(a[k] for a in acts)
                     for k in ("new_listings", "already_listed", "awaited", "arrived")},
        "gaps": [{"reason": r, "rows": sum(n for (_, rr), n in gaps.items() if rr == r)}
                 for r in arrival.REASONS],
        "listed_elsewhere": sum(a["listed_elsewhere"] for a in acts),
        "quality": [{
            "rule": rule, "hits": sum(h["rule"] == rule for h in hits),
            "standing": sum(h["rule"] == rule and h["standing"] for h in hits),
            "acts": len({h["act"] for h in hits if h["rule"] == rule}),
            "drawn": sum(h["rule"] == rule and h["checked"] != "no" for h in hits),
            "real": sum(h["rule"] == rule and h["checked"] == "real" for h in hits),
            "repeats": sum(h["rule"] == rule and h["checked"] == "act repeats" for h in hits),
        } for rule in quality.RULES],
        "latest": max((a for a in acts if a["awaited"] and not a["un"]),
                      key=lambda a: (a["published"], a["act"]), default={"act": None})["act"],
        "october": [a["act"] for a in acts
                    if a["published"] == OCTOBER.isoformat() and a["new_listings"]],
        "stalled": [a["act"] for a in acts if a["stalled"]],
        "waiting": read_register(data)["waiting"],  # EUR-Lex has no text of these that we can read
    }  # fmt: skip
    summary |= versions_part(con, acts, summary)
    return {"summary": summary, "acts": acts, "versions": summary.pop("_versions")}


def version_day(generated_at: str, start: date) -> date:
    """The day a version counts from: the day it was generated, in Brussels, as for arrivals. It may
    have been saved later. The first version was there before our first day, `start`."""
    return max(date.fromisoformat(generated_at[:10]), start)


def versions_part(con: duckdb.DuckDBPyConnection, acts: list[dict], summary: dict) -> dict:
    """Each list version: its first day, records, changes from the one before, rows that arrived
    in it and the quality rules (from quality-history.csv)."""
    (start,) = con.execute("SELECT min(day) FROM list_day").fetchone()
    made = con.execute("SELECT version, generated_at FROM list_version").fetchall()
    first = {v: version_day(generated, start) for v, generated in made}
    records = dict(con.execute("SELECT version, records FROM list_version").fetchall())
    order = changes.versions(con)
    history = defaultdict(list)
    for h in read(DATA / "quality-history.csv"):
        counts = {k: int(h[k]) for k in ("hits", "standing", "new", "gone")}
        history[h["version"]].append({"rule": h["rule"], **counts})
    arrived = Counter()
    for a in acts:
        before = 0
        for step in a["arrivals"]:
            arrived[step["day"]] += step["arrived"] - before
            before = step["arrived"]
    table = []
    for i, v in enumerate(order):
        counts = changes.summary(changes.changes(con, order[i - 1], v)) if i else None
        day = first[v].isoformat()
        table.append({
            "version": v, "day": day, "records": records[v],
            **{k: counts[k] if counts else None for k in ("added", "removed", "reissued")},
            "changed": counts["changed"] + counts["noise only"] if counts else None,
            "arrived": arrived.pop(day, 0), "quality": history[v],
        })  # fmt: skip
    if arrived or [t["day"] for t in table] != sorted(t["day"] for t in table):
        raise ValueError("an arrival falls on no version's first day, or versions are out of order")
    if {q["rule"]: q["standing"] for q in summary["quality"]} != {
        q["rule"]: q["standing"] for q in table[-1]["quality"]
    }:
        raise ValueError("what stands in the newest version differs from quality-history.csv")
    return {"_versions": table, "version": order[-1], "version_day": table[-1]["day"],
            "versions": len(order), "first_day": table[0]["day"]}  # fmt: skip


def write(files: dict[str, object], site: Path = SITE) -> None:
    (site / "data").mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        text = json.dumps(value, indent=1, ensure_ascii=True, sort_keys=False) + "\n"
        (site / "data" / f"{name}.json").write_text(text)


def load(site: Path = SITE) -> tuple[dict[str, object], list[str]]:
    """The JSON files that exist and pass the schema, and the problems of the others."""
    files, problems = {}, []
    for name in FILES:
        path = site / "data" / f"{name}.json"
        try:
            value = json.loads(path.read_text())
        except (OSError, ValueError):
            problems.append(f"{path.name} is missing or not JSON")
            continue
        found = valid(value, SCHEMA[name], name)
        if found:
            problems.append(f"{path.name}: {len(found)} values break the schema, first {found[0]}")
        else:
            files[name] = value
    return files, problems


# --- the site -----------------------------------------------------------------------------------


def build(files: dict[str, object], site: Path = SITE) -> list[Path]:
    from sanctions_lag import render

    written = []
    pages = render.pages(files)
    old = set((site / "acts").glob("*.html")) if (site / "acts").exists() else set()
    for relative, html in pages.items():
        path = site / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html)
        written.append(path)
    for path in old - set(written):
        path.unlink()
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=("all", "build", "check"), default="all")
    args = parser.parse_args()
    if args.command in ("all", "check"):
        with duckdb.connect(str(DB), read_only=True) as con:
            fresh = export(con)
        for name in FILES:
            problems = valid(fresh[name], SCHEMA[name], name)
            if problems:
                print(f"{name}: {len(problems)} values break the schema, first {problems[0]}")
                return 1
        if args.command == "all":
            write(fresh)
    files, problems = load()
    if args.command == "check":
        if not problems:
            problems += [f"{n}.json is out of date" for n in FILES if files[n] != fresh[n]]
        from sanctions_lag import render

        for relative, html in render.pages(files).items() if not problems else ():
            path = SITE / relative
            if not path.exists() or path.read_text() != html:
                problems.append(f"site/{relative} is out of date: run python -m sanctions_lag.page")
                break
        print("\n".join(problems) or "the JSON files pass the schema, and the site is current")
        return bool(problems)
    written = build(files)
    s = files.get("summary", {})
    print(f"wrote {len(written)} pages to site/, as of {s.get('as_of', 'unknown')}")
    if "summary" in files:
        print("headline EU: " + ", ".join(f"{n} {k}" for k, n in s["headline"].items()))
    print("\n".join(problems))
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
