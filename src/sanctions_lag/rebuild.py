"""The unattended full rebuild of the page and the dataset, run by
`.github/workflows/rebuild.yml` with the archive from a private repository.

    python -m sanctions_lag.rebuild archive   # save the Commission's list; prints its checksum
    python -m sanctions_lag.rebuild check     # may the rebuilt files be published?

It takes new lists from the Commission only. The daily job on GitHub keeps no list, but its
`days.csv` says which version was current on each day it ran, so days on which this job did
not run are filled in from there. `check` compares the rebuilt files with the last commit and prints
counts, file names and row IDs only.
"""

import argparse
import html
import json
import re
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb

from sanctions_lag import archive, arrival, daily, database
from sanctions_lag.archive import DATA, OFFICIAL, ROOT

# What a rebuild may change. Anything else stops it.
MAY_CHANGE = re.compile(
    r"data/(rows|days|versions|first-seen|arrivals|gaps|quality|quality-history|details)\.csv"
    r"|data/acts\.json|CITATION\.cff|site/feed\.xml|site/[a-z]+\.html|site/acts/\d{4}-\d+\.html"
    r"|site/articles/[a-z0-9-]+\.html"
    r"|site/data/[a-z]+\.json|site/dataset/(\d{4}-\d\d-\d\d/)?[a-z-]+\.(csv|json|html)"
)
# Listed names that are also plain English, so that they stand in our own texts.
PLAIN = {"the base"}


def fill_days(manifest: list[dict], days: list[dict]) -> tuple[list[dict], set[str]]:
    """The manifest with a row for each day the daily job saw a saved version and we saw none.
    Also the versions it saw that we never saved. The newest row stays last."""
    saved = {r["change_key"]: r for r in manifest if r["dataset"] == OFFICIAL}
    known = {r["day"] for r in manifest if r["dataset"] == OFFICIAL}
    ours = [d for d in days if d["source"] == OFFICIAL and d["day"] not in known]
    lost = {d["version"] for d in ours} - {r["change_key"] for r in manifest}
    extra = [
        saved[d["version"]] | {"day": d["day"], "changed": False}
        for d in ours
        if d["version"] in saved
    ]
    return manifest[:-1] + extra + manifest[-1:], lost


def save_lists(data: Path = DATA, today: date | None = None) -> int:
    today = today or datetime.now(UTC).date()
    archive.sync_official(data, today)
    rows, lost = fill_days(archive.read_manifest(data), daily.read_csv(data / "days.csv"))
    (data / "manifest.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    if lost:
        print(f"{len(lost)} versions seen by the daily job were never saved here", file=sys.stderr)
        return 1
    print(next(r["change_key"] for r in reversed(rows) if r["dataset"] == OFFICIAL))
    return 0


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def names_in(text: str, names: set[str]) -> int:
    """How many whole names stand in a text."""
    folded = " ".join(html.unescape(text).casefold().split())
    return sum(
        bool(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", folded)) for n in names if n in folded
    )


def lost_state(before: dict, after: dict) -> list[str]:
    """What the last commit had and the rebuild may not lose or undo."""
    versions = {v["version"] for v in after["versions"]}
    old = before["versions"][-1]["records"] if before["versions"] else 0
    new = after["versions"][-1]["records"] if after["versions"] else 0
    problems = daily.compare(before["rows"], after["rows"], versions, int(old), int(new))
    if lost := {v["version"] for v in before["versions"]} - versions:
        problems.append(f"{len(lost)} list versions are gone")
    if lost := {d["day"] for d in before["days"]} - {d["day"] for d in after["days"]}:
        problems.append(f"{len(lost)} days are gone")
    if lost := set(before["first"]) - set(after["first"]):
        problems.append(f"{len(lost)} record IDs are gone")
    return problems


def check() -> int:
    with tempfile.TemporaryDirectory() as folder:
        for name in daily.STATE_FILES:
            (Path(folder) / name).write_text(git("show", f"HEAD:data/{name}"))
        problems = lost_state(daily.read_state(Path(folder)), daily.read_state(DATA))
    changed = [
        line[3:] for line in git("status", "--porcelain", "--untracked-files=all").splitlines()
    ]
    problems += [f"{f}: may not change" for f in changed if not MAY_CHANGE.fullmatch(f)]
    with duckdb.connect(str(database.DB), read_only=True) as con:
        names = daily.whole_names(arrival.record_facts(con), arrival.row_facts(con)) - PLAIN
        as_of = arrival.last_day(con)
    texts = {f: (ROOT / f).read_text() for f in changed if (ROOT / f).exists()}

    if names_in("\n\n".join(texts.values()), names):
        problems += [
            f"{f}: {n} listed names" for f, t in texts.items() if (n := names_in(t, names))
        ]
    state = {f: (ROOT / f).read_text() for f in daily.ALLOWED}
    problems += daily.guard(state, set(), as_of)
    print("\n".join(problems[:20]) or f"{len(changed)} files may be published, as of {as_of}")
    return bool(problems)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("archive", "check"))
    return save_lists() if parser.parse_args().command == "archive" else check()


if __name__ == "__main__":
    sys.exit(main())
