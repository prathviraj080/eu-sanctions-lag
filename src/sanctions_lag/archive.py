"""Archive dated versions of the source lists, downloading only what changed.

The Commission's feed gives the checksum of the current list, so a new version is saved as soon as
we see it. Older versions come from OpenSanctions, which publishes a small index.json per dataset
per day and removes old days. An unchanged day costs one tiny request from either.

    python -m sanctions_lag.archive sync [--start 2026-04-01] [--end 2026-12-11]
    python -m sanctions_lag.archive verify
    python -m sanctions_lag.archive status
"""

import argparse
import gzip
import hashlib
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree

import certifi

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
BASE = "https://data.opensanctions.org/datasets"
FIRST_DAY = date(2026, 4, 1)  # the oldest day still available in December 2026
PAUSE_SECONDS = 1.0
SLOW_SECONDS = 30  # an answer that takes longer is reported at once
# The Commission's root certificate is missing from the bundle that macOS gives to Python.
TRUST = ssl.create_default_context(cafile=certifi.where())
FEED = "https://webgate.ec.europa.eu/fsd/fsf/public/rss"
OFFICIAL = "eu_commission"  # the Commission's own file, as a dataset in the manifest
OFFICIAL_FILE = "xmlFullSanctionsList_1_1"


@dataclass(frozen=True)
class Source:
    name: str
    files: tuple[str, ...]
    # The official XML has a stable checksum, so it is the best sign of a real change. The Journal
    # set has no source file, and its exports differ daily, so its last_change is used instead.
    key_file: str | None = None

    def change_key(self, index: dict) -> str:
        if self.key_file:
            return resources(index)[self.key_file]["checksum"]
        return index["last_change"]


SOURCES = (
    Source("eu_fsf", ("source.xml", "entities.ftm.json"), key_file="source.xml"),
    Source("eu_journal_sanctions", ("entities.ftm.json",)),
)


def resources(index: dict) -> dict[str, dict]:
    return {r["name"]: r for r in index["resources"]}


# Every attempt to download something: the website, the seconds it took, and the error if it failed.
ATTEMPTS: list[tuple[str, float, str]] = []


def note(url: str, seconds: float, error: str = "") -> None:
    """Keep the time of one attempt. A slow or failed one is shown at once, so that it's in the log
    also when the job is cut off. On stderr, because the output of some commands is read."""
    host = urllib.parse.urlsplit(url).hostname or "?"
    ATTEMPTS.append((host, seconds, error))
    if error or seconds > SLOW_SECONDS:
        print(f"{host}: {error or 'slow'} after {seconds:.0f} s", file=sys.stderr, flush=True)


def timings() -> list[str]:
    """One line per website. Counts and seconds only."""
    lines = []
    for host in sorted({h for h, _, _ in ATTEMPTS}):
        mine = [(s, e) for h, s, e in ATTEMPTS if h == host]
        seconds = [s for s, _ in mine]
        lines.append(
            f"{host}: {len(mine)} requests, {sum(bool(e) for _, e in mine)} failed, "
            f"{sum(seconds):.0f} s waiting, slowest {max(seconds):.0f} s"
        )
    return lines


def fetch(url: str, headers: dict | None = None, attempts: int = 4) -> bytes | None:
    """Return the body, or None when the server says this version is not available."""
    agent = {"User-Agent": "sanctions-lag-archiver/0.1"}
    request = urllib.request.Request(url, headers=agent | (headers or {}))
    for attempt in range(attempts):
        time.sleep(PAUSE_SECONDS)
        start = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=180, context=TRUST) as response:
                body = response.read()
            note(url, time.monotonic() - start)
            return body
        except urllib.error.HTTPError as error:
            note(url, time.monotonic() - start, f"HTTP {error.code}")
            if error.code in (403, 404):
                return None
            if attempt == attempts - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            note(url, time.monotonic() - start, type(error).__name__)
            if attempt == attempts - 1:
                raise
        time.sleep(2**attempt * 2)
    return None


def read_manifest(data: Path) -> list[dict]:
    path = data / "manifest.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def days(start: date, end: date) -> Iterator[date]:
    while start <= end:
        yield start
        start += timedelta(days=1)


