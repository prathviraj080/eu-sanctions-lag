"""Check our saved list versions against independent copies in the Internet Archive.

Our history reached us through OpenSanctions. The Internet Archive saved the same file straight
from the Commission's server, so equal checksums show that nobody changed it on the way.

Prints dates, counts and checksums only. The copies go to data/raw/wayback, which Git ignores.
"""

import gzip
import hashlib
import re
import urllib.parse

from sanctions_lag.archive import DATA, fetch, read_manifest

OFFICIAL = "webgate.ec.europa.eu/fsd/fsf/public/files/xmlFull*"
SEARCH = "https://web.archive.org/cdx/search/cdx?"
PICK = ("202605", "202608", "202609", "202610", "20261119", "20261122", "202612")


def describe(xml):
    generated = re.search(rb'generationDate="([^"]+)"', xml)[1].decode()
    ids = set(re.findall(rb'<sanctionEntity [^>]*?logicalId="(\d+)"', xml))
    return generated, ids, hashlib.sha1(xml).hexdigest()


def main():
    ours = {}
    for row in read_manifest(DATA):
        if row["dataset"] == "eu_fsf" and row["changed"]:
            path = next(f["path"] for f in row["files"] if f["name"] == "source.xml")
            generated, ids, sha1 = describe(gzip.decompress((DATA / path).read_bytes()))
            ours[generated] = (row["day"], ids, sha1)
    print(f"{len(ours)} versions of our own, generated {min(ours)[:10]} to {max(ours)[:10]}")
    query = {
        "url": OFFICIAL,
        "from": "202604",
        "filter": "statuscode:200",
        "fl": "timestamp,original",
    }
    copies = fetch(SEARCH + urllib.parse.urlencode(query)).decode().split("\n")
    folder = DATA / "raw" / "wayback"
    folder.mkdir(parents=True, exist_ok=True)
    for stamp, url in sorted(line.split() for line in copies if line):
        if not stamp.startswith(PICK):
            continue
        path = folder / f"{stamp}.xml.gz"
        if not path.exists():
            body = fetch(f"https://web.archive.org/web/{stamp}id_/{url}")
            if body is None:
                print(f"  {stamp[:8]} not available")
                continue
            path.write_bytes(body if body[:2] == b"\x1f\x8b" else gzip.compress(body, mtime=0))
        xml = gzip.decompress(path.read_bytes())
        generated, ids, sha1 = describe(xml)
        schema = "1.1" if "_1_1" in url else "1.0"
        line = f"  saved {stamp[:8]}, format {schema}, made {generated[:16]}, {len(ids)} records, "
        line += f"{xml.count(b'designationDate=' + b'"2026-10-12"')} dated 12 October: "
        if generated not in ours:
            line += "a version we don't have"
        elif ours[generated][2] == sha1:
            line += f"same checksum as our {ours[generated][0]}"
        else:
            same = "the same" if ids == ours[generated][1] else "DIFFERENT"
            line += f"same time as our {ours[generated][0]}, {same} record IDs"
        print(line)


if __name__ == "__main__":
    main()
