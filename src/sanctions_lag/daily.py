"""The daily job: move the public state forward by one day, from a clean copy.

    python -m sanctions_lag.daily export    # write the state files from the full database
    python -m sanctions_lag.daily replay    # replay every saved version: must equal the database
    python -m sanctions_lag.daily run       # one day: download, match in memory, write, delete
    python -m sanctions_lag.daily changed   # fail if anything outside the allowed files changed
    python -m sanctions_lag.daily update F  # the same day from a list saved by hand (make update)

The public state holds no names. `data/rows.csv` has one row per act, annex section and row number:
status, first-seen date, record ID and list checksum. `days.csv` and `versions.csv` say which list
version was current on each day, and `first-seen.csv` gives the first day of each record ID. With
these and the newest list, one day of matching gives the same rows as a full rebuild from every
saved version (`replay`). The job downloads the current list and the texts of the acts it needs,
works in a temporary folder, and deletes it. Its output holds counts, row IDs and record IDs only.
What needs the whole history (the changes between versions, the quality rules, the reasons for
gaps, the page and the dataset folder) is rebuilt on the owner's computer.
"""

import argparse
import csv
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

from sanctions_lag import acts as acts_module
from sanctions_lag import archive, arrival, database, feed
from sanctions_lag import schema as shapes
from sanctions_lag.acts import register_text, write_register
from sanctions_lag.archive import DATA, ROOT, fetch

ROW_COLUMNS = (
    "row_id", "act", "annex", "section", "row_number", "status", "first_seen", "record_id",
    "list_checksum", "how", "kind", "note", "as_of",
)  # fmt: skip
STATE_FILES = ("rows.csv", "days.csv", "versions.csv", "first-seen.csv")
HEAD = {
    "rows.csv": ROW_COLUMNS,
    "days.csv": ("day", "version", "source"),
    "versions.csv": ("version", "generated_at", "records"),
    "first-seen.csv": ("record_id", "first_seen"),
}
STATUSES = ("arrived", "already listed", "awaited", "moved", "not a new listing")
# What the job may change. Anything else in the working copy stops the job before it commits.
ALLOWED = (
    "data/acts.json", "data/arrivals.csv", "data/last-updated.txt", "site/feed.xml",
    *(f"data/{name}" for name in STATE_FILES),
)  # fmt: skip
FLOOR = date(2026, 3, 1)  # no date of ours is older: this rules out every birth date
SHORTEST_NAME = 7  # shortest name that the name guard looks for


# --- what the job may write: one shape for every column of every file ---------------------------
# A value outside its shape stops the job. A problem names the file, the column and the row ID,
# never the value: the log of a public repository is public.


def opt(pattern: str) -> str:
    return f"(?:{pattern})?"


