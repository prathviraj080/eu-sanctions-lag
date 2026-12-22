"""The feed: an Atom feed that announces each new act and each stalled one.

    python -m sanctions_lag.feed           # write site/feed.xml from data/arrivals.csv
    python -m sanctions_lag.feed check     # is it current?

One entry for every act that adds new listings or whose annex we could not read, dated by its day
in the Official Journal; one for every act that is in the list in full, dated by the day its last
listing arrived; and one for every stalled act (not complete 180 days after publication), dated by
the 180th day. An entry
holds an act number, a programme and counts, never a name or an act title. Its text doesn't
change from day to day; the link leads to the act's page for what has arrived. Links are relative
to the feed until `SITE_URL` is set."""

import argparse
import csv
import os
import sys
from datetime import date, timedelta
from html import escape
from pathlib import Path

from sanctions_lag.archive import DATA
from sanctions_lag.render import CREDIT, PROGRAMMES, count, slug

FEED = Path(__file__).resolve().parents[2] / "site" / "feed.xml"
STALLED_DAYS = 180
TAG = "tag:sanctions-lag,2026"


def entries(acts: list[dict]) -> list[dict]:
    """The announcements, newest first. Each has id, day, title, text and the act's page."""
    found = []
    for a in acts:
        published = date.fromisoformat(a["published"])
        page = f"acts/{slug(a['act'])}.html"
        adds = count(int(a["new_listings"]), "listing")
        known = int(a["already_listed"])
        if known:
            adds += f", {known} already listed"
        where = PROGRAMMES.get(a["programme"], a["programme"])
        if a["reading"] == "new listings":
            found.append(
                {
                    "id": f"{TAG}:new:{slug(a['act'])}",
                    "day": published,
                    "page": page,
                    "title": f"New act {a['act']}: {adds} ({where})",
                    "text": (
                        f"Act {a['act']} was published on {published} and adds {adds} "
                        "to annexes that feed the consolidated list. The act's page shows "
                        "how many have arrived."
                    ),
                }
            )
        if a["reading"] == "cannot tell":
            found.append(
                {
                    "id": f"{TAG}:unread:{slug(a['act'])}",
                    "day": published,
                    "page": page,
                    "title": f"Act {a['act']} was not assessed: read the official text",
                    "text": (
                        f"Act {a['act']} was published on {published}. We couldn't read its annex "
                        "with certainty, so it may add listings that we don't count."
                    ),
                }
            )
        if a["status"] == "complete":
            found.append(
                {
                    "id": f"{TAG}:complete:{slug(a['act'])}",
                    "day": date.fromisoformat(a["last_arrived"]),
                    "page": page,
                    "title": f"Act {a['act']} is now in the list in full",
                    "text": (
                        f"The EU's list now has every new listing of act {a['act']} "
                        f"({a['awaited']}), {count(int(a['days']), 'day')} after publication."
                    ),
                }
            )
        if a["stalled"] == "true":
            found.append(
                {
                    "id": f"{TAG}:stalled:{slug(a['act'])}",
                    "day": published + timedelta(days=STALLED_DAYS),
                    "page": page,
                    "title": f"Act {a['act']} was not in the list in full after "
                    f"{STALLED_DAYS} days",
                    "text": (
                        f"Act {a['act']}, published on {published}, had listings that had not "
                        f"arrived {STALLED_DAYS} days later. This says nothing about the cause."
                    ),
                }
            )
    return sorted(found, key=lambda e: (e["day"], e["id"]), reverse=True)


def atom(acts: list[dict], as_of: str, base: str = "") -> str:
    def link(rel: str, href: str) -> str:
        return f'<link rel="{rel}" href="{escape(base + href)}"/>'

    items = []
    for e in entries(acts):
        items.append(
            f"<entry><id>{e['id']}</id><title>{escape(e['title'])}</title>"
            f"<updated>{e['day']}T00:00:00Z</updated>{link('alternate', e['page'])}"
            f"<summary>{escape(e['text'])}</summary></entry>"
        )
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">\n'
        f"<id>{TAG}:feed</id><title>New EU sanctions acts and stalled ones</title>\n"
        f"<subtitle>Research data, not a screening tool.</subtitle>\n"
        f"<rights>{escape(CREDIT)}</rights>\n"
        f"<updated>{as_of}T00:00:00Z</updated>{link('self', 'feed.xml')}"
        f"{link('alternate', 'index.html')}\n" + "\n".join(items) + "\n</feed>\n"
    )


def build(data: Path = DATA) -> str:
    with (data / "arrivals.csv").open(newline="") as f:
        acts = list(csv.DictReader(f))
    return atom(acts, acts[0]["as_of"], os.environ.get("SITE_URL", ""))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=("build", "check"), default="build")
    args = parser.parse_args()
    text = build()
    if args.command == "check":
        current = FEED.exists() and FEED.read_text() == text
        print("the feed is current" if current else "site/feed.xml is out of date")
        return 0 if current else 1
    FEED.write_text(text)
    print(f"wrote site/feed.xml with {text.count('<entry>')} entries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
