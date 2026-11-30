"""Download the raw files: daily IstDaten CSVs and hourly MeteoSwiss station CSVs.

Sources (details in docs/api/):

- Trains, recent days: the daily files linked on the ist-daten-v2 dataset page (about the last
  50 days). Their URLs come from the CKAN API when OTD_CKAN_KEY is set, otherwise from the
  dataset page itself (no key needed).
- Trains, older days: the monthly ZIP archive. The server accepts HTTP range requests, so a
  single day is read straight out of the ZIP (~50 MB) instead of downloading the whole month
  (~1.5 GB).
- Weather: the STAC API of data.geo.admin.ch lists the files of a station; a file is only
  downloaded again when its ETag changed.

Standard library only (urllib). Every request sends a User-Agent and follows redirects; network
errors and HTTP 429/5xx are retried with exponential backoff. Files are written to `<name>.part`
and renamed when complete, so an interrupted download never looks finished.
"""

import http.client
import io
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Iterator
from datetime import date
from email.message import Message
from http.client import HTTPResponse
from pathlib import Path

USER_AGENT = "open-data-downloader/1.0"  # the docs require a User-Agent; any value works
TIMEOUT_S = 120
RETRIES = 4  # attempts per request
CHUNK = 8 * 2**20  # bytes per range request and per copy step

DATASET_PAGE = "https://data.opentransportdata.swiss/dataset/ist-daten-v2"
CKAN_PACKAGE = "https://api.opentransportdata.swiss/ckan-api/package_show?id=ist-daten-v2"
CKAN_KEY_ENV = "OTD_CKAN_KEY"  # API key from https://api-manager.opentransportdata.swiss/
ARCHIVE_ZIP = "https://archive.opentransportdata.swiss/istdaten/{y}/ist-daten-v2-{y}-{m:02d}.zip"
STAC_ITEM = "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/{}"

# Download links of daily files on the dataset page, e.g. .../download/2026-11-24_istdaten.csv
DAILY_LINK = re.compile(
    r'href="(https://data\.opentransportdata\.swiss/dataset/[^"]+/download/'
    r'(\d{4}-\d{2}-\d{2})_istdaten\.csv)"',
    re.IGNORECASE,
)
HISTORICAL_DECADE = re.compile(r"_h_historical_(\d{4})-(\d{4})\.csv$")


class DownloadError(Exception):
    """A file could not be downloaded (not available, or the server kept failing)."""


class LocalWriteError(Exception):
    """Writing a downloaded file to disk failed (e.g. disk full): not retried, stops the run."""


# --- HTTP -------------------------------------------------------------------------------------


def _open(request: urllib.request.Request) -> HTTPResponse:
    """The single place that talks to the network (replaced in tests)."""
    return urllib.request.urlopen(request, timeout=TIMEOUT_S)


def _request(url: str, headers: dict[str, str] | None, secret: dict[str, str] | None):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    for name, value in (secret or {}).items():
        request.add_unredirected_header(name, value)  # not sent on to a redirect target
    return request


def _with_retries[T](action: Callable[[], T]) -> T:
    """Run a whole request (open and read) and retry it on transient failures.

    Retried: network errors, broken connections while reading, HTTP 429 and 5xx, with
    exponential backoff and jitter. Other HTTP errors (404, 401, 304 ...) are raised at once as
    urllib.error.HTTPError.
    """
    for attempt in range(1, RETRIES + 1):
        try:
            return action()
        except urllib.error.HTTPError as e:
            e.close()
            if e.code != 429 and e.code < 500 or attempt == RETRIES:
                raise
        except (urllib.error.URLError, OSError, http.client.HTTPException):
            if attempt == RETRIES:
                raise
        time.sleep(2**attempt + random.random())
    raise AssertionError("unreachable")


def fetch(url: str, headers: dict[str, str] | None = None, secret=None) -> HTTPResponse:
    """GET url with retries for opening the connection; the caller reads and closes it.

    `secret` headers (e.g. Authorization) are not forwarded when the server redirects.
    """
    return _with_retries(lambda: _open(_request(url, headers, secret)))


