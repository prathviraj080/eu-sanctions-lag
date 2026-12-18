import pytest

from sanctions_lag import annexes

ACT = {"celex": "32026R0001", "base": ["32014R0269"], "published": "2026-05-01", "corrections": {}}
UN_ACT = ACT | {"base": ["32002R0881"]}
HEAD = ("", "Name", "Identifying information", "Reasons", "Date of listing")
ADDED = "In Annex I to Regulation (EU) No 269/2014, the following entries are added:"


def p(*lines):
    return "".join(f"<p>{line}</p>" for line in lines)


def table(*rows):
    cells = ("".join(f"<td>{p(c)}</td>" for c in row) for row in rows)
    return "<table>" + "".join(f"<tr>{c}</tr>" for c in cells) + "</table>"


def person(number, name="Invented Person", details="DOB: 3.4.1970", reasons="Is included here."):
    return (f"{number}.", name, details, reasons, "1.5.2026")


def page(recital, *body, articles="Annex I to Regulation (EU) No 269/2014 is amended in accordance "
         "with the Annex to this Regulation."):  # fmt: skip
    start = p("Whereas:", f"(1) {recital}", "HAS ADOPTED THIS REGULATION:", "Article 1", articles)
    return f"<html>{start}{p('ANNEX')}{''.join(body)}{p('ELI: http://x')}</html>"


def read(html, act=ACT, previous=None):
    return annexes.read(act, "2026/1", html, annexes.feeds(), previous)


def ids(result):
    return [r["row_id"] for r in result["rows"]]


def test_people_and_entities_are_numbered_apart_and_match_the_recital():
    result = read(
        page(
            "One person and two legal persons should be added to the list of natural persons.",
            p(ADDED, "Persons"),
            table(HEAD, person(7)),
            p("Entities"),
            # A reason that sounds like an instruction, and a number without its full stop.
            table(HEAD, person(7, reasons="The group is added to the entities in Annex I."),
                  ("8", "Invented Ltd", "Tax no: 1234567890", "x", "1.5.2026")),
        )
    )  # fmt: skip
    assert result["result"] == "new listings" and not result["un"]
    assert ids(result) == ["2026/1 I person 7", "2026/1 I entity 7", "2026/1 I entity 8"]
    assert ("birth", 1, "1970-04-03", "2026/1") in result["rows"][0]["fields"]
    assert ("number", 1, "1234567890", "2026/1") in result["rows"][2]["fields"]


def test_a_second_column_of_names_gets_its_own_positions():
    head = ("", "Names (Latin)", "Names", "Identifying information", "Reasons", "Date of listing")
    row = ("7.", "Invented One", "Other Script", "DOB: 3.4.1970", "x", "1.5.2026")
    html = page("One person should be added to the list.", p(ADDED, "Persons"), table(head, row))
    names = [f[:3] for f in read(html)["rows"][0]["fields"] if f[0] == "name"]
    assert names == [("name", 1, "Invented One"), ("name", 2, "Other Script")]


def test_replaced_and_deleted_entries_are_kept_apart_from_new_ones():
    html = page(
        "One person should be added to the list.",
        p("Annex I to Regulation (EU) No 269/2014 is amended as follows:"),
        table(("(1)", "under the heading ‘A. Natural persons’, entries 3 and 5 are deleted;")),
        p("under the heading ‘A. Natural persons’, entry 4 is replaced by the following:"),
        table(HEAD, person(4)),
        p("under the heading ‘A. Natural persons’, the following entry is added:"),
        table(HEAD, person(5)),
    )
    assert ids(read(html)) == [
        "2026/1 I person 3 deleted",
        "2026/1 I person 5 deleted",
        "2026/1 I person 4 replaced",
        "2026/1 I person 5",
    ]


def added(recital, *rows):
    return page(recital, p(ADDED, "Persons"), table(HEAD, *rows))


TWO = "Two persons should be added to the list."


@pytest.mark.parametrize(
    ("html", "reason"),
    [
        (added(TWO, person(7)), "another number"),
        (added(TWO, person(7), person(7)), "same row number twice"),
        (added("Nothing is said.", person(7), person(9)), "nothing else to check"),
        (page(TWO, p(ADDED)), "find no entry"),
        (page(TWO, p("In Annex I, entry 4 is deleted.")), "recitals add something"),
        (page("Nothing is said.", table(person(7))), "without an instruction"),
        (added(TWO, person(7), person(8)).replace("Annex I ", "Annex IX "), "isn't in our table"),
    ],
)
def test_a_doubtful_act_is_cannot_tell_and_never_zero(html, reason):
    result = read(html)
    assert result["result"] == "cannot tell" and reason in result["reason"]


def test_rows_that_run_on_are_enough_when_the_recital_gives_no_number():
    assert read(added("Nothing is said.", person(7), person(8)))["result"] == "new listings"


def test_an_annex_that_does_not_feed_the_list_is_not_in_scope():
    goods = page(
        "Nothing is said.",
        p("In Annex XIX to Regulation (EC) No 765/2006, the following entries are added:"),
        table(("1234", "Invented goods")),
    )
    assert read(goods, ACT | {"base": ["32006R0765"]})["result"] == "not in scope"
    assert read(goods, ACT | {"base": ["32014R0833"]})["result"] == "not in scope"


def test_a_change_to_an_article_adds_nothing():
    html = page("x", articles="In Article 4, the following point is added:")
    assert read(html.split("<p>ANNEX")[0] + "</html>")["result"] == "nothing new"


