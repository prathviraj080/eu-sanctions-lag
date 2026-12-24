import gzip
import hashlib
import io
import json
import urllib.error
from datetime import date

import pytest

from sanctions_lag import archive
from sanctions_lag.archive import Source

KEYED = Source("demo", ("source.xml",), key_file="source.xml")
DATED = Source("demo", ("source.xml",))


class FakeServer:
    def __init__(self, bodies, checksum=None):
        self.bodies, self.checksum, self.downloads = bodies, checksum, []

    def __call__(self, url):
        if not url.endswith("index.json"):
            self.downloads.append(url)
            return self.bodies[url.split("/")[0]]
        stamp = url.split("/")[-3]
        body = self.bodies.get(stamp)
        if body is None:
            return None
        sha1 = self.checksum or hashlib.sha1(body).hexdigest()
        resource = {"name": "source.xml", "checksum": sha1, "url": f"{stamp}/source.xml"}
        return json.dumps(
            {"version": stamp, "last_change": body.decode(), "resources": [resource]}
        ).encode()


def run(path, server, source=KEYED, last=3):
    return archive.sync(path, date(2026, 10, 1), date(2026, 10, last), server, (source,))


@pytest.mark.parametrize("source", [KEYED, DATED])
def test_unchanged_days_are_recorded_but_not_downloaded(tmp_path, source):
    server = FakeServer({"20261001": b"a", "20261002": b"a", "20261003": b"b"})
    assert run(tmp_path, server, source) == []
    rows = archive.read_manifest(tmp_path)
    assert [r["changed"] for r in rows] == [True, False, True]
    assert rows[0]["files"] == rows[1]["files"]
    assert len(server.downloads) == 2


def test_second_run_does_nothing(tmp_path):
    server = FakeServer({"20261001": b"a", "20261002": b"a", "20261003": b"b"})
    run(tmp_path, server)
    run(tmp_path, server)
    assert len(archive.read_manifest(tmp_path)) == 3
    assert len(server.downloads) == 2


def test_missing_day_is_reported_and_can_be_filled_later(tmp_path):
    server = FakeServer({"20261001": b"a", "20261003": b"b"})
    assert run(tmp_path, server) == ["demo 2026-10-02"]
    server.bodies["20261002"] = b"a"
    assert run(tmp_path, server) == []
    assert len(archive.read_manifest(tmp_path)) == 3


def test_wrong_checksum_stops_and_records_nothing(tmp_path):
    with pytest.raises(RuntimeError, match="checksum"):
        run(tmp_path, FakeServer({"20261001": b"a"}, checksum="0" * 40))
    assert archive.read_manifest(tmp_path) == []


def test_verify_finds_corrupt_and_missing_files(tmp_path):
    run(tmp_path, FakeServer({"20261001": b"a", "20261002": b"b"}))
    assert archive.verify(tmp_path) == []
    first, second = (tmp_path / r["files"][0]["path"] for r in archive.read_manifest(tmp_path))
    first.write_bytes(gzip.compress(b"tampered"))
    second.unlink()
    assert [p.split(":")[0] for p in archive.verify(tmp_path)] == ["corrupt", "missing"]


FEED = """<rss><channel>
<item><link>http://list/pdf</link><pubDate>Thu, 10 Dec 2026 15:00:10 GMT</pubDate>
<guid>http://list/pdfFullSanctionsList?checksum={other}</guid></item>
<item><link>http://list/xml</link><pubDate>Thu, 10 Dec 2026 {time} GMT</pubDate>
<guid>http://list/xmlFullSanctionsList_1_1?token=a&amp;checksum={sha1}</guid></item>
</channel></rss>"""


class FakeCommission:
    def __init__(self):
        self.downloads = 0

    def publish(self, body, time="15:00:14"):
        self.body, sha1 = body, hashlib.sha1(body).hexdigest().upper()
        self.feed = FEED.format(other="0" * 40, sha1=sha1, time=time).encode()

    def __call__(self, url):
        if url == archive.FEED:
            return self.feed
        assert url == "http://list/xml"
        self.downloads += 1
        return self.body


def test_official_file_is_saved_only_when_the_feed_shows_a_new_version(tmp_path):
    server, today = FakeCommission(), date(2026, 12, 14)
    server.publish(b"a")
    assert archive.sync_official(tmp_path, today, server)
    assert not archive.sync_official(tmp_path, today, server)
    assert not archive.sync_official(tmp_path, date(2026, 12, 15), server)
    rows = archive.read_manifest(tmp_path)
    assert [(r["day"], r["changed"]) for r in rows] == [("2026-12-14", True), ("2026-12-15", False)]
    assert rows[0]["files"] == rows[1]["files"]
    assert server.downloads == 1


