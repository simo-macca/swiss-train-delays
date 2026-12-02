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
    assert len(retries) == 1 and "Retrying" in retries[0].getMessage()
    assert retries[0].name == "swiss_train_delays.http_client"
