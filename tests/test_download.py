import io
import json
import urllib.error
import zipfile
from datetime import date
from email.message import Message
from pathlib import Path

import pytest

from swiss_train_delays import download

ZIP_URL = download.archive_url(2026, 10)
DAILY_URL = (
    "https://data.opentransportdata.swiss/dataset/x/resource/y/download/2026-11-24_istdaten.csv"
)


class FakeResponse(io.BytesIO):
    """Enough of http.client.HTTPResponse for download.py: read(), status, headers."""

    def __init__(self, body: bytes, status: int = 200, headers: dict | None = None):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value


class FakeServer:
    """Serves bytes per URL; honours Range and If-None-Match; records the requests."""

    def __init__(self, files: dict[str, bytes], etags: dict[str, str] | None = None):
        self.files, self.etags, self.requests = files, etags or {}, []
        self.fail_next: list[int] = []  # HTTP codes to answer before serving normally

    def __call__(self, request):
        url = request.full_url
        self.requests.append(request)
        if self.fail_next:
            raise urllib.error.HTTPError(url, self.fail_next.pop(0), "fail", Message(), None)
        if url not in self.files:
            raise urllib.error.HTTPError(url, 404, "Not Found", Message(), None)
        body, etag = self.files[url], self.etags.get(url)
        if etag and request.get_header("If-none-match") == etag:
            raise urllib.error.HTTPError(url, 304, "Not Modified", Message(), None)
        headers = {"ETag": etag} if etag else {}
        if range_header := request.get_header("Range"):
            start, end = map(int, range_header.removeprefix("bytes=").split("-"))
            headers["Content-Range"] = f"bytes {start}-{end}/{len(body)}"
            return FakeResponse(body[start : end + 1], 206, headers)
        return FakeResponse(body, 200, headers)


@pytest.fixture
def server(monkeypatch):
    fake = FakeServer({})
    monkeypatch.setattr(download, "_open", fake)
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
    url = DAILY_URL
    html = f'<a href="{url}">2026-11-24_IstDaten.csv</a> <a href="/other.csv">x</a>'
    assert download.daily_files_from_page(html) == {date(2026, 11, 24): url}

    package = {"result": {"resources": [{"name": "2026-11-24_IstDaten.csv", "url": url}, {}]}}
    assert download.daily_files_from_ckan(package) == {date(2026, 11, 24): url}


def test_list_daily_files_uses_ckan_only_with_a_key(server, monkeypatch):
    url = DAILY_URL
    server.files[download.DATASET_PAGE] = f'<a href="{url}">'.encode()
    resources = [{"name": "2026-11-25_IstDaten.csv", "url": url}]
    server.files[download.CKAN_PACKAGE] = json.dumps({"result": {"resources": resources}}).encode()

    monkeypatch.delenv(download.CKAN_KEY_ENV, raising=False)
    assert list(download.list_daily_files()) == [date(2026, 11, 24)]  # from the page

    monkeypatch.setenv(download.CKAN_KEY_ENV, "secret")
    assert list(download.list_daily_files()) == [date(2026, 11, 25)]  # from the API
    assert server.requests[-1].get_header("Authorization") == "Bearer secret"
    assert server.requests[-1].get_header("User-agent") == download.USER_AGENT


def test_fetch_retries_server_errors_but_not_404(server):
    server.files["https://x/file"] = b"ok"
    server.fail_next = [503, 429]
    with download.fetch("https://x/file") as response:
        assert response.read() == b"ok"
    assert len(server.requests) == 3

    with pytest.raises(urllib.error.HTTPError):
        download.fetch("https://x/missing")
    assert len(server.requests) == 4  # 404 is not retried


def test_download_file_writes_via_part_file(server, tmp_path):
    server.files["https://x/day.csv"] = b"a;b\n1;2\n"
    out = download.download_file("https://x/day.csv", tmp_path / "raw" / "day.csv")
    assert out.read_bytes() == b"a;b\n1;2\n"
    assert [p.name for p in out.parent.iterdir()] == ["day.csv"]  # no .part left


def test_archive_days_are_read_out_of_the_zip(server, tmp_path):
    server.files[ZIP_URL] = month_zip({"2026-10-01": b"day one", "2026-10-02": b"day two"})
    days = [date(2026, 10, 2), date(2026, 10, 3)]

    result = list(download.iter_archive_days(2026, 10, days, tmp_path))
    assert result == [(date(2026, 10, 2), tmp_path / "2026-10-02_istdaten.csv"), (days[1], None)]
    assert (tmp_path / "2026-10-02_istdaten.csv").read_bytes() == b"day two"
    assert all(r.get_header("Range") for r in server.requests)  # never the whole ZIP


def test_month_not_archived_raises(server, tmp_path):
    with pytest.raises(download.DownloadError, match="HTTP 404"):
        list(download.iter_archive_days(2026, 11, [date(2026, 11, 1)], tmp_path))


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
    assert server.requests[-1].get_header("If-none-match") == '"abc"'

    server.files[url], server.etags[url] = b"v2", '"def"'
    assert download.download_if_changed(url, out) is True
    assert out.read_bytes() == b"v2"


def test_fetch_gives_up_after_the_last_retry(server):
    server.files["https://x/file"] = b"ok"
    server.fail_next = [503] * download.RETRIES
    with pytest.raises(urllib.error.HTTPError):
        download.fetch("https://x/file")
    assert len(server.requests) == download.RETRIES


def test_broken_connection_while_reading_is_retried(server, monkeypatch):
    server.files["https://x/file"] = b"ok"
    real_open, calls = download._open, []

    def open_breaking_once(request):
        response = real_open(request)
        calls.append(request)
        if len(calls) == 1:  # the first body read fails, as with a dropped connection

            def broken_read(*args):
                raise ConnectionResetError("connection reset")

            response.read = broken_read
        return response

    monkeypatch.setattr(download, "_open", open_breaking_once)
    assert download.fetch_bytes("https://x/file")[2] == b"ok"
    assert len(calls) == 2


def test_server_without_range_support_is_rejected_before_reading(server, monkeypatch):
    whole_file = FakeResponse(month_zip({"2026-10-01": b"x"}), 200)  # Range ignored

    def read_whole(*args):
        raise AssertionError("the whole archive must not be read")

    whole_file.read = read_whole
    monkeypatch.setattr(download, "_open", lambda request: whole_file)
    with pytest.raises(download.DownloadError, match="range requests"):
        list(download.iter_archive_days(2026, 10, [date(2026, 10, 1)], Path("unused")))


def test_disk_errors_are_not_retried(server, monkeypatch, tmp_path):
    server.files["https://x/day.csv"] = b"data"
    (tmp_path / "day.csv.part").mkdir()  # opening the .part file for writing fails
    with pytest.raises(download.LocalWriteError):
        download.download_file("https://x/day.csv", tmp_path / "day.csv")
    assert len(server.requests) == 1


def test_ckan_key_is_not_forwarded_on_redirects(server, monkeypatch):
    server.files[download.CKAN_PACKAGE] = json.dumps({"result": {"resources": []}}).encode()
    monkeypatch.setenv(download.CKAN_KEY_ENV, "secret")
    download.list_daily_files()
    request = server.requests[-1]
    assert "Authorization" in request.unredirected_hdrs and "Authorization" not in request.headers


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
