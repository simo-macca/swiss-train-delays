import io
import json
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest

from swiss_train_delays import download

ZIP_URL = download.archive_url(2026, 10)
DAILY_URL = (
    "https://data.opentransportdata.swiss/dataset/x/resource/y/download/2026-11-24_istdaten.csv"
)


class FakeServer:
    """httpx transport handler: serves bytes per URL, honours Range and If-None-Match, records
    the requests and can fail the next ones."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.etags: dict[str, str] = {}
        self.redirects: dict[str, str] = {}
        self.requests: list[httpx.Request] = []
        self.fail_next: list[int | Exception] = []  # HTTP codes or exceptions, served first

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(request)
        if self.fail_next:
            failure = self.fail_next.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return httpx.Response(failure)
        if url in self.redirects:
            return httpx.Response(302, headers={"Location": self.redirects[url]})
        if url not in self.files:
            return httpx.Response(404)
        body, etag = self.files[url], self.etags.get(url)
        if etag and request.headers.get("If-None-Match") == etag:
            return httpx.Response(304)
        headers = {"ETag": etag} if etag else {}
        if range_header := request.headers.get("Range"):
            start, end = map(int, range_header.removeprefix("bytes=").split("-"))
            headers["Content-Range"] = f"bytes {start}-{end}/{len(body)}"
            return httpx.Response(206, headers=headers, content=body[start : end + 1])
        return httpx.Response(200, headers=headers, content=body)


@pytest.fixture
def server(monkeypatch):
    fake = FakeServer()
    # the real client settings (User-Agent, redirects ...), only the transport is fake
    monkeypatch.setattr(download, "_client", download.new_client(httpx.MockTransport(fake)))
    monkeypatch.setattr(download.time, "sleep", lambda s: None)  # no waiting between retries
    return fake


def month_zip(days: dict[str, bytes]) -> bytes:
    """A small archive like ist-daten-v2-2026-10.zip: one `<day>_IstDaten.csv` per day."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for day, content in days.items():
            z.writestr(f"{day}_IstDaten.csv", content)
    return buffer.getvalue()


def test_daily_files_from_page_and_ckan():
    html = f'<a href="{DAILY_URL}">2026-11-24_IstDaten.csv</a> <a href="/other.csv">x</a>'
    assert download.daily_files_from_page(html) == {date(2026, 11, 24): DAILY_URL}

    # as the real portal answers: name per language (seen 2026-12-01), plain identifier
    per_language = {lang: "2026-11-24_IstDaten.csv" for lang in ("de", "en", "fr", "it")}
    resources = [
        {"name": per_language, "identifier": "2026-11-24_IstDaten.csv", "url": DAILY_URL},
        {"name": "2026-11-25_IstDaten.csv", "url": DAILY_URL.replace("11-24", "11-25")},
        {"identifier": "2026-11-26_istdaten.csv", "url": DAILY_URL.replace("11-24", "11-26")},
        {"name": {"de": "readme.pdf"}, "url": "https://x/readme.pdf"},
        {"name": "2026-11-27_IstDaten.csv"},  # no url: skipped
        {"name": "latest_istdaten.csv", "url": "https://x/latest"},  # no date: skipped
        {},
    ]
    assert download.daily_files_from_ckan({"result": {"resources": resources}}) == {
        date(2026, 11, 24): DAILY_URL,
        date(2026, 11, 25): DAILY_URL.replace("11-24", "11-25"),
        date(2026, 11, 26): DAILY_URL.replace("11-24", "11-26"),
    }


def test_list_daily_files_uses_ckan_only_with_a_key(server, monkeypatch):
    server.files[download.DATASET_PAGE] = f'<a href="{DAILY_URL}">'.encode()
    resources = [{"name": {"de": "2026-11-25_IstDaten.csv"}, "url": DAILY_URL}]
    server.files[download.CKAN_PACKAGE] = json.dumps({"result": {"resources": resources}}).encode()

    monkeypatch.delenv(download.CKAN_KEY_ENV, raising=False)
    assert list(download.list_daily_files()) == [date(2026, 11, 24)]  # from the page

    monkeypatch.setenv(download.CKAN_KEY_ENV, "secret")
    assert list(download.list_daily_files()) == [date(2026, 11, 25)]  # from the API
    assert server.requests[-1].headers["Authorization"] == "Bearer secret"
    assert server.requests[-1].headers["User-Agent"] == download.USER_AGENT


def test_ckan_key_is_not_sent_to_another_host_on_redirect(server, monkeypatch):
    elsewhere = "https://elsewhere.example/package.json"
    server.redirects[download.CKAN_PACKAGE] = elsewhere
    server.files[elsewhere] = json.dumps({"result": {"resources": []}}).encode()
    monkeypatch.setenv(download.CKAN_KEY_ENV, "secret")
    download.list_daily_files()
    assert str(server.requests[-1].url) == elsewhere
    assert "Authorization" not in server.requests[-1].headers


def test_server_errors_and_broken_connections_are_retried_but_not_404(server):
    server.files["https://x/file"] = b"ok"
    server.fail_next = [503, 429, httpx.ReadError("connection reset")]
    assert download.fetch_bytes("https://x/file").content == b"ok"
    assert len(server.requests) == 4

    with pytest.raises(httpx.HTTPStatusError):
        download.fetch_bytes("https://x/missing")
    assert len(server.requests) == 5  # 404 is not retried


