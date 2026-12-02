"""Download the raw files: daily IstDaten CSVs and hourly MeteoSwiss station CSVs.

Sources (details in docs/api/):

- Trains, archived days (first choice): the monthly ZIP archive. The server accepts HTTP range
  requests, so a single day is read straight out of the ZIP (~50 MB) instead of downloading the
  whole month (~1.5 GB).
- Trains, days not archived yet: the daily files linked on the ist-daten-v2 dataset page (about
  the last 50 days, the whole ~660 MB CSV each). Their URLs come from the CKAN API when
  OTD_CKAN_KEY is set (shell or .env, see settings.py), otherwise from the links on the dataset
  page itself (no key needed).
- Weather: the STAC API of data.geo.admin.ch lists the files of a station; a file is only
  downloaded again when its ETag changed.

HTTP goes through one shared httpx client (connections are reused, redirects followed, a
User-Agent sent). Network errors and HTTP 429/5xx are retried by tenacity with exponential
backoff and jitter. Files are written to `<name>.part` and renamed when complete, so an
interrupted download never looks finished; disk errors raise LocalWriteError and are not retried.
"""

import io
import re
import threading
import time
import zipfile
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from swiss_train_delays.settings import Settings

USER_AGENT = "open-data-downloader/1.0"  # the docs require a User-Agent; any value works
TIMEOUT_S = 120
RETRIES = 4  # attempts per request
CHUNK = 8 * 2**20  # bytes per range request and per write

DATASET_PAGE = "https://data.opentransportdata.swiss/dataset/ist-daten-v2"
CKAN_PACKAGE = "https://api.opentransportdata.swiss/ckan-api/package_show?id=ist-daten-v2"
ARCHIVE_ZIP = "https://archive.opentransportdata.swiss/istdaten/{y}/ist-daten-v2-{y}-{m:02d}.zip"
STAC_ITEM = "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/{}"

# Download link of a daily file on the dataset page, e.g. .../download/2026-11-24_istdaten.csv
DAILY_LINK = re.compile(
    r"^https://data\.opentransportdata\.swiss/dataset/.+/download/(\d{4}-\d{2}-\d{2})_istdaten\.csv$",
    re.IGNORECASE,
)
DAILY_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_istdaten\.csv$", re.IGNORECASE)
HISTORICAL_DECADE = re.compile(r"_h_historical_(\d{4})-(\d{4})\.csv$")


class DownloadError(Exception):
    """A file could not be downloaded (not available, or the server kept failing)."""


class NotArchived(DownloadError):
    """The month's archive ZIP doesn't exist (yet): HTTP 404 on the archive server."""


class LocalWriteError(Exception):
    """Writing a downloaded file to disk failed (e.g. disk full): not retried, stops the run."""


# --- HTTP -------------------------------------------------------------------------------------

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


def fetch_json(url: str, headers: dict[str, str] | None = None) -> dict:
    return fetch_bytes(url, headers).json()


def fetch_text(url: str) -> str:
    return fetch_bytes(url).text


def save_chunks(chunks: Iterable[bytes], out_path: Path) -> Path:
    """Write chunks to out_path via `<name>.part`, so a broken download never looks finished.

    Reading `chunks` may raise network errors (retried by the caller); every local file operation
    (open, write, close, rename) raises LocalWriteError instead, which is not retried. A failed
    copy removes the `.part` file again.
    """
    part = out_path.with_name(out_path.name + ".part")

    def local(action: Callable, *args):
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

    def __init__(self, url: str, size: int):
        self.url, self.size, self.pos = url, size, 0

    @classmethod
    def open(cls, url: str) -> "RangeReader":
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

    def readinto(self, buffer) -> int:
        end = min(self.pos + len(buffer), self.size) - 1
        if end < self.pos:
            return 0

        def check(response: httpx.Response) -> None:
            content_range = response.headers.get("Content-Range", "")
            if response.status_code != 206 or not content_range.startswith(f"bytes {self.pos}-"):
                raise DownloadError(
                    f"{self.url}: bad answer to a range request ({response.status_code})"
                )

        data = fetch_bytes(self.url, {"Range": f"bytes={self.pos}-{end}"}, check=check).content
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
    """Map day -> download URL from the links (`<a href>`) on the dataset page."""
    files = {}
    for link in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        url = urljoin(DATASET_PAGE, link["href"])  # also works if the page uses relative links
        if match := DAILY_LINK.match(url):
            files[date.fromisoformat(match.group(1))] = url
    return files


