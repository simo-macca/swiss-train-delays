"""Download the raw files: daily IstDaten CSVs, the service-point list and MeteoSwiss CSVs.

Sources (details in docs/reference/api/):

- Trains, archived days (first choice): the monthly ZIP archive. The server accepts HTTP range
  requests, so a single day is read straight out of the ZIP (~50 MB) instead of downloading the
  whole month (~1.5 GB).
- Trains, days not archived yet: the daily files linked on the ist-daten-v2 dataset page (about
  the last 50 days, the whole ~660 MB CSV each). Their URLs come from the CKAN API when
  OTD_CKAN_KEY is set (shell or .env, see settings.py), otherwise from the links on the dataset
  page itself (no key needed).
- Stops: the service-point list of today (`actual-date-swiss-service-point.csv`, about 27 MB,
  republished daily), linked on the service-point-v2 dataset page (no key needed).
- Weather: the STAC API of data.geo.admin.ch lists the files of a station; the station list
  and data inventory have fixed URLs. A file is only downloaded again when its ETag changed.

The HTTP itself (shared client, retries, `.part` files, range reads) is in http_client.py.
"""

import io
import logging
import re
import zipfile
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from swiss_train_delays.http_client import (
    CHUNK,
    DownloadError,
    RangeReader,
    client,
    download_file,
    fetch_json,
    fetch_text,
    retrying,
    save_chunks,
)
from swiss_train_delays.settings import Settings

logger = logging.getLogger(__name__)

DATASET_PAGE = "https://data.opentransportdata.swiss/dataset/ist-daten-v2"
CKAN_PACKAGE = "https://api.opentransportdata.swiss/ckan-api/package_show?id=ist-daten-v2"
ARCHIVE_ZIP = "https://archive.opentransportdata.swiss/istdaten/{y}/ist-daten-v2-{y}-{m:02d}.zip"
# The first day of IstDaten v2 (in ist-daten-v2-2025-07.zip); earlier days exist only as v1
FIRST_V2_DAY = date(2025, 7, 13)
STAC_ITEM = "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/{}"
# The station list and data inventory of the automatic stations (stable URLs)
WEATHER_META_URL = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/{}"
WEATHER_META_FILES = ("ogd-smn_meta_stations.csv", "ogd-smn_meta_datainventory.csv")
SERVICE_POINT_PAGE = "https://data.opentransportdata.swiss/dataset/service-point-v2"
SERVICE_POINT_NAME = "actual-date-swiss-service-point.csv"

# Download link of a daily file on the dataset page, e.g. .../download/2026-11-24_istdaten.csv
DAILY_LINK = re.compile(
    r"^https://data\.opentransportdata\.swiss/dataset/.+/download/(\d{4}-\d{2}-\d{2})_istdaten\.csv$",
    re.IGNORECASE,
)
DAILY_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_istdaten\.csv$", re.IGNORECASE)
HISTORICAL_DECADE = re.compile(r"_h_historical_(\d{4})-(\d{4})\.csv$")


class NotArchived(DownloadError):
    """The month's archive ZIP doesn't exist (yet): HTTP 404 on the archive server."""


class UnknownStation(ValueError):
    """MeteoSwiss has no station with this abbreviation (HTTP 404 on its STAC item): a mistake
    in the command, not a server problem, so it stops the run."""


# --- Trains -----------------------------------------------------------------------------------


def train_file_name(day: date) -> str:
    """The raw file name of one day, the same for both sources: `2026-11-24_istdaten.csv`."""
    return f"{day.isoformat()}_istdaten.csv"


def daily_files_from_page(html: str) -> dict[date, str]:
    """Map day -> download URL from the links (`<a href>`) on the dataset page."""
    files = {}
    for link in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        href = link.get("href")
        if not isinstance(href, str):  # bs4 gives a list for multi-valued attributes, never here
            continue
        url = urljoin(DATASET_PAGE, href)  # also works if the page uses relative links
        if match := DAILY_LINK.match(url):
            files[date.fromisoformat(match.group(1))] = url
    return files


def _plain_text(value: str | dict[str, Any] | None) -> str:
    """A CKAN text field: a plain string, or one string per language ({"de": ..., "en": ...})."""
    if isinstance(value, dict):
        return value.get("en") or next((v for v in value.values() if v), "")
    return value or ""


