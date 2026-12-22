"""Download raw files and clean them into Parquet with the existing ingest functions.

Trains (`fetch_trains`, below), today's service-point list (`fetch_stops`), the hourly files of
a weather station (`fetch_weather`) and MeteoSwiss' station list and inventory
(`fetch_weather_meta`, read as they are by `stations`, never cleaned).

Ingest modes (`ingest`):

- "each": clean every file right after it is downloaded (default). The train CSV is then
  removed once its Parquet exists (unless `keep_raw`), so a long history needs only one raw day
  on disk at a time.
- "end": download everything first, then clean all files.
- "none": only download.

With `staged_dir`, every train CSV is first kept as a compact staged copy (trains.stage) and
cleaned from it. A train day is skipped when its output exists (and, with `staged_dir`, its
staged copy; without ingest: its CSV or staged copy), unless `force` is set. A day with a staged
copy but no output is cleaned again right away, without downloading (also in "end" mode). A day
that is neither in the archive nor on the dataset page is reported as missing, and the run
continues. The archive is tried first: one day out of the monthly ZIP is ~50 MB and ~2 s, a daily
file from the dataset page the whole ~660 MB CSV.

Progress (each phase before it starts, each finished download) is logged at INFO, problems the
run survives at WARNING, and with `--verbose` the decisions behind them at DEBUG (where each day
comes from, how long cleaning takes); the command line sets up the logging (cli.py). The result
is the returned Report.
"""

import itertools
import logging
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import httpx

from swiss_train_delays import download, http_client, stops, trains, weather

logger = logging.getLogger(__name__)

INGEST_MODES = ("each", "end", "none")
WORKERS = 4  # parallel downloads: fast, and still a light load on the servers
# Download failures that make one file unavailable without stopping the run. Local write errors
# are http_client.LocalWriteError and stop the run, like errors while cleaning.
NETWORK_ERRORS = (http_client.DownloadError, httpx.HTTPError)


@dataclass
class Report:
    """What a run did. Days and files that weren't downloaded are given by name: a day as
    `2026-11-24`, a weather file by its name or pattern."""

    downloaded: list[Path] = field(default_factory=list)  # raw files fetched in this run
    skipped: list[str] = field(default_factory=list)  # days or files already done
    missing: list[str] = field(default_factory=list)  # days or files not available
    written: list[Path] = field(default_factory=list)  # Parquet files created in this run


def days_between(start: date, end: date) -> list[date]:
    """Every day from start to end, both included."""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


class _Ingester:
    """Runs the ingest function per file ("each"), at the end ("end") or never ("none")."""

    def __init__(
        self, mode: str, ingest: Callable[[Path, Path], Path], out_dir: Path, report: Report
    ) -> None:
        if mode not in INGEST_MODES:
            raise ValueError(f"ingest must be one of {INGEST_MODES}, not {mode!r}")
        self.mode, self.ingest, self.out_dir, self.report = mode, ingest, out_dir, report
        self.pending: list[Path] = []

    def add(self, csv: Path, delete_raw: bool = False) -> None:
        if self.mode == "each":
            self._clean(csv, delete_raw)
        elif self.mode == "end":
            self.pending.append(csv)

    def finish(self, delete_raw: bool = False) -> None:
        if self.pending:
            logger.info("cleaning %d files", len(self.pending))
        for csv in self.pending:
            self._clean(csv, delete_raw)

    def _clean(self, csv: Path, delete_raw: bool) -> None:
        self.report.written.append(_timed(self.ingest, csv, self.out_dir))
        if delete_raw:
            csv.unlink()
            logger.debug("deleted the raw file %s", csv)


def _timed(ingest: Callable[[Path, Path], Path], path: Path, out_dir: Path) -> Path:
    """Run one ingest and log at DEBUG how long it took."""
    start = time.perf_counter()
    written = ingest(path, out_dir)
    logger.debug("cleaned %s -> %s in %.1f s", path.name, written, time.perf_counter() - start)
    return written


