import json
import re
import urllib.parse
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


def waiting_case(missing, old=None, twins=()):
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

    waits = wait_for_texts(acts, old or {}, {"32026R0001": list(twins)}, text)
    return acts, [w["celex"] for w in waits]


def test_a_new_act_without_a_text_waits_and_an_old_one_is_kept():
    acts, waits = waiting_case({"32026R0001"})
    assert acts == {} and waits == ["32026R0001"]
    old = {"2026/1": {"corrections": {}}}
    acts, waits = waiting_case({"32026R0001"}, old)
    assert list(acts) == ["2026/1"] and waits == []


def test_a_new_act_waits_for_the_twins_it_is_compared_with():
    twins = ("32026D0002", "32026D0003")
    acts, waits = waiting_case({"32026D0003"}, twins=twins)
    assert acts == {} and waits == ["32026R0001"]
    assert waiting_case({"32026D0002"}, twins=twins[:1])[1] == []


def test_a_correction_without_a_text_waits_alone():
    acts, waits = waiting_case({"32026R0001R(01)"})
    assert acts["2026/1"]["corrections"] == {} and waits == ["32026R0001R(01)"]


def test_an_act_with_only_a_pdf_waits_however_long_and_is_named_until_it_has_a_text(tmp_path):
    for day in (date(2026, 5, 4), date(2026, 12, 30)):
        got = acts.sync(tmp_path, day, eur_lex(whole, withdrawn={NEW}), fetch_old=False)
        assert list(got["acts"]) == ["2026/1"]
        assert got["waiting"] == [{"act": "2026/2", "celex": NEW, "published": "2026-05-02"}]
    waiting = got["waiting"]
    got = synced(tmp_path, lambda c, n: c != NEW)  # in no answer: still named
    assert got["waiting"] == waiting
    got = synced(tmp_path, whole)
    assert list(got["acts"]) == ["2026/1", "2026/2"] and got["waiting"] == []


ACT, NEW, TWIN = "32026R0001", "32026R0002", "32026D0003"
HTML = b"<html>an invented act</html>"


def eur_lex(answers, withdrawn=()):
    """An invented EUR-Lex. `answers(celex, n)` says whether the n-th answer to one and the same
    query holds that act, because its servers don't all hold the same acts."""
    asked: dict = {}
    signed = {ACT: "2026-05-01", NEW: "2026-05-02", TWIN: "2026-05-02"}
    correction = f"{ACT}R(01)"

    def get(url, headers=None):
        if not url.startswith(acts.SPARQL):
            celex = urllib.parse.unquote(url.rsplit("/", 1)[1])
            return None if celex in withdrawn else HTML
        query = urllib.parse.parse_qs(url.split("?", 1)[1])["query"][0]
        n = asked[query] = asked.get(query, -1) + 1
        about = set(re.findall(r'"(3[^"]+)"\^\^xsd:string', query))
        rows = []
        if "expression_title" in query:
            letter = re.search(r'"32026([RD])"', query)[1]
            rows = [
                {"celex": c, "signed": d, "published": d, "title": "restrictive measures"}
                for c, d in signed.items()
                if c[5] == letter
            ]
        elif "?language" in query and correction in about:
            row = {"celex": correction, "day": "2026-05-03"}
            rows = [row | {"language": f"x/{name}"} for name in ("ENG", "FRA")]
        elif "?day" in query:
            rows = [{"celex": c, "day": signed[c]} for c in about & {ACT, NEW}]
        elif "?base" in query:
            bases = {ACT: "32014R0269", NEW: "32014R0269", TWIN: "32014D0145"}
            rows = [{"celex": c, "base": bases[c]} for c in about & set(bases)]
        rows = [r for r in rows if answers(r["celex"][:10], n)]
        found = [{k: {"value": v} for k, v in r.items()} for r in rows]
        return json.dumps({"results": {"bindings": found}}).encode()

    return get


def synced(folder, *answers, fetch_old=False, **kwargs):
    """The register after one run per answer, all in the same folder."""
    monday = date(2026, 5, 4)
    for answer in answers:
        found = acts.sync(folder, monday, eur_lex(answer, **kwargs), fetch_old=fetch_old)
    return found


def whole(celex, n):
    return True


@pytest.mark.parametrize("fetch_old", [False, True])
def test_answers_that_miss_known_acts_change_nothing(tmp_path, capsys, fetch_old):
    want = synced(tmp_path, whole)
    assert want["acts"]["2026/2"]["decision"] == TWIN
    assert want["acts"]["2026/1"]["corrections"][f"{ACT}R(01)"]["languages"] == ["ENG", "FRA"]
    for missing in ({ACT}, {NEW}, {TWIN}, {ACT, NEW, TWIN}):
        got = synced(tmp_path, lambda c, n, m=missing: c not in m, fetch_old=fetch_old)
        assert got == want, missing
    assert "our copy is kept: 2026/1, 2026/2" in capsys.readouterr().out


def test_a_new_act_is_complete_when_only_the_last_answer_holds_it(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    last = acts.PASSES - 1
    got = synced(tmp_path / "a", lambda c, n: c == ACT or n == last)
    assert got == synced(tmp_path / "b", whole)


def test_an_act_without_an_answer_and_without_a_text_stops_the_run(tmp_path, capsys):
    synced(tmp_path, whole)
    before = (tmp_path / "acts.json").read_text()
    with pytest.raises(RuntimeError, match="no longer gives"):
        synced(tmp_path, lambda c, n: c != ACT, withdrawn={ACT})
    assert (tmp_path / "acts.json").read_text() == before
    assert "may be withdrawn: 2026/1" in capsys.readouterr().out


def test_a_changed_value_is_taken_over_and_only_a_missing_one_is_put_back():
    before = {"published": "2026-05-01", "in_force": ["2026-05-02"], "base": ["x"],
              "corrections": {}}  # fmt: skip
    act = {"published": None, "in_force": ["2026-05-09"], "base": [], "corrections": {}}
    acts.keep_known(act, before)
    assert act == before | {"in_force": ["2026-05-09"]}