def daily_files_from_ckan(package: dict[str, Any]) -> dict[date, str]:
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
    """The daily files currently on the dataset page: CKAN API with a key, else the page.

    If the CKAN API fails (e.g. a key that is wrong or expired: HTTP 401/403, or an answer in
    an unexpected form) or lists no daily file at all, the page is used instead, with a warning
    that never shows the key.
    """
    key = Settings().otd_ckan_key  # shell variable or .env
    if key:
        logger.debug("listing the daily files with the CKAN API (OTD_CKAN_KEY is set)")
        headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
        try:
            files = daily_files_from_ckan(fetch_json(CKAN_PACKAGE, headers))
        except (httpx.HTTPError, DownloadError, ValueError, KeyError, TypeError) as e:
            logger.warning("CKAN API not usable (%s), using the dataset page instead", e)
        else:
            if files:
                return files
            # e.g. the answer's format changed so no name matches any more
            logger.warning("CKAN API listed no daily files, using the dataset page instead")
    else:
        logger.debug("listing the daily files from the dataset page (no OTD_CKAN_KEY)")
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
        logger.debug(
            "%s: %.1f MB in the ZIP, %.1f MB unpacked",
            info.filename,
            info.compress_size / 1e6,
            info.file_size / 1e6,
        )
        try:
            with archive.open(info) as member:
                chunks = iter(lambda: member.read(CHUNK), b"")
                return save_chunks(chunks, out_dir / train_file_name(day))
        except (zipfile.BadZipFile, EOFError) as e:  # corrupt member, bad CRC
            raise DownloadError(f"{url}: {info.filename} is damaged ({e})") from e


# --- Stops ------------------------------------------------------------------------------------


def service_points_url_from_page(html: str) -> str:
    """The download URL of today's service-point list among the links of its dataset page.

    Raises DownloadError when no link ends with the file name (e.g. the page changed).
    """
    for link in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        href = link.get("href")
        if not isinstance(href, str):  # bs4 gives a list for multi-valued attributes, never here
            continue
        url = urljoin(SERVICE_POINT_PAGE, href)  # also works if the page uses relative links
        if url.endswith(f"/download/{SERVICE_POINT_NAME}"):
            return url
    raise DownloadError(f"{SERVICE_POINT_PAGE}: no link to {SERVICE_POINT_NAME}")


def service_points_url() -> str:
    """The download URL of today's service-point list (from its dataset page)."""
    return service_points_url_from_page(fetch_text(SERVICE_POINT_PAGE))


# --- Weather ----------------------------------------------------------------------------------


def station_files(station: str) -> dict[str, str]:
    """Map file name -> download URL for every file of a station (STAC item assets).

    Raises UnknownStation for a station MeteoSwiss doesn't have, DownloadError for an answer
    that isn't the expected JSON (e.g. an HTML error page), so the run can report it.
    """
    url = STAC_ITEM.format(station.lower())
    try:
        item = fetch_json(url)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            raise UnknownStation(f"MeteoSwiss has no station {station!r} ({url}: HTTP 404)") from e
        raise
    except ValueError as e:  # not JSON
        raise DownloadError(f"{url}: the answer is not JSON ({e})") from e
    try:
        return {name: asset["href"] for name, asset in item["assets"].items()}
    except (KeyError, TypeError, AttributeError) as e:
        raise DownloadError(f"{url}: unexpected answer ({e!r})") from e


def hourly_files(files: dict[str, str], station: str, first_year: int) -> dict[str, str]:
    """The hourly files covering first_year until now: `recent` plus the needed decades."""
    prefix = f"ogd-smn_{station.lower()}_h_"
    chosen = {}
    for name, url in files.items():
        if not name.startswith(prefix):
            continue
        decade = HISTORICAL_DECADE.search(name)
        is_recent = name.endswith("_h_recent.csv")
        covers_first_year = decade is not None and int(decade.group(2)) >= first_year
        if is_recent or covers_first_year:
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
            logger.debug("%s: unchanged on the server (same ETag)", out_path.name)
            return False
        response.raise_for_status()
        save_chunks(response.iter_bytes(CHUNK), out_path)
        etag = response.headers.get("ETag")
    if etag:
        etag_path.write_text(etag)
    return True