L = shapes.LEAVES
SHA, DAY, NUMBER, BOOL = L["version"], L["date"], r"\d{1,6}", "true|false"
PROGRAMMES = "|".join(
    sorted({b["programme"] for b in acts_module.bases().values()} - {""})
)  # a new programme needs a new row in reference/base_regulation.csv anyway
ROW_ID, EU_ID, CELEX_ANY = L["row_id"], L["eu_id"], r"[03]\d{4}R\d{4}(?:-\d{8})?"
# `how` and `note` are written by `arrival` from fixed words, an act number or an ID
HOW = r"cites (?:act|twin)(?:, (?:exact|normalised|similar|number))?(?:, number)?"
NOTE = (
    rf"in the list before the act(?: as {EU_ID})?(?:, its number in {CELEX_ANY})?"
    rf"|repeats row {ROW_ID}"
)
VERSION_TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)"
DECISION_HOW = ("the only one left", "named in the act", "same annex")
SHAPE = {
    "rows.csv": {
        "row_id": ROW_ID, "act": L["act"], "annex": opt(r"[IVX]+a?"),
        "section": "person|entity|entry", "row_number": r"\d{1,4}[a-z]?|p\d{1,2}",
        "status": "|".join(STATUSES), "first_seen": opt(DAY), "record_id": opt(EU_ID),
        "list_checksum": opt(SHA), "how": opt(HOW), "kind": opt("person|enterprise"),
        "note": opt(NOTE), "as_of": DAY,
    },
    "days.csv": {"day": DAY, "version": SHA, "source": f"eu_fsf|{archive.OFFICIAL}"},
    "versions.csv": {
        "version": SHA,
        "generated_at": VERSION_TIME,
        "records": NUMBER,
    },
    "first-seen.csv": {"record_id": EU_ID, "first_seen": DAY},
    "arrivals.csv": {
        "act": L["act"], "celex": L["celex"], "programme": opt(PROGRAMMES), "un": BOOL,
        "published": DAY, "reading": "|".join(shapes.READING),
        **dict.fromkeys(
            ("new_listings", "already_listed", "awaited", "arrived", "possibly_listed",
             "listed_elsewhere", "in_list_before"), NUMBER),
        "first_arrived": opt(DAY), "last_arrived": opt(DAY), "days": opt(NUMBER),
        "days_from": opt(NUMBER), "at_least": opt(NUMBER),
        "status": "|".join(shapes.STATUS), "stalled": BOOL, "age": r"-?\d{1,6}", "as_of": DAY,
    },
}  # fmt: skip
KEY = {  # the column that names a row in a problem, when it has the shape of an ID itself
    "rows.csv": "row_id",
    "days.csv": "day",
    "versions.csv": "version",
    "first-seen.csv": "record_id",
    "arrivals.csv": "act",
}
ACT_TEXT = r"[03]\d{4}[RD]\d{4}(?:R\(\d\d\))?(?:-\d{8})?"
ACT_LEAVES = L | {
    "celex_any": CELEX_ANY,
    "decision": r"3\d{4}D\d{4}",
    "language": r"[A-Z]{3}",
    "how": "|".join(DECISION_HOW),
    "text": ACT_TEXT,
    "correction": r"3\d{4}R\d{4}R\(\d\d\)",
}
ACT_ENTRY = {
    "celex": "celex",
    "signed": "date",
    "published": ("date", None),
    "in_force": ["date"],
    "base": ["celex_any"],
    "decisions": ["decision"],
    "decision": ("decision", None),
    "decision_how": ("how", None),
}  # corrections are checked by key, below
CORRECTION = {"published": ("date", None), "languages": ["language"]}
WAITING = [{"act": "act", "celex": ("celex", "correction"), "published": "date"}]


def out_of_range(value: object, as_of: date) -> bool:
    """A date (or the date of a timestamp) before FLOOR or after the as-of day, or not a date."""
    try:
        return not FLOOR <= date.fromisoformat(str(value)[:10]) <= as_of
    except ValueError:
        return True


def csv_problems(file: str, text: str, columns: dict[str, str], key: str, as_of: date) -> list[str]:
    """Each cell of a CSV against the pattern of its column, and each date between FLOOR and the
    as-of day. Reports the file, the column and the row ID (or the line, if the ID does not have
    the shape of an ID itself), never a value."""
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        return [f"{file}: not a CSV"]
    if not rows or tuple(rows[0]) != tuple(columns):
        return [f"{file}: header: not the known columns"]
    problems, at = [], list(columns).index(key)
    dated = {c for c, p in columns.items() if p in (DAY, opt(DAY), VERSION_TIME)}
    for line, row in enumerate(rows[1:], 2):
        if len(row) != len(columns):
            problems.append(f"{file}: line {line}: wrong number of columns")
            continue
        who = row[at] if re.fullmatch(columns[key], row[at], re.ASCII) else f"line {line}"
        for i, (column, pattern) in enumerate(columns.items()):
            cell = row[i]
            if not re.fullmatch(pattern, cell, re.ASCII) or (
                cell and column in dated and out_of_range(cell, as_of)
            ):
                problems.append(f"{file}: {column}: {who}")
    return problems


def act_dates(register: dict) -> list[object]:
    """Every date in a register that has its shape: the day checked and those of each act."""
    dates = [register["checked"]]
    for entry in register["acts"].values():
        dates += [entry.get("signed"), entry.get("published"), *entry.get("in_force", [])]
        dates += [fix.get("published") for fix in entry["corrections"].values()]
    dates += [w["published"] for w in register["waiting"]]
    return [d for d in dates if d is not None]