def test_entries_in_plain_paragraphs():
    instruction = "In Annex I the following entries are added under the heading ‘Natural persons’:"
    said = "The Sanctions Committee decided to add two entries to the list."
    loose = page(
        said, p(instruction, "‘Invented One (alias A). Nationality: x.", "Invented Two. x")
    )
    result = read(loose, UN_ACT)
    assert result["un"] and ids(result) == ["2026/1 I person p1", "2026/1 I person p2"]
    names = [f[2] for r in result["rows"] for f in r["fields"] if f[0] == "name"]
    assert names == ["Invented One", "Invented Two"]

    numbered = page(
        said, p(instruction, "‘11. Invented One", "Born: 3 May 1970", "12. Invented Two")
    )
    result = read(numbered, UN_ACT)
    assert ids(result) == ["2026/1 I person 11", "2026/1 I person 12"]
    assert ("birth", 1, "1970-05-03", "2026/1") in result["rows"][0]["fields"]

    surname = page(said, p(instruction, "‘11. INVENTOV, Ivan Petrovich", "12. Invented Two, x"))
    names = [f[2] for r in read(surname, UN_ACT)["rows"] for f in r["fields"] if f[0] == "name"]
    assert names == ["INVENTOV, Ivan Petrovich", "Invented Two"]  # one word is no name


def test_an_entry_without_an_instruction_is_read_from_the_recital():
    result = read(page("One person should be added to the list.", table(("‘14.", "Invented One"))))
    assert ids(result) == ["2026/1 I person 14"]


def test_a_whole_new_list_is_compared_with_the_previous_one():
    act = ACT | {"base": ["32001R2580"]}
    articles = "The list in Annex II to Regulation (EC) No 2580/2001 is set out in the Annex."
    title = "List of persons referred to in Article 2(3)"
    rows = [(f"{i}.", f"Invented {i}, born in X") for i in range(1, 5)]
    html = page("Reviewed.", p(title, "A. Natural persons"), table(*rows), articles=articles)
    old = "<html>" + p(*(f"{int(n[0]) + 3}. {text}" for n, text in rows[:3])) + "</html>"
    assert read(html, act)["reason"].startswith("a whole new list, and no earlier")
    assert ids(read(html, act, old)) == ["2026/1 II person 4"]
    same = old.replace("</html>", p("9. Invented 4, born in X") + "</html>")
    assert read(html, act, same)["result"] == "nothing new"


def rows():
    return read(added(TWO, person(7), person(8, "Wrong Name")))["rows"]


def correction(*body):
    return f"<html>{''.join(body)}</html>"


def test_a_correction_renumbers_but_the_first_number_stays():
    html = correction(
        p("under the heading ‘Persons’, entry numbers 7 to 8 are renumbered 17 to 18.")
    )
    mine = rows()
    assert annexes.correct(mine, "X", html) == "renumbers 2 entries"
    assert [(r["row_printed"], r["row_now"]) for r in mine] == [("7", "17"), ("8", "18")]
    with pytest.raises(annexes.CannotTell, match="don't have"):
        annexes.correct(rows(), "X", html.replace("7 to 8", "6 to 7"))


def test_a_corrected_name_is_kept_next_to_the_first_one():
    change = table(("for:", "‘Wrong Name’"), ("read:", "‘Right Name’."))
    mine = rows()
    annexes.correct(mine, "X", correction(p("In the Annex, entry 8, second column:"), change))
    names = [f for f in mine[1]["fields"] if f[0] == "name"]
    assert names == [("name", 1, "Wrong Name", "2026/1"), ("name", 1, "Right Name", "X")]
    with pytest.raises(annexes.CannotTell, match="can't find"):
        annexes.correct(rows(), "X", correction(p("In the Annex, entry 7:"), change))


def test_a_correction_outside_the_entries_changes_nothing():
    change = table(("for:", "‘Regulation (CFSP)’"), ("read:", "‘Regulation (EU)’"))
    assert (
        annexes.correct(rows(), "X", correction(p("On page 1, the title:"), change)) == "no entries"
    )
    with pytest.raises(annexes.CannotTell, match="can't read"):
        annexes.correct(rows(), "X", correction(p("In the Annex, the entry on page 3 is void.")))


def test_a_corrected_number_that_is_taken_makes_the_act_cannot_tell():
    texts = {
        "32026R0001": added(TWO, person(7), person(8)),
        "32026R0002": added(TWO, person(17), person(18)),
        "32026R0001R(01)": correction(
            p("under the heading ‘Persons’, entry numbers 7 to 8 are renumbered 17 to 18.")
        ),
    }
    fixed = {"32026R0001R(01)": {"published": "2026-06-01", "languages": ["ENG"]}}
    acts = {
        "2026/1": ACT | {"corrections": fixed},
        "2026/2": ACT | {"celex": "32026R0002"},
    }
    results = annexes.read_all({"acts": acts, "texts": dict.fromkeys(texts, "")}, texts.get)
    assert [r["result"] for r in results.values()] == ["cannot tell", "new listings"]


def test_the_table_of_annexes_is_complete_and_without_doubles():
    feeds = annexes.feeds()
    bases = annexes.bases()
    assert {celex for celex, _ in feeds} <= set(bases)
    feeding = {celex for (celex, _), row in feeds.items() if row["feeds"] == "yes"}
    assert feeding == {celex for celex, row in bases.items() if row["programme"]}
    lines = (annexes.REFERENCE / "annex_feed.csv").read_text().splitlines()
    assert len(lines) - 1 == len(feeds)
