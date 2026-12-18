"""Pairs for two judges, to measure the matching steps (P5.2), and their frozen answers.

    python -m sanctions_lag.judging draw       # 100 pairs and instructions in data/work/judging/
    python -m sanctions_lag.judging freeze     # checksums and answers into data/judging.json
    python -m sanctions_lag.judging compare    # where the two judges agree, per stratum
    python -m sanctions_lag.judging tune       # other pairs, to choose the cut-off (P5.3)
    python -m sanctions_lag.judging freeze --tune, compare --tune: the same for those
    python -m sanctions_lag.judging measure    # the cut-off, precision and recall per step (P5.3)

A pair is a new listing of an act and a record of the list of the same programme. The pairs come
from every such pair that shares a rarer word of a name, a long number or a birth date (the
universe), in strata by how hard they look to `arrival.step`. The judges see the details of both
sides, never a step, a score or a stratum: those stay in the key, outside their folder.

Pairs and answers hold names, so they stay in data/work/, and nothing here prints them.
"""

import argparse
import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from sanctions_lag import arrival
from sanctions_lag.archive import DATA
from sanctions_lag.database import DB

SEED = 20261216
FOLDER = DATA / "work" / "judging"
KEY = DATA / "work" / "judging-key.json"  # outside the judges' folder
FROZEN = DATA / "judging.json"  # committed: IDs, strata, answers and checksums, no names
TUNE_SEED = 20261217  # the tuning pairs of P5.3: other pairs than the 100, same format
TUNE = DATA / "work" / "judging-tune"
TUNE_KEY = DATA / "work" / "judging-tune-key.json"
TUNE_FROZEN = DATA / "judging-tune.json"
JUDGES = ("judge-a", "judge-b")
RARE = 30  # a word in more records of a programme than this doesn't make a pair
FLOOR = 0.5  # pairs less alike than this, with no number or birth date, aren't in the universe
NEAR = 0.65  # from here to the cut-off, a pair is "below the cut-off"

# Strata, first that fits wins, and how many pairs each gets. 75 of 100 are difficult.
STRATA = {
    "same name, other birth date": 10,  # exact or normalised, both have birth dates, none shared
    "exact": 12,  # easy
    "normalised": 13,
    "similar": 12,
    "number": 10,
    "alike, unconfirmed": 15,  # at least the cut-off, but nothing confirms it
    "below the cut-off": 15,
    "far": 13,  # easy: one rarer word in common, little else
}
EASY = ("exact", "far")
SPARE = ("alike, unconfirmed", "below the cut-off")  # take the pairs other strata lack


# --- the universe and the draw -------------------------------------------------------------------


def newest(history: list) -> dict[str, str]:
    """Each EU ID ever in the list: the content of the last version that has it."""
    last = {}
    for _, _, present in history:
        last.update(present)
    return last


def stratum(found: tuple[str, float] | None, score: float, births: tuple[bool, bool]) -> str:
    """The stratum of a pair, from its step, its name similarity and its birth dates: whether
    both sides have one, and whether one is shared."""
    both, shared = births
    if found and found[0] in ("exact", "normalised") and both and not shared:
        return "same name, other birth date"
    if found:
        return found[0]
    if score >= arrival.SIMILAR:
        return "alike, unconfirmed"
    return "below the cut-off" if score >= NEAR else "far"


def drawn_step(row: dict, record: dict, cites: bool) -> tuple[str, float] | None:
    """`arrival.step` as it was when the 100 pairs were drawn (P5.1, decision 34): a record that
    cites the act or its twin confirmed a similar name, and one shared long number was enough
    for the step "number". Only to reproduce that draw; decision 36 dropped both."""
    found = arrival.step(row, record)
    numbers = row["numbers"] & record["numbers"]
    if found or not (cites or numbers):
        return found
    score = max(
        (arrival.similarity(a, b) for a in row["names"] for b in record["names"]), default=0.0
    )
    if score >= arrival.SIMILAR:
        return "similar", score
    return ("number", score) if numbers else None