def acts_problems(file: str, text: str, as_of: date) -> list[str]:
    """The register: every key and value against its shape, each date between FLOOR and the
    as-of day, `texts` as texts and checksums, and the text as `register_text` writes it."""
    try:
        register = json.loads(text)
    except ValueError:
        return [f"{file}: not JSON"]
    if not isinstance(register, dict) or set(register) != {"checked", "acts", "texts", "waiting"}:
        return [f"{file}: other keys than checked, acts, texts, waiting"]
    problems = shapes.valid(register["checked"], "date", f"{file}.checked", ACT_LEAVES)
    problems += shapes.valid(register["waiting"], WAITING, f"{file}.waiting", ACT_LEAVES)
    for name, kind in (("acts", dict), ("texts", dict)):
        if not isinstance(register[name], kind):
            return problems + [f"{file}.{name}: not an object"]

    def at(key: object, pattern: str, where: str) -> str:
        return where + (
            f"[{key}]" if isinstance(key, str) and re.fullmatch(pattern, key) else "[?]"
        )

    for key, text_sha in register["texts"].items():
        where = at(key, ACT_TEXT, f"{file}.texts")
        if where.endswith("[?]"):
            problems.append(f"{where}: not a text key")
        problems += shapes.valid(text_sha, "version", where, ACT_LEAVES)
    for key, entry in register["acts"].items():
        where = at(key, L["act"], f"{file}.acts")
        if where.endswith("[?]"):
            problems.append(f"{where}: not an act")
        if not isinstance(entry, dict) or not isinstance(entry.get("corrections"), dict):
            problems.append(f"{where}: not an act entry")
            continue
        rest = {k: v for k, v in entry.items() if k != "corrections"}
        problems += shapes.valid(rest, ACT_ENTRY, where, ACT_LEAVES)
        for fix, value in entry["corrections"].items():
            there = at(fix, ACT_LEAVES["correction"], f"{where}.corrections")
            if there.endswith("[?]"):
                problems.append(f"{there}: not a correction")
            problems += shapes.valid(value, CORRECTION, there, ACT_LEAVES)
    if not problems:  # the shapes hold, so the dates and the written text can be read
        if any(out_of_range(d, as_of) for d in act_dates(register)):
            problems.append(f"{file}: a date before {FLOOR} or after the as-of day")
        if text != register_text(register):
            problems.append(f"{file}: not the text that register_text writes")
    return problems


def feed_problems(texts: dict[str, str], as_of: date) -> list[str]:
    """The feed is a function of arrivals.csv: it must equal what `feed.atom` makes of it."""
    rows = list(csv.DictReader(io.StringIO(texts["data/arrivals.csv"])))
    want = feed.atom(rows, as_of.isoformat(), os.environ.get("SITE_URL", ""))
    return [] if texts["site/feed.xml"] == want else ["site/feed.xml: not the feed of arrivals.csv"]


OTHER_FILES = ("data/acts.json", "data/last-updated.txt", "site/feed.xml")  # checked in `check`


def check(texts: dict[str, str], as_of: date) -> list[str]:
    """Every file against its shape. A file without a shape, or a missing one, is a problem."""
    if set(texts) != set(ALLOWED):
        return ["the files to write are not the allowed files"]
    problems = []
    for name in ALLOWED:
        short = name.rsplit("/", 1)[1]
        if short in SHAPE:
            problems += csv_problems(name, texts[name], SHAPE[short], KEY[short], as_of)
        elif name not in OTHER_FILES:
            problems.append(f"{name}: no shape for this file")
    problems += acts_problems("data/acts.json", texts["data/acts.json"], as_of)
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\n", texts["data/last-updated.txt"]):
        problems.append("data/last-updated.txt: not a timestamp")
    if not problems:  # the feed is a function of a file that is now known to have its shape
        problems += feed_problems(texts, as_of)
    return problems


# --- the state files ----------------------------------------------------------------------------


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def csv_text(columns: tuple, rows: list[tuple]) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(["" if v is None else v for v in row] for row in rows)
    return out.getvalue()


def state_texts(
    con: duckdb.DuckDBPyConnection, as_of: date, first_seen: dict[str, date]
) -> dict[str, str]:
    """The four state files, as text, from a database that holds the whole history."""
    rows = con.execute("""
        SELECT r.row_id, r.act, r.annex, r.section, r.row_now, a.result, a.day, a.eu_id,
            a.version, a.how, a.kind, a.note
        FROM annex_row r JOIN arrival a USING (row_id) WHERE r.action = 'added'
        ORDER BY r.row_id""").fetchall()
    return {
        "rows.csv": csv_text(ROW_COLUMNS, [(*row, as_of) for row in rows]),
        "days.csv": csv_text(
            HEAD["days.csv"], con.execute("SELECT * FROM list_day ORDER BY day").fetchall()
        ),
        "versions.csv": csv_text(
            HEAD["versions.csv"],
            con.execute("SELECT * FROM list_version ORDER BY generated_at, version").fetchall(),
        ),
        "first-seen.csv": csv_text(HEAD["first-seen.csv"], sorted(first_seen.items())),
    }


