"""The independent check of Phase 4: the general method against Phase 1's count of 36 acts.

Phase 1 (docs/findings.md, section 2) found, in the list of 10 December, 18 of 36 acts in full,
1 in part (13 of 16 rows of 2026/1708) and 17 not at all, with all 216 rows of 2026/1843. The 36
are the EU acts with new listings published from April to November, less 2026/2616, which the
first script couldn't read. This runs `sanctions_lag.arrival` on the versions up to 10 December,
with no rule for any act, and prints the same counts. Run it after `make db`:

    uv run python research/arrival_check.py
"""

from collections import Counter
from datetime import date

import duckdb

from sanctions_lag import arrival
from sanctions_lag.database import DB

PHASE_1 = {"complete": 18, "part arrived": 1, "not arrived": 17}
UNREAD = {"2026/2616"}  # read only in Phase 2

with duckdb.connect(str(DB), read_only=True) as con:
    rows, records = arrival.row_facts(con), arrival.record_facts(con)
    history = [v for v in arrival.versions(con) if v[1] <= date(2026, 12, 10)]
    found = arrival.arrivals(rows, records, history, arrival.tracked(con))
    listed = arrival.already(rows, records, history, found)
    table = arrival.acts(con, rows, found, listed, date(2026, 12, 11))

same = [
    a for a in table
    if not a["un"] and a["new_listings"] and a["published"] < date(2026, 12, 1)
    and a["act"] not in UNREAD
]  # fmt: skip
count = Counter(a["status"] for a in same)
by_act = {a["act"]: a for a in table}
print(f"newest version used: {history[-1][1]}, acts: {len(same)}")
print("general method:", {k: count[k] for k in PHASE_1}, " Phase 1:", PHASE_1)
for act in ("2026/1843", "2026/1708"):
    print(f"{act}: {by_act[act]['arrived']} of {by_act[act]['awaited']} arrived")
print("agrees" if {k: count[k] for k in PHASE_1} == PHASE_1 else "DIFFERS")