def universe(rows: dict, records: dict, history: list, matcher=None) -> list[dict]:
    """Every new listing and record of its programme that share a rarer word of a name, a long
    number or a birth date, and are at least FLOOR alike or share a number or birth date.

    The step is `arrival.step`, or `matcher(row, record, cites)`, such as `drawn_step`. Each pair
    also counts its shared birth dates and long numbers. Sorted by row and EU ID.
    """
    last = newest(history)
    by_programme = defaultdict(list)
    for eu_id, cid in last.items():
        by_programme[records[cid]["programme"]].append(eu_id)
    index = {}
    for programme, eu_ids in by_programme.items():
        seen = Counter(w for e in eu_ids for w in set().union(*records[last[e]]["names"]))
        keys = defaultdict(set)
        for e in eu_ids:
            record = records[last[e]]
            for w in set().union(*record["names"]):
                if seen[w] <= RARE and len(w) > 2:
                    keys["w", w].add(e)
            for n in record["numbers"]:
                keys["n", n].add(e)
            for b in record["births"]:
                keys["b", b].add(e)
        index[programme] = keys
    pairs = []
    for r, row in sorted(rows.items()):
        if not arrival.new_listing(row):
            continue
        keys = index.get(row["programme"], {})
        wanted = [("w", w) for w in set().union(*row["names"])]
        wanted += [("n", n) for n in row["numbers"]] + [("b", b) for b in row["births"]]
        for e in sorted(set().union(*(keys.get(k, set()) for k in wanted))):
            record = records[last[e]]
            score = max(
                (arrival.similarity(a, b) for a in row["names"] for b in record["names"]),
                default=0.0,
            )
            numbers = bool(row["numbers"] & record["numbers"])
            births = (
                bool(row["births"] and record["births"]),
                bool(row["births"] & record["births"]),
            )
            if score < FLOOR and not numbers and not births[1]:
                continue
            if matcher:
                cites = row["act"] in record["cites"] or row["twin"] in record["cites"]
                found = matcher(row, record, cites)
            else:
                found = arrival.step(row, record)
            pairs.append({
                "row_id": r, "eu_id": e, "content_id": last[e],
                "stratum": stratum(found, score, births),
                "step": found[0] if found else None, "score": score,
                "births": len(row["births"] & record["births"]),
                "numbers": len(row["numbers"] & record["numbers"]),
            })  # fmt: skip
    return pairs


def draw(pairs: list[dict], seed: int = SEED) -> tuple[list[dict], dict]:
    """100 pairs by the quotas of STRATA, at random with `seed`. A stratum with too few pairs
    gives all it has, and the SPARE strata make up the rest. Returns the pairs, shuffled and
    numbered p001 to p100, and per stratum the size of the universe and the number drawn.
    """
    rng = random.Random(seed)
    groups = defaultdict(list)
    for pair in pairs:
        groups[pair["stratum"]].append(pair)
    quota = {s: min(n, len(groups[s])) for s, n in STRATA.items()}
    short = sum(STRATA.values()) - sum(quota.values())
    for s in SPARE:
        extra = min(short, len(groups[s]) - quota[s])
        quota[s] += extra
        short -= extra
    chosen = [p for s in STRATA for p in rng.sample(groups[s], quota[s])]
    rng.shuffle(chosen)
    drawn = [{"pair": f"p{n:03d}", **p} for n, p in enumerate(chosen, 1)]
    sizes = {s: {"universe": len(groups[s]), "drawn": quota[s]} for s in STRATA}
    return drawn, sizes


def tuning(pairs: list[dict], judged: set[tuple[str, str]], seed: int = TUNE_SEED) -> list[dict]:
    """The pairs that place the cut-off of the step "similar" (P5.3): every pair of the universe,
    other than the `judged` (row, EU ID), whose names are not equal but that shares a birth date
    or long number. Only those can pass "similar", whatever the cut-off (decision 36). Shuffled
    with `seed` and numbered t001 on."""
    chosen = [
        p for p in pairs
        if (p["row_id"], p["eu_id"]) not in judged
        and p["step"] not in ("exact", "normalised") and (p["births"] or p["numbers"])
    ]  # fmt: skip
    random.Random(seed).shuffle(chosen)
    return [{"pair": f"t{n:03d}", **p} for n, p in enumerate(chosen, 1)]


# --- what the judges see -------------------------------------------------------------------------


