from datetime import date

import pytest

from sanctions_lag import acts
from sanctions_lag.acts import NoText, wait_for_texts


def regulation(title, published="2026-05-01"):
    return {"title": title, "signed": "2026-04-30", "published": published}


def test_an_act_is_found_by_title_or_by_link_and_corrections_are_left_out():
    regulations = {
        "32026R0001": regulation("Regulation concerning restrictive measures against X"),
        "32026R0002": regulation("Regulation on relations with Y"),
        "32026R0003": regulation("Regulation on fishing"),
        "32026R0004": regulation("Regulation concerning restrictive measures", "2026-03-31"),
        "32026R0001R(01)": regulation("Corrigendum to Regulation concerning restrictive measures"),
    }
    chosen = acts.select(regulations, {"32026R0002"}, date(2026, 4, 1))
    assert chosen == ["32026R0001", "32026R0002"]


def page(opening="", *names):
    rows = "".join(f"<tr><td>1.</td><td>{n}</td></tr>" for n in names)
    return f"<html><p>{opening}</p><p>Whereas: Decision (CFSP) 2026/99</p>{rows}</html>"


def twins(texts, decisions):
    register = {c: {"celex": c} for c in texts if "R" in c}
    acts.parallel(register, decisions, texts.__getitem__)
    return {c: (a["decision"], a["decision_how"]) for c, a in register.items()}


def test_a_decision_named_by_one_act_is_not_the_twin_of_another():
    both = ["32026D0010", "32026D0011"]
    texts = {
        "32026R0001": page("Having regard to Council Decision (CFSP) 2026/11 of 1 May 2026,"),
        "32026R0002": page(),
        "32026R0003": page(),
        "32026R0004": page(),
    }
    possible = {"32026R0001": both, "32026R0002": both, "32026R0003": [], "32026R0004": both[1:]}
    found = twins(texts, possible)
    assert found == {
        "32026R0001": ("32026D0011", "named in the act"),
        "32026R0002": ("32026D0010", "the only one left"),
        "32026R0003": (None, None),
        "32026R0004": ("32026D0011", "the only one left"),
    }


def test_two_possible_twins_are_told_apart_by_their_annexes():
    both = ["32026D0010", "32026D0011"]
    texts = {
        "32026R0001": page("", "Invented Person One", "Invented Person Two"),
        "32026R0002": page("", "Nobody Elsewhere"),
        "32026D0010": page("", "Somebody Different"),
        "32026D0011": page("", "Invented Person One", "Invented Person Two"),
    }
    found = twins(texts, {"32026R0001": both, "32026R0002": both})
    assert found["32026R0001"] == ("32026D0011", "same annex")
    assert found["32026R0002"] == (None, None)


def test_a_text_is_fetched_once_and_a_changed_text_is_refused(tmp_path):
    asked, texts = [], {}

    def get(url, headers):
        asked.append(url)
        return b"<html>first</html>"

    for _ in range(2):
        assert "first" in acts.saved_text(tmp_path, texts, "32026R0001R(01)", get)
    assert asked == [acts.TEXT + "32026R0001R%2801%29"]
    (tmp_path / "raw/eurlex/32026R0001R(01).html").write_bytes(b"<html>second</html>")
    with pytest.raises(RuntimeError, match="differs"):
        acts.saved_text(tmp_path, texts, "32026R0001R(01)", get)


def test_every_base_regulation_has_its_own_row_and_known_programme():
    known = acts.bases()
    assert len({b["regulation"] for b in known.values()}) == len(known)
    assert [b["regulation"] for b in known.values() if not b["programme"]] == ["833/2014"]


def waiting_case(missing, today, old=None, twins=()):
    """One new act of 1 May with a correction; `missing` are the texts EUR-Lex doesn't have."""
    act = {
        "celex": "32026R0001",
        "signed": "2026-05-01",
        "published": "2026-05-01",
        "corrections": {"32026R0001R(01)": {"published": "2026-05-01", "languages": ["ENG"]}},
    }
    acts = {"2026/1": act}

    def text(celex):
        if celex in missing:
            raise NoText(celex)
        return "<html></html>"

    waits = wait_for_texts(acts, old or {}, {"32026R0001": list(twins)}, today, text)
    return acts, waits


def test_a_new_act_without_a_text_waits_and_an_old_one_is_kept():
    acts, waits = waiting_case({"32026R0001"}, date(2026, 5, 2))
    assert acts == {} and waits == ["2026/1"]
    old = {"2026/1": {"corrections": {}}}
    acts, waits = waiting_case({"32026R0001"}, date(2026, 5, 2), old)
    assert list(acts) == ["2026/1"] and waits == []


def test_a_new_act_waits_for_the_twins_it_is_compared_with():
    twins = ("32026D0002", "32026D0003")
    acts, waits = waiting_case({"32026D0003"}, date(2026, 5, 2), twins=twins)
    assert acts == {} and waits == ["2026/1"]
    assert waiting_case({"32026D0002"}, date(2026, 5, 2), twins=twins[:1])[1] == []


def test_a_correction_without_a_text_waits_alone():
    acts, waits = waiting_case({"32026R0001R(01)"}, date(2026, 5, 2))
    assert acts["2026/1"]["corrections"] == {} and waits == ["32026R0001R(01)"]


def test_a_text_still_missing_after_two_weeks_stops_the_run():
    waiting_case({"32026R0001"}, date(2026, 5, 15))
    with pytest.raises(NoText):
        waiting_case({"32026R0001"}, date(2026, 5, 16))
