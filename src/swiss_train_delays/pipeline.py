"""Download raw files and clean them into Parquet with the existing ingest functions.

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

Progress (each download) is logged at INFO, problems the run survives at WARNING; the command
line sets up the logging (cli.py). The result is the returned Report.
"""

import itertools
import logging
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import httpx

from swiss_train_delays import download, trains, weather

logger = logging.getLogger(__name__)

INGEST_MODES = ("each", "end", "none")
WORKERS = 4  # parallel downloads: fast, and still a light load on the servers
# Download failures that make one file unavailable without stopping the run. Local write errors
# are download.LocalWriteError and stop the run, like errors while cleaning.
NETWORK_ERRORS = (download.DownloadError, httpx.HTTPError)


@dataclass
class Report:
    """What a run did; `written` are the Parquet files created in this run."""

    downloaded: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    written: list[Path] = field(default_factory=list)


def days_between(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


class _Ingester:
    """Runs the ingest function per file ("each"), at the end ("end") or never ("none")."""

    def __init__(self, mode: str, ingest: Callable[[Path, Path], Path], out_dir: Path, report):
        if mode not in INGEST_MODES:
            raise ValueError(f"ingest must be one of {INGEST_MODES}, not {mode!r}")
        self.mode, self.ingest, self.out_dir, self.report = mode, ingest, out_dir, report
        self.pending: list[Path] = []

    def add(self, csv: Path, delete_raw: bool = False) -> None:
        if self.mode == "each":
            self.report.written.append(self.ingest(csv, self.out_dir))
            if delete_raw:
                csv.unlink()
        elif self.mode == "end":
            self.pending.append(csv)

    def finish(self, delete_raw: bool = False) -> None:
        for csv in self.pending:
            self.report.written.append(self.ingest(csv, self.out_dir))
            if delete_raw:
                csv.unlink()


def fetch_trains(
    start: date,
    end: date,
    raw_dir: Path,
    out_dir: Path,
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

    def staged(day: date) -> Path | None:
        return None if staged_dir is None else staged_dir / f"{day.isoformat()}.parquet"

    def done(day: date) -> bool:
        """Nothing left to do: output (and staged copy) exist, or without ingest the CSV does."""
        csv = raw_dir / download.train_file_name(day)
        if ingest == "none":
            return csv.exists() or bool(staged(day) and staged(day).exists())
        output_ok = (out_dir / trains.output_name(csv)).exists()
        return output_ok and (staged(day) is None or staged(day).exists())

    todo = [d for d in days_between(start, end) if force or not done(d)]
    report.skipped += [d.isoformat() for d in days_between(start, end) if d not in todo]

    # Days with a staged copy only need cleaning again (e.g. after a rule change)
    if ingest != "none":
        for day in [d for d in todo if not force and staged(d) and staged(d).exists()]:
            todo.remove(day)
            report.written.append(trains.ingest(staged(day), out_dir))
            if not keep_raw:  # a raw CSV left from an earlier run isn't needed any more
                (raw_dir / download.train_file_name(day)).unlink(missing_ok=True)

    def got(day: date, csv: Path) -> None:
        report.downloaded.append(csv)
        logger.info("downloaded %s", csv)
        ingester.add(csv, not keep_raw)

    # Days whose CSV is already in raw_dir only need the ingest
    for day in [d for d in todo if (raw_dir / download.train_file_name(d)).exists() and not force]:
        todo.remove(day)
        ingester.add(raw_dir / download.train_file_name(day), not keep_raw)

    daily: dict[date, str] = {}
    if todo:
        try:
            daily = download.list_daily_files()
        except NETWORK_ERRORS as e:  # the archived days can still be fetched
            logger.warning("dataset page not available, trying the archive only: %s", e)

    # Months whose archive ZIP doesn't exist yet: asked once per month, then straight to the
    # dataset page (days downloaded at the same time may each ask once; harmless).
    not_archived: set[tuple[int, int]] = set()

    def fetch(day: date) -> Path | None:
        """The archive first (~50 MB per day), else the dataset page (~660 MB); None: neither."""
        month = (day.year, day.month)
        if month not in not_archived:
            try:
                csv = download.archive_day(day, raw_dir)
            except download.NotArchived:
                not_archived.add(month)
            except NETWORK_ERRORS as e:
                if download.stop_downloads.is_set() or day not in daily:
                    raise  # stopping (Ctrl-C, an error), or no other source
                logger.warning("archive not readable for %s, using the dataset page: %s", day, e)
            else:
                if csv is not None:
                    return csv
        if day in daily:
            return download.download_day(daily[day], raw_dir, day)
        return None

    # Sliding window: at most `workers` downloads in flight, so raw CSVs can't pile up while the
    # main thread cleans; a new day starts only when an earlier one has been handled.
    queue = iter(todo)
    pool = ThreadPoolExecutor(max_workers=workers)
    running: dict[Future, date] = {}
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
                    csv = None
                else:
                    if csv is None:
                        logger.warning(
                            "not available: %s: not on the dataset page or in the archive", day
                        )
                        report.missing.append(day.isoformat())
                    else:
                        got(day, csv)
                for next_day in itertools.islice(queue, 1):
                    running[pool.submit(fetch, next_day)] = next_day
    except BaseException:
        download.stop_downloads.set()  # running downloads stop at their next chunk
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        download.stop_downloads.clear()

    ingester.finish(not keep_raw)  # "end": clean now, in download order
    report.missing.sort()
    report.downloaded.sort()
    report.written.sort()
    return report


def fetch_weather(
    station: str,
    first_year: int,
    raw_dir: Path,
    out_dir: Path,
    ingest: str = "each",
    force: bool = False,
) -> Report:
    """Download the hourly files of a station covering first_year until now into raw_dir (only
    files that changed on the server) and clean them into out_dir."""
    report = Report()
    ingester = _Ingester(ingest, weather.ingest, out_dir, report)
    files = download.hourly_files(download.station_files(station), station, first_year)
    if not files:
        report.missing.append(f"no hourly files for station {station}")
    for name, url in sorted(files.items()):
        csv = raw_dir / name
        if force:
            csv.with_name(csv.name + ".etag").unlink(missing_ok=True)
        parquet = out_dir / weather.output_name(csv)
        if download.download_if_changed(url, csv):
            report.downloaded.append(csv)
            logger.info("downloaded %s", csv)
            ingester.add(csv)
        elif not parquet.exists() and ingest != "none":
            ingester.add(csv)  # unchanged on the server, but not cleaned yet
        else:
            report.skipped.append(name)
    ingester.finish()
    return report
