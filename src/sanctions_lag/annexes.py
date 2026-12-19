"""Read the annex of each act: which entries does it add, replace or delete, and in which annex?

The sentence above an entry decides. What we can't read with certainty is "cannot tell", with the
reason, and never zero. Prints act numbers and counts, never names.

    python -m sanctions_lag.annexes
"""

import csv
import re
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from xml.etree import ElementTree

from sanctions_lag.acts import REFERENCE, bases, read_register, saved_text
from sanctions_lag.archive import DATA

NUMBER = re.compile(r"\W*?(\(?)(\d{1,4}\s?[a-z]?)\)?\.?\W*")
VERB = re.compile(
    r"\b(?:is|are|be) (?:hereby )?(added|inserted|replaced|deleted|removed|amended)\b"
)
ACTION = {
    "added": "added", "inserted": "added", "replaced": "replaced",
    "deleted": "deleted", "removed": "deleted",
}  # fmt: skip
# What an instruction to a list is about. Articles and paragraphs are added as well.
LISTED = re.compile(r"\b(entr(?:y|ies)|persons?|entit(?:y|ies)|individuals?|groups?|vessels?)\b")
ADDING = re.compile(r"\bfollowing\b.* (?:added|inserted)\b")
ANNEX = re.compile(r"\b[Aa]nnex(?:es)? ([IVXLC]+[a-z]?)\b")
NEW_ANNEX = re.compile(r"[‘'“\"]\s*ANNEX ([IVXLC]+[a-z]?)\b")
PERSON = re.compile(r"\b(?:persons?|individuals?)\b", re.I)
ENTITY = re.compile(r"\b(?:legal persons?|entit(?:y|ies)|groups?|undertakings?)\b", re.I)
HEADING = re.compile(
    r"\W*(?:(?:[A-Z]|[IVX]+)\.|\(?[a-z]\))?\W*"
    r"(?:List of |Natural |Legal )?(?:persons|individuals|entities|groups)\b", re.I
)  # fmt: skip
TARGET = re.compile(  # "Annex Ia is amended in accordance with Annex II to this Regulation"
    r"\bAnnex ([IVXLC]+[a-z]?)\b[^;]*?(?:in accordance with|set out in) (?:the )?"
    r"Annex(?: ([IVXLC]+)\b)?"
)
FOOTER = re.compile(r"ELI: http|ISSN |\(\w{1,4}\)$")  # and the number of a point, such as (a)
OWN_NUMBERS = """I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX
XXI XXII XXIII XXIV XXV""".split()  # noqa: SIM905
BLOCKS = {"p", "table", "tbody", "tr", "td", "div"}


@dataclass
class Block:
    """The entries that stand under one instruction and one heading."""

    annex: str | None
    section: str | None
    action: str | None
    one: bool = False  # the instruction speaks of one entry
    new_list: bool = False  # the act gives a whole list instead of changes to it
    header: list[str] = field(default_factory=list)
    rows: list[tuple[str, list[list[str]]]] = field(default_factory=list)  # number and cells
    lines: list[str] = field(default_factory=list)  # text outside a table


# --- from the page to blocks --------------------------------------------------------------------


def tag(element: ElementTree.Element) -> str:
    return element.tag.split("}")[-1]


