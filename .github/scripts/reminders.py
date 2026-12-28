"""One GitHub issue for each official text that EUR-Lex has kept us waiting for. For
.github/workflows/reminders.yml only.

It compares the issues that should be there with those that are, and only acts on the difference.
So it can run any number of times, and a missed run is made up for by the next one. An issue closes
itself when its text is read. One that a person closed stays closed: they have seen it.

    python3 .github/scripts/reminders.py [--dry-run]    (reads the live page)
"""

import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import UTC, date, datetime, timedelta

PAGE = "https://prathviraj080.github.io/eu-sanctions-lag/data/summary.json"
EURLEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{}"
LABEL = "waiting for text"  # only the owner and this job can set a label, so nobody can fake one
PATIENCE = timedelta(days=14)  # most texts come within days
CELEX = re.compile(r"3\d{4}R\d{4}(?:R\(\d\d\))?", re.ASCII)


def plan(waiting: list[dict], issues: list[dict], today: date) -> tuple[list[dict], list[int]]:
    """What to open and which issue numbers to close. `issues` are all with our label, also the
    closed ones."""
    for w in waiting:
        if not CELEX.fullmatch(w["celex"]):
            raise ValueError("the page names something that is not an act number")
    about = {i["number"]: m[0] for i in issues if (m := CELEX.search(i["title"]))}
    due = [w for w in waiting if today - date.fromisoformat(w["published"]) > PATIENCE]
    to_open = [w for w in due if w["celex"] not in about.values()]
    still = {w["celex"] for w in waiting}
    is_open = {i["number"] for i in issues if i["state"] == "OPEN"}
    return to_open, sorted(n for n, c in about.items() if n in is_open and c not in still)


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout


def main() -> int:
    dry = "--dry-run" in sys.argv[1:]
    with urllib.request.urlopen(PAGE, timeout=60) as response:
        waiting = json.load(response)["waiting"]  # without this key it stops, and closes nothing
    issues = json.loads(
        gh("issue", "list", "--label", LABEL, "--state", "all", "--limit", "1000",
           "--json", "number,title,state")
    )  # fmt: skip
    to_open, to_close = plan(waiting, issues, datetime.now(UTC).date())
    print(f"{len(waiting)} waiting, {len(to_open)} to open, {len(to_close)} to close")
    if dry:
        return 0
    if to_open:
        gh("label", "create", LABEL, "--force", "--color", "fbca04",
           "--description", "EUR-Lex has no web version of this text yet")  # fmt: skip
    for w in to_open:
        link = EURLEX.format(w["celex"])
        body = (
            f"Published on {w['published']}, and EUR-Lex still has no web version that the job can "
            f"read, so no number on the site counts it.\n\n[Official text]({link})"
            "\n\nThe job keeps trying and closes this issue when it has read the text. Close it "
            "yourself to stop the reminder."
        )
        gh("issue", "create", "--title", f"No readable text yet: {w['celex']}", "--body", body,
           "--label", LABEL, "--assignee", os.environ["GITHUB_REPOSITORY_OWNER"])  # fmt: skip
    for number in to_close:
        gh("issue", "close", str(number), "--comment", "Nothing is waiting for this text any more.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