def _plain_text(value: str | dict | None) -> str:
    """A CKAN text field: a plain string, or one string per language ({"de": ..., "en": ...})."""
    if isinstance(value, dict):
        return value.get("en") or next((v for v in value.values() if v), "")
    return value or ""


def daily_files_from_ckan(package: dict) -> dict[date, str]:
    """Map day -> download URL from the CKAN `package_show` response.

    The file name is in `name` (one string per language on this portal) or `identifier`.
    """
    files = {}
    for resource in package["result"]["resources"]:
        name = _plain_text(resource.get("name")) or _plain_text(resource.get("identifier"))
        if (match := DAILY_NAME.match(name)) and resource.get("url"):
            files[date.fromisoformat(match.group(1))] = resource["url"]
    return files


def list_daily_files() -> dict[date, str]:
    """The daily files currently on the dataset page: CKAN API with a key, else the page."""
    key = Settings().otd_ckan_key  # shell variable or .env
    if key:
        headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
        package = fetch_json(CKAN_PACKAGE, headers)
        return daily_files_from_ckan(package)
    return daily_files_from_page(fetch_text(DATASET_PAGE))


def download_day(url: str, out_dir: Path, day: date) -> Path:
    """Download one daily file from the dataset page to `<out_dir>/<day>_istdaten.csv`."""
    return download_file(url, out_dir / train_file_name(day))


def archive_url(year: int, month: int) -> str:
    return ARCHIVE_ZIP.format(y=year, m=month)


def archive_day(day: date, out_dir: Path) -> Path | None:
    """Read one day out of its month's archive ZIP into `<out_dir>/<day>_istdaten.csv`.

    Only the ZIP's directory and that day's part are downloaded (range requests). Returns None
    when the day isn't in the ZIP; raises NotArchived when the month isn't archived (yet) and
    DownloadError when the ZIP is damaged or can't be read. Safe to run for several days at once
    (one ZIP handle per call).
    """
    url = archive_url(day.year, day.month)
    try:
        remote = io.BufferedReader(RangeReader.open(url), buffer_size=CHUNK)
        archive = zipfile.ZipFile(remote)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            raise NotArchived(f"{url}: HTTP 404") from e
        raise DownloadError(f"{url}: HTTP {e.response.status_code}") from e
    except (httpx.HTTPError, zipfile.BadZipFile, EOFError, ValueError) as e:
        raise DownloadError(f"{url}: {e}") from e
    with archive:
        members = {info.filename.lower(): info for info in archive.infolist()}
        info = members.get(train_file_name(day))  # names are e.g. 2026-10-01_IstDaten.csv
        if info is None:
            return None
        try:
            with archive.open(info) as member:
                chunks = iter(lambda: member.read(CHUNK), b"")
                return save_chunks(chunks, out_dir / train_file_name(day))
        except (zipfile.BadZipFile, EOFError) as e:  # corrupt member, bad CRC
            raise DownloadError(f"{url}: {info.filename} is damaged ({e})") from e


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


@retrying
def download_if_changed(url: str, out_path: Path) -> bool:
    """Download url unless the server's ETag equals the one saved next to out_path.

    The ETag is kept in `<name>.etag`. Returns True when the file was (re)downloaded.
    """
    etag_path = out_path.with_name(out_path.name + ".etag")
    headers = {}
    if out_path.exists() and etag_path.exists():
        headers["If-None-Match"] = etag_path.read_text().strip()
    with client().stream("GET", url, headers=headers) as response:
        if response.status_code == 304:  # not modified
            return False
        response.raise_for_status()
        save_chunks(response.iter_bytes(CHUNK), out_path)
        etag = response.headers.get("ETag")
    if etag:
        etag_path.write_text(etag)
    return True