def fetch_bytes(
    url: str, headers=None, secret=None, check: Callable[[HTTPResponse], None] | None = None
) -> tuple[int, Message, bytes]:
    """GET url and read the whole body, retrying both: returns (status, headers, body).

    `check` runs on the response before the body is read, so a wrong answer (e.g. a full file
    instead of a range) fails without loading it.
    """

    def get() -> tuple[int, Message, bytes]:
        with _open(_request(url, headers, secret)) as response:
            if check:
                check(response)
            return response.status, response.headers, response.read()

    return _with_retries(get)


def fetch_json(url: str, headers=None, secret=None) -> dict:
    return json.loads(fetch_bytes(url, headers, secret)[2])


def fetch_text(url: str) -> str:
    return fetch_bytes(url)[2].decode("utf-8", errors="replace")


def save_stream(source: io.BufferedIOBase, out_path: Path) -> Path:
    """Copy a stream to out_path via `<name>.part`, so a broken download never looks finished.

    Reading `source` may raise network errors (retried by the caller); every local file
    operation (open, write, close, rename) raises LocalWriteError instead, which is not retried.
    A failed copy removes the `.part` file again.
    """
    part = out_path.with_name(out_path.name + ".part")

    def local(action, *args):
        try:
            return action(*args)
        except OSError as e:
            raise LocalWriteError(f"can't write {part}: {e}") from e

    local(lambda: out_path.parent.mkdir(parents=True, exist_ok=True))
    f = local(open, part, "wb")
    try:
        try:
            while chunk := source.read(CHUNK):
                local(f.write, chunk)
        finally:
            local(f.close)  # flushes the last buffered bytes: may fail on a full disk
        local(part.replace, out_path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return out_path


def download_file(url: str, out_path: Path, headers: dict[str, str] | None = None) -> Path:
    """Download url to out_path (redirects are followed, e.g. to a signed storage URL).

    A connection that breaks during the download restarts the whole file.
    """

    def get() -> Path:
        with _open(_request(url, headers, None)) as response:
            return save_stream(response, out_path)

    return _with_retries(get)


class RangeReader(io.RawIOBase):
    """A remote file read with HTTP range requests; seekable, so zipfile can open it."""

    def __init__(self, url: str, size: int):
        self.url, self.size, self.pos = url, size, 0

    @classmethod
    def open(cls, url: str) -> "RangeReader":
        """Find the file size with a 1-byte range request (HEAD isn't allowed everywhere)."""

        def check(response: HTTPResponse) -> None:
            total = (response.headers.get("Content-Range") or "").rsplit("/", 1)[-1]
            if response.status != 206 or not total.isdigit():
                raise DownloadError(f"{url}: the server doesn't support range requests")

        _, headers, _ = fetch_bytes(url, {"Range": "bytes=0-0"}, check=check)
        return cls(url, int(headers["Content-Range"].rsplit("/", 1)[-1]))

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

    def readinto(self, buffer) -> int:
        end = min(self.pos + len(buffer), self.size) - 1
        if end < self.pos:
            return 0

        def check(response: HTTPResponse) -> None:
            content_range = response.headers.get("Content-Range") or ""
            if response.status != 206 or not content_range.startswith(f"bytes {self.pos}-"):
                raise DownloadError(
                    f"{self.url}: bad answer to a range request ({response.status})"
                )

        _, _, data = fetch_bytes(self.url, {"Range": f"bytes={self.pos}-{end}"}, check=check)
        if not 0 < len(data) <= len(buffer):
            raise DownloadError(f"{self.url}: range request returned {len(data)} bytes")
        buffer[: len(data)] = data
        self.pos += len(data)
        return len(data)


# --- Trains -----------------------------------------------------------------------------------


def train_file_name(day: date) -> str:
    """The raw file name of one day, the same for both sources: `2026-11-24_istdaten.csv`."""
    return f"{day.isoformat()}_istdaten.csv"


def daily_files_from_page(html: str) -> dict[date, str]:
    """Map day -> download URL from the HTML of the dataset page."""
    return {date.fromisoformat(day): url for url, day in DAILY_LINK.findall(html)}


def daily_files_from_ckan(package: dict) -> dict[date, str]:
    """Map day -> download URL from the CKAN `package_show` response."""
    files = {}
    for resource in package["result"]["resources"]:
        name = resource.get("name", "")
        if name.lower().endswith("_istdaten.csv"):
            files[date.fromisoformat(name[:10])] = resource["url"]
    return files


def list_daily_files() -> dict[date, str]:
    """The daily files currently on the dataset page: CKAN API with a key, else the page."""
    key = os.environ.get(CKAN_KEY_ENV)
    if key:
        package = fetch_json(CKAN_PACKAGE, secret={"Authorization": f"Bearer {key}"})
        return daily_files_from_ckan(package)
    return daily_files_from_page(fetch_text(DATASET_PAGE))


def download_day(url: str, out_dir: Path, day: date) -> Path:
    """Download one daily file from the dataset page to `<out_dir>/<day>_istdaten.csv`."""
    return download_file(url, out_dir / train_file_name(day))


def archive_url(year: int, month: int) -> str:
    return ARCHIVE_ZIP.format(y=year, m=month)


def iter_archive_days(
    year: int, month: int, days: list[date], out_dir: Path
) -> Iterator[tuple[date, Path | None]]:
    """Extract the given days of one month from the archive ZIP, one after another.

    Yields (day, path) as soon as a day is written, so the caller can process it before the
    next one is read; (day, None) for a day that isn't in the ZIP. Raises DownloadError when the
    month isn't archived (yet).
    """
    url = archive_url(year, month)
    try:
        remote = io.BufferedReader(RangeReader.open(url), buffer_size=CHUNK)
    except urllib.error.HTTPError as e:
        raise DownloadError(f"{url}: HTTP {e.code}") from e
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        raise DownloadError(f"{url}: {e}") from e
    try:
        archive = zipfile.ZipFile(remote)
    except (zipfile.BadZipFile, EOFError, ValueError) as e:  # e.g. truncated directory
        raise DownloadError(f"{url}: not a valid ZIP ({e})") from e
    with archive:
        members = {info.filename.lower(): info for info in archive.infolist()}
        for day in days:
            info = members.get(train_file_name(day))  # names are e.g. 2026-10-01_IstDaten.csv
            if info is None:
                yield day, None
                continue
            try:
                with archive.open(info) as member:
                    path = save_stream(member, out_dir / train_file_name(day))
            except (zipfile.BadZipFile, EOFError) as e:  # corrupt member, bad CRC
                raise DownloadError(f"{url}: {info.filename} is damaged ({e})") from e
            yield day, path


# --- Weather ----------------------------------------------------------------------------------


def station_files(station: str) -> dict[str, str]:
    """Map file name -> download URL for every file of a station (STAC item assets)."""
    item = fetch_json(STAC_ITEM.format(station.lower()))
    return {name: asset["href"] for name, asset in item["assets"].items()}


def hourly_files(files: dict[str, str], station: str, first_year: int) -> dict[str, str]:
    """The hourly files covering first_year until now: `recent` plus the needed decades."""
    prefix = f"ogd-smn_{station.lower()}_h_"
    chosen = {}
    for name, url in files.items():
        if not name.startswith(prefix):
            continue
        decade = HISTORICAL_DECADE.search(name)
        if name.endswith("_h_recent.csv") or decade and int(decade.group(2)) >= first_year:
            chosen[name] = url
    return chosen


def download_if_changed(url: str, out_path: Path) -> bool:
    """Download url unless the server's ETag equals the one saved next to out_path.

    The ETag is kept in `<name>.etag`. Returns True when the file was (re)downloaded.
    """
    etag_path = out_path.with_name(out_path.name + ".etag")
    headers = {}
    if out_path.exists() and etag_path.exists():
        headers["If-None-Match"] = etag_path.read_text().strip()

    def get() -> str | None:
        with _open(_request(url, headers, None)) as response:
            save_stream(response, out_path)
            return response.headers.get("ETag")

    try:
        etag = _with_retries(get)
    except urllib.error.HTTPError as e:
        if e.code == 304:  # not modified
            return False
        raise
    if etag:
        etag_path.write_text(etag)
    return True
