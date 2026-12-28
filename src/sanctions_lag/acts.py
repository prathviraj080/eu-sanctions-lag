"""Find every EU sanctions act since 1 April 2026 on EUR-Lex and save its official text.

The register in data/acts.json holds act numbers, dates, links and checksums, never names. The texts
are in data/raw/eurlex/, which Git ignores. A text that is saved already is never fetched again.

    python -m sanctions_lag.acts sync
    python -m sanctions_lag.acts save 02001R2580-20260227    (a consolidated text we need)
    python -m sanctions_lag.acts verify
"""

import argparse
import csv
import hashlib
import json
import re
import sys
import urllib.parse
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from html import unescape
from pathlib import Path

from sanctions_lag.archive import DATA, FIRST_DAY, ROOT, fetch

SPARQL = "https://publications.europa.eu/webapi/rdf/sparql?"
TEXT = "http://publications.europa.eu/resource/celex/"
REFERENCE = ROOT / "reference"
PREFIXES = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
PREFIX lang: <http://publications.europa.eu/resource/authority/language/>
"""
TITLE = re.compile(r"restrictive measures|Al-Qaida|Taliban|ISIL|freezing|terroris", re.I)
SIGNED_EARLIER = timedelta(days=14)  # an act appears at most a few days after its signature
BATCH = 12  # the service refuses long queries
PASSES = 3  # its servers don't all hold the newest acts, so one answer can miss some


class NoText(RuntimeError):
    """EUR-Lex lists the document but has no English text of it (yet)."""


def bases() -> dict[str, dict]:
    """The base regulations by CELEX number, each with its decision and list programme."""
    with (REFERENCE / "base_regulation.csv").open() as handle:
        return {row["celex"]: row for row in csv.DictReader(handle)}


def short(celex: str) -> str:
    """32026R2574 is written as 2026/2574."""
    return f"{celex[1:5]}/{int(celex[6:10])}"


# --- asking EUR-Lex -----------------------------------------------------------------------------


def ask(where: str, get: Callable) -> list[dict]:
    query = urllib.parse.urlencode({"query": f"{PREFIXES}SELECT DISTINCT * WHERE {{ {where} }}"})
    body = get(SPARQL + query, {"Accept": "application/sparql-results+json"})
    if body is None:
        raise RuntimeError("EUR-Lex refused a query")
    rows = json.loads(body)["results"]["bindings"]
    return [{name: cell["value"] for name, cell in row.items()} for row in rows]


def ask_about(
    celexes: list[str], where: str, get: Callable, again: list[str] | None = None
) -> list[dict]:
    """Ask the same about many acts, a few at a time. The act is ?a and its number ?celex.
    Those in `again` are asked about in every pass, and the answers are combined."""
    rows = {}
    for asked in [celexes] + [again or []] * (PASSES - 1):
        for i in range(0, len(asked), BATCH):
            values = " ".join(f'"{c}"^^xsd:string' for c in asked[i : i + BATCH])
            start = f"VALUES ?celex {{ {values} }} ?a cdm:resource_legal_id_celex ?celex . "
            for row in ask(start + where, get):
                rows[tuple(sorted(row.items()))] = row
    return list(rows.values())


def titled(letter: str, since: date, today: date, get: Callable) -> dict[str, dict]:
    """Every regulation (R) or decision (D) signed since a day, with dates and English title.
    Combines the answers of a few passes. A date in a later pass only fills a gap."""
    found = {}
    for year in list(range(since.year, today.year + 1)) * PASSES:
        rows = ask(
            f"""?a cdm:resource_legal_id_celex ?celex ; cdm:work_date_document ?signed .
            FILTER(?signed >= "{since}"^^xsd:date && STRSTARTS(STR(?celex), "3{year}{letter}"))
            ?e cdm:expression_belongs_to_work ?a ; cdm:expression_title ?title ;
               cdm:expression_uses_language lang:ENG .
            OPTIONAL {{ ?a cdm:official-journal-act_date_publication ?published }}""",
            get,
        )
        answer = {}
        for row in rows:
            first = answer.setdefault(row["celex"], row)
            if (first["signed"], first.get("published")) != (row["signed"], row.get("published")):
                raise RuntimeError(f"{row['celex']} has two dates on EUR-Lex")
        for celex, row in answer.items():
            if celex not in found or not found[celex].get("published"):
                found[celex] = row
    return found


def select(regulations: dict[str, dict], linked: set[str], first: date) -> list[str]:
    """The sanctions acts among all regulations: by title or by link, because each misses some."""
    return sorted(
        celex
        for celex, row in regulations.items()
        if re.fullmatch(r"3\d{4}R\d{4}", celex)
        and (celex in linked or TITLE.search(row["title"]))
        and row.get("published", row["signed"]) >= first.isoformat()
    )


# --- the parallel decision ----------------------------------------------------------------------


def plain(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def cells(html: str) -> set[str]:
    found = (plain(c) for c in re.findall(r"<td\b(?:(?!<td\b).)*?</td>", html, re.S))
    return {c for c in found if len(c) > 5}


def named_decision(html: str, possible: list[str]) -> str | None:
    """The one possible twin that the act rests on ("Having regard to"), or names in a recital."""
    recitals = plain(html).split("ADOPTED THIS")[0]
    for part in (recitals.split("Whereas")[0], recitals):
        numbers = re.findall(r"Decision \(CFSP\) (\d{4})/(\d+)", part)
        named = {f"3{year}D{int(number):04d}" for year, number in numbers} & set(possible)
        if len(named) == 1:
            return named.pop()
    return None


def parallel(acts: dict[str, dict], decisions: dict[str, list[str]], text: Callable) -> None:
    """Choose each act's twin: signed the same day, and changing the decision behind its base.

    `decisions` gives the possible twins per act. An act that names its twin goes first. Of several
    decisions, one that another act names is less likely. If two are left, the annexes decide.
    """
    taken = set()
    for act in acts.values():
        act["decisions"] = decisions[act["celex"]]
        act["decision"] = named_decision(text(act["celex"]), act["decisions"])
        act["decision_how"] = "named in the act" if act["decision"] else None
        taken.add(act["decision"])
    for act in acts.values():
        if act["decision"] or not act["decisions"]:
            continue
        left = [d for d in act["decisions"] if d not in taken] or act["decisions"]
        if len(left) == 1:
            act["decision"], act["decision_how"] = left[0], "the only one left"
            continue
        mine = cells(text(act["celex"]))
        shared = sorted(((len(mine & cells(text(d))), d) for d in left), reverse=True)
        if len(shared) > 1 and shared[0][0] > 2 * shared[1][0]:
            act["decision"], act["decision_how"] = shared[0][1], "same annex"


# --- saving -------------------------------------------------------------------------------------


def read_register(data: Path) -> dict:
    path = data / "acts.json"
    empty = {"acts": {}, "texts": {}, "waiting": []}
    return empty | json.loads(path.read_text()) if path.exists() else empty


def register_text(register: dict) -> str:
    """The register exactly as it is written to `acts.json`."""
    register["texts"] = dict(sorted(register["texts"].items()))
    return json.dumps(register, indent=1, ensure_ascii=False) + "\n"


def write_register(data: Path, register: dict) -> None:
    (data / "acts.json").write_text(register_text(register))


def entry(celex: str, regulation: dict) -> dict:
    """An act's row in the register. The official title is used to find the act but never kept:
    some titles name listed organisations."""
    return {
        "celex": celex,
        "signed": regulation["signed"],
        "published": regulation.get("published"),
        "in_force": [],
        "base": [],
        "corrections": {},
    }


def add_missing(regulations: dict[str, dict], old: dict[str, dict], get: Callable) -> None:
    """Add the acts of the register that no pass gave, with the dates we have. EUR-Lex must still
    serve their text: if it doesn't, the act may be withdrawn, and the run stops."""
    missing = {n: a for n, a in old.items() if a["celex"] not in regulations}
    if not missing:
        return
    print(f"not in EUR-Lex's answers, our copy is kept: {', '.join(missing)}")
    accept = {"Accept": "application/xhtml+xml", "Accept-Language": "eng"}
    gone = [
        n
        for n, a in missing.items()
        if b"</html>" not in (get(TEXT + urllib.parse.quote(a["celex"]), accept) or b"")
    ]
    if gone:
        print(f"EUR-Lex has no text of these either, so they may be withdrawn: {', '.join(gone)}")
        raise RuntimeError(f"EUR-Lex no longer gives these acts: {gone}")
    for act in missing.values():
        regulations[act["celex"]] = {k: act[k] for k in ("signed", "published")}