def row_side(con: duckdb.DuckDBPyConnection, row_id: str, row: dict) -> dict:
    """The new listing as the act prints it: kind, programme, name lines and identifying details."""
    fields = defaultdict(list)
    for field, value in con.execute(
        "SELECT field, value FROM annex_field WHERE row_id = ? ORDER BY source, field, position",
        [row_id],
    ).fetchall():
        if field in ("name", "details", "text") and value not in fields[field]:
            fields[field].append(value)
    section = con.execute("SELECT section FROM annex_row WHERE row_id = ?", [row_id]).fetchone()[0]
    return {
        "source": "the act that adds the listing",
        "kind": section,
        "programme": row["programme"],
        "names": fields["name"],
        "details": fields["details"] + [t for t in fields["text"] if t not in fields["name"]],
    }


RECORD_FIELDS = {  # element: the fields a judge needs, in this order
    "nameAlias": ("wholeName", "gender", "function"),
    "birthdate": ("birthdate", "year", "city", "place", "region", "countryDescription"),
    "citizenship": ("countryDescription",),
    "identification": ("identificationTypeDescription", "number", "countryDescription"),
    "address": ("street", "city", "place", "region", "zipCode", "countryDescription"),
}


def record_side(con: duckdb.DuckDBPyConnection, content_id: str, record: dict) -> dict:
    """The record as the list has it: kind, programme, names, and its births, citizenships,
    identity documents and addresses, each as one line."""
    items = defaultdict(dict)
    for element, item, place, field, value in con.execute(
        "SELECT element, item_id, place, field, value FROM record_field WHERE content_id = ?",
        [content_id],
    ).fetchall():
        if field in RECORD_FIELDS.get(element, ()):
            items[element, item, place][field] = value
    side = {
        "source": "the consolidated list",
        "kind": record["kind"],
        "programme": record["programme"],
    }
    labels = {"nameAlias": "names", "birthdate": "births", "citizenship": "citizenships",
              "identification": "documents", "address": "addresses"}  # fmt: skip
    for element, label in labels.items():
        lines = []
        for (e, _, _), values in sorted(items.items(), key=lambda i: (str(i[0][1]), i[0][2])):
            if e == element:
                line = ", ".join(values[f] for f in RECORD_FIELDS[element] if values.get(f))
                if line and line not in lines:
                    lines.append(line)
        side[label] = lines
    return side


INSTRUCTIONS = """# Instructions for a judge

You judge {n} pairs. Each pair has two descriptions: one from an EU legal act that adds a party to a
sanctions list, and one record of the EU's consolidated sanctions list. Decide for each pair whether
both describe the **same party**: the same person, or the same company or organisation.

## What you read

Only `pairs.jsonl` in this folder: one JSON object per line, with

- `pair`: its ID, such as `{first}`
- `a`: the party as the act prints it: `kind` (person or entity), `programme`, `names` (name
  lines, often with other spellings and aliases) and `details` (identifying information)
- `b`: the record of the list: `kind`, `programme`, `names`, `births`, `citizenships`, `documents`
  (identity documents and registration numbers) and `addresses`

The pairs are in no particular order. Some are the same party and some are not; don't assume any
share of either.

## How to judge

- Use everything given: all spellings of the names, birth dates and places, numbers, addresses,
  and for a company its legal form and location.
- Names are often transliterated, so one name may be spelled in several ways. Word order may differ.
- Different people can share a name. A different birth date, number or country is evidence against.
- A field that one side lacks is no evidence either way.
- Use `null` ("cannot tell") when the evidence doesn't settle it. Don't guess.
- Judge each pair on its own.

## What you write

You are told whether you are judge A or judge B. Write one JSON line per pair to **your own
answer file** in this folder: `judge-a.jsonl` if you are judge A, `judge-b.jsonl` if you are
judge B. Exactly {n} lines, one for each pair, in the order of `pairs.jsonl`:

    {{"pair": "{first}", "same": true, "why": "same full name and birth date"}}

- `same`: `true` (same party), `false` (different) or `null` (cannot tell)
- `why`: a few words on the evidence, **without any name, birth date or number** from the
  pairs. Write "one word spelled differently; birth dates match", not the words or the date.

## Rules

- Open no other file in the project, including the other judge's answers, and don't search the web.
  Work only from `pairs.jsonl`.
- Don't change `pairs.jsonl` or this file.
- When your file is complete, reply only: done
"""


def instructions(count: int = 100, first: str = "p001") -> str:
    """The judges' instructions for `count` pairs numbered from `first`."""
    return INSTRUCTIONS.format(n=count, first=first)