def first_days(history: list) -> dict[str, date]:
    """The first day (generated, in Brussels) of each EU ID over all versions."""
    first: dict[str, date] = {}
    for _, day, present in history:
        for eu_id in present:
            first.setdefault(eu_id, day)
    return first


def day_of(text: str) -> date | None:
    return date.fromisoformat(text) if text else None


def read_state(data: Path = DATA) -> dict:
    """The state files as values: rows by row ID, days, versions and first days."""
    rows = {}
    for r in read_csv(data / "rows.csv"):
        rows[r["row_id"]] = r | {"first_seen": day_of(r["first_seen"])}
    firsts = read_csv(data / "first-seen.csv")
    return {
        "rows": rows,
        "days": read_csv(data / "days.csv"),
        "versions": read_csv(data / "versions.csv"),
        "first": {r["record_id"]: day_of(r["first_seen"]) for r in firsts},
    }


# --- one day ------------------------------------------------------------------------------------


def answers(state_rows: dict) -> tuple[dict, dict]:
    """`found` and `listed` of `arrival`, as the saved rows say them."""
    found, listed = {}, {}
    for r, s in state_rows.items():
        if s["status"] == "arrived":
            found[r] = {
                "version": s["list_checksum"], "day": s["first_seen"], "eu_id": s["record_id"],
                "how": s["how"], "kind": s["kind"],
                "seen_before": s["note"] == "in the list before the act",
            }  # fmt: skip
        elif s["status"] == "already listed":
            listed[r] = ("listed", s["note"])
        elif s["status"] == "awaited" and s["note"]:
            listed[r] = ("possibly", s["note"])
    return found, listed


def just_before(present: dict, first_seen: dict, rows: dict) -> list:
    """What the list looked like before each act, as far as the newest version and the first days
    tell: its records first seen before the act's day. The job has no older version (live mode)."""
    days = sorted({row["published"] for row in rows.values()})
    return [
        (f"before {d}", d - timedelta(1), {e: c for e, c in present.items() if first_seen[e] < d})
        for d in days
    ]  # fmt: skip


def advance(
    state_rows: dict, rows: dict, records: dict, others: set, history: list, first_seen: dict,
    before: list | None = None, data: Path = DATA, as_of: date | None = None,
) -> dict:  # fmt: skip
    """The rows after one more version. `history` holds that version last, `before` the versions
    to look back in for "already listed" (all of them in a replay, `just_before` in the job).
    `first_seen` is changed in place. Rows not yet in `state_rows` enter once their act is out on
    `as_of` (the day of the check, which can be later than the version's day)."""
    version, day, present = history[-1]
    rows = {r: row for r, row in rows.items() if row["published"] <= (as_of or day)}
    found, listed = answers(state_rows)
    arrival.arrivals(rows, records, [history[-1]], others, found, first_seen)
    if before is None:
        before = just_before(present, first_seen, rows)
    listed |= arrival.already(rows, records, before, found, data, set(state_rows))
    out = {}
    for row_id, result, v, d, eu_id, how, kind, note in arrival.table_of(rows, found, listed):
        old = state_rows.get(row_id)
        fixed = {"act": rows[row_id]["act"], "annex": rows[row_id]["annex"] or ""}
        out[row_id] = (old or {}) | fixed | {
            "row_id": row_id, "section": rows[row_id]["section"],
            "row_number": rows[row_id]["row_now"], "status": result, "first_seen": d,
            "record_id": eu_id or "", "list_checksum": v or "", "how": how or "",
            "kind": kind or "", "note": note or "",
        }  # fmt: skip
    return out


def rows_text(rows: dict, as_of: date) -> str:
    return csv_text(
        ROW_COLUMNS,
        [
            tuple(s.get(c) if c != "as_of" else as_of for c in ROW_COLUMNS)
            for _, s in sorted(rows.items())
        ],
    )


