"""Pairs for the judges and their frozen answers (P5.2), on invented names and answers."""

import json
from collections import Counter
from datetime import date

import pytest

from sanctions_lag import arrival, judging


def facts(names, numbers=(), births=(), **more):
    """Row or record facts as `arrival.row_facts` and `arrival.record_facts` give them."""
    return {
        "names": [w for n in names for w in arrival.spellings(n)],
        "lines": {p for n in names for p in arrival.parts(n) if arrival.name(p)},
        "numbers": set(numbers), "births": set(births), **more,
    }  # fmt: skip


def row(names, numbers=(), births=()):
    return facts(
        names, numbers, births, act="2026/1", twin=None, programme="UKR", feeds=True,
        moved=None, result="new listings", published=date(2026, 5, 1),
    )  # fmt: skip


def record(eu_id, names, numbers=(), births=(), cites=()):
    return facts(names, numbers, births, eu_id=eu_id, programme="UKR", cites=set(cites))


def test_strata_follow_the_steps():
    rows = {
        "r1": row(["Anna Invented Example"], births=["1970-01-01"]),
        "r2": row(["Boris Madeup Sample"], ["1234567890", "1111111111"]),
    }
    records = {
        "c1": record("EU.1", ["Anna Invented Example"], births=["1970-01-01"]),  # exact
        "c2": record("EU.2", ["Anna Invented Example"], births=["1980-02-02"]),  # other birth
        "c3": record("EU.3", ["Example Anna Invented"]),  # normalised
        "c4": record("EU.4", ["Boris Madeup Sampel"], ["1234567890"]),  # similar
        "c5": record("EU.5", ["Totally Other Party"], ["1234567890", "1111111111"]),  # number
        "c9": record("EU.9", ["Totally Other Party"], ["1234567890"]),  # one number: far
        "c6": record("EU.6", ["Boris Madeup"]),  # alike, unconfirmed
        "c7": record("EU.7", ["Anna Invented Qqqq Wwww Xxxx"]),  # far: half alike
        "c8": record("EU.8", ["Nothing Shared Here"]),  # not in the universe
    }
    history = [("v1", date(2026, 5, 2), {r["eu_id"]: c for c, r in records.items()})]
    found = {
        (p["row_id"], p["eu_id"]): p["stratum"] for p in judging.universe(rows, records, history)
    }
    assert found == {
        ("r1", "EU.1"): "exact",
        ("r1", "EU.2"): "same name, other birth date",
        ("r1", "EU.3"): "normalised",
        ("r1", "EU.7"): "far",
        ("r2", "EU.4"): "similar",
        ("r2", "EU.5"): "number",
        ("r2", "EU.6"): "alike, unconfirmed",
        ("r2", "EU.9"): "far",
    }


def test_drawn_step_is_the_step_of_the_draw():
    """As in P5.1: a citation confirmed a similar name, and one number made the step "number"."""
    one = row(["Boris Madeup Sample"], ["1234567890"])
    alike, other = (
        record("EU.6", ["Boris Madeup"]),
        record("EU.9", ["Totally Other"], ["1234567890"]),
    )
    assert arrival.step(one, alike) is None and judging.drawn_step(one, alike, cites=False) is None
    assert judging.drawn_step(one, alike, cites=True)[0] == "similar"
    assert arrival.step(one, other) is None and judging.drawn_step(one, other, False)[0] == "number"
    exact = record("EU.1", ["Boris Madeup Sample"])
    assert judging.drawn_step(one, exact, True) == arrival.step(one, exact) == ("exact", 1.0)


def test_tuning_takes_other_pairs_that_share_a_birth_date_or_number():
    pairs = [
        {"row_id": "r1", "eu_id": "EU.1", "step": "similar", "births": 1, "numbers": 0},
        {"row_id": "r1", "eu_id": "EU.2", "step": None, "births": 0, "numbers": 1},
        {"row_id": "r1", "eu_id": "EU.3", "step": None, "births": 0, "numbers": 0},  # no proof
        {"row_id": "r1", "eu_id": "EU.4", "step": "exact", "births": 1, "numbers": 0},  # equal
        {"row_id": "r2", "eu_id": "EU.1", "step": "similar", "births": 0, "numbers": 2},  # judged
    ]
    chosen = judging.tuning(pairs, judged={("r2", "EU.1")})
    assert {p["eu_id"] for p in chosen} == {"EU.1", "EU.2"} and chosen[0]["pair"] == "t001"
    assert judging.tuning(pairs, judged={("r2", "EU.1")}) == chosen


def invented_pairs():
    """Many invented pairs per stratum, but only 3 "number" pairs."""
    pairs = []
    for s in judging.STRATA:
        for n in range(3 if s == "number" else 40):
            pairs.append({"row_id": f"{s} {n}", "eu_id": f"EU.{n}", "stratum": s})
    return pairs


def test_draw_keeps_the_quotas_and_the_seed():
    drawn, sizes = judging.draw(invented_pairs())
    assert len(drawn) == 100 and [p["pair"] for p in drawn][:2] == ["p001", "p002"]
    count = Counter(p["stratum"] for p in drawn)
    assert count["number"] == 3 and count["alike, unconfirmed"] == 15 + 7
    assert sum(sizes[s]["drawn"] for s in judging.EASY) == 25
    assert judging.draw(invented_pairs())[0] == drawn
    assert judging.draw(invented_pairs(), seed=1)[0] != drawn


