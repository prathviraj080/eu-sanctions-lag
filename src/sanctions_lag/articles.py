"""The articles of the site, newest or most useful first. The text of each is a file in
`templates/articles/`. Its numbers are fixed at `day` and are not rewritten later."""

from typing import NamedTuple


class Article(NamedTuple):
    slug: str
    kind: str
    title: str
    lead: str
    day: str
    minutes: int


ARTICLES = (
    Article(
        "while-the-list-is-behind", "Guide", "The EU's list is behind. What do you do meanwhile?",
        "The rules count from the day a sanction enters into force, not from the day the list has it. "
        "Here is what they say, and a routine that covers the gap.",
        "2026-12-22", 4,
    ),
    Article(
        "questions-for-your-supplier", "Checklist", "Eight questions for your sanctions data supplier",
        "\"We cover the EU\" says nothing about when. These questions do, and three real acts let you "
        "test the answers.",
        "2026-12-22", 3,
    ),
    Article(
        "1569-listings-65-days", "Story", "1,569 listings, 65 days",
        "In October 2026 the EU published the largest act since this project began in April. It took 65 days to "
        "reach the EU's own list.",
        "2026-12-22", 4,
    ),
    Article(
        "what-changes-on-the-way", "Analysis", "What changes between the law and the list",
        "Fifty companies arrived as people, and 77 records carry a date four months off. What that does "
        "to screening, and what to check.",
        "2026-12-22", 4,
    ),
)  # fmt: skip
