"""Recount the gap reasons of data/gaps.csv with raw SQL, without `arrival.gaps` (P5.4).

    uv run python research/gap_check.py

Late: arrivals more than 30 days after the Official Journal whose EU ID wasn't in the list before
the act. Not arrived: rows the table `arrival` calls awaited. Other spelling: per act with such
rows, EU IDs that ever cite the act or its twin, or carry its day as designation date in its
programme without citing another act we track, and whose listing answered no row. Counts and IDs
only, never a name.
"""

import csv
from collections import Counter

import duckdb

from sanctions_lag.archive import DATA
from sanctions_lag.database import DB

with duckdb.connect(str(DB), read_only=True) as con:
    late = con.execute("""
        WITH first AS (
            SELECT r.eu_id, min(CAST(substr(v.generated_at, 1, 10) AS DATE)) AS d
            FROM list_record r JOIN list_version v USING (version) GROUP BY 1)
        SELECT count(*) FROM arrival ar JOIN annex_row r USING (row_id) JOIN act a USING (act)
        JOIN first f USING (eu_id)
        WHERE ar.result = 'arrived' AND ar.day - a.published > 30 AND f.d >= a.published
        """).fetchone()[0]
    awaited = con.execute("SELECT count(*) FROM arrival WHERE result = 'awaited'").fetchone()[0]
    listing = dict(con.execute("SELECT eu_id, listing_id FROM listing").fetchall())
    answered = {
        listing.get(e, e)
        for (e,) in con.execute("SELECT eu_id FROM arrival WHERE eu_id IS NOT NULL").fetchall()
    }
    tracked = {a for (a,) in con.execute("SELECT act FROM act").fetchall()}
    tracked |= {
        f"{d[1:5]}/{int(d[6:])}"
        for (d,) in con.execute("SELECT decision FROM act_decision").fetchall()
    }
    cites = {}
    for cid, value in con.execute(
        "SELECT content_id, value FROM record_field WHERE field = 'numberTitle'"
    ).fetchall():
        cites.setdefault(cid, set()).add(value.split(" ")[0])
    contents = con.execute(
        "SELECT content_id, eu_id, programme, designation_date FROM record_content"
    ).fetchall()
    acts = con.execute("""
        SELECT DISTINCT r.act, a.published, min(f.programme), any_value(d.decision)
        FROM arrival ar JOIN annex_row r USING (row_id) JOIN act a USING (act)
        LEFT JOIN annex_feed f ON f.base = a.base AND f.annex IS NOT DISTINCT FROM r.annex
        LEFT JOIN act_decision d ON d.act = r.act AND d.chosen
        WHERE ar.result = 'awaited' GROUP BY r.act, a.published""").fetchall()

left = {}
for act, published, programme, decision in acts:
    own = {act} | ({f"{decision[1:5]}/{int(decision[6:])}"} if decision else set())
    ids = set()
    for cid, eu_id, prog, day in contents:
        mine = cites.get(cid, set())
        if prog == programme and (mine & own or (day == published and not mine & (tracked - own))):
            ids.add(eu_id)
    left[act] = sorted({listing.get(e, e) for e in ids} - answered)

with (DATA / "gaps.csv").open() as handle:
    reasons = Counter(line["reason"] for line in csv.DictReader(handle))
spelling = sum(1 for ids in left.values() if ids)
print(f"by SQL: {late} late, {awaited} not arrived, {spelling} acts with a record left over")
print("gaps.csv:", dict(reasons))
same = (
    reasons["late"] == late
    and sum(reasons.values()) - reasons["late"] == awaited
    and (reasons["other spelling"] > 0) == (spelling > 0)
)
print("gap reasons agree" if same else "gap reasons DIFFER")
