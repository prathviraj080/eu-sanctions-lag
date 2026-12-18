"""When each new listing reached the list, and the status of each act (Phase 4).

`arrivals` goes through the list versions in order and gives each added row the first record that
fits it, by the rule "Arrived" in docs/definitions.md (P4.1). `step` is the one matcher: exact,
normalised or similar name, or a shared number (P5.1). `already` gives the rows that didn't
arrive and were already listed (definitions, "Already listed"). `acts` gives each act its counts,
days and status (P4.3, P4.4), and `by_date` counts a second way, by designation date only (P4.2).

    python -m sanctions_lag.arrival            # fill table `arrival`, write data/arrivals.csv
    python -m sanctions_lag.arrival check      # the checks of Phase 4, and the headline

Values hold names, so nothing here prints one: only counts, row IDs, record IDs and dates.
"""

import argparse
import csv
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
from functools import cache
from pathlib import Path
from xml.etree import ElementTree

import duckdb

from sanctions_lag.acts import read_register, saved_text
from sanctions_lag.annexes import lines, tag, text
from sanctions_lag.archive import DATA
from sanctions_lag.database import DB, LONG_NUMBER, NO_NUMBERS

CSV = DATA / "arrivals.csv"
STALLED = 180  # days, see "Lag and status of an act"
HEADLINE_AGE = 30
CITE_RANK = {"act": 0, "twin": 1, "date": 2}
STEPS = ("exact", "normalised", "similar", "number")  # matching steps, best first (P5.1)
SIMILAR = 0.8  # cut-off of the step "similar", chosen on 15 judged tuning pairs (decision 38)
NUMBERS = 2  # shared long numbers for the step "number" (decision 36)


# --- facts ---------------------------------------------------------------------------------------


def words(name: str) -> frozenset[str]:
    """The words of a name, without accents, case or punctuation."""
    folded = unicodedata.normalize("NFKD", name).casefold()
    return frozenset(re.findall(r"\w+", "".join(c for c in folded if not unicodedata.combining(c))))


def parts(line: str) -> list[str]:
    """The names in one name line of an annex as printed: the whole line, and each alias apart,
    without a label such as "Russian:", spaces or punctuation around it.
    """
    split = re.split(r"\ba\.?k\.?a\.?:?|;|\bformerly\b|\balso known as\b", line, flags=re.I)
    found = []
    for part in [line, *split]:
        part = " ".join(re.sub(r"^\W*[^\W\d_]+:", "", part).split()).strip(" ,.;:")
        if part not in found:
            found.append(part)
    return found


def name(part: str) -> bool:
    """A name needs two words, and one of them longer than a character."""
    found = words(part)
    return len(found) > 1 and max(map(len, found)) > 1


def spellings(line: str) -> list[frozenset[str]]:
    """The words of each name in one name line of an annex (see `parts`)."""
    found = []
    for part in parts(line):
        if name(part) and words(part) not in found:
            found.append(words(part))
    return found


