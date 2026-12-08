"""Fakes for the tests: the data folders of a test and a fake train source.

The fixtures that create them (`dirs`, `train_source`) are in conftest.py.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import httpx
from samples import ARCHIVED, RECENT, write_train_day

from swiss_train_delays import download


@dataclass
class Dirs:
    """The data folders of one test, all inside tmp_path (not created yet)."""

    raw: Path
    out: Path
    staged: Path


@dataclass
class FakeTrainSource:
    """Stands in for the train sources of download.py; every 'download' writes the train sample.

    Set the fields before running the pipeline to describe what the servers have. Every call is
    recorded in `calls` as ("archive", day) or ("page", day), also the ones that fail.
    """

    archived_months: set[tuple[int, int]] = field(default_factory=lambda: {(2026, 10)})
    archived: set[date] = field(default_factory=lambda: {ARCHIVED})  # days inside those ZIPs
    on_page: set[date] = field(default_factory=lambda: {RECENT})  # days on the dataset page
    fail: dict[date, Exception] = field(default_factory=dict)  # page downloads that raise
    archive_error: Exception | None = None  # raised by every archive read, e.g. a damaged ZIP
    page_down: bool = False  # the list of daily files can't be fetched
    before: Callable[[str, date], None] | None = None  # runs first in each call (source, day)
    calls: list[tuple[str, date]] = field(default_factory=list)
    page_urls: list[str] = field(default_factory=list)  # the URL each page download got

    def downloads(self, source: str) -> list[date]:
        """The days asked from one source ("archive" or "page"), in call order."""
        return [day for s, day in self.calls if s == source]

    def list_daily_files(self) -> dict[date, str]:
        if self.page_down:
            raise httpx.ConnectError("connection refused")
        return {day: self.url(day) for day in self.on_page}

    @staticmethod
    def url(day: date) -> str:
        """The URL the fake dataset page lists for a day."""
        return f"https://x/{day}_istdaten.csv"

    def archive_day(self, day: date, out_dir: Path) -> Path | None:
        self._start("archive", day)
        if self.archive_error is not None:
            raise self.archive_error
        if (day.year, day.month) not in self.archived_months:
            raise download.NotArchived("HTTP 404")
        return write_train_day(out_dir, day) if day in self.archived else None

    def download_day(self, url: str, out_dir: Path, day: date) -> Path:
        self.page_urls.append(url)
        self._start("page", day)
        if day in self.fail:
            raise self.fail[day]
        return write_train_day(out_dir, day)

    def _start(self, source: str, day: date) -> None:
        self.calls.append((source, day))
        if self.before is not None:
            self.before(source, day)