def fetch_trains(
    start: date,
    end: date,
    raw_dir: Path,
    out_dir: Path,
    *,
    ingest: str = "each",
    keep_raw: bool = False,
    force: bool = False,
    staged_dir: Path | None = None,
    workers: int = WORKERS,
) -> Report:
    """Download the train days start..end (from the monthly archive when it has them, else from
    the dataset page) into raw_dir and clean them into out_dir.

    Up to `workers` days are downloaded at the same time; each finished download is cleaned in
    this thread, one day at a time, so memory use stays that of one day and at most `workers` + 1
    raw CSVs are on disk.

    With staged_dir, each CSV is first kept as a compact staged copy (trains.stage) and cleaned
    from it; a day whose staged copy exists but whose output is missing is only cleaned again,
    without downloading.
    """
    report = Report()
    ingester = _Ingester(
        ingest, lambda csv, out: trains.ingest(csv, out, staged_dir), out_dir, report
    )
    days = days_between(start, end)
    done = {
        d for d in days if not force and _train_day_done(d, raw_dir, out_dir, staged_dir, ingest)
    }
    todo = [d for d in days if d not in done]
    report.skipped += [d.isoformat() for d in days if d in done]
    logger.info(
        "trains %s to %s: %d days, %d already done, %d to do",
        start,
        end,
        len(days),
        len(done),
        len(todo),
    )
    if not force:
        if ingest != "none":
            todo = _clean_from_staged(todo, raw_dir, out_dir, staged_dir, keep_raw, report)
        todo = _ingest_raw_already_there(todo, raw_dir, ingester, keep_raw)
    if todo:
        _download_days(todo, raw_dir, workers, report, lambda csv: ingester.add(csv, not keep_raw))
    ingester.finish(not keep_raw)  # "end": clean now, in download order
    report.missing.sort()
    report.downloaded.sort()
    report.written.sort()
    return report


def _staged_path(staged_dir: Path | None, day: date) -> Path | None:
    return None if staged_dir is None else staged_dir / f"{day.isoformat()}.parquet"


def _train_day_done(
    day: date, raw_dir: Path, out_dir: Path, staged_dir: Path | None, ingest: str
) -> bool:
    """Nothing left to do: output (and staged copy) exist, or without ingest the CSV does."""
    csv = raw_dir / download.train_file_name(day)
    staged = _staged_path(staged_dir, day)
    if ingest == "none":
        return csv.exists() or bool(staged and staged.exists())
    output_ok = (out_dir / trains.output_name(csv)).exists()
    return output_ok and (staged is None or staged.exists())


def _clean_from_staged(
    todo: list[date],
    raw_dir: Path,
    out_dir: Path,
    staged_dir: Path | None,
    keep_raw: bool,
    report: Report,
) -> list[date]:
    """Clean the days that have a staged copy (e.g. after a rule change); returns the rest."""
    from_staged = {
        day: staged
        for day in todo
        if (staged := _staged_path(staged_dir, day)) is not None and staged.exists()
    }
    if from_staged:
        logger.info("cleaning %d train days from their staged copies", len(from_staged))
    for day, staged in from_staged.items():
        logger.debug("%s: cleaning again from its staged copy, no download", day)
        report.written.append(_timed(trains.ingest, staged, out_dir))
        if not keep_raw:  # a raw CSV left from an earlier run isn't needed any more
            (raw_dir / download.train_file_name(day)).unlink(missing_ok=True)
    return [day for day in todo if day not in from_staged]


def _ingest_raw_already_there(
    todo: list[date], raw_dir: Path, ingester: _Ingester, keep_raw: bool
) -> list[date]:
    """Hand the days whose CSV is already in raw_dir to the ingester; returns the rest."""
    there = {day: csv for day in todo if (csv := raw_dir / download.train_file_name(day)).exists()}
    if there:
        logger.info("%d train days already downloaded, only cleaning", len(there))
    for day, csv in there.items():
        logger.debug("%s: raw CSV already in %s, only cleaning", day, raw_dir)
        ingester.add(csv, not keep_raw)
    return [day for day in todo if day not in there]


