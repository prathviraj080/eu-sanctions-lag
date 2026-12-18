"""Check your own list against ours, on your own computer (P8.3).

    python3 src/sanctions_lag/compare.py YOURS.csv [--ours site/dataset/listings.csv]
        [--day 2026-12-14] [--out missing.csv]

Nothing is uploaded and nothing but the Python standard library is used. YOURS can be any text file
(CSV, XML, JSON): every record ID of the form EU.123.45 in it counts. If it is a CSV with a column
`added` (or `date_added`, `loaded`, `first_seen`) holding the day your list got the record, the
lateness is measured too. Only counts and record IDs are printed, never another value of your file;
`--out` saves the missing IDs.

For each record ID of ours that was in the EU list on the day (default: the newest day of ours):
missing means your file lacks it. For each of yours with a day: late is that day minus the day we
first saw the record in the EU list. We save the list daily, so the days are right to within a day.
A record already in the list on our first saved day (1 April 2026) has no known first day and is
left out of the lateness."""

from __future__ import annotations

import argparse
import csv
import re
import statistics
import sys
from datetime import date
from pathlib import Path

ID = re.compile(r"\bEU\.\d+(?:\.\d+)?\b", re.IGNORECASE)
DATE_COLUMNS = ("added", "date_added", "loaded", "first_seen")
BUCKETS = ((0, "same day or 1 day"), (7, "2 to 7 days"), (30, "8 to 30 days"))


def day_of(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError:
        return None


def read_yours(text: str) -> tuple[dict[str, date | None], int]:
    """Record ID to the day your list got it (None if unknown), and the unreadable days."""
    lines = text.splitlines()
    delimiter = max(",;\t", key=lambda d: lines[0].count(d)) if lines else ","
    rows = list(csv.reader(lines, delimiter=delimiter))
    header = [c.strip().lower() for c in rows[0]] if rows else []
    column = next((header.index(c) for c in DATE_COLUMNS if c in header), None)
    found: dict[str, date | None] = {}
    unreadable = 0
    for row in rows:
        for match in ID.findall(" ".join(row)):
            added = None
            if column is not None and column < len(row) and row[column].strip():
                added = day_of(row[column])
                unreadable += added is None
            found[match.upper()] = min(
                filter(None, (found.get(match.upper()), added)), default=None
            )
    return found, unreadable


def read_ours(text: str) -> dict[str, tuple[date | None, date | None]]:
    """Record ID to (first seen, gone). Empty first seen means older than our first saved day."""
    return {
        r["eu_id"]: (day_of(r["first_seen"]), day_of(r["gone"]))
        for r in csv.DictReader(text.splitlines())
    }


def compare(yours: dict[str, date | None], ours: dict, day: date) -> dict:
    listed = {
        i
        for i, (first, gone) in ours.items()
        if (first is None or first <= day) and not (gone and gone <= day)
    }
    missing = sorted(listed - yours.keys())
    lags = [
        (added - ours[i][0]).days
        for i, added in yours.items()
        if added and i in ours and ours[i][0]
    ]
    return {
        "listed": len(listed),
        "missing": missing,
        "unknown": sorted(yours.keys() - ours.keys()),
        "removed": sorted(
            i for i in yours if i in ours and i not in listed and ours[i][1] and ours[i][1] <= day
        ),
        "lags": lags,
        "undated": sum(1 for a in yours.values() if a is None),
    }


def report(result: dict, yours: int, unreadable: int, day: date) -> list[str]:
    lines = [
        f"Our list on {day}: {result['listed']} records. Yours: {yours} record IDs.",
        f"Missing from yours: {len(result['missing'])} of {result['listed']}.",
        f"In yours but never in the EU list we saved: {len(result['unknown'])}.",
        f"In yours but already removed from the EU list on {day}: {len(result['removed'])}.",
    ]
    lags = result["lags"]
    if lags:
        early = sum(1 for lag in lags if lag < 0)
        lines.append(
            f"Lateness, for {len(lags)} records with a day of yours and a known first day of ours:"
        )
        low = -1
        for top, label in BUCKETS:
            lines.append(f"  {label}: {sum(1 for lag in lags if low < lag <= top)}")
            low = top
        lines.append(f"  over 30 days: {sum(1 for lag in lags if lag > 30)}")
        lines.append(f"  before our first sight (dates differ): {early}")
        lines.append(f"  median {statistics.median(lags)} days, longest {max(lags)} days.")
    else:
        lines.append("No lateness: your file has no readable day per record, or none matches ours.")
    if unreadable:
        lines.append(f"{unreadable} days in your file could not be read as YYYY-MM-DD.")
    lines.append("This is a comparison of two lists, not a screening tool.")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("yours", type=Path)
    parser.add_argument(
        "--ours",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "site" / "dataset" / "listings.csv",
    )
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        yours, unreadable = read_yours(args.yours.read_text(errors="replace"))
        text = args.ours.read_text()
    except OSError as error:
        print(f"cannot read {error.filename}")
        return 2
    ours = read_ours(text)
    as_of = day_of(text.splitlines()[1].rsplit(",", 1)[1]) if len(text.splitlines()) > 1 else None
    day = args.day or as_of
    if not yours or day is None:
        print("no record IDs of the form EU.123.45 in your file, or an empty copy of ours")
        return 2
    if as_of and day > as_of:
        print(f"our copy ends on {as_of}; --day {day} is after it")
        return 2
    result = compare(yours, ours, day)
    print("\n".join(report(result, len(yours), unreadable, day)))
    if args.out:
        with args.out.open("w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["eu_id", "problem"])
            for key, problem in (
                ("missing", "missing"),
                ("unknown", "not in our list"),
                ("removed", "removed"),
            ):
                writer.writerows([i, problem] for i in result[key])
        print(f"IDs saved to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