def write_pairs(con, drawn: list[dict], rows: dict, records: dict, folder: Path = FOLDER) -> None:
    """pairs.jsonl and instructions.md for the judges. Nothing about steps, scores or strata.
    Refuses once a judge has written an answer file there."""
    if any((folder / f"{j}.jsonl").exists() for j in JUDGES):
        raise ValueError(f"{folder.name} already has answers; its pairs are never drawn again")
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "pairs.jsonl").open("w") as out:
        for pair in drawn:
            line = {
                "pair": pair["pair"],
                "a": row_side(con, pair["row_id"], rows[pair["row_id"]]),
                "b": record_side(con, pair["content_id"], records[pair["content_id"]]),
            }
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
    (folder / "instructions.md").write_text(instructions(len(drawn), drawn[0]["pair"]))


# --- freezing and comparing the answers ----------------------------------------------------------


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def answers(path: Path, ids: list[str]) -> dict[str, bool | None]:
    """A judge's answers by pair. Raises ValueError, without quoting the file, if a line is not
    valid JSON with a known pair, a `same` of true, false or null and a `why`, or if a pair is
    missing or answered twice."""
    found = {}
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            answer = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError(f"{path.name} line {n}: not JSON") from None
        if not isinstance(answer, dict) or answer.get("pair") not in ids:
            raise ValueError(f"{path.name} line {n}: unknown pair")
        if answer["pair"] in found:
            raise ValueError(f"{path.name} line {n}: pair answered twice")
        if "same" not in answer or answer["same"] not in (True, False, None):
            raise ValueError(f"{path.name} line {n}: same must be true, false or null")
        if not isinstance(answer.get("why"), str):
            raise ValueError(f"{path.name} line {n}: why is missing")
        found[answer["pair"]] = answer["same"]
    if len(found) != len(ids):
        raise ValueError(f"{path.name}: {len(ids) - len(found)} pairs unanswered")
    return found


def freeze(folder: Path = FOLDER, key: Path = KEY, frozen: Path = FROZEN) -> dict:
    """Write the key, the answers of both judges (true, false or null, no reasons) and the
    SHA-256 of every judging file to `frozen`. Refuses to overwrite a different freeze."""
    drawn = json.loads(key.read_text())
    ids = [p["pair"] for p in drawn["pairs"]]
    result = {
        **drawn,
        "answers": {j: answers(folder / f"{j}.jsonl", ids) for j in JUDGES},
        "sha256": {
            name: sha256(folder / name)
            for name in ("pairs.jsonl", "instructions.md", *(f"{j}.jsonl" for j in JUDGES))
        },
    }
    text = json.dumps(result, indent=1, sort_keys=True) + "\n"
    if frozen.exists() and frozen.read_text() != text:
        raise ValueError(f"{frozen.name} already holds another freeze; it is never overwritten")
    frozen.write_text(text)
    return result


def verify(folder: Path = FOLDER, frozen: Path = FROZEN) -> list[str]:
    """Judging files whose checksum differs from the freeze."""
    sums = json.loads(frozen.read_text())["sha256"]
    return [name for name, digest in sums.items() if sha256(folder / name) != digest]


def compare(frozen: dict) -> dict[str, Counter]:
    """Per stratum, and in all: how the two answers combine, such as "true/true" or "false/null"."""
    a, b = (frozen["answers"][j] for j in JUDGES)
    word = {True: "true", False: "false", None: "null"}
    table = defaultdict(Counter)
    for pair in frozen["pairs"]:
        both = "/".join(sorted((word[a[pair["pair"]]], word[b[pair["pair"]]]), reverse=True))
        table[pair["stratum"]][both] += 1
        table["all"][both] += 1
    return table


# --- precision, recall and the cut-off (P5.3) ----------------------------------------------------

AI = "judged by AI, not checked by a person"


def verdict(a: bool | None, b: bool | None) -> str:
    """ "same" if both judges say same, "different" if both say different, else "unsettled"."""
    return {(True, True): "same", (False, False): "different"}.get((a, b), "unsettled")