def test_two_official_versions_on_one_day_are_both_kept(tmp_path):
    server, today = FakeCommission(), date(2026, 12, 10)
    for body, time in ((b"a", "09:00:00"), (b"b", "15:00:14")):
        server.publish(body, time)
        assert archive.sync_official(tmp_path, today, server)
    assert len({r["files"][0]["path"] for r in archive.read_manifest(tmp_path)}) == 2
    assert archive.verify(tmp_path) == []


def test_official_file_that_differs_from_the_feed_is_refused(tmp_path):
    server = FakeCommission()
    server.publish(b"a")
    server.body = b"error page"
    with pytest.raises(RuntimeError, match="checksum"):
        archive.sync_official(tmp_path, date(2026, 12, 14), server)
    server.feed = b"<rss><channel></channel></rss>"
    with pytest.raises(RuntimeError, match="no checksum"):
        archive.sync_official(tmp_path, date(2026, 12, 14), server)
    assert archive.read_manifest(tmp_path) == []


NS = "http://eu.europa.ec/fpi/fsd/export"


def invented_list(generated="2026-12-17T10:00:00.000+01:00", records=3, root="export") -> bytes:
    entities = "".join(f'<sanctionEntity logicalId="{n}"/>' for n in range(records))
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><{root} xmlns="{NS}" generationDate="{generated}">'
        f"{entities}<!--{'x' * 2100}--></{root}>"  # the size floor is 1 KB a record
    ).encode()


TODAY = date(2026, 12, 18)


def test_a_list_saved_by_hand_is_checked_and_saved_like_one_from_the_feed(tmp_path):
    body = invented_list()
    assert archive.save_official(tmp_path, TODAY, body, minimum=2) is True
    (row,) = archive.read_manifest(tmp_path)
    assert (row["dataset"], row["day"], row["version"]) == (
        "eu_commission", "2026-12-18", "2026-12-17T09:00:00+00:00")  # fmt: skip
    assert row["change_key"] == hashlib.sha1(body).hexdigest() == row["files"][0]["sha1"]
    path = tmp_path / row["files"][0]["path"]
    assert path.parts[-3:-1] == ("eu_commission", "2026-12-17T090000")
    assert gzip.decompress(path.read_bytes()) == body
    assert archive.save_official(tmp_path, TODAY, body, minimum=2) is False  # the same day again
    assert len(archive.read_manifest(tmp_path)) == 1
    later = date(2026, 12, 19)
    assert archive.save_official(tmp_path, later, body, minimum=2) is False  # a day, no new file
    assert [r["changed"] for r in archive.read_manifest(tmp_path)] == [True, False]


@pytest.mark.parametrize(
    "body, why",
    [
        (b"<html><body>EU Login " + b"x" * 5000 + b"</body></html>", "web page"),
        (b"<export>", "too small"),
        (b"<a>" + b"x" * 5000 + b"</a", "not valid XML"),
        (invented_list(root="other"), "root element"),
        (invented_list(records=1), "records"),
        (invented_list(generated="soon"), "generation date"),
        (invented_list(generated="2027-01-01T00:00:00+00:00"), "future"),
        (invented_list(generated="2026-12-01T00:00:00+00:00"), "older"),
    ],
)
def test_a_file_that_is_not_the_full_list_is_refused_without_a_value(tmp_path, body, why):
    archive.save_official(tmp_path, TODAY, invented_list(), minimum=2)
    with pytest.raises(ValueError, match=why) as error:
        archive.save_official(tmp_path, TODAY, body, minimum=2)
    assert "EU Login" not in str(error.value)  # a message holds no part of the file
    assert len(archive.read_manifest(tmp_path)) == 1


def test_each_attempt_is_timed_and_the_log_names_only_the_website(monkeypatch, capsys):
    answers = [
        urllib.error.HTTPError("u", 503, "busy", {}, None),
        TimeoutError(),
        io.BytesIO(b"ok"),
    ]

    def urlopen(*args, **kwargs):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    clock = iter([0, 5, 10, 190, 200, 202])
    monkeypatch.setattr(archive, "ATTEMPTS", [])
    monkeypatch.setattr(archive.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(archive.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(archive.time, "monotonic", lambda: next(clock))
    assert archive.fetch("https://demo.example/secret-path?q=secret") == b"ok"
    shown = capsys.readouterr()
    assert shown.out == ""
    assert shown.err.splitlines() == [
        "demo.example: HTTP 503 after 5 s",
        "demo.example: TimeoutError after 180 s",
    ]
    assert archive.timings() == ["demo.example: 3 requests, 2 failed, 187 s waiting, slowest 180 s"]
