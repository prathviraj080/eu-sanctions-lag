"""Why are 2,524 EU links in Dutch law malformed? Needs a checkout of degrootruben/lean-dutch-law.

    python research/celex_pattern.py ../lean-dutch-law

A CELEX number for Regulation 2021/1275 is 32021R1275. Many links say 33175R2021 instead: the
number was read as a two-digit-style year, 1900 was added, and year and number changed places.
"""

import csv
import gzip
import re
import sys
from collections import Counter
from pathlib import Path


def explain(text, link):
    code = re.fullmatch(r"3(\d{4})[A-Z](\d{4})", link.strip())
    cited = re.search(r"(?<!\d)(\d{1,4})/(\d{1,4})(?!\d)", text)
    if not code or not cited:
        return "unexplained"
    first, second = int(cited[1]), int(cited[2])
    return {
        (second + 1900, first): "swapped, 1900 added (year/number)",
        (second, first): "swapped",
        (first + 1900, second): "1900 added (number/year)",
    }.get((int(code[1]), int(code[2])), "unexplained")


def main():
    path = Path(sys.argv[1]) / "results" / "all-tagged-refs.csv.gz"
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        rows = [r for r in csv.DictReader(handle) if r["class"] == "eu-celex"]
    broken = [r for r in rows if r["status"] == "form-bad"]
    print(f"{len(rows)} EU links, {len(broken)} malformed")
    for reason, count in Counter(explain(r["text"], r["doc"]) for r in broken).most_common():
        print(f"{count:>6}  {reason}")


if __name__ == "__main__":
    main()