def test_fetch_gives_up_after_the_last_retry(server):
    server.files["https://x/file"] = b"ok"
    server.fail_next = [503] * download.RETRIES
    with pytest.raises(httpx.HTTPStatusError):
        download.fetch_bytes("https://x/file")
    assert len(server.requests) == download.RETRIES


def test_download_file_writes_via_part_file(server, tmp_path):
    server.files["https://x/day.csv"] = b"a;b\n1;2\n"
    out = download.download_file("https://x/day.csv", tmp_path / "raw" / "day.csv")
    assert out.read_bytes() == b"a;b\n1;2\n"
    assert [p.name for p in out.parent.iterdir()] == ["day.csv"]  # no .part left


def test_disk_errors_are_not_retried(server, tmp_path):
    server.files["https://x/day.csv"] = b"data"
    (tmp_path / "day.csv.part").mkdir()  # opening the .part file for writing fails
    with pytest.raises(download.LocalWriteError):
        download.download_file("https://x/day.csv", tmp_path / "day.csv")
    assert len(server.requests) == 1


def test_full_disk_on_close_is_a_local_error(server, monkeypatch, tmp_path):
    server.files["https://x/day.csv"] = b"data"
    real_open = open

    class FullDisk:
        def __init__(self, *args):
            self.f = real_open(*args)

        def write(self, data):
            return self.f.write(data)

        def close(self):
            self.f.close()
            raise OSError(28, "No space left on device")

    monkeypatch.setattr("builtins.open", lambda *args: FullDisk(*args))
    with pytest.raises(download.LocalWriteError, match="No space left"):
        download.download_file("https://x/day.csv", tmp_path / "day.csv")
    monkeypatch.undo()
    assert len(server.requests) == 1  # not retried
    assert list(tmp_path.iterdir()) == []  # .part removed


def test_archive_day_is_read_out_of_the_zip(server, tmp_path):
    server.files[ZIP_URL] = month_zip({"2026-10-01": b"day one", "2026-10-02": b"day two"})

    assert download.archive_day(date(2026, 10, 2), tmp_path) == tmp_path / "2026-10-02_istdaten.csv"
    assert (tmp_path / "2026-10-02_istdaten.csv").read_bytes() == b"day two"
    assert download.archive_day(date(2026, 10, 3), tmp_path) is None  # not in the ZIP
    assert all("Range" in r.headers for r in server.requests)  # never the whole ZIP


def test_month_not_archived_raises(server, tmp_path):
    with pytest.raises(download.DownloadError, match="HTTP 404"):
        download.archive_day(date(2026, 11, 1), tmp_path)


def test_server_without_range_support_is_rejected_before_reading(monkeypatch):
    class NeverRead(httpx.SyncByteStream):
        def __iter__(self):
            raise AssertionError("the whole archive must not be read")

    def ignore_range(request):  # answers 200 with the whole file
        return httpx.Response(200, stream=NeverRead())

    monkeypatch.setattr(download, "_client", download.new_client(httpx.MockTransport(ignore_range)))
    with pytest.raises(download.DownloadError, match="range requests"):
        download.archive_day(date(2026, 10, 1), Path("unused"))


def test_hourly_files_picks_recent_and_needed_decades():
    names = [
        "ogd-smn_sma_h_recent.csv",
        "ogd-smn_sma_h_now.csv",
        "ogd-smn_sma_h_historical_2010-2019.csv",
        "ogd-smn_sma_h_historical_2020-2029.csv",
        "ogd-smn_sma_d_recent.csv",
        "ogd-smn_sma_t_recent.csv",
    ]
    files = {n: f"https://x/{n}" for n in names}
    assert sorted(download.hourly_files(files, "SMA", 2025)) == [
        "ogd-smn_sma_h_historical_2020-2029.csv",
        "ogd-smn_sma_h_recent.csv",
    ]


def test_download_if_changed_uses_the_etag(server, tmp_path):
    url, out = "https://x/ogd-smn_sma_h_recent.csv", tmp_path / "ogd-smn_sma_h_recent.csv"
    server.files[url], server.etags[url] = b"v1", '"abc"'

    assert download.download_if_changed(url, out) is True
    assert (tmp_path / "ogd-smn_sma_h_recent.csv.etag").read_text() == '"abc"'
    assert download.download_if_changed(url, out) is False  # 304: unchanged
    assert server.requests[-1].headers["If-None-Match"] == '"abc"'

    server.files[url], server.etags[url] = b"v2", '"def"'
    assert download.download_if_changed(url, out) is True
    assert out.read_bytes() == b"v2"


def test_relative_links_on_the_page_are_found():
    html = '<a href="/dataset/x/resource/y/download/2026-11-24_istdaten.csv">day</a>'
    assert download.daily_files_from_page(html) == {date(2026, 11, 24): DAILY_URL}


def test_stopped_download_leaves_no_file(server, tmp_path):
    server.files["https://x/day.csv"] = b"data"
    download.stop_downloads.set()
    try:
        with pytest.raises(download.DownloadError, match="stopped"):
            download.download_file("https://x/day.csv", tmp_path / "day.csv")
    finally:
        download.stop_downloads.clear()
    assert list(tmp_path.iterdir()) == []
