from sanctions_lag import rebuild

A, B, C = "a" * 40, "b" * 40, "c" * 40


def saved(day, key, dataset="eu_commission"):
    return {"dataset": dataset, "day": day, "change_key": key, "changed": True, "files": [key]}


def seen(day, key, source="eu_commission"):
    return {"day": day, "version": key, "source": source}


def test_days_the_daily_job_saw_are_filled_in_and_the_newest_row_stays_last():
    manifest = [saved("2026-12-01", A), saved("2026-12-05", B)]
    days = [seen("2026-12-01", A), seen("2026-12-02", A), seen("2026-12-04", B)]
    rows, lost = rebuild.fill_days(manifest, days)
    assert [(r["day"], r["change_key"]) for r in rows] == [
        ("2026-12-01", A), ("2026-12-02", A), ("2026-12-04", B), ("2026-12-05", B),
    ]  # fmt: skip
    assert lost == set() and rows[1]["changed"] is False
    assert rebuild.fill_days(rows, days) == (rows, set())


def test_a_version_that_was_never_saved_is_reported():
    rows, lost = rebuild.fill_days([saved("2026-12-05", B)], [seen("2026-12-03", C)])
    assert lost == {C} and len(rows) == 1


def test_only_whole_names_count():
    assert rebuild.names_in("<b>Invented  Person</b>", {"invented person"}) == 1
    assert rebuild.names_in("Invented &amp; Sons", {"invented & sons"}) == 1
    assert rebuild.names_in("reinvented persons", {"invented person"}) == 0


def test_a_rebuild_may_change_its_own_files_only():
    for good in ("data/rows.csv", "site/acts/2026-1.html", "site/dataset/2026-12-22/gaps.csv",
                 "site/articles/1569-listings-65-days.html"):  # fmt: skip
        assert rebuild.MAY_CHANGE.fullmatch(good)
    for bad in ("data/raw/x.gz", "src/sanctions_lag/acts.py", "site/x.js", "data/names.csv"):
        assert not rebuild.MAY_CHANGE.fullmatch(bad)


def state(versions, days=("2026-12-01",), first=("EU.1.1",)):
    return {
        "rows": {},
        "versions": [{"version": v, "records": "10"} for v in versions],
        "days": [{"day": d} for d in days],
        "first": dict.fromkeys(first),
    }


def test_a_rebuild_may_not_lose_versions_days_or_records():
    assert rebuild.lost_state(state([A]), state([A, B])) == []
    assert len(rebuild.lost_state(state([A, B]), state([A], days=(), first=()))) == 3
