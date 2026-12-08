import logging
from pathlib import Path

import httpx
import pytest
from fakes import Dirs, FakeTrainSource

from swiss_train_delays import download, http_client


@pytest.fixture(autouse=True)
def run_in_tmp_dir(tmp_path, monkeypatch):
    """Run every test inside its own temporary folder.

    Default paths such as data/raw, data/staged and data/processed are relative, so a test that
    forgets to pass a folder writes into tmp_path instead of the real data/ of the repository.
    Fixtures are read through absolute paths (Path(__file__).parent / "fixtures").
    """
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def package_log_level():
    """Every test starts with the package logger at its default level: the CLI's --verbose
    (and `debug_logs`) change it, and a level left over would change what later tests capture."""
    logger = logging.getLogger("swiss_train_delays")
    level = logger.level
    yield
    logger.setLevel(level)


@pytest.fixture
def debug_logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    """caplog with the package's DEBUG messages captured, as with `swiss-train-delays -v`."""
    caplog.set_level(logging.DEBUG, logger="swiss_train_delays")
    return caplog


@pytest.fixture(autouse=True)
def downloads_not_stopped():
    """The global stop flag (set on Ctrl-C) is clear at the start and end of every test, so a
    test that fails while it is set can't make later tests fail."""
    http_client.stop_downloads.clear()
    yield
    http_client.stop_downloads.clear()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail any test that would reach a real server: the shared client gets a transport that
    raises. Tests that need HTTP use the `server` fixture below instead.
    RuntimeError is not a network error, so the pipeline doesn't swallow it as "not available".
    """

    def refuse(request: httpx.Request) -> httpx.Response:
        raise RuntimeError(f"tests must not use the network: {request.method} {request.url}")

    monkeypatch.setattr(http_client, "_client", http_client.new_client(httpx.MockTransport(refuse)))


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
    """A fake server behind the real client settings (User-Agent, redirects ...); no waiting
    between retries."""
    fake = FakeServer()
    monkeypatch.setattr(http_client, "_client", http_client.new_client(httpx.MockTransport(fake)))
    monkeypatch.setattr(http_client.time, "sleep", lambda s: None)
    return fake


@pytest.fixture
def dirs(tmp_path: Path) -> Dirs:
    return Dirs(raw=tmp_path / "raw", out=tmp_path / "out", staged=tmp_path / "staged")


@pytest.fixture
def train_source(monkeypatch: pytest.MonkeyPatch) -> FakeTrainSource:
    """A FakeTrainSource in place of the real one: RECENT on the page, ARCHIVED in the archive."""
    fake = FakeTrainSource()
    monkeypatch.setattr(download, "list_daily_files", fake.list_daily_files)
    monkeypatch.setattr(download, "archive_day", fake.archive_day)
    monkeypatch.setattr(download, "download_day", fake.download_day)
    return fake