def judged(folder, ids, judge, same):
    lines = [{"pair": i, "same": same(n), "why": "invented"} for n, i in enumerate(ids)]
    (folder / f"{judge}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


def test_freeze_verify_and_compare(tmp_path):
    drawn, sizes = judging.draw(invented_pairs())
    ids = [p["pair"] for p in drawn]
    key = tmp_path / "key.json"
    key.write_text(json.dumps({"seed": judging.SEED, "strata": sizes, "pairs": drawn}))
    (tmp_path / "pairs.jsonl").write_text("invented\n")
    (tmp_path / "instructions.md").write_text(judging.instructions())
    judged(tmp_path, ids, "judge-a", lambda n: n % 2 == 0)
    judged(tmp_path, ids, "judge-b", lambda n: None if n == 0 else n % 2 == 0)
    frozen = tmp_path / "judging.json"
    result = judging.freeze(tmp_path, key, frozen)
    assert judging.freeze(tmp_path, key, frozen) == result  # the same freeze again is fine
    assert set(result["sha256"]) == {
        "pairs.jsonl",
        "instructions.md",
        "judge-a.jsonl",
        "judge-b.jsonl",
    }
    assert "invented" not in frozen.read_text()  # no reasons, no pair text
    table = judging.compare(json.loads(frozen.read_text()))
    assert table["all"] == Counter({"true/true": 49, "false/false": 50, "true/null": 1})
    assert judging.verify(tmp_path, frozen) == []
    judged(tmp_path, ids, "judge-b", lambda n: True)
    assert judging.verify(tmp_path, frozen) == ["judge-b.jsonl"]
    with pytest.raises(ValueError, match="another freeze"):
        judging.freeze(tmp_path, key, frozen)
    with pytest.raises(ValueError, match="never drawn again"):
        judging.write_pairs(None, drawn, {}, {}, tmp_path)


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (['{"pair": "p001", "same": "yes", "why": ""}'], "true, false or null"),
        (["not json"], "not JSON"),
        (['{"pair": "p999", "same": true, "why": ""}'], "unknown pair"),
        (['{"pair": "p001", "same": true}'], "why is missing"),
        (['{"pair": "p001", "same": true, "why": ""}'] * 2, "twice"),
        (['{"pair": "p001", "same": null, "why": ""}'], "1 pairs unanswered"),
    ],
)
def test_answers_are_checked(tmp_path, lines, message):
    path = tmp_path / "judge-a.jsonl"
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError, match=message):
        judging.answers(path, ["p001", "p002"])


def test_instructions_ask_for_the_answer_format():
    text = judging.instructions()
    assert "You judge 100 pairs" in text and "Exactly 100 lines" in text
    assert '{"pair": "p001", "same": true, "why":' in text
    tune = judging.instructions(15, "t001")
    assert "You judge 15 pairs" in tune and '{"pair": "t001", "same"' in tune and "`t001`" in tune
    assert "judge-a.jsonl" in text and "judge-b.jsonl" in text and "reply only: done" in text
    assert "Open no other file" in text


def test_verdict_needs_both_judges():
    assert judging.verdict(True, True) == "same"
    assert judging.verdict(False, False) == "different"
    assert {judging.verdict(*x) for x in [(True, False), (None, False), (None, None)]} == {
        "unsettled"
    }


def test_interval_is_the_exact_binomial_interval():
    low, high = judging.interval(14, 14)
    assert high == 1.0 and abs(low - 0.025 ** (1 / 14)) < 1e-9
    low, high = judging.interval(0, 72)
    assert low == 0.0 and abs(high - (1 - 0.025 ** (1 / 72))) < 1e-9
    low, high = judging.interval(11, 13)  # published tables give 0.546 to 0.981
    assert round(low, 3) == 0.546 and round(high, 3) == 0.981


def invented_freeze(scores_and_answers, strata=None):
    """A freeze with pairs x1, x2, ... of the given score, stratum and two answers."""
    pairs = [
        {"pair": f"x{n}", "score": score, "stratum": stratum}
        for n, (score, stratum, _, _) in enumerate(scores_and_answers, 1)
    ]
    answers = {
        j: {f"x{n}": item[2 + i] for n, item in enumerate(scores_and_answers, 1)}
        for i, j in enumerate(judging.JUDGES)
    }
    return {"pairs": pairs, "answers": answers, "strata": strata or {}}


def test_cut_off_gives_the_gap_between_different_and_same():
    tune = invented_freeze([(0.95, "similar", True, True), (0.6, "far", False, False),
                            (0.7, "far", True, None)])  # fmt: skip
    assert judging.cut_off(tune) == (0.6, 0.95)  # the unsettled pair places nothing


def test_report_counts_per_step_and_weights_by_stratum():
    frozen = invented_freeze(
        [(1.0, "exact", True, True), (1.0, "normalised", True, True),
         (1.0, "normalised", False, None), (0.5, "far", False, False)],
        {"exact": {"universe": 10, "drawn": 1}, "normalised": {"universe": 4, "drawn": 2},
         "far": {"universe": 100, "drawn": 1}},
    )  # fmt: skip
    steps = {"x1": "exact", "x2": "normalised", "x3": "normalised", "x4": None}
    tune = invented_freeze([(0.9, "similar", True, True), (0.6, "far", False, False)])
    lines = judging.report(frozen, steps, tune, {"x1": "similar", "x2": None})
    text = "\n".join(lines)
    assert "sorts them all as the judges did" in text
    assert "exact: 1 of 1 same" in text
    assert "normalised: 1 of 2 same" in text and "1 unsettled" in text
    assert "similar: no pair" in text  # on the judged pairs; the tuning pair is apart
    assert "similar: 1 of 1 same" in text
    assert "3 judged pairs are the same party" in text
    assert "about 13 same pairs" in text  # 10 exact, 2 normalised, 1 similar
    assert "far: 0 of 1 same; up to" in text
    assert all(judging.AI in line for line in lines[:2])