def interval(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """The exact (Clopper-Pearson) interval for a share of k in n, by bisection."""

    def tail(p: float, low: int, high: int) -> float:  # P(low <= X <= high), X ~ Bin(n, p)
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(low, high + 1))

    def solve(f) -> float:  # f rises from below 0 to above 0 on [0, 1]
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
        return (lo + hi) / 2

    alpha = (1 - level) / 2
    lower = 0.0 if k == 0 else solve(lambda p: tail(p, k, n) - alpha)
    upper = 1.0 if k == n else solve(lambda p: alpha - tail(p, 0, k))
    return lower, upper


def tally(frozen: dict, steps: dict[str, str | None]) -> Counter:
    """(stratum, step, verdict): pairs. `steps` gives each pair its step under today's
    `arrival.step`, or None; the stratum is that of the draw."""
    a, b = (frozen["answers"][j] for j in JUDGES)
    return Counter(
        (p["stratum"], steps[p["pair"]] or "none", verdict(a[p["pair"]], b[p["pair"]]))
        for p in frozen["pairs"]
    )


def cut_off(frozen: dict) -> tuple[float, float]:
    """On the tuning pairs: the highest score judged different and the lowest judged same. Any
    cut-off above the first and up to the second sorts them all as the judges did."""
    a, b = (frozen["answers"][j] for j in JUDGES)
    seen = defaultdict(list)
    for p in frozen["pairs"]:
        seen[verdict(a[p["pair"]], b[p["pair"]])].append(p["score"])
    return max(seen["different"], default=0.0), min(seen["same"], default=1.0)


def share(k: int, n: int) -> str:
    low, high = interval(k, n)
    return f"{k} of {n} same ({low:.0%} to {high:.0%}, 95% interval)"


def report(frozen: dict, steps: dict, tune: dict, tune_steps: dict) -> list[str]:
    """Lines on the cut-off, precision and recall per step. Counts only, never a name."""
    lines = []
    below, above = cut_off(tune)
    split = below < arrival.SIMILAR <= above
    lines.append(
        f"cut-off, on {len(tune['pairs'])} tuning pairs ({AI}): judged different up to "
        f"{below:.3f}, same from {above:.3f}; the cut-off {arrival.SIMILAR} "
        + ("sorts them all as the judges did" if split else "does NOT sort them as the judges did")
    )
    count, tuned = tally(frozen, steps), tally(tune, tune_steps)
    per_step = defaultdict(Counter)
    for (_, s, v), n in count.items():
        per_step[s][v] += n
    lines.append(f"precision per step, on the {len(frozen['pairs'])} pairs ({AI}):")
    for s in (*arrival.STEPS, "none"):
        got = per_step[s]
        n = sum(got.values())
        more = ", ".join(f"{got[v]} {v}" for v in ("different", "unsettled") if got[v])
        text = share(got["same"], n) + (f", {more}" if more else "") if n else "no pair"
        lines.append(f"  {s}: {text}")
    tuned_step = defaultdict(Counter)
    for (_, s, v), n in tuned.items():
        tuned_step[s][v] += n
    lines.append("  on the tuning pairs, which chose the cut-off and so don't test it:")
    for s, got in sorted(tuned_step.items()):
        lines.append(f"    {s}: {got['same']} of {sum(got.values())} same")
    same = {s: per_step[s]["same"] + tuned_step[s]["same"] for s in (*arrival.STEPS, "none")}
    lines.append(
        f"recall: {sum(same.values())} judged pairs are the same party (100 and tuning pairs); "
        + ", ".join(f"{same[s]} pass {s}" for s in arrival.STEPS)
        + f", {same['none']} pass no step"
    )
    sizes = frozen["strata"]
    weighted = Counter()
    for (stratum, s, v), n in count.items():
        if v == "same":
            weighted[s] += n * sizes[stratum]["universe"] / sizes[stratum]["drawn"]
    for (_, s, v), n in tuned.items():
        weighted[s] += n * (v == "same")  # the tuning pairs are all such pairs, not a sample
    total = sum(weighted.values())
    lines.append(
        f"  weighted by stratum, about {total:.0f} same pairs in the universe: "
        + ", ".join(f"{s} {weighted[s] / total:.1%}" for s in arrival.STEPS)
        + f", no step {weighted['none'] / total:.1%}"
    )
    lines.append(
        "  pairs with no step, per stratum: judged same, and the most the 95% interval allows"
    )
    for stratum, size in sizes.items():
        n = sum(k for (st, s, _), k in count.items() if st == stratum and s == "none")
        if n:
            k = sum(k for (st, s, v), k in count.items() if (st, s, v) == (stratum, "none", "same"))
            high = interval(k, n)[1]
            if size["drawn"] == size["universe"]:  # every pair of the stratum was judged
                lines.append(f"    {stratum}: {k} of {n} same, every pair of the stratum judged")
            else:
                lines.append(
                    f"    {stratum}: {k} of {n} same; up to {high:.0%} of {size['universe']} "
                    f"pairs (about {high * size['universe']:.0f}) could be"
                )
    return lines