def replay(con: duckdb.DuckDBPyConnection, live: bool = False) -> list[str]:
    """Go through every saved version with `advance`, writing and reading the state between
    versions, and compare the end with the database. `live` looks back as the job does."""
    rows, records = arrival.row_facts(con), arrival.record_facts(con)
    history, others = arrival.versions(con), arrival.tracked(con)
    state, first, seen, last = {}, {}, [], arrival.last_day(con)
    for i, (version, day, present) in enumerate(history):
        seen.append((version, day, present))
        state = advance(
            state,
            rows,
            records,
            others,
            seen[-1:],
            first,
            None if live else list(seen),
            as_of=last if i == len(history) - 1 else None,
        )
        with tempfile.TemporaryDirectory() as folder:  # what the next day would read
            (Path(folder) / "rows.csv").write_text(rows_text(state, day))
            state = read_state(Path(folder))["rows"]
    wanted = {
        row_id: (result, version, day, eu_id, how, kind, note)
        for row_id, result, version, day, eu_id, how, kind, note in con.execute(
            "SELECT * FROM arrival WHERE row_id IN "
            "(SELECT row_id FROM annex_row WHERE action = 'added')"
        ).fetchall()
    }  # fmt: skip
    problems = []
    if set(state) != set(wanted):
        problems.append(f"{len(set(state) ^ set(wanted))} row IDs differ")
    for row_id, w in sorted(wanted.items()):
        s = state.get(row_id)
        got = None if s is None else (
            s["status"], s["list_checksum"] or None, s["first_seen"], s["record_id"] or None,
            s["how"] or None, s["kind"] or None, s["note"] or None,
        )  # fmt: skip
        if got != w:
            problems.append(f"{row_id} differs: {got and got[:1]} against {w[:1]}")
    if first != first_days(history):
        problems.append("the first days of the record IDs differ")
    return problems


# --- the job ------------------------------------------------------------------------------------


def needed(register: dict, state_rows: dict) -> set[str]:
    """Acts to read again: those with a row still open or not yet saved, the acts of their base
    regulations (rows are replaced and compared within a base) and of the same day (moves)."""
    open_rows = {
        s["act"] for s in state_rows.values() if s["status"] in ("awaited", "already listed")
    }
    acts = register["acts"]
    first = {n for n in acts if n in open_rows or n not in {s["act"] for s in state_rows.values()}}
    bases = {tuple(acts[n]["base"]) for n in first}
    days = {acts[n]["published"] for n in first}
    return {n for n, a in acts.items() if tuple(a["base"]) in bases or a["published"] in days}


def tracked(register: dict) -> set[str]:
    """`arrival.tracked`, from the register: every act and decision as the list writes them."""
    found = set(register["acts"])
    return found | {
        arrival.short(d)
        for a in register["acts"].values()
        for d in a["decisions"]
        if a["decision"] == d
    }


def whole_names(*groups: dict) -> set[str]:
    """Every whole name of the newest list and of the annex rows the job read (parties that are
    awaited, so not in the list), folded, for the guard. Never printed. Names of one word or of
    fewer than SHORTEST_NAME letters are not looked for: common words would refuse every day."""
    names = set()
    for group in groups:
        for item in group.values():
            names |= {" ".join(line.casefold().split()) for line in item["lines"]}
    return {n for n in names if len(n) >= SHORTEST_NAME and " " in n}


def guard(texts: dict[str, str], names: set[str], as_of: date) -> list[str]:
    """Problems with the files to be written. First every value against its shape (`check`); then,
    as a second check, a whole name of the list inside (counts only, never the name)."""
    problems = check(texts, as_of)
    for file, text in texts.items():
        folded = " ".join(text.casefold().split())
        plain = " ".join(html.unescape(text).casefold().split())  # a feed escapes & and quotes
        hits = sum(1 for n in names if n in folded or n in plain)
        if hits:
            problems.append(f"{file}: {hits} names of the list inside")
    return problems


def publish(
    texts: dict[str, str], names: set[str], as_of: date, root: Path, problems: list[str]
) -> list[str]:
    """The one way the job writes: every file is checked first, and if any problem is found (here
    or in `problems`, those of the day's other checks), none is written. `texts` is keyed by the
    paths of ALLOWED, from the root of the repository. Returns the problems."""
    problems = problems + guard(texts, names, as_of)
    if problems:
        return problems
    for name, text in texts.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return []


def safe(row_id: object) -> str:
    """A row ID for a message, if it has the shape of one."""
    ok = isinstance(row_id, str) and re.fullmatch(ROW_ID, row_id)
    return row_id if ok else "?"


