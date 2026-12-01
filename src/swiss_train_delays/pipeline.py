"""Download raw files and clean them into Parquet with the existing ingest functions.

Ingest modes (`ingest`):

- "each": clean every file right after it is downloaded (default). The train CSV is then
  removed once its Parquet exists (unless `keep_raw`), so a long history needs only one raw day
  on disk at a time.
- "end": download everything first, then clean all files.
- "none": only download.

A train day is skipped when its Parquet already exists (or, without ingest, its CSV), unless
`force` is set; a day that is neither on the dataset page nor in the archive is reported as
missing, and the run continues.
"""

import http.client
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from swiss_train_delays import download, trains, weather

INGEST_MODES = ("each", "end", "none")
# Download failures that make one file unavailable without stopping the run (HTTPError and
# URLError are OSErrors). Local write errors are download.LocalWriteError and stop the run.
NETWORK_ERRORS = (download.DownloadError, OSError, http.client.HTTPException)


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
) -> Report:
    """Download the train days start..end (recent days from the dataset page, older ones from
    the monthly archive) into raw_dir and clean them into out_dir."""
    report = Report()
    ingester = _Ingester(ingest, trains.ingest, out_dir, report)

    def done(day: date) -> bool:
        """Nothing left to do: the Parquet exists, or without ingest the CSV does."""
        csv = raw_dir / download.train_file_name(day)
        return csv.exists() if ingest == "none" else (out_dir / trains.output_name(csv)).exists()

    todo = [d for d in days_between(start, end) if force or not done(d)]
    report.skipped += [d.isoformat() for d in days_between(start, end) if d not in todo]

    def got(day: date, csv: Path) -> None:
        report.downloaded.append(csv)
        print(f"downloaded {csv}")
        ingester.add(csv, not keep_raw)

    # Days whose CSV is already in raw_dir only need the ingest
    for day in [d for d in todo if (raw_dir / download.train_file_name(d)).exists() and not force]:
        todo.remove(day)
        ingester.add(raw_dir / download.train_file_name(day), not keep_raw)

    daily: dict[date, str] = {}
    if todo:
        try:
            daily = download.list_daily_files()
        except NETWORK_ERRORS as e:  # the archive days can still be fetched
            print(f"dataset page not available, trying the archive only: {e}")
    for day in [d for d in todo if d in daily]:
        try:
            csv = download.download_day(daily[day], raw_dir, day)
        except NETWORK_ERRORS as e:
            print(f"not available: {day}: {e}")
            report.missing.append(day.isoformat())
            continue
        got(day, csv)  # errors while cleaning (e.g. disk full) stop the run

    by_month: dict[tuple[int, int], list[date]] = {}
    for day in [d for d in todo if d not in daily]:
        by_month.setdefault((day.year, day.month), []).append(day)
    for (year, month), days in sorted(by_month.items()):
        handled: set[date] = set()
        extracted = download.iter_archive_days(year, month, days, raw_dir)
        try:
            while True:
                try:  # only the download is guarded; cleaning errors stop the run
                    day, csv = next(extracted)
                except StopIteration:
                    break
                except NETWORK_ERRORS as e:
                    print(f"not available: {e}")
                    report.missing += [d.isoformat() for d in days if d not in handled]
                    break
                handled.add(day)
                if csv is None:
                    report.missing.append(day.isoformat())
                else:
                    got(day, csv)
        finally:
            extracted.close()  # closes the archive also when cleaning fails

    ingester.finish(not keep_raw)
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
            print(f"downloaded {csv}")
            ingester.add(csv)
        elif not parquet.exists() and ingest != "none":
            ingester.add(csv)  # unchanged on the server, but not cleaned yet
        else:
            report.skipped.append(name)
    ingester.finish()
    return report