def keep_known(act: dict, before: dict) -> None:
    """Put back what an incomplete answer left out of an act in the register. A changed value is
    taken over; only a value that is missing, with nothing new in its place, is put back."""
    act["published"] = act["published"] or before["published"]
    for key in ("in_force", "base"):
        if set(act[key]) < set(before[key]):
            act[key] = list(before[key])
    for celex, correction in before["corrections"].items():
        now = act["corrections"].setdefault(celex, correction)
        if set(now["languages"]) < set(correction["languages"]):
            now["languages"] = list(correction["languages"])
    act["corrections"] = dict(sorted(act["corrections"].items()))


def saved_text(data: Path, texts: dict[str, str], celex: str, get: Callable = fetch) -> str:
    """One official English text. Fetched once, then read from disk against its checksum."""
    path = data / "raw" / "eurlex" / f"{celex}.html"
    if path.exists():
        body = path.read_bytes()
    else:
        accept = {"Accept": "application/xhtml+xml", "Accept-Language": "eng"}
        body = get(TEXT + urllib.parse.quote(celex), accept)
        if body is None or b"</html>" not in body:
            raise NoText(f"{celex}: EUR-Lex gives no text")
    sha1 = hashlib.sha1(body).hexdigest()
    if texts.setdefault(celex, sha1) != sha1:
        raise RuntimeError(f"{celex}: the text differs from the one first saved")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return body.decode("utf-8")