def store(data: Path, folder: str, name: str, url: str, checksum: str, get: Callable) -> dict:
    """Download, check against the published SHA-1, and gzip. Raises if the file is wrong."""
    body = get(url)
    if body is None:
        raise RuntimeError(f"{folder}: {name} is listed but not available")
    sha1 = hashlib.sha1(body).hexdigest()
    if sha1 != checksum:
        raise RuntimeError(f"{folder}: {name} does not match its checksum")
    path = data / "raw" / folder / f"{name}.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_bytes(gzip.compress(body, mtime=0))
    partial.replace(path)
    return {"name": name, "sha1": sha1, "size": len(body), "path": str(path.relative_to(data))}


def record(data: Path, row: dict) -> None:
    row["fetched_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    with (data / "manifest.jsonl").open("a") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")


def sync_official(data: Path, today: date, get: Callable = fetch) -> bool:
    """Save the Commission's own file if its feed shows a new version. Returns whether it did."""
    feed = get(FEED)
    if feed is None:
        raise RuntimeError("the Commission's feed is not available")
    if not feed.lstrip().startswith(b"<?xml") and b"<rss" not in feed[:500]:
        raise RuntimeError("the Commission's feed answered with a page, not a feed (server busy?)")
    items = {i.findtext("guid"): i for i in ElementTree.fromstring(feed).iter("item")}
    guid = next((g for g in items if g and OFFICIAL_FILE in g), "")
    checksum = re.search(r"checksum=([0-9A-Fa-f]{40})\b", guid)
    if not checksum:
        raise RuntimeError(f"the Commission's feed has no checksum for {OFFICIAL_FILE}")
    key = checksum[1].lower()
    released = parsedate_to_datetime(items[guid].findtext("pubDate")).astimezone(UTC)

    data.mkdir(parents=True, exist_ok=True)
    rows = [r for r in read_manifest(data) if r["dataset"] == OFFICIAL]
    changed = not rows or rows[-1]["change_key"] != key
    if not changed and rows[-1]["day"] == today.isoformat():
        return False
    # Named after the moment of release, because two versions can come out on one day.
    folder = f"{OFFICIAL}/{released:%Y-%m-%dT%H%M%S}"
    if changed:
        url = items[guid].findtext("link")
        files = [store(data, folder, "source.xml", url, key, get)]
    else:
        files = rows[-1]["files"]
    row = {"dataset": OFFICIAL, "day": today.isoformat(), "version": released.isoformat()}
    record(
        data, row | {"change_key": key, "changed": changed, "target_count": None, "files": files}
    )
    return changed


EXPORT = "{http://eu.europa.ec/fpi/fsd/export}export"
LEAST_RECORDS = 1000  # the real file holds about 6,400 sanctionEntity elements, in 26 MB


def newest_official(data: Path) -> datetime | None:
    """The version time of the newest Commission list in the manifest."""
    rows = [r for r in read_manifest(data) if r["dataset"] == OFFICIAL]
    return datetime.fromisoformat(rows[-1]["version"]) if rows else None


def check_official(
    body: bytes, today: date, minimum: int = LEAST_RECORDS, newest: datetime | None = None
) -> tuple[datetime, str]:
    """Is this the Commission's full list? Returns its generation time (UTC) and SHA-1, or raises
    ValueError. A message never holds a value of the file (a web page or a list holds names)."""
    if body.lstrip()[:5].lower() in (b"<!doc", b"<html"):
        raise ValueError("the file is a web page, not the list (not signed in?)")
    if len(body) < minimum * 1000:  # at least 1 KB a record: 1 MB for the real list
        raise ValueError("the file is too small to be the full list")
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        raise ValueError("the file is not valid XML") from None
    if root.tag != EXPORT:
        raise ValueError("the root element is not the Commission's export")
    records = len(root.findall("{http://eu.europa.ec/fpi/fsd/export}sanctionEntity"))
    if records < minimum:
        raise ValueError(f"the file holds {records} records; the full list holds thousands")
    try:
        generated = datetime.fromisoformat(root.get("generationDate", "")).astimezone(UTC)
    except ValueError:
        raise ValueError("the file has no usable generation date") from None
    if generated.date() > today + timedelta(days=1):
        raise ValueError("the generation date is in the future")
    if newest and generated < newest - timedelta(hours=1):  # the feed's time comes after generation
        raise ValueError("the file is older than the newest saved version")
    return generated, hashlib.sha1(body).hexdigest()