def _day_fetcher(raw_dir: Path, daily: dict[date, str]) -> Callable[[date], Path | None]:
    """A function that downloads one day: the archive first (~50 MB per day), else the dataset
    page (~660 MB); it returns None when neither has the day. Runs in the worker threads."""
    # Months whose archive ZIP doesn't exist yet: asked once per month, then straight to the
    # dataset page (days downloaded at the same time may each ask once; harmless).
    not_archived: set[tuple[int, int]] = set()

    def fetch(day: date) -> Path | None:
        month = (day.year, day.month)
        if month not in not_archived:
            try:
                csv = download.archive_day(day, raw_dir)
            except download.NotArchived:
                not_archived.add(month)
                logger.debug("%d-%02d isn't archived yet: its days come from the page", *month)
            except NETWORK_ERRORS as e:
                if http_client.stop_downloads.is_set() or day not in daily:
                    raise  # stopping (Ctrl-C, an error), or no other source
                logger.warning("archive not readable for %s, using the dataset page: %s", day, e)
            else:
                if csv is not None:
                    logger.debug("%s: read out of the monthly archive", day)
                    return csv
                logger.debug("%s: not in its month's archive", day)
        if day in daily:
            logger.debug("%s: downloading the whole file from the dataset page", day)
            return download.download_day(daily[day], raw_dir, day)
        return None

    return fetch


def _downloaded_message(day: date, csv: Path, *, cleaned: bool) -> str:
    """The INFO line of a downloaded train day: where its raw CSV is, or that it is gone."""
    if not cleaned:
        return f"{day}: downloaded to {csv}"
    if csv.exists():
        return f"{day}: downloaded to {csv} and cleaned"
    return f"{day}: downloaded and cleaned (raw file deleted)"


def _download_days(
    todo: list[date],
    raw_dir: Path,
    workers: int,
    report: Report,
    on_download: Callable[[Path], None],
) -> None:
    """Download the days in `workers` threads; each finished CSV goes to on_download, in this
    thread, before the next day starts (sliding window: raw CSVs can't pile up while cleaning)."""
    logger.info(
        "downloading %d train days, up to %d at a time (each is logged when it is finished)",
        len(todo),
        workers,
    )
    daily: dict[date, str] = {}
    try:
        daily = download.list_daily_files()
    except NETWORK_ERRORS as e:  # the archived days can still be fetched
        logger.warning("dataset page not available, trying the archive only: %s", e)
    if daily and logger.isEnabledFor(logging.DEBUG):
        logger.debug("dataset page: %d daily files, %s to %s", len(daily), min(daily), max(daily))
    fetch = _day_fetcher(raw_dir, daily)

    queue = iter(todo)
    pool = ThreadPoolExecutor(max_workers=workers)
    running: dict[Future[Path | None], date] = {}
    try:
        for day in itertools.islice(queue, workers):
            running[pool.submit(fetch, day)] = day
        while running:
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for job in finished:
                day = running.pop(job)
                try:  # only the download is guarded; cleaning errors stop the run
                    csv = job.result()
                except NETWORK_ERRORS as e:
                    logger.warning("not available: %s: %s", day, e)
                    report.missing.append(day.isoformat())
                else:
                    if csv is None:
                        logger.warning(
                            "not available: %s: not on the dataset page or in the archive", day
                        )
                        report.missing.append(day.isoformat())
                    else:
                        report.downloaded.append(csv)
                        cleaned_before = len(report.written)
                        on_download(csv)
                        cleaned = len(report.written) > cleaned_before
                        logger.info("%s", _downloaded_message(day, csv, cleaned=cleaned))
                for next_day in itertools.islice(queue, 1):
                    running[pool.submit(fetch, next_day)] = next_day
    except BaseException:
        http_client.stop_downloads.set()  # running downloads stop at their next chunk
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        http_client.stop_downloads.clear()