def wait_for_texts(
    acts: dict[str, dict], old: dict, possible: dict[str, list[str]], text: Callable
) -> list[dict]:
    """Take out what EUR-Lex lists but has no text of yet: new acts (also when a twin they must be
    compared with has none) and new corrections. They are not among the register's acts,
    so every run tries again, however long it takes: some acts have only a PDF. Returns what waits,
    which the page shows."""

    def missing(celexes: list[str]) -> bool:
        try:
            for celex in celexes:
                text(celex)
        except NoText:
            return True
        return False

    waiting = []
    for name, act in list(acts.items()):
        if name not in old:
            twins = possible[act["celex"]]
            late = missing([act["celex"]])
            if not late and len(twins) > 1 and not named_decision(text(act["celex"]), twins):
                late = missing(twins)
            if late:
                del acts[name]
                day = act["published"] or act["signed"]
                waiting.append({"act": name, "celex": act["celex"], "published": day})
                continue
        known = old.get(name, {}).get("corrections", {})
        for celex, correction in list(act["corrections"].items()):
            new = celex not in known and "ENG" in correction["languages"]
            if new and missing([celex]):
                del act["corrections"][celex]
                day = correction["published"]
                waiting.append({"act": name, "celex": celex, "published": day})
    return waiting


def sync(data: Path, today: date, get: Callable = fetch, fetch_old: bool = True) -> dict:
    """Find every act and save the texts. `fetch_old=False` (the daily job) reads only the
    texts of acts and corrections that the register doesn't have yet, and keeps the twin it chose
    for each act it has."""
    known, since = bases(), FIRST_DAY - SIGNED_EARLIER
    register = read_register(data)
    texts, old = register["texts"], register["acts"]

    regulations = titled("R", since, today, get)
    amending = """?x cdm:resource_legal_amends_resource_legal ?a ; cdm:work_date_document ?signed ;
        cdm:resource_legal_id_celex ?celex2 . FILTER(?signed >= "%s"^^xsd:date)"""
    linked = {row["celex2"] for row in ask_about(sorted(known), amending % since, get)}
    ours = {a["celex"] for a in old.values()}
    chosen = sorted({*select(regulations, linked, FIRST_DAY), *ours})
    add_missing(regulations, old, get)
    new = [c for c in chosen if c not in ours]  # nothing saved to compare with: ask again
    acts = {short(c): entry(c, regulations[c]) for c in chosen}

    for row in ask_about(chosen, "?a cdm:resource_legal_date_entry-into-force ?day", get, new):
        acts[short(row["celex"])]["in_force"].append(row["day"])
    amends = "?a cdm:resource_legal_amends_resource_legal ?b . ?b cdm:resource_legal_id_celex ?base"
    for row in ask_about(chosen, amends, get, new):
        acts[short(row["celex"])]["base"].append(row["base"])

    def numbers(celexes: list[str]) -> list[str]:
        return [f"{c}R({i:02d})" for c in celexes for i in range(1, 6)]

    about = """?a cdm:work_date_document ?day . ?e cdm:expression_belongs_to_work ?a ;
        cdm:expression_uses_language ?language"""
    for row in ask_about(numbers(chosen), about, get, numbers(new)):
        corrections = acts[short(row["celex"])]["corrections"]
        item = corrections.setdefault(row["celex"], {"published": row["day"], "languages": []})
        item["languages"].append(row["language"].rsplit("/")[-1])

    possible = {c: [] for c in chosen}
    amended = {}
    decisions = titled("D", since, today, get)
    days = {regulations[c]["signed"] for c in new}
    plain_decisions = sorted(c for c in decisions if "R(" not in c)
    same_day = [c for c in plain_decisions if decisions[c]["signed"] in days]
    for row in ask_about(plain_decisions, amends, get, same_day):
        amended.setdefault(row["base"], []).append(row["celex"])
    for name, act in acts.items():
        for lst in (act["in_force"], act["base"]):
            lst.sort()
        for correction in act["corrections"].values():
            correction["languages"].sort()
        if name in old:
            keep_known(act, old[name])
        for base in act["base"]:
            for decision in sorted(amended.get(known.get(base, {}).get("decision"), [])):
                if decisions[decision]["signed"] == act["signed"]:
                    possible[act["celex"]].append(decision)
        if name in old and (lost := set(old[name]["decisions"]) - set(possible[act["celex"]])):
            possible[act["celex"]] = sorted(lost.union(possible[act["celex"]]))

    def text(celex: str) -> str:
        return saved_text(data, texts, celex, get)

    seen = set(chosen) | {c for act in acts.values() for c in act["corrections"]}
    waiting = wait_for_texts(acts, old, possible, text)
    # what waited before and is in no answer now is missed, not solved
    waiting += [w for w in register["waiting"] if w["celex"] not in seen]
    if waiting:
        numbered = ", ".join(w["celex"] for w in waiting)
        print(f"no text on EUR-Lex yet, tried again next time: {numbered}")
    fresh = {n: a for n, a in acts.items() if fetch_old or n not in old}
    for celex in list(texts) if fetch_old else []:
        text(celex)
    for act in fresh.values():
        text(act["celex"])
    for name, act in acts.items():
        for celex, correction in act["corrections"].items():
            if "ENG" in correction["languages"] and (fetch_old or celex not in texts):
                text(celex)
        if name not in fresh:
            act |= {k: old[name][k] for k in ("decisions", "decision", "decision_how")}
    parallel(fresh, possible, text)

    register = {"checked": today.isoformat(), "acts": acts, "texts": texts, "waiting": waiting}
    write_register(data, register)
    return register


def verify(data: Path) -> list[str]:
    """Re-hash every saved text. Returns the problems found."""
    problems = []
    for celex, sha1 in read_register(data)["texts"].items():
        path = data / "raw" / "eurlex" / f"{celex}.html"
        if not path.exists():
            problems.append(f"missing: {celex}")
        elif hashlib.sha1(path.read_bytes()).hexdigest() != sha1:
            problems.append(f"changed: {celex}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("sync", "save", "verify"))
    parser.add_argument("celex", nargs="*")
    args = parser.parse_args()
    if args.command == "save":
        register = read_register(DATA)
        for celex in args.celex:
            saved_text(DATA, register["texts"], celex)
        write_register(DATA, register)
        return 0
    if args.command == "verify":
        problems = verify(DATA)
        print("\n".join(problems) or "every saved act matches its checksum")
        return bool(problems)
    register = sync(DATA, datetime.now(UTC).date())
    acts = register["acts"].values()
    print(f"{len(acts)} acts, {len(register['texts'])} texts")
    print(f"{sum(bool(a['decision']) for a in acts)} acts with a parallel decision")
    print(f"{sum(len(a['corrections']) for a in acts)} corrections")
    return 0


if __name__ == "__main__":
    sys.exit(main())