def save_official(data: Path, today: date, body: bytes, minimum: int = LEAST_RECORDS) -> bool:
    """Save a list that the owner downloaded by hand, as `sync_official` saves one from the feed.
    Returns whether it is a new version. Raises ValueError for a file that is not the list or is
    older than the newest one saved (see `check_official`)."""
    generated, key = check_official(body, today, minimum, newest_official(data))
    rows = [r for r in read_manifest(data) if r["dataset"] == OFFICIAL]
    changed = not rows or rows[-1]["change_key"] != key
    if not changed and rows[-1]["day"] == today.isoformat():
        return False
    data.mkdir(parents=True, exist_ok=True)
    if changed:
        files = [store(data, f"{OFFICIAL}/{generated:%Y-%m-%dT%H%M%S}", "source.xml", "", key,
                       lambda _: body)]  # fmt: skip
    else:
        files = rows[-1]["files"]
    row = {"dataset": OFFICIAL, "day": today.isoformat(), "version": generated.isoformat()}
    record(
        data, row | {"change_key": key, "changed": changed, "target_count": None, "files": files}
    )
    return changed


def sync(
    data: Path, start: date, end: date, get: Callable = fetch, sources: tuple = SOURCES
) -> list[str]:
    """Record every missing day. Returns the days the server no longer has."""
    data.mkdir(parents=True, exist_ok=True)
    rows = read_manifest(data)
    missing = []
    for source in sources:
        known = {r["day"]: r for r in rows if r["dataset"] == source.name}
        previous = None
        for day in days(start, end):
            if day.isoformat() in known:
                previous = known[day.isoformat()]
                continue
            body = get(f"{BASE}/{day:%Y%m%d}/{source.name}/index.json")
            if body is None:
                missing.append(f"{source.name} {day}")
                continue
            index = json.loads(body)
            key = source.change_key(index)
            changed = previous is None or previous["change_key"] != key
            files = previous["files"] if previous else []
            if changed:
                folder, listed = f"{source.name}/{day}", resources(index)
                files = [
                    store(data, folder, n, listed[n]["url"], listed[n]["checksum"], get)
                    for n in source.files
                ]
            row = {
                "dataset": source.name,
                "day": day.isoformat(),
                "version": index["version"],
                "change_key": key,
                "changed": changed,
                "target_count": index.get("target_count"),
                "files": files,
            }
            record(data, row)
            previous = row
            print(f"{source.name} {day} {'SAVED' if changed else 'unchanged'}", flush=True)
    return missing


def verify(data: Path) -> list[str]:
    """Re-hash every archived file. Returns the problems found."""
    problems = []
    files = {f["path"]: f["sha1"] for row in read_manifest(data) for f in row["files"]}
    for path, sha1 in sorted(files.items()):
        full = data / path
        if not full.exists():
            problems.append(f"missing: {path}")
        elif hashlib.sha1(gzip.decompress(full.read_bytes())).hexdigest() != sha1:
            problems.append(f"corrupt: {path}")
    return problems


def status(data: Path) -> str:
    lines = []
    for name in (OFFICIAL, *(s.name for s in SOURCES)):
        rows = sorted(
            (r for r in read_manifest(data) if r["dataset"] == name), key=lambda r: r["day"]
        )
        if not rows:
            lines.append(f"{name}: nothing archived")
            continue
        first, last = (date.fromisoformat(rows[i]["day"]) for i in (0, -1))
        checked = len({r["day"] for r in rows})
        gaps = (last - first).days + 1 - checked
        versions = sum(r["changed"] for r in rows)
        lines.append(f"{name}: {first} to {last}, {checked} days, {versions} versions, {gaps} gaps")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("sync", "verify", "status"))
    parser.add_argument("--start", type=date.fromisoformat, default=FIRST_DAY)
    # A day's version can still change until the day is over, so stop at yesterday (UTC).
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    parser.add_argument("--end", type=date.fromisoformat, default=yesterday)
    args = parser.parse_args()
    if args.command == "sync":
        new = sync_official(DATA, datetime.now(UTC).date())
        print(f"{OFFICIAL}: {'new version SAVED' if new else 'no new version'}", flush=True)
        missing = sync(DATA, args.start, min(args.end, yesterday))
        print(status(DATA))
        if missing:
            print(f"not available ({len(missing)}): " + ", ".join(missing))
        return 0
    if args.command == "verify":
        problems = verify(DATA)
        print("\n".join(problems) or "every archived file matches its checksum")
        return bool(problems)
    print(status(DATA))
    return 0


if __name__ == "__main__":
    sys.exit(main())