def fetch_weather(
    station: str,
    first_year: int,
    raw_dir: Path,
    out_dir: Path,
    *,
    ingest: str = "each",
    force: bool = False,
) -> Report:
    """Download the hourly files of a station covering first_year until now into raw_dir (only
    files that changed on the server) and clean them into out_dir.

    Like a train day, a file (or the station's file list) that can't be downloaded is reported
    as missing with a warning and the run goes on; a disk error stops it.
    """
    report = Report()
    ingester = _Ingester(ingest, weather.ingest, out_dir, report)
    pattern = f"ogd-smn_{station.lower()}_h_*.csv"
    try:
        listed = download.station_files(station)
    except NETWORK_ERRORS as e:
        logger.warning("not available: the file list of station %s: %s", station, e)
        report.missing.append(pattern)
        return report
    files = download.hourly_files(listed, station, first_year)
    if logger.isEnabledFor(logging.DEBUG):
        chosen = ", ".join(sorted(files)) or "none"
        logger.debug("station %s from %d: %s", station, first_year, chosen)
    if not files:
        logger.warning("no hourly files for station %s", station)
        report.missing.append(pattern)
    for name, url in sorted(files.items()):
        csv = raw_dir / name
        if force:
            csv.with_name(csv.name + ".etag").unlink(missing_ok=True)
        parquet = out_dir / weather.output_name(csv)
        try:
            changed = download.download_if_changed(url, csv)
        except NETWORK_ERRORS as e:
            logger.warning("not available: %s: %s", name, e)
            report.missing.append(name)
            continue
        if changed:
            report.downloaded.append(csv)
            logger.info("downloaded %s", csv)
            ingester.add(csv)
        elif not parquet.exists() and ingest != "none":
            ingester.add(csv)  # unchanged on the server, but not cleaned yet
        else:
            if parquet.exists():
                logger.debug("%s: unchanged on the server and already cleaned", name)
            else:
                logger.debug("%s: unchanged on the server, not cleaned (ingest none)", name)
            report.skipped.append(name)
    ingester.finish()
    return report


def fetch_weather_meta(raw_dir: Path, *, force: bool = False) -> Report:
    """Download the MeteoSwiss station list and data inventory into raw_dir (only when they
    changed on the server). They are read as they are by `stations`, so nothing is cleaned.

    A file that can't be downloaded is reported as missing with a warning; a disk error stops
    the run.
    """
    report = Report()
    logger.info("checking the weather station list for changes")
    for name in download.WEATHER_META_FILES:
        csv = raw_dir / name
        if force:
            csv.with_name(csv.name + ".etag").unlink(missing_ok=True)
        try:
            changed = download.download_if_changed(download.WEATHER_META_URL.format(name), csv)
        except NETWORK_ERRORS as e:
            logger.warning("not available: %s: %s", name, e)
            report.missing.append(name)
            continue
        if changed:
            report.downloaded.append(csv)
            logger.info("downloaded %s", csv)
        else:
            report.skipped.append(name)
    return report


def fetch_stops(
    raw_dir: Path, out_dir: Path, *, ingest: str = "each", force: bool = False
) -> Report:
    """Download today's service-point list into raw_dir (only when it changed on the server)
    and clean it into out_dir (`stops.ingest`).

    Like a weather file, a list that can't be found or downloaded is reported as missing with a
    warning and the run goes on; a disk error stops it.
    """
    report = Report()
    ingester = _Ingester(ingest, stops.ingest, out_dir, report)
    logger.info("checking the list of stops for changes")
    csv = raw_dir / download.SERVICE_POINT_NAME
    if force:
        csv.with_name(csv.name + ".etag").unlink(missing_ok=True)
    try:
        changed = download.download_if_changed(download.service_points_url(), csv)
    except NETWORK_ERRORS as e:
        logger.warning("not available: %s: %s", csv.name, e)
        report.missing.append(csv.name)
        return report
    if changed:
        report.downloaded.append(csv)
        logger.info("downloaded %s", csv)
        ingester.add(csv)
    elif not (out_dir / stops.OUT_NAME).exists() and ingest != "none":
        ingester.add(csv)  # unchanged on the server, but not cleaned yet
    else:
        report.skipped.append(csv.name)
    ingester.finish()
    return report
