"""The reminders for texts that EUR-Lex doesn't have: opened once, closed when solved."""

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "reminders.py"
spec = importlib.util.spec_from_file_location("reminders", PATH)
reminders = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reminders)

DAY = date(2026, 5, 1)
ACT = {"act": "2026/1", "celex": "32026R0001", "published": "2026-05-01"}
FIX = {"act": "2026/1", "celex": "32026R0001R(01)", "published": "2026-05-01"}
LATE = DAY + reminders.PATIENCE + timedelta(days=1)


def issue(number, celex, state="OPEN"):
    return {"number": number, "title": f"No readable text yet: {celex}", "state": state}


def test_nothing_is_opened_before_two_weeks_are_over():
    assert reminders.plan([ACT], [], DAY + reminders.PATIENCE) == ([], [])
    assert reminders.plan([ACT], [], LATE) == ([ACT], [])


def test_a_second_run_does_nothing_and_a_closed_issue_stays_closed():
    for state in ("OPEN", "CLOSED"):
        assert reminders.plan([ACT], [issue(7, ACT["celex"], state)], LATE) == ([], [])


def test_an_issue_closes_when_its_text_is_read_and_only_then():
    issues = [issue(7, ACT["celex"]), issue(8, FIX["celex"]), issue(9, "32026R0009", "CLOSED")]
    assert reminders.plan([FIX], issues, LATE) == ([], [7])
    assert reminders.plan([], issues, LATE) == ([], [7, 8])


def test_an_act_and_its_correction_are_two_things():
    assert reminders.plan([ACT, FIX], [issue(7, FIX["celex"])], LATE) == ([ACT], [])


def test_an_issue_about_something_else_is_left_alone_and_an_odd_number_is_refused():
    other = {"number": 1, "title": "Docs are out of date", "state": "OPEN"}
    assert reminders.plan([], [other], LATE) == ([], [])
    with pytest.raises(ValueError):
        reminders.plan([ACT | {"celex": "--repo x"}], [], LATE)