def text(element: ElementTree.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def lines(cell: ElementTree.Element) -> list[str]:
    found = [text(p) for p in cell.iter() if tag(p) == "p"] or [text(cell)]
    return [line for line in found if line]


def is_instruction(line: str) -> bool:
    about = LISTED.search(line) or ANNEX.search(line) or ADDING.search(line)
    return bool(TARGET.search(line) or (len(line) < 700 and VERB.search(line) and about))


def sections(line: str) -> set[str]:
    """Person, entity or both, from the last quoted heading, or else from the whole line."""
    quoted = [q for q in re.findall(r"[‘'“]([^’”]+)", line) if HEADING.match(q)]
    words = quoted[-1] if quoted else line
    # "... to the list of natural and legal persons, entities and bodies" says nothing about a row.
    words = (
        re.sub(r"\blist (?:of|set out|referred)\b.*?(?:bodies|entities\b(?! [ao])|$)", "", words)
        or words
    )
    words = re.sub(r"\b(?:referred to|associated|involved|designated|listed)\b.*", "", words)
    entity = bool(ENTITY.search(words))
    person = bool(PERSON.search(re.sub(r"legal persons?", "", words, flags=re.I)))
    return {kind for kind, found in (("person", person), ("entity", entity)) if found}


class Reader:
    """Goes through the page in order and remembers the last annex, heading and instruction."""

    def __init__(self) -> None:
        self.blocks = [Block(None, None, None)]
        self.started = False  # the recitals are behind us
        self.in_annex = False
        self.target: str | None = None  # the annex that the articles say is amended
        self.numbers = iter(OWN_NUMBERS)
        self.own: dict[str, str] = {}  # the act's own annexes, and what each of them amends

    @property
    def now(self) -> Block:
        return self.blocks[-1]

    def start(self, **changes) -> None:
        now = self.now
        state = {"annex": now.annex, "section": now.section, "action": now.action}
        state |= {"one": now.one, "new_list": now.new_list}
        self.blocks.append(Block(**(state | changes)))

    def paragraph(self, line: str) -> None:
        if not self.started:
            self.started = "ADOPTED THIS REGULATION" in line
            return
        if not line or FOOTER.match(line):
            return
        own = re.fullmatch(r"ANNEX(?: ([IVXLC]+[a-z]?))?", line)
        if own and (own[1] is None or own[1] == next(self.numbers, None)):
            self.in_annex = True
            if own[1] is None:
                self.numbers = iter(())  # a single annex, so a numbered one is new text
            annex = self.own.get(own[1] or "", self.target)
            self.start(annex=annex, section=None, action=None, one=False, new_list=False)
        elif new := own or NEW_ANNEX.match(line):
            self.start(annex=new[1], section=None, action="added", one=False, new_list=True)
        elif is_instruction(line):
            self.instruction(line)
        elif re.match(r"Article \d+\w?$", line):
            self.start(action=None)
        elif self.in_annex and not self.now.action and re.match(r"List of .* in Article", line):
            self.start(new_list=True)
        elif len(line) < 250 and HEADING.match(line) and len(sections(line)) == 1:
            self.start(section=sections(line).pop())
        elif self.now.action or self.now.new_list:
            self.now.lines.append(line)

    def instruction(self, line: str) -> None:
        verb = (VERB.findall(line) or ["amended"])[-1]
        named = ANNEX.search(line)
        annex = named[1] if named else self.now.annex or self.target
        if not self.in_annex:
            for target, own in TARGET.findall(line):
                self.target, self.own[own] = target, target
            if re.search(r"\b(?:Article|paragraph|point)\b[^;:]*\b(?:added|inserted)", line):
                return
            if not named:
                return
        action = ACTION.get(verb)
        if action is None and re.search(r"following entr|identifying", line):
            action = "replaced"
        kinds = sections(line)
        section = self.now.section if not kinds and annex == self.now.annex else None
        section = kinds.pop() if len(kinds) == 1 else section
        one = bool(re.search(r"\b(?:entry|person|entity|individual|vessel) is\b", line))
        for numbers in re.findall(
            r"entr(?:y|ies)(?: numbers?)? ([\d, and]+?)\b(?:,)? (?:is|are) (?:deleted|removed)",
            line,
        ):
            rows = [(n, []) for n in re.findall(r"\d+", numbers)]
            self.start(annex=annex, section=section, action="deleted", one=False, new_list=False)
            self.now.rows = rows
        self.start(annex=annex, section=section, action=action, one=one, new_list=False)

    def table_row(self, cells: list[ElementTree.Element]) -> None:
        if len(cells) > 2 and not text(cells[0]) and NUMBER.fullmatch(text(cells[1])):
            cells = cells[1:]
        number = NUMBER.fullmatch(text(cells[0]))
        content = [line for cell in cells[1:] for line in lines(cell)]
        active = self.now.action or (self.in_annex and not (number and number[1]))
        entry = len(cells) >= 4 or not any(map(is_instruction, content))
        if number and active and len(cells) > 1 and entry:
            self.now.rows.append((number[2].replace(" ", ""), [lines(c) for c in cells[1:]]))
        elif len(cells) >= 4 and not number:
            self.now.header = [text(c).casefold() for c in cells[1:]]
        else:
            for cell in cells[1:] if number else cells:
                self.walk(cell)

    def walk(self, element: ElementTree.Element) -> None:
        if not any(tag(e) in BLOCKS for e in element.iter() if e is not element):
            self.paragraph(text(element))
            return
        for child in element:
            if tag(child) == "tr":
                cells = [c for c in child if tag(c) in ("td", "th")]
                if cells:
                    self.table_row(cells)
            else:
                self.walk(child)


def blocks(html: str) -> list[Block]:
    """Everything below "HAS ADOPTED THIS REGULATION", split by instruction and heading."""
    reader = Reader()
    reader.walk(ElementTree.fromstring(html.encode()))
    return [b for b in reader.blocks if b.action or b.rows]


# --- from blocks to rows ------------------------------------------------------------------------


def entries(block: Block) -> list[tuple[str, list[list[str]]]]:
    """The entries of a block as number and cells. Without numbers they get p1, p2 and so on."""
    if block.rows or not block.lines:
        return block.rows
    found, said = block.lines, "is replaced by the following:"
    if said in found:  # old text, "is replaced by the following:", new text
        found = [new for old, new in zip(found, found[1:], strict=False) if old == said]
    starts = [re.match(r"\W{0,2}(\d{1,4})\. (.+)", line) for line in found]
    if not any(starts):
        return [(f"p{i}", [[line]]) for i, line in enumerate(found, 1)]
    rows = []
    for line, start in zip(found, starts, strict=True):
        if start and (not rows or int(start[1]) == int(rows[-1][0]) + 1):
            rows.append((start[1], [[start[2]]]))
        elif rows:
            rows[-1][1][0].append(line)
    return rows


COLUMNS = (  # the first word that fits decides, so "date of designation" comes before "name"
    ("listed", "date"),
    ("reasons", "reasons|grounds"),
    ("details", "identifying|location"),
    ("name", "name|alias"),
)
MONTHS = "january february march april may june july august september october november december"
BIRTH = r"(?:DOB|birth|born)\D{0,15}"


def placed(fields: list[tuple[str, str]], source: str) -> list[tuple[str, int, str, str]]:
    """Field, position, value and source. The position counts within one field of one entry."""
    seen, result = Counter(), []
    for name, value in fields:
        seen[name] += 1
        result.append((name, seen[name], value, source))
    return result


def columns(block: Block, cells: list[list[str]]) -> list[str]:
    """What each cell holds, according to the header of the table."""
    if len(block.header) != len(cells):
        return ["text"] * len(cells)
    return [
        next((name for name, words in COLUMNS if re.search(words, title)), "text")
        for title in block.header
    ]


def details(name: str, content: list[str]) -> list[tuple[str, str]]:
    """The fields of one cell: its text line by line, and the numbers and birth dates in it."""
    found = [(name, line) for line in content]
    if name not in ("details", "text"):
        return found
    whole = " ".join(content)
    numbers = dict.fromkeys(re.findall(r"(?<!\d)\d{10,15}(?!\d)", whole))
    found += [("number", number) for number in numbers]
    births = [
        f"{y}-{int(m):02d}-{int(d):02d}"
        for d, m, y in re.findall(BIRTH + r"(\d{1,2})\.(\d{1,2})\.(\d{4})", whole, re.I)
    ] + [
        f"{y}-{MONTHS.split().index(m.casefold()) + 1:02d}-{int(d):02d}"
        for d, m, y in re.findall(
            BIRTH + rf"(\d{{1,2}}) ({MONTHS.replace(' ', '|')}) (\d{{4}})", whole, re.I
        )
    ]
    found += [("birth", birth) for birth in dict.fromkeys(births)]
    if name == "text" and content:  # a name without its own column ends at the first detail,
        # or at a comma, unless that leaves one word: "SURNAME, Given Names" as the UN writes it
        ends = r" ?\(|[.;] |: | born |Address|Date of|Designation|DOB"
        name = re.split(ends + "|, ", content[0])[0]
        if len(name.split()) == 1:
            name = re.split(ends, content[0])[0]
        found.append(("name", name.strip(" ‘’.,;")))
    return found


# --- the numbers in the recitals ----------------------------------------------------------------

UNITS = """one two three four five six seven eight nine ten eleven twelve thirteen fourteen
fifteen sixteen seventeen eighteen nineteen""".split()  # noqa: SIM905
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()  # noqa: SIM905
COUNT = {word: n for n, word in enumerate(UNITS, 1)} | {w: 10 * n for n, w in enumerate(TENS, 2)}
COUNT |= {f"{t}-{u}": COUNT[t] + COUNT[u] for t in TENS for u in UNITS[:9]}
NOUN = (
    r"(natural |legal )?(persons?|individuals?|entit(?:y|ies)|entr(?:y|ies)|bod(?:y|ies)|groups?)"
)
COUNTED = re.compile(rf"\b([\w-]+) (?:(?:of those|further|additional|new|other|more) )*{NOUN}\b")
PROMISE = re.compile(
    r"should (?:\w+ )?be (?:added|included|removed .*? and included)|decided to add"
)


def promised(html: str) -> dict[str, int] | None:
    """How many people and entities the recitals say are added, or None if they don't say."""
    recitals = text(ElementTree.fromstring(html.encode())).split("ADOPTED THIS")[0]
    sentences = re.split(r"(?<=\.) (?=\(\d+\) |[A-Z])", recitals)
    said = Counter()
    for before, sentence in zip([""] + sentences, sentences, strict=False):
        if not PROMISE.search(sentence):
            continue
        if sentence.startswith("They"):
            sentence = before + sentence
        sentence = re.split(r"\bto the list\b|\bin the list\b", sentence)[0]
        for number, legal, noun in COUNTED.findall(sentence):
            count = int(number) if number.isdigit() else COUNT.get(number.casefold())
            if count:
                person = noun[:3] in ("per", "ind") and legal != "legal "
                kind = "person" if person else "entry" if noun[:4] == "entr" else "entity"
                said[kind] += count
        if not said and re.search(r"\bThe \w+ person listed\b", sentence):
            said["person"] = 1
    return dict(said) or None


# --- one act ------------------------------------------------------------------------------------


def feeds() -> dict[tuple[str, str], dict]:
    """Which annex of which base regulation feeds the list."""
    with (REFERENCE / "annex_feed.csv").open() as handle:
        return {(row["celex"], row["annex"]): row for row in csv.DictReader(handle)}


class CannotTell(Exception):
    """We can't read the act with certainty. The message is the reason."""


def key(line: str) -> str:
    return re.sub(r"[\W_]+", " ", line).strip().casefold()


def name_rows(act: str, found: list[Block]) -> list[dict]:
    """Give every entry its row_id, such as "2026/2574 I entity 1846"."""
    rows, places = [], Counter()
    for block in found:
        for number, cells in entries(block):
            section = block.section or "entry"
            place = (block.annex, section, block.action)
            if number.startswith("p"):
                places[place] += 1
                number = f"p{places[place]}"
            row_id = f"{act} {block.annex} {section} {number}"
            if block.action != "added":
                row_id += f" {block.action}"
            fields = [
                f
                for name, cell in zip(columns(block, cells), cells, strict=True)
                for f in details(name, cell)
            ]
            rows.append(
                {"row_id": row_id, "act": act, "annex": block.annex, "section": section,
                 "action": block.action, "row_printed": number, "row_now": number,
                 "fields": placed(fields, act)}
            )  # fmt: skip
    return rows


def settle(found: list[Block], said: dict[str, int] | None) -> None:
    """Use the recitals for entries without an instruction, or without a heading, above them."""
    bare = [b for b in found if not b.action and entries(b)]
    if bare and not any(b.action == "added" for b in found):
        if not said:
            raise CannotTell("entries without an instruction")
        for block in bare:
            block.action = "added"
    if said and len(said) == 1 and "entry" not in said:
        for block in found:
            if block.action == "added" and not block.section:
                block.section = next(iter(said))


def check_count(rows: list[dict], found: list[Block], said: dict[str, int] | None) -> None:
    """The recitals must give the same number. If they give none, the row numbers must run on."""
    if len({r["row_id"] for r in rows}) != len(rows):
        raise CannotTell("the same row number twice")
    count = Counter(r["section"] for r in rows)
    if said and "entry" not in said and "entry" not in count:
        if dict(count) != said:
            raise CannotTell("the recitals give another number")
    elif said:
        if count.total() != sum(said.values()):
            raise CannotTell("the recitals give another number")
    elif not all(b.one and len(entries(b)) == 1 for b in found if entries(b)):
        for section in count:
            numbers = [r["row_printed"] for r in rows if r["section"] == section]
            if not all(n.isdigit() for n in numbers) or any(
                int(b) != int(a) + 1 for a, b in zip(numbers, numbers[1:], strict=False)
            ):
                raise CannotTell("no number in the recitals, and nothing else to check it with")


def read(act: dict, name: str, html: str, feed: dict, previous: str | None = None) -> dict:
    """The entries of one act, and whether it adds names to the list."""
    known = bases()
    result = {"result": None, "reason": None, "said": None, "un": False, "rows": []}
    try:
        if len(act["base"]) != 1 or act["base"][0] not in known:
            raise CannotTell("no single base regulation that we know")
        base = act["base"][0]
        if not known[base]["programme"]:
            return result | {"result": "not in scope"}
        found = blocks(html)
        said = result["said"] = promised(html)
        if any(b.new_list and not b.action for b in found):
            compare_editions(found, previous)
        settle(found, said)

        listing, other = [], False
        for block in found:
            feeding = feed.get((base, block.annex), {}).get("feeds")
            if feeding is None and (entries(block) or block.action == "added"):
                raise CannotTell(f"annex {block.annex} isn't in our table")
            other |= feeding == "no"
            if feeding == "yes":
                listing.append(block)
        rows = result["rows"] = name_rows(name, [b for b in listing if b.action])
        new = [b for b in listing if b.action == "added"]
        # A sentence such as "The following persons and entities are added" comes before the tables.
        if new and not entries(new[-1]):
            raise CannotTell("adds something, but we find no entry")
        if not new:
            if said:
                raise CannotTell("the recitals add something, but we find no entry")
            only_other = other and not listing
            return result | {"result": "not in scope" if only_other else "nothing new"}
        result["un"] = feed[base, new[0].annex]["un"] == "yes"
        check_count([r for r in rows if r["action"] == "added"], new, said)
        return result | {"result": "new listings"}
    except CannotTell as problem:
        return result | {"result": "cannot tell", "reason": str(problem)}


def compare_editions(found: list[Block], previous: str | None) -> None:
    """A whole new list: only entries that the previous edition doesn't have are new."""
    if previous is None:
        raise CannotTell("a whole new list, and no earlier edition to compare with")
    old = {key(re.sub(r"^\d+\. ", "", p)) for p in lines(ElementTree.fromstring(previous.encode()))}
    for block in found:
        if block.new_list and not block.action:
            rows = entries(block)
            new = [r for r in rows if key(" ".join(line for c in r[1] for line in c)) not in old]
            if len(new) > len(rows) / 2:
                raise CannotTell("a whole new list that looks nothing like the earlier edition")
            block.rows, block.lines, block.action = new, [], "added" if new else "kept"


# --- corrections --------------------------------------------------------------------------------

RENUMBER = re.compile(
    r"under (?:the heading )?[‘'“](\w+)[^.]*?entr(?:ies|y numbers?) (\d+) to (\d+) "
    r"are renumbered (?:as )?(?:entries )?(\d+) to (\d+)"
)


def whole(row: dict, name: str) -> str:
    return key(" ".join(value for column, _, value, _ in row["fields"] if column == name))


def correct(rows: list[dict], celex: str, html: str) -> str:
    """Apply a correction to the entries of its act. Returns what it did, without names."""
    page = ElementTree.fromstring(html.encode())
    words, done = text(page), []
    for heading, *numbers in RENUMBER.findall(words):
        first, last, new_first, new_last = map(int, numbers)
        section = "person" if PERSON.match(heading) else "entity"
        mine = {r["row_printed"]: r for r in rows if r["section"] == section}
        old = [str(n) for n in range(first, last + 1)]
        if last - first != new_last - new_first or not all(n in mine for n in old):
            raise CannotTell(f"{celex} renumbers entries that we don't have")
        for number in old:
            mine[number]["row_now"] = str(int(number) - first + new_first)
        done.append(f"renumbers {len(old)} entries")

    cells = [[c for c in tr if tag(c) == "td"] for tr in page.iter() if tag(tr) == "tr"]
    pairs = [(text(c[0]).strip(" :").casefold(), lines(c[1])) for c in cells if len(c) == 2]
    texts = [content for said, content in pairs if said in ("for", "read")]
    for wrong, right in zip(texts[::2], texts[1::2], strict=True):
        hits = [
            (row, name)
            for row in rows
            for name in ("name", "details", "reasons", "text")
            if key(" ".join(wrong)) and key(" ".join(wrong)) in whole(row, name)
        ]
        entry = re.search(r"\bentry (\d+)", words)
        if len(hits) > 1 or (entry and [r["row_printed"] for r, _ in hits] != [entry[1]]):
            raise CannotTell(f"{celex} corrects an entry that we can't find")
        for row, name in hits:
            right = [
                line.strip("‘’;.,") if line in (right[0], right[-1]) else line for line in right
            ]
            row["fields"] += placed(details(name, right), celex)
            done.append(f"the {name} of {row['row_id']}")
    if not done and not texts and re.search(r"\bentr(?:y|ies)\b", words):
        raise CannotTell(f"{celex} changes entries in a way that we can't read")
    return ", ".join(done) or "no entries"


# --- every act ----------------------------------------------------------------------------------


def read_all(register: dict, texts: Callable[[str], str]) -> dict[str, dict]:
    """Read every act in the register, with its corrections in English."""
    feed, results = feeds(), {}
    for name, act in register["acts"].items():
        day = act["published"].replace("-", "")
        base = act["base"][0][1:] if act["base"] else None  # a new act may not be linked yet
        before = [c for c in register["texts"] if c[0] == "0" and c[1:10] == base]
        before = [c for c in before if c[-8:] <= day]
        previous = texts(max(before)) if before else None
        result = results[name] = read(act, name, texts(act["celex"]), feed, previous)
        result["corrections"] = {}
        for celex, correction in act["corrections"].items():
            if "ENG" not in correction["languages"] or not result["rows"]:
                continue
            try:
                result["corrections"][celex] = correct(result["rows"], celex, texts(celex))
            except CannotTell as problem:
                result |= {"result": "cannot tell", "reason": str(problem)}

    # A corrected number must not be the number of another entry on the same annex.
    owners = {}
    for name, result in results.items():
        base = register["acts"][name]["base"]
        for row in result["rows"]:
            if row["action"] == "added" and row["row_now"].isdigit():
                place = (*base, row["annex"], row["section"], row["row_now"])
                owners.setdefault(place, []).append(row)
    for rows in owners.values():
        for row in rows:
            if len(rows) > 1 and row["row_now"] != row["row_printed"]:
                reason = "a corrected entry number is used twice"
                results[row["act"]] |= {"result": "cannot tell", "reason": reason}
    return results


def main() -> int:
    register = read_register(DATA)
    results = read_all(register, lambda c: saved_text(DATA, register["texts"], c))
    total, new = Counter(), 0
    for name, result in results.items():
        total[result["result"]] += 1
        count = Counter((r["action"], r["section"]) for r in result["rows"])
        new += sum(n for (action, _), n in count.items() if action == "added")
        what = ", ".join(f"{n} {section} {action}" for (action, section), n in count.items())
        said = sum((result["said"] or {}).values()) or "-"
        line = f"{name:9} {result['result']:12} recital {said:>4}  {what}{' (UN)' * result['un']}"
        print(line.rstrip(), result["reason"] or "")
        for celex, effect in result["corrections"].items():
            print(f"{'':10}{celex}: {effect}")
    print("\n" + "\n".join(f"{n:>3} acts: {kind}" for kind, n in total.most_common()))
    print(f"{new} new listings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