def row_facts(con: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    """Every added row: its act, programme, dates, names, long numbers and birth dates.

    Names and numbers come from the act, its corrections, and later acts that replace the entry
    under the number it had then.
    """
    rows = {}
    for row in con.execute("""
        SELECT r.row_id, r.act, r.annex, r.section, r.row_now, r.moved_from, a.published, a.base,
            a.result, f.programme, coalesce(f.feeds, false), coalesce(f.un, a.un),
            d.decision
        FROM annex_row r JOIN act a USING (act)
        LEFT JOIN annex_feed f ON f.base = a.base AND f.annex IS NOT DISTINCT FROM r.annex
        LEFT JOIN act_decision d ON d.act = r.act AND d.chosen
        WHERE r.action = 'added' ORDER BY r.row_id""").fetchall():
        row_id, act, annex, section, now, moved, published, base, result, prog, feeds, un, twin = (
            row
        )
        rows[row_id] = {
            "act": act, "annex": annex, "section": section, "row_now": now, "moved": moved,
            "published": published, "base": base, "result": result, "programme": prog,
            "feeds": feeds, "un": un, "twin": short(twin) if twin else None,
            "names": [], "lines": set(), "numbers": set(), "births": set(),
        }  # fmt: skip
    fields = con.execute("""
        SELECT r.row_id, f.field, f.value FROM annex_row r JOIN annex_field f USING (row_id)
        WHERE r.action = 'added'
        UNION ALL
        SELECT r.row_id, f.field, f.value FROM annex_row r JOIN act a USING (act)
        JOIN act a2 ON a2.base = a.base AND a2.published > a.published
        JOIN annex_row l ON l.act = a2.act AND l.action = 'replaced'
            AND l.annex IS NOT DISTINCT FROM r.annex AND l.section = r.section
            AND l.row_now = r.row_now
        JOIN annex_field f ON f.row_id = l.row_id
        WHERE r.action = 'added'""").fetchall()
    for row_id, field, value in fields:
        row = rows[row_id]
        if field == "name":
            row["names"] += [w for w in spellings(value) if w not in row["names"]]
            row["lines"] |= {part for part in parts(value) if name(part)}
        elif field == "number":
            row["numbers"].add(value)
        elif field == "birth":
            row["births"].add(value)
    return rows


def short(celex: str) -> str:
    """32026D1845 is 2026/1845."""
    return f"{celex[1:5]}/{int(celex[6:])}"


def record_facts(con: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    """Every different content of a record: programme, kind, date, cited acts, names, numbers."""
    facts = {}
    for cid, eu_id, kind, programme, day in con.execute(
        "SELECT content_id, eu_id, kind, programme, designation_date FROM record_content"
    ).fetchall():
        facts[cid] = {
            "eu_id": eu_id, "kind": kind, "programme": programme, "date": day,
            "cites": set(), "names": set(), "lines": set(), "numbers": set(), "births": set(),
        }  # fmt: skip
    for cid, element, field, value in con.execute(
        "SELECT content_id, element, field, value FROM record_field"
    ).fetchall():
        fact = facts[cid]
        if field == "numberTitle":
            fact["cites"].add(value.split(" ")[0])
        elif element == "nameAlias" and field == "wholeName" and name(value):
            fact["names"].add(words(value))
            fact["lines"].add(" ".join(value.split()))
        elif element == "birthdate" and field == "birthdate":
            fact["births"].add(value)
        if field not in NO_NUMBERS and not any(p in NO_NUMBERS for p in element.split("/")):
            fact["numbers"] |= set(LONG_NUMBER.findall(value))
    return facts


def versions(con: duckdb.DuckDBPyConnection) -> list[tuple[str, date, dict[str, str]]]:
    """Each version, oldest first: SHA-1, the day it was generated in Brussels, EU ID: content."""
    present = defaultdict(dict)
    for version, eu_id, cid in con.execute(
        "SELECT version, eu_id, content_id FROM list_record"
    ).fetchall():
        present[version][eu_id] = cid
    order = con.execute("SELECT version, generated_at FROM list_version ORDER BY 2, 1").fetchall()
    return [(v, date.fromisoformat(g[:10]), present[v]) for v, g in order]


def tracked(con: duckdb.DuckDBPyConnection) -> set[str]:
    """Every act and parallel decision we follow, as the list writes them: 2026/1845."""
    found = {a for (a,) in con.execute("SELECT act FROM act").fetchall()}
    return found | {
        short(d) for (d,) in con.execute("SELECT decision FROM act_decision").fetchall()
    }


# --- arrival (P4.1) ------------------------------------------------------------------------------


def new_listing(row: dict) -> bool:
    """An added row on an annex that feeds the list, that the same act doesn't only move."""
    return row["feeds"] and not row["moved"] and row["result"] == "new listings"


def cite(row: dict, record: dict, others: set[str]) -> str | None:
    """Condition 3: the record cites the act or its twin, or else has its date and no other act."""
    if record["programme"] != row["programme"]:
        return None
    if row["act"] in record["cites"]:
        return "act"
    if row["twin"] and row["twin"] in record["cites"]:
        return "twin"
    if record["date"] == row["published"] and not record["cites"] & others:
        return "date"
    return None


def similarity(a: frozenset[str], b: frozenset[str]) -> float:
    """How alike two names are, from 0 to 1, whatever the order of their words.

    Each word of the shorter name counts as much as it looks like its closest word in the other
    (difflib's ratio). Twice their sum, divided by the words of both names. So equal names give 1,
    a word spelled another way a little less, and each word that one name lacks pulls it down.
    """
    short, long = sorted((a, b), key=len)
    alike = sum(1.0 if w in long else max(ratio(w, v) for v in long) for w in short)
    return round(2 * alike / (len(a) + len(b)), 3)


@cache
def ratio(w: str, v: str) -> float:
    return SequenceMatcher(None, w, v).ratio()


def step(row: dict, record: dict) -> tuple[str, float] | None:
    """The first matching step that a row and a record pass, and their best name similarity.

    1. exact: a name the same, character for character, apart from runs of spaces
    2. normalised: a name with the same words, without accents, case, punctuation or word order
    3. similar: names at least SIMILAR alike, and a shared full birth date or long number
    4. number: at least NUMBERS shared long numbers, whatever the names

    None if none fits. A citation of the act never stands in for a birth date or number: the
    judges found such pairs to be other parties of the same act (decisions 34 and 36).
    """
    if row["lines"] & record["lines"]:
        return "exact", 1.0
    if any(a == b for a in row["names"] for b in record["names"]):
        return "normalised", 1.0
    numbers = row["numbers"] & record["numbers"]
    if not (numbers or row["births"] & record["births"]):
        return None
    score = max((similarity(a, b) for a in row["names"] for b in record["names"]), default=0.0)
    if score >= SIMILAR:
        return "similar", score
    return ("number", score) if len(numbers) >= NUMBERS else None


def assign(options: dict[str, list[str]]) -> dict[str, str]:
    """One record per row and one row per record, for as many rows as possible.

    `options` gives each row its records, best first. A row takes its best free record, and moves
    an earlier row to that row's next record if it must (augmenting paths).
    """
    owner: dict[str, str] = {}

    def place(row: str, seen: set[str]) -> bool:
        for record in options[row]:
            if record in seen:
                continue
            seen.add(record)
            if record not in owner or place(owner[record], seen):
                owner[record] = row
                return True
        return False

    for row in sorted(options, key=lambda r: (len(options[r]), r)):
        place(row, set())
    return {row: record for record, row in owner.items()}


def arrivals(
    rows: dict, records: dict, history: list, others: set[str],
    found: dict | None = None, first_seen: dict | None = None,
) -> dict[str, dict]:  # fmt: skip
    """Row ID: the version, day, EU ID, how it matched, the record's kind on arrival, and whether
    that EU ID was in the list before the act (as UN listings can be, under another programme).

    `history` is `versions()`. A record that answered one row never answers another. The daily
    job passes the rows that already arrived (`found`) and the first day of each EU ID, and
    `history` holds only the newest version; both are changed in place (P8.4).
    """
    found = {} if found is None else found
    first_seen = {} if first_seen is None else first_seen
    used = {f["eu_id"] for f in found.values()}
    for version, day, present in history:
        for eu_id in present:
            first_seen.setdefault(eu_id, day)
        waiting = [r for r, row in rows.items() if r not in found and row["published"] <= day]
        waiting = [r for r in waiting if new_listing(rows[r])]
        by_programme = defaultdict(list)
        for eu_id, cid in present.items():
            if eu_id not in used:
                by_programme[records[cid]["programme"]].append(eu_id)
        options, how = {}, {}
        for r in waiting:
            row = rows[r]
            mine = others - {row["act"], row["twin"]}
            ranked = []
            for eu_id in by_programme.get(row["programme"], []):
                record = records[present[eu_id]]
                why = cite(row, record, mine)
                passed = step(row, record) if why else None
                if passed:
                    numbers = len(row["numbers"] & record["numbers"])
                    order = (CITE_RANK[why], -numbers, STEPS.index(passed[0]), -passed[1], eu_id)
                    ranked.append((order, eu_id))
                    how[r, eu_id] = f"cites {why}, {passed[0]}" + (
                        ", number" if numbers and passed[0] != "number" else ""
                    )
            if ranked:
                options[r] = [eu_id for _, eu_id in sorted(ranked)]
        for r, eu_id in assign(options).items():
            used.add(eu_id)
            found[r] = {
                "version": version, "day": day, "eu_id": eu_id, "how": how[r, eu_id],
                "kind": records[present[eu_id]]["kind"],
                "seen_before": first_seen[eu_id] < rows[r]["published"],
            }  # fmt: skip
    return found


# --- already listed ------------------------------------------------------------------------------


def evidence(row: dict, other: dict) -> tuple[str, tuple[int, int, int]] | None:
    """Is `other` (a record or an earlier row) the same party? "listed" or "possibly", with the
    shared long numbers, equal names and equal birth dates, or None.

    Two numbers, or one with the same name, or the same name and birth date: "listed". A name or
    a number alone: "possibly". See "Already listed" in docs/definitions.md.
    """
    numbers = len(row["numbers"] & other["numbers"])
    names = sum(1 for name in row["names"] if name in other["names"])
    births = len(row["births"] & other["births"])
    strength = (numbers, names, births)
    if numbers >= 2 or (numbers and names) or (names and births):
        return "listed", strength
    return ("possibly", strength) if numbers or names else None


def before(history: list, day: date) -> tuple[str, dict]:
    """The last version generated before a day."""
    earlier = [(v, present) for v, d, present in history if d < day]
    return earlier[-1] if earlier else (history[0][0], history[0][2])


def consolidated(data: Path, base: str, day: date) -> list[dict]:
    """Rows of the saved consolidated texts of a base regulation dated before a day."""
    register = read_register(data)
    rows = []
    for celex in sorted(register["texts"]):
        if celex[0] != "0" or celex[1:10] != base[1:] or celex[11:19] >= day.strftime("%Y%m%d"):
            continue
        page = ElementTree.fromstring(saved_text(data, register["texts"], celex).encode())
        for element in page.iter():
            cells = [c for c in element if tag(c) == "td"] if tag(element) == "tr" else []
            if len(cells) < 3 or not re.fullmatch(r"\d+\.?", text(cells[0])):
                continue
            names = [w for line in lines(cells[1]) for w in spellings(line)]
            numbers = set(LONG_NUMBER.findall(" ".join(text(c) for c in cells[2:])))
            rows.append({"celex": celex, "names": names, "numbers": numbers, "births": set()})
    return rows


def already(
    rows: dict, records: dict, history: list, found: dict, data: Path = DATA,
    fixed: frozenset | set = frozenset(),
) -> dict[str, tuple[str, str]]:  # fmt: skip
    """Row ID: (result, reason) for new listings that didn't arrive but match an earlier party.

    The result is "listed" (not awaited) or "possibly" (still awaited, with a note). The party
    must be on the same base regulation: a record of its programme in the version before the act,
    or an earlier row of our own acts. A name alone is settled by a saved consolidated text.
    Rows in `fixed` keep the answer they were given (the daily job), and are skipped here.
    """
    result, texts = {}, {}
    order = sorted(rows, key=lambda r: (rows[r]["published"], rows[r]["act"], r))
    for place, r in enumerate(order):
        row = rows[r]
        if r in found or r in fixed or not new_listing(row):
            continue
        hits = []
        for eu_id, cid in sorted(before(history, row["published"])[1].items()):
            record = records[cid]
            if record["programme"] == row["programme"] and (why := evidence(row, record)):
                hits.append((*why, f"in the list before the act as {eu_id}"))
        for earlier in order[:place]:
            other = rows[earlier]
            if (
                other["base"] == row["base"]
                and new_listing(other)
                and (why := evidence(row, other))
            ):
                hits.append((*why, f"repeats row {earlier}"))
        hits.sort(key=lambda h: (h[0] != "listed", *(-n for n in h[1]), h[2]))
        named = [h for h in hits if h[1][1] and h[2].startswith("in the list")]
        if named and hits[0][0] == "possibly":
            key = (row["base"], row["published"])
            if key not in texts:
                texts[key] = consolidated(data, row["base"], row["published"])
            proof = [t["celex"] for t in texts[key] if (evidence(row, t) or ("",))[0] == "listed"]
            if proof:
                hits.insert(0, ("listed", (), f"{named[0][2]}, its number in {proof[0]}"))
        if hits:
            result[r] = (hits[0][0], hits[0][2])
    return result


# --- in the list under another programme (B7) ----------------------------------------------------


def alike(a: list[frozenset[str]], b: set[frozenset[str]] | list[frozenset[str]]) -> float:
    """The best `similarity` between any name of one side and any of the other, 0 without names."""
    return max((similarity(x, y) for x in a for y in b), default=0.0)


def moves(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Entries that one act deletes from an annex that feeds the list on the day another act
    adds rows: maybe a move made by two acts. Per entry and adding act: the adding act (`act`),
    the deleting act (`by`), the day, the programme it is deleted from and the names it had."""
    found = []
    for row_id, by, act, day, programme in con.execute("""
        SELECT r.row_id, a.act, a2.act, a.published, f.programme
        FROM annex_row r JOIN act a USING (act)
        JOIN annex_feed f ON f.base = a.base AND f.annex IS NOT DISTINCT FROM r.annex AND f.feeds
        JOIN act a2 ON a2.published = a.published AND a2.act <> a.act
        WHERE r.action = 'deleted' ORDER BY r.row_id, a2.act""").fetchall():
        names = [
            w for (v,) in con.execute(
                "SELECT value FROM annex_field WHERE row_id = ? AND field = 'name'", [row_id]
            ).fetchall() for w in spellings(v)
        ]  # fmt: skip
        found.append({"act": act, "by": by, "day": day, "programme": programme, "names": names})
    return found


def elsewhere(
    rows: dict, records: dict, newest: dict, found: dict, listed: dict, moved: list[dict]
) -> dict[str, str]:
    """Row ID: a note, for each awaited row that didn't arrive and whose party is in the newest
    version under another programme, so that a bank already blocks it. See "Another base
    regulation" in docs/definitions.md. The party is the same when

    - a record of another programme shares a full birth date or long number with the row and has
      a name at least SIMILAR alike (the step "similar", which equal names pass too), or
    - another act of the same day deletes an entry of another programme (`moved`, from `moves`)
      whose name is at least SIMILAR alike, and a record of that programme has the entry's name.

    The row stays awaited: the note changes no status.
    """
    index = defaultdict(set)
    for eu_id, cid in newest.items():
        for key in records[cid]["numbers"] | records[cid]["births"]:
            index[key].add(eu_id)
    notes = {}
    for r, row in sorted(rows.items()):
        if not new_listing(row) or r in found or listed.get(r, ("",))[0] == "listed":
            continue
        hits = []
        for eu_id in sorted(set().union(*(index[k] for k in row["numbers"] | row["births"]))):
            record = records[newest[eu_id]]
            if record["programme"] != row["programme"] and alike(row["names"], record["names"]) >= (
                SIMILAR
            ):
                hits.append(f"in the list under {record['programme']} as {eu_id}")
        for move in moved:
            if (
                move["act"] != row["act"]
                or move["programme"] == row["programme"]
                or alike(row["names"], move["names"]) < SIMILAR
            ):
                continue
            hits += [
                f"in the list under {move['programme']} as {eu_id}, an entry that {move['by']} "
                f"deleted on {move['day']}"
                for eu_id, cid in sorted(newest.items())
                if records[cid]["programme"] == move["programme"]
                and set(move["names"]) & records[cid]["names"]
            ]  # fmt: skip
        if hits:
            notes[r] = hits[0]
    return notes


def listed_elsewhere(con: duckdb.DuckDBPyConnection, measured: tuple) -> dict:
    """`elsewhere` from the database, for the newest version and the arrivals of `measure`."""
    rows, records, history, found, listed = measured
    return elsewhere(rows, records, history[-1][2], found, listed, moves(con))


# --- a second count, by designation date only (P4.2) ---------------------------------------------


def by_date(rows: dict, records: dict, history: list, found: dict, listed: dict) -> list[dict]:
    """Per programme and day of publication: rows that arrived by name or number, and records of
    the newest version with that programme and designation date, which uses no names.

    The two differ by: arrival records that are gone from the newest version (`gone`) or carry
    another date there (`other_date`), and dated records that answered no row (`extra`). Those
    that look like a row of that day by name or number are `extra_like_a_row`. So:
    by_name - gone - other_date + extra = by_date.
    """
    newest = history[-1][2]
    groups = defaultdict(list)
    for r, row in rows.items():
        if new_listing(row) and listed.get(r, ("",))[0] != "listed":
            groups[row["programme"], row["published"]].append(r)
    answers = {f["eu_id"] for f in found.values()}
    table = []
    for (programme, day), mine in sorted(groups.items(), key=lambda g: (g[0][1], g[0][0])):
        arrived = [found[r]["eu_id"] for r in mine if r in found]
        dated = [
            e for e, cid in newest.items()
            if records[cid]["programme"] == programme and records[cid]["date"] == day
        ]  # fmt: skip
        extra = [e for e in dated if e not in answers]
        table.append({
            "programme": programme, "day": day,
            "acts": " ".join(sorted({rows[r]["act"] for r in mine})),
            "awaited": len(mine), "by_name": len(arrived), "by_date": len(dated),
            "gone": sum(e not in newest for e in arrived),
            "other_date": sum(e in newest and records[newest[e]]["date"] != day for e in arrived),
            "extra": len(extra),
            "extra_like_a_row": sum(
                any(step(rows[r], records[newest[e]]) for r in mine) for e in extra
            ),
        })  # fmt: skip
    return table


# --- acts (P4.3, P4.4) ---------------------------------------------------------------------------


def unsaved(con: duckdb.DuckDBPyConnection) -> list[date]:
    """Days without a saved version on which a new version may have come out unseen.

    A missing day doesn't matter if the version on the day before and the day after is the same.
    """
    days = dict(con.execute("SELECT day, version FROM list_day").fetchall())
    first, last = min(days), max(days)
    gaps = [
        first + timedelta(n) for n in range((last - first).days) if first + timedelta(n) not in days
    ]
    return [d for d in gaps if days.get(d - timedelta(1)) != days.get(d + timedelta(1))]


def acts(
    con: duckdb.DuckDBPyConnection, rows: dict, found: dict, listed: dict, as_of: date,
    notes: dict | None = None,
) -> list[dict]:  # fmt: skip
    """One row per act: counts, days and status. See "Lag and status of an act". `notes` gives
    the awaited rows in the list under another programme (`elsewhere`), counted apart.

    The days of a complete act run to its last awaited row. If a version may have come out unseen
    on a day without a saved version, between the version before and that day, the days are a
    range: `days_from` to `days`.
    """
    gaps = unsaved(con)
    order = [
        v
        for v, _ in con.execute(
            "SELECT version, generated_at FROM list_version ORDER BY 2, 1"
        ).fetchall()
    ]
    seen_until = dict(con.execute("SELECT version, max(day) FROM list_day GROUP BY ALL").fetchall())
    per_act = defaultdict(list)
    for r, row in rows.items():
        per_act[row["act"]].append(r)
    table = []
    for act, celex, base, published, result, un, programme in con.execute("""
        SELECT a.act, a.celex, a.base, a.published, a.result, a.un, min(f.programme)
        FROM act a LEFT JOIN annex_feed f USING (base) GROUP BY ALL ORDER BY a.published, a.act
        """).fetchall():
        mine = [r for r in per_act[act] if new_listing(rows[r])]
        arrived = [r for r in mine if r in found]
        known = [r for r in mine if r not in found and listed.get(r, ("",))[0] == "listed"]
        awaited = [r for r in mine if r not in known]
        possibly = [r for r in awaited if r not in found and r in listed]
        notes = notes or {}
        age = (as_of - published).days
        last = max((found[r]["day"] for r in arrived), default=None)
        if result == "cannot tell":
            status = "cannot tell"
        elif not awaited:
            status = "nothing new"
        elif len(arrived) == len(awaited):
            status = "complete"
        else:
            status = "part arrived" if arrived else "not arrived"
        earliest = None
        if status == "complete":
            version = max((found[r] for r in arrived), key=lambda a: a["day"])["version"]
            previous = order[order.index(version) - 1] if order.index(version) else None
            since = seen_until.get(previous, published)
            early = [g for g in gaps if since < g < last and g >= published]
            earliest = min(early) if early else None
        table.append({
            "act": act, "celex": celex, "base": base, "programme": programme, "un": un,
            "published": published,
            "reading": result, "added": len(per_act[act]), "new_listings": len(mine),
            "already_listed": len(known), "awaited": len(awaited), "arrived": len(arrived),
            "possibly_listed": len(possibly),
            "listed_elsewhere": sum(r in notes for r in awaited),
            "in_list_before": sum(found[r]["seen_before"] for r in arrived),
            "first_arrived": min((found[r]["day"] for r in arrived), default=None),
            "last_arrived": last, "status": status, "age": age,
            "days": (last - published).days if status == "complete" else None,
            "days_from": (earliest - published).days if earliest else None,
            "at_least": age if status in ("part arrived", "not arrived") else None,
            "stalled": status in ("part arrived", "not arrived") and age >= STALLED,
        })  # fmt: skip
    return table


def headline(table: list[dict], as_of: date, un: bool = False) -> dict[str, int]:
    """EU acts (or UN acts) at least 30 days old with awaited rows: complete, part arrived, not
    arrived, and complete within 30 days. Next to it, the acts that are younger, "nothing new" or
    "cannot tell". Ages run to `as_of`.
    """
    mine = [a for a in table if a["un"] == un and a["reading"] != "not in scope"]
    open_or_done = [a for a in mine if a["status"] in ("complete", "part arrived", "not arrived")]
    old = [a for a in open_or_done if (as_of - a["published"]).days >= HEADLINE_AGE]
    count = Counter(a["status"] for a in old)
    return {
        "acts": len(old), "complete": count["complete"], "part arrived": count["part arrived"],
        "not arrived": count["not arrived"],
        "complete within 30 days": sum(
            a["status"] == "complete" and a["days"] <= HEADLINE_AGE for a in old
        ),
        "younger": len(open_or_done) - len(old),
        "nothing new": sum(a["status"] == "nothing new" for a in mine),
        "cannot tell": sum(a["status"] == "cannot tell" for a in mine),
    }  # fmt: skip


# --- gap reasons (P5.4) ---------------------------------------------------------------------------

GAPS = DATA / "gaps.csv"
REASONS = (
    "removed again", "not an asset freeze", "late", "other spelling", "not 30 days old",
    "unexplained",
)  # fmt: skip


def removed(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[str, date]]:
    """Added rows that a later act on the same base deletes, by the number the row has now:
    row ID: (the deleting act, its day of publication)."""
    found = con.execute("""
        SELECT r.row_id, l.act, a2.published FROM annex_row r JOIN act a USING (act)
        JOIN act a2 ON a2.base = a.base AND a2.published >= a.published AND a2.act <> a.act
        JOIN annex_row l ON l.act = a2.act AND l.action = 'deleted'
            AND l.annex IS NOT DISTINCT FROM r.annex AND l.section = r.section
            AND l.row_now = r.row_now
        WHERE r.action = 'added' ORDER BY a2.published, l.act""").fetchall()
    result = {}
    for row_id, act, day in found:
        result.setdefault(row_id, (act, day))
    return result


def gaps(
    rows: dict, records: dict, history: list, found: dict, listed: dict, others: set[str],
    listing: dict[str, str], deleted: dict[str, tuple[str, date]], as_of: date,
    notes: dict[str, str] | None = None,
) -> list[dict]:  # fmt: skip
    """One line per gap, with one reason from REASONS and its evidence: IDs, dates and counts.

    A gap is an awaited row that wasn't in the list HEADLINE_AGE days after its act was
    published: it arrived later, or not yet. A row whose record was in the list before the act
    is no gap. The first reason that fits counts:

    - removed again: a later act deletes the row before it arrived (`deleted`, from `removed`)
    - not an asset freeze: its annex isn't one the regulation freezes funds for
    - late: it arrived, after more than HEADLINE_AGE days
    - other spelling: a record of its programme meets condition 3 of "Arrived" (it cites the act,
      its twin or only its date) but belongs to no listing that answered a row
    - not 30 days old: none of these, and its act is younger than HEADLINE_AGE days, so it may
      still arrive in time; the evidence is that of "unexplained"
    - unexplained: none of these. Its evidence says how many records meet condition 3, all of
      them listings that answered other rows, and any earlier party it may repeat

    `listing` gives each EU ID its listing (table `listing`), so a reissued ID of a record that
    answered a row is never taken for another spelling. `notes` (from `elsewhere`) gives a row
    that hasn't arrived the note that its party is in the list under another programme.
    """
    notes = notes or {}
    last = {}
    for _, _, present in history:
        last.update(present)
    answered = {listing.get(f["eu_id"], f["eu_id"]) for f in found.values()}
    per_act = {}
    table = []
    for r, row in sorted(rows.items()):
        if row["moved"] or row["result"] != "new listings":
            continue  # moved, or its act was read as cannot tell: never a gap
        if listed.get(r, ("",))[0] == "listed":
            continue
        got = found.get(r)
        line = {"row_id": r, "act": row["act"], "published": row["published"], "eu_id": None,
                "day": None, "days": None, "at_least": None, "note": None,
                "as_of": as_of}  # fmt: skip
        if got:
            days = (got["day"] - row["published"]).days
            if got["seen_before"] or days <= HEADLINE_AGE:
                continue
            line |= {"reason": "late", "eu_id": got["eu_id"], "day": got["day"], "days": days,
                     "evidence": f"arrived on {got['day']} as {got['eu_id']}"}  # fmt: skip
            table.append(line)
            continue
        line["at_least"] = (as_of - row["published"]).days
        line["note"] = notes.get(r)
        if r in deleted and deleted[r][1] <= as_of:
            act, day = deleted[r]
            line |= {"reason": "removed again", "evidence": f"deleted by {act} of {day}"}
        elif not row["feeds"]:
            where = f"annex {row['annex']} of {row['base']}"
            line |= {"reason": "not an asset freeze", "evidence": f"{where} doesn't feed the list"}
        else:
            key = row["act"], row["programme"]
            if key not in per_act:
                mine = others - {row["act"], row["twin"]}
                fits = {listing.get(e, e) for e, c in last.items() if cite(row, records[c], mine)}
                per_act[key] = sorted(fits - answered), len(fits & answered)
            left, used = per_act[key]
            if left:
                ids = " ".join(left[:5])
                why = f"{len(left)} listings meet condition 3 and answered no row: {ids}"
                line |= {"reason": "other spelling", "evidence": why}
            else:
                note = listed.get(r, (None, None))[1]
                why = f"no listing left that meets condition 3; {used} answered other rows"
                why += f"; possibly listed before: {note}" if note else ""
                young = line["at_least"] < HEADLINE_AGE  # the headline's boundary: old at 30
                line |= {"reason": "not 30 days old" if young else "unexplained", "evidence": why}
        table.append(line)
    return table


GAP_COLUMNS = (
    "row_id", "act", "published", "reason", "eu_id", "day", "days", "at_least", "evidence", "note",
    "as_of",
)  # fmt: skip


def write_gaps(table: list[dict], path: Path = GAPS) -> None:
    """One line per gap, with row IDs, act numbers, EU IDs, dates, counts and fixed words only."""
    with path.open("w", newline="") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(GAP_COLUMNS)
        for gap in table:
            out.writerow(["" if gap[c] is None else gap[c] for c in GAP_COLUMNS])


# --- output --------------------------------------------------------------------------------------

COLUMNS = (  # the published CSV, described in docs/tables.md
    "act", "celex", "programme", "un", "published", "reading", "new_listings", "already_listed",
    "awaited", "arrived", "possibly_listed", "listed_elsewhere", "in_list_before", "first_arrived",
    "last_arrived",
    "days", "days_from", "at_least", "status", "stalled", "age", "as_of",
)  # fmt: skip


def write_csv(table: list[dict], as_of: date, path: Path = CSV) -> None:
    """One row per act, with act numbers, dates, counts and statuses only: never a name."""
    with path.open("w", newline="") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(COLUMNS)
        for act in table:
            values = act | {"as_of": as_of}
            out.writerow(
                [
                    ""
                    if values[c] is None
                    else str(values[c]).lower()
                    if isinstance(values[c], bool)
                    else values[c]
                    for c in COLUMNS
                ]
            )


def table_of(rows: dict, found: dict, listed: dict) -> list[tuple]:
    """The rows of table `arrival`: row ID, result, version, day, EU ID, how, kind, note."""
    table = []
    for r, row in sorted(rows.items()):
        got = found.get(r, {})
        if not new_listing(row):
            result = "moved" if row["moved"] else "not a new listing"
        elif got:
            result = "arrived"
        elif listed.get(r, ("",))[0] == "listed":
            result = "already listed"
        else:
            result = "awaited"
        note = (
            listed.get(r, (None, None))[1]
            if not got
            else ("in the list before the act" if got["seen_before"] else None)
        )
        table.append((
            r, result, got.get("version"), got.get("day"), got.get("eu_id"), got.get("how"),
            got.get("kind"), note,
        ))  # fmt: skip
    return table


def store(con: duckdb.DuckDBPyConnection, rows: dict, found: dict, listed: dict) -> None:
    """The table `arrival`: one row per added row, with its result. See docs/tables.md."""
    con.execute("""CREATE OR REPLACE TABLE arrival (
        row_id VARCHAR PRIMARY KEY, result VARCHAR NOT NULL, version VARCHAR, day DATE,
        eu_id VARCHAR UNIQUE, how VARCHAR, kind VARCHAR, note VARCHAR)""")
    con.executemany(
        "INSERT INTO arrival VALUES (?, ?, ?, ?, ?, ?, ?, ?)", table_of(rows, found, listed)
    )


def gap_table(con: duckdb.DuckDBPyConnection, measured: tuple, as_of: date) -> list[dict]:
    """`gaps` from the database, for the rows, records, history, arrivals and already listed of
    `measure`."""
    rows, records, history, found, listed = measured
    listing = dict(con.execute("SELECT eu_id, listing_id FROM listing").fetchall())
    return gaps(
        rows, records, history, found, listed, tracked(con), listing, removed(con), as_of,
        listed_elsewhere(con, measured),
    )  # fmt: skip


def measure(con: duckdb.DuckDBPyConnection, data: Path = DATA, drop_last: bool = False) -> tuple:
    """Rows, records, history, arrivals and already listed, from the database."""
    rows, records, history = row_facts(con), record_facts(con), versions(con)
    history = history[:-1] if drop_last else history
    found = arrivals(rows, records, history, tracked(con))
    return rows, records, history, found, already(rows, records, history, found, data)


# --- checks and command line ---------------------------------------------------------------------


def check(
    con: duckdb.DuckDBPyConnection, data: Path = DATA, path: Path = CSV, gaps_path: Path = GAPS
) -> list[str]:
    """The checks of Phase 4 and the gap reasons. Each problem is one line without names."""
    measured = measure(con, data)
    rows, records, history, found, listed = measured
    problems = []
    used = Counter(f["eu_id"] for f in found.values())
    if any(n > 1 for n in used.values()):
        problems.append("an EU ID answers more than one row")
    if any(found[r]["day"] < rows[r]["published"] for r in found):
        problems.append("a row arrived before its act was published")
    shorter = measure(con, data, drop_last=True)[3]
    earlier = {r: f for r, f in found.items() if f["version"] != history[-1][0]}
    if shorter != earlier:
        problems.append("leaving out the newest version changes an earlier arrival")
    for group in by_date(rows, records, history, found, listed):
        parts = group["by_name"] - group["gone"] - group["other_date"] + group["extra"]
        if parts != group["by_date"]:
            problems.append(f"{group['programme']} {group['day']}: the two counts don't add up")
    as_of = last_day(con)
    table = acts(con, rows, found, listed, as_of, listed_elsewhere(con, measured))
    for act in table:
        if act["arrived"] + act["possibly_listed"] > act["awaited"]:
            problems.append(f"{act['act']}: more arrived than awaited")
    if path.exists():
        fresh = path.with_suffix(".new.csv")
        write_csv(table, as_of, fresh)
        if fresh.read_text() != path.read_text():
            problems.append(f"{path.name} is out of date: run python -m sanctions_lag.arrival")
        fresh.unlink()
    table_gaps = gap_table(con, measured, as_of)
    awaited = sum(a["awaited"] - a["arrived"] for a in table if a["reading"] == "new listings")
    if sum(g["reason"] != "late" for g in table_gaps) != awaited:
        problems.append("the gaps that haven't arrived differ from the awaited rows")
    if gaps_path.exists():
        fresh = gaps_path.with_suffix(".new.csv")
        write_gaps(table_gaps, fresh)
        if fresh.read_text() != gaps_path.read_text():
            problems.append(f"{gaps_path.name} is out of date: run python -m sanctions_lag.arrival")
        fresh.unlink()
    return problems


def last_day(con: duckdb.DuckDBPyConnection) -> date:
    """As of: the last day on which we checked which list version was current."""
    return con.execute("SELECT max(day) FROM list_day").fetchone()[0]


def summary(table: list[dict], as_of: date) -> str:
    status = Counter((a["un"], a["status"]) for a in table)
    lines = [
        "acts: "
        + ", ".join(f"{n} {'UN ' if un else ''}{s}" for (un, s), n in sorted(status.items())),
        f"rows: {sum(a['new_listings'] for a in table)} new listings, "
        f"{sum(a['already_listed'] for a in table)} already listed, "
        f"{sum(a['awaited'] for a in table)} awaited, {sum(a['arrived'] for a in table)} arrived",
    ]
    for day in sorted({date(2026, 12, 11), as_of}):
        for un in (False, True):
            numbers = ", ".join(f"{n} {k}" for k, n in headline(table, day, un).items())
            lines.append(f"headline {'UN' if un else 'EU'} as of {day}: {numbers}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=("build", "check"), default="build")
    args = parser.parse_args()
    if args.command == "check":
        with duckdb.connect(str(DB), read_only=True) as con:
            problems = check(con)
        print("\n".join(problems) or "every check of Phase 4 passes")
        return bool(problems)
    with duckdb.connect(str(DB)) as con:
        measured = measure(con)
        rows, _, _, found, listed = measured
        store(con, rows, found, listed)
        as_of = last_day(con)
        table = acts(con, rows, found, listed, as_of, listed_elsewhere(con, measured))
        table_gaps = gap_table(con, measured, as_of)
    write_csv(table, as_of)
    write_gaps(table_gaps)
    print(summary(table, as_of))
    reasons = Counter(g["reason"] for g in table_gaps)
    print(f"gaps: {len(table_gaps)}, " + ", ".join(f"{reasons[r]} {r}" for r in REASONS))
    noted = [g for g in table_gaps if g["note"]]
    acts_noted = len({g["act"] for g in noted})
    print(f"in the list under another programme: {len(noted)} rows of {acts_noted} acts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