def compare(old: dict, new: dict, versions: set[str], old_records: int, records: int) -> list[str]:
    """What must hold between yesterday's rows and today's: nothing lost, nothing undone."""
    problems = []
    if lost := set(old) - set(new):
        problems.append(f"{len(lost)} rows are gone")
    for r in set(old) & set(new):
        was, now = old[r], new[r]
        if was["status"] == "arrived" and (
            now["status"] != "arrived"
            or (was["record_id"], was["list_checksum"], was["first_seen"])
            != (now["record_id"], now["list_checksum"], now["first_seen"])
        ):
            problems.append(f"{safe(r)}: an arrival changed")
    arrived = Counter(s["record_id"] for s in new.values() if s["status"] == "arrived")
    if repeated := [e for e, n in arrived.items() if n > 1]:
        problems.append(f"{len(repeated)} record IDs answer two rows")
    if bad := [
        r for r, s in new.items() if s["status"] == "arrived" and s["list_checksum"] not in versions
    ]:
        problems.append(f"{len(bad)} arrivals name a list that versions.csv doesn't have")
    if old_records and records < 0.9 * old_records:
        problems.append(f"the list fell from {old_records} to {records} records")
    return problems


def list_history(state: dict, con: duckdb.DuckDBPyConnection, today: date) -> tuple[dict, dict]:
    """The days and versions of the public state plus today's, by key. Also put them into the
    database of the day, which `arrival.acts` reads."""
    (version,) = con.execute("SELECT version FROM list_version").fetchone()
    days = {d["day"]: tuple(d.values()) for d in state["days"]}
    days[today.isoformat()] = (today.isoformat(), version, archive.OFFICIAL)
    versions = {v["version"]: tuple(v.values()) for v in state["versions"]}
    versions |= {v[0]: v for v in con.execute("SELECT * FROM list_version").fetchall()}
    con.execute("DELETE FROM list_day")
    con.execute("DELETE FROM list_version")
    con.executemany("INSERT INTO list_day VALUES (?, ?, ?)", list(days.values()))
    con.executemany("INSERT INTO list_version VALUES (?, ?, ?)", list(versions.values()))
    return days, versions


def run(
    data: Path = DATA, today: date | None = None, get: Callable = fetch, xml: bytes | None = None
) -> int:
    """One day. Writes the public files only if every check passes. Prints counts only. `xml` is
    the Commission's list that the owner saved by hand (`update`); without it, the feed gives it."""
    today = today or datetime.now(UTC).date()
    state = read_state(data)
    with tempfile.TemporaryDirectory() as folder:
        stage = Path(folder)
        shutil.copy(data / "acts.json", stage / "acts.json")
        full = acts_module.sync(stage, today, get, fetch_old=False)
        trimmed = full | {"acts": {n: full["acts"][n] for n in needed(full, state["rows"])}}
        write_register(stage, trimmed)
        if xml is None:
            archive.sync_official(stage, today, get)
        else:
            archive.save_official(stage, today, xml)
        database.build(stage / "day.duckdb", stage)
        with duckdb.connect(str(stage / "day.duckdb")) as con:
            rows, records, history = (
                arrival.row_facts(con), arrival.record_facts(con), arrival.versions(con),
            )  # fmt: skip
            if len(history) != 1:
                raise RuntimeError("the day's database should hold one version")
            version, day, present = history[0]
            first = dict(state["first"])
            new_rows = advance(
                state["rows"], rows, records, tracked(full), history, first, data=stage, as_of=today
            )
            last = state["versions"][-1]["records"] if state["versions"] else 0
            problems = compare(
                state["rows"], new_rows, {v["version"] for v in state["versions"]} | {version},
                int(last), len(present),
            )  # fmt: skip
            days, versions = list_history(state, con, today)
            found, listed = answers(new_rows)
            mine = {r: row for r, row in rows.items() if r in new_rows}
            notes = arrival.elsewhere(mine, records, present, found, listed, arrival.moves(con))
            table = arrival.acts(con, mine, found, listed, today, notes)
        texts = outputs(data, new_rows, table, today, days, versions, first)
        texts["data/acts.json"] = register_text(full)  # as `write_register` writes it
        problems = publish(texts, whole_names(records, rows), today, data.parent, problems)
        if problems:
            print(f"refused: {len(problems)} problems")
            print("\n".join(problems[:20]))
            return 1
    counts = Counter(s["status"] for s in new_rows.values())
    print(
        f"as of {today}: {len(new_rows)} rows, "
        + ", ".join(f"{k} {n}" for k, n in sorted(counts.items()))
    )
    return 0


