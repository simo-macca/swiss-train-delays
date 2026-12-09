import io
import logging

import httpx
import pytest
from samples import names

from swiss_train_delays import http_client


def test_server_errors_and_broken_connections_are_retried_but_not_404(server):
    server.files["https://x/file"] = b"ok"
    server.fail_next = [503, 429, httpx.ReadError("connection reset")]
    assert http_client.fetch_bytes("https://x/file").content == b"ok"
    assert len(server.requests) == 4

    with pytest.raises(httpx.HTTPStatusError):
        http_client.fetch_bytes("https://x/missing")
    assert len(server.requests) == 5  # 404 is not retried


def test_fetch_gives_up_after_the_last_retry(server):
    server.files["https://x/file"] = b"ok"
    server.fail_next = [503] * http_client.RETRIES
    with pytest.raises(httpx.HTTPStatusError):
        http_client.fetch_bytes("https://x/file")
    assert len(server.requests) == http_client.RETRIES


def test_download_file_writes_via_part_file(server, tmp_path):
    server.files["https://x/day.csv"] = b"a;b\n1;2\n"
    out = http_client.download_file("https://x/day.csv", tmp_path / "raw" / "day.csv")
    assert out.read_bytes() == b"a;b\n1;2\n"
    assert names(out.parent.iterdir()) == ["day.csv"]  # no .part left


def test_disk_errors_are_not_retried(server, tmp_path):
    server.files["https://x/day.csv"] = b"data"
    (tmp_path / "day.csv.part").mkdir()  # opening the .part file for writing fails
    with pytest.raises(http_client.LocalWriteError):
        http_client.download_file("https://x/day.csv", tmp_path / "day.csv")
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
    with pytest.raises(http_client.LocalWriteError, match="No space left"):
        http_client.download_file("https://x/day.csv", tmp_path / "day.csv")
    monkeypatch.undo()
    assert len(server.requests) == 1  # not retried
    assert list(tmp_path.iterdir()) == []  # .part removed


def test_stopped_download_leaves_no_file(server, tmp_path):
    server.files["https://x/day.csv"] = b"data"
    http_client.stop_downloads.set()
    try:
        with pytest.raises(http_client.DownloadError, match="stopped"):
            http_client.download_file("https://x/day.csv", tmp_path / "day.csv")
    finally:
        http_client.stop_downloads.clear()
    assert list(tmp_path.iterdir()) == []


def test_each_retry_is_logged_as_a_warning(server, caplog):
    server.files["https://x/file"] = b"ok"
    server.fail_next = [503]
    assert http_client.fetch_bytes("https://x/file").content == b"ok"
    retries = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(retries) == 1
    assert "Retrying" in retries[0].getMessage()
    assert retries[0].name == "swiss_train_delays.http_client"


@pytest.mark.parametrize(
    ("content_range", "body", "message"),
    [
        pytest.param("bytes 5-9/10", b"12345", "bad answer to a range request", id="wrong part"),
        pytest.param("bytes 0-4/10", b"", "range request returned 0 bytes", id="empty answer"),
        pytest.param("", b"12345", "bad answer to a range request", id="empty Content-Range"),
        pytest.param(None, b"12345", "bad answer to a range request", id="no Content-Range"),
    ],
)
def test_range_reader_rejects_a_wrong_answer(
    monkeypatch, content_range: str | None, body: bytes, message: str
):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["Range"] == "bytes=0-0":  # RangeReader.open asks for the size first
            return httpx.Response(206, headers={"Content-Range": "bytes 0-0/10"}, content=b"x")
        headers = {} if content_range is None else {"Content-Range": content_range}
        return httpx.Response(206, headers=headers, content=body)

    fake = http_client.new_client(httpx.MockTransport(handler))
    monkeypatch.setattr(http_client, "_client", fake)
    reader = http_client.RangeReader.open("https://x/file.zip")
    with pytest.raises(http_client.DownloadError, match=message):
        reader.read(5)


def test_range_reader_reads_and_seeks(server):
    server.files["https://x/file.zip"] = b"0123456789"
    reader = http_client.RangeReader.open("https://x/file.zip")
    assert reader.size == 10
    assert reader.read(4) == b"0123"
    reader.seek(-3, io.SEEK_END)
    assert reader.tell() == 7
    assert reader.read(10) == b"789"
    requests = len(server.requests)
    assert reader.read(1) == b""  # end of the file
    assert len(server.requests) == requests  # answered without a request


def test_range_reader_rejects_a_file_of_unknown_length(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:  # "*": the server doesn't know
        return httpx.Response(206, headers={"Content-Range": "bytes 0-0/*"}, content=b"x")

    fake = http_client.new_client(httpx.MockTransport(handler))
    monkeypatch.setattr(http_client, "_client", fake)
    with pytest.raises(http_client.DownloadError, match="range requests"):
        http_client.RangeReader.open("https://x/file.zip")


def test_range_reader_reads_single_bytes(server):
    server.files["https://x/file.zip"] = b"0123456789"
    reader = http_client.RangeReader.open("https://x/file.zip")
    reader.seek(4)
    assert reader.read(1) == b"4"
    assert reader.read(1) == b"5"  # one byte: end == start
    reader.seek(9)
    assert reader.read(1) == b"9"
    assert reader.read(1) == b""  # the last byte, then the end


def test_download_file_creates_missing_folders(server, tmp_path):
    server.files["https://x/day.csv"] = b"data"
    out = http_client.download_file("https://x/day.csv", tmp_path / "a" / "b" / "c" / "day.csv")
    assert out.read_bytes() == b"data"


def test_new_client_has_the_project_settings():
    with http_client.new_client() as client:
        assert client.timeout == httpx.Timeout(http_client.TIMEOUT_S)
        assert client.headers["User-Agent"] == http_client.USER_AGENT
        assert client.follow_redirects


def test_client_is_built_once_and_shared(monkeypatch):
    monkeypatch.setattr(http_client, "_client", None)  # as at the start of a run
    shared = http_client.client()
    try:
        assert isinstance(shared, httpx.Client)
        assert http_client.client() is shared
    finally:
        shared.close()