# --- command line --------------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("draw", "tune", "freeze", "compare", "measure"))
    parser.add_argument("--tune", action="store_true", help="freeze or compare the tuning pairs")
    args = parser.parse_args()
    folder, key, frozen = (TUNE, TUNE_KEY, TUNE_FROZEN) if args.tune else (FOLDER, KEY, FROZEN)
    if args.command == "tune":
        judged = {(p["row_id"], p["eu_id"]) for p in json.loads(FROZEN.read_text())["pairs"]}
        with duckdb.connect(str(DB), read_only=True) as con:
            rows, records, history = (
                arrival.row_facts(con), arrival.record_facts(con), arrival.versions(con)
            )  # fmt: skip
            chosen = tuning(universe(rows, records, history), judged)
            write_pairs(con, chosen, rows, records, TUNE)
        TUNE_KEY.write_text(json.dumps({
            "seed": TUNE_SEED, "newest_version": history[-1][0], "cut_off": arrival.SIMILAR,
            "strata": dict(Counter(p["stratum"] for p in chosen)), "pairs": chosen,
        }, indent=1, default=str) + "\n")  # fmt: skip
        print(f"tuning pairs: {len(chosen)}, none of the 100, seed {TUNE_SEED}, in {TUNE.name}/")
        for s, n in sorted(Counter(p["stratum"] for p in chosen).items()):
            print(f"  {s}: {n}")
        return 0
    if args.command == "draw":
        with duckdb.connect(str(DB), read_only=True) as con:
            rows, records, history = (
                arrival.row_facts(con), arrival.record_facts(con), arrival.versions(con)
            )  # fmt: skip
            pairs = universe(rows, records, history, drawn_step)
            drawn, sizes = draw(pairs)
            write_pairs(con, drawn, rows, records)
        key = {"seed": SEED, "newest_version": history[-1][0], "cut_off": arrival.SIMILAR,
               "strata": sizes, "pairs": drawn}  # fmt: skip
        KEY.write_text(json.dumps(key, indent=1, default=str) + "\n")
        print(f"universe: {len(pairs)} pairs; drawn {len(drawn)} with seed {SEED}")
        for s, n in sizes.items():
            print(f"  {s}: {n['drawn']} of {n['universe']}{' (easy)' if s in EASY else ''}")
        rows_drawn, records_drawn = {p["row_id"] for p in drawn}, {p["eu_id"] for p in drawn}
        print(f"rows: {len(rows_drawn)}, records: {len(records_drawn)}")
        return 0
    if args.command == "measure":
        changed = verify(FOLDER, FROZEN) + verify(TUNE, TUNE_FROZEN)
        if changed:
            print("changed since the freeze: " + ", ".join(changed))
            return 1
        with duckdb.connect(str(DB), read_only=True) as con:
            rows, records = arrival.row_facts(con), arrival.record_facts(con)
        frozen, tune = (json.loads(f.read_text()) for f in (FROZEN, TUNE_FROZEN))

        def steps(pairs: list[dict]) -> dict[str, str | None]:
            found = {p["pair"]: arrival.step(rows[p["row_id"]], records[p["content_id"]])
                     for p in pairs}  # fmt: skip
            return {pair: s[0] if s else None for pair, s in found.items()}

        print("\n".join(report(frozen, steps(frozen["pairs"]), tune, steps(tune["pairs"]))))
        return 0
    if args.command == "freeze":
        result = freeze(folder, key, frozen)
        print(f"frozen: {len(result['pairs'])} pairs, both judges, in {frozen.name}")
        return 0
    changed = verify(folder, frozen)
    if changed:
        print("changed since the freeze: " + ", ".join(changed))
        return 1
    for s, counts in compare(json.loads(frozen.read_text())).items():
        print(f"{s}: " + ", ".join(f"{n} {k}" for k, n in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