def cell(value: object) -> str:
    """A value as `arrival.write_csv` prints it."""
    return "" if value is None else str(value).lower() if isinstance(value, bool) else str(value)


def outputs(
    data: Path, new_rows: dict, table: list[dict], today: date, days: dict, versions: dict,
    first: dict,
) -> dict[str, str]:  # fmt: skip
    """Every file the job writes, by path, as text. Acts the job did not read again keep their
    row of arrivals.csv, with a new age."""
    merged = {r["act"]: r for r in read_csv(data / "arrivals.csv")}
    for row in table:
        merged[row["act"]] = {c: cell(row[c]) for c in arrival.COLUMNS if c != "as_of"}
    ordered = sorted(merged.values(), key=lambda r: (r["published"], r["act"]))
    for r in ordered:
        r["age"] = str((today - date.fromisoformat(r["published"])).days)
        r["as_of"] = today.isoformat()
    arrivals_csv = csv_text(
        arrival.COLUMNS, [tuple(r[c] for c in arrival.COLUMNS) for r in ordered]
    )
    return {
        "data/rows.csv": rows_text(new_rows, today),
        "data/days.csv": csv_text(HEAD["days.csv"], sorted(days.values())),
        "data/versions.csv": csv_text(
            HEAD["versions.csv"], sorted(versions.values(), key=lambda v: (v[1], v[0]))
        ),
        "data/first-seen.csv": csv_text(HEAD["first-seen.csv"], sorted(first.items())),
        "data/arrivals.csv": arrivals_csv,
        "data/last-updated.txt": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}\n",
        "site/feed.xml": feed.atom(ordered, today.isoformat(), os.environ.get("SITE_URL", "")),
    }


def changed() -> int:
    """Fail if the working copy holds a change outside ALLOWED. Ignored files are not looked at:
    the commit step names its files one by one."""
    out = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()  # fmt: skip
    odd = [line[3:] for line in out if line[3:] not in ALLOWED]
    print(f"{len(out)} files changed, {len(odd)} outside the allowed list")
    return 1 if odd else 0


def update(file: Path, data: Path = DATA, today: date | None = None) -> int:
    """The daily steps on a list that the owner saved by hand. The file is
    checked first; the same `run` and the same allowlist follow; only then is the file saved in
    the archive. Prints counts only."""
    today = today or datetime.now(UTC).date()
    try:
        body = file.read_bytes()
        generated, _ = archive.check_official(body, today, newest=archive.newest_official(data))
    except (OSError, ValueError) as error:
        print(f"refused: {error if isinstance(error, ValueError) else 'cannot read the file'}")
        return 1
    print(f"the file looks like the full list, generated {generated:%Y-%m-%d %H:%M} UTC")
    if (code := run(data, today, xml=body)) or (code := changed()):
        return code
    archive.save_official(data, today, body)
    print("saved in the archive")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("export", "replay", "run", "changed", "update"))
    parser.add_argument(
        "file", nargs="?", type=Path, help="update: the list saved from the browser"
    )
    parser.add_argument("--live", action="store_true", help="replay: look back as the job does")
    args = parser.parse_args()
    if args.command == "changed":
        return changed()
    if args.command in ("run", "update"):
        if args.command == "update" and not args.file:
            parser.error("update needs the saved file")
        try:
            return run() if args.command == "run" else update(args.file)
        except Exception as error:  # a message can quote a value, and values hold names
            where = [
                f"{Path(f.filename).name}:{f.lineno}"
                for f in traceback.extract_tb(error.__traceback__)
            ]
            print(f"the job stopped: {type(error).__name__} in {' > '.join(where[-4:])}")
            return 1
        finally:
            print("\n".join(archive.timings()))
    with duckdb.connect(str(database.DB), read_only=True) as con:
        if args.command == "replay":
            problems = replay(con, args.live)
            print(
                "\n".join(problems[:20])
                or "replaying every saved version gives the database's rows"
            )
            print(f"{len(problems)} differences")
            return bool(problems)
        history = arrival.versions(con)
        as_of = arrival.last_day(con)
        for name, text in state_texts(con, as_of, first_days(history)).items():
            (DATA / name).write_text(text)
    print(f"wrote {len(STATE_FILES)} state files, as of {as_of}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
