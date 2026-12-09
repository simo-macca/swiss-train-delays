"""HTTP for every download: one shared client, retries, safe file writes, range reads.

- One shared httpx client (`client()`): connections are reused, redirects followed, a generic
  User-Agent sent (no personal or project details). Tests replace `_client` with a client on a
  fake transport.
- Network errors and HTTP 429/5xx are retried by tenacity (`retrying`) with exponential backoff
  and jitter; each retry is logged as a warning, so a long wait doesn't look like a hang.
- Files are written to `<name>.part` and renamed when complete (`save_chunks`), so an interrupted
  download never looks finished; disk errors raise LocalWriteError and are not retried.
- `RangeReader` reads a remote file with HTTP range requests, e.g. one member of a ZIP.
"""

import io
import logging
import threading
import time
from collections.abc import Buffer, Callable, Iterable
from pathlib import Path
from typing import Any

import httpx
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

logger = logging.getLogger(__name__)

USER_AGENT = "open-data-downloader/1.0"  # the docs require a User-Agent; any value works
TIMEOUT_S = 120
RETRIES = 4  # attempts per request
CHUNK = 8 * 2**20  # bytes per range request and per write


class DownloadError(Exception):
    """A file could not be downloaded (not available, or the server kept failing)."""


class LocalWriteError(Exception):
    """Writing a downloaded file to disk failed (e.g. disk full): not retried, stops the run."""


_client: httpx.Client | None = None
# Set by the pipeline to stop running downloads quickly (checked between chunks), e.g. on Ctrl-C
stop_downloads = threading.Event()


def new_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """An HTTP client with the project's settings; tests pass a mock transport."""
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_S,
        follow_redirects=True,  # e.g. to the signed storage URL of a daily file
        transport=transport,
    )


def client() -> httpx.Client:
    """The shared HTTP client: one connection pool for the whole run (thread-safe)."""
    global _client
    if _client is None:
        _client = new_client()
    return _client


def _retryable(error: BaseException) -> bool:
    """Network errors, 429 and 5xx are worth another try; 404, 401 ... are not."""
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code == 429 or error.response.status_code >= 500
    return isinstance(error, httpx.TransportError)  # connect/read errors, timeouts


retrying = retry(
    retry=retry_if_exception(_retryable),
    stop=stop_after_attempt(RETRIES),
    wait=wait_exponential_jitter(multiplier=2, max=30),
    sleep=lambda seconds: time.sleep(seconds),  # looked up at call time: tests replace it
    before_sleep=before_sleep_log(logger, logging.WARNING),  # e.g. "Retrying ... in 2.3 seconds"
    reraise=True,
)


@retrying
def fetch_bytes(
    url: str,
    headers: dict[str, str] | None = None,
    check: Callable[[httpx.Response], None] | None = None,
) -> httpx.Response:
    """GET url and read the whole body (both retried); returns the read response.

    `check` runs on the response before the body is read, so a wrong answer (e.g. a whole file
    instead of a range) fails without downloading it. httpx drops an Authorization header when
    a redirect leads to another host.
    """
    with client().stream("GET", url, headers=headers) as response:
        response.raise_for_status()  # HTTP errors first (404 is "not there", not "no ranges")
        if check:
            check(response)
        response.read()
        return response


def fetch_json(url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    """GET url and parse the body as JSON."""
    return fetch_bytes(url, headers).json()


def fetch_text(url: str) -> str:
    """GET url and decode the body as text."""
    return fetch_bytes(url).text


def save_chunks(chunks: Iterable[bytes], out_path: Path) -> Path:
    """Write chunks to out_path via `<name>.part`, so a broken download never looks finished.

    Reading `chunks` may raise network errors (retried by the caller); every local file operation
    (open, write, close, rename) raises LocalWriteError instead, which is not retried. A failed
    copy removes the `.part` file again.
    """
    part = out_path.with_name(out_path.name + ".part")

    def local(action: Callable[..., Any], *args: Any) -> Any:
        try:
            return action(*args)
        except OSError as e:
            raise LocalWriteError(f"can't write {part}: {e}") from e

    local(lambda: out_path.parent.mkdir(parents=True, exist_ok=True))
    f = local(open, part, "wb")
    try:
        try:
            for chunk in chunks:
                if stop_downloads.is_set():
                    raise DownloadError(f"stopped while writing {out_path.name}")
                local(f.write, chunk)
        finally:
            local(f.close)  # flushes the last buffered bytes: may fail on a full disk
        local(part.replace, out_path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return out_path


@retrying
def download_file(url: str, out_path: Path, headers: dict[str, str] | None = None) -> Path:
    """Stream url to out_path; a connection that breaks during the download restarts the file."""
    with client().stream("GET", url, headers=headers) as response:
        response.raise_for_status()
        return save_chunks(response.iter_bytes(CHUNK), out_path)


class RangeReader(io.RawIOBase):
    """A remote file read with HTTP range requests; seekable, so zipfile can open it."""

    def __init__(self, url: str, size: int) -> None:
        self.url, self.size, self.pos = url, size, 0

    @classmethod
    def open(cls, url: str) -> RangeReader:
        """Find the file size with a 1-byte range request (HEAD isn't allowed everywhere)."""

        def check(response: httpx.Response) -> None:
            total = response.headers.get("Content-Range", "").rsplit("/", 1)[-1]
            if response.status_code != 206 or not total.isdigit():
                raise DownloadError(f"{url}: the server doesn't support range requests")

        response = fetch_bytes(url, {"Range": "bytes=0-0"}, check=check)
        return cls(url, int(response.headers["Content-Range"].rsplit("/", 1)[-1]))

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence]
        self.pos = base + offset
        return self.pos

    def readinto(self, buffer: Buffer) -> int:
        view = memoryview(buffer).cast("B")  # any contiguous writable buffer, as single bytes
        end = min(self.pos + len(view), self.size) - 1
        if end < self.pos:
            return 0

        def check(response: httpx.Response) -> None:
            content_range = response.headers.get("Content-Range", "")
            if response.status_code != 206 or not content_range.startswith(f"bytes {self.pos}-"):
                raise DownloadError(
                    f"{self.url}: bad answer to a range request ({response.status_code})"
                )

        data = fetch_bytes(self.url, {"Range": f"bytes={self.pos}-{end}"}, check=check).content
        if not 0 < len(data) <= len(view):
            raise DownloadError(f"{self.url}: range request returned {len(data)} bytes")
        view[: len(data)] = data
        self.pos += len(data)
        return len(data)
