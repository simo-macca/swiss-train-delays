"""Shared test data: the sample files, the days the fake sources know, and small helpers.

Imported by the tests as `from samples import ...` (pytest puts tests/ on the import path).
What each test journey in the train sample covers: tests/fixtures/README.md.
"""

import logging
import shutil
from collections.abc import Iterable
from datetime import date
from pathlib import Path

import pytest

from swiss_train_delays import download

FIXTURES = Path(__file__).parent / "fixtures"
TRAINS_SAMPLE = FIXTURES / "trains_sample.csv"  # mostly operating day 24.11.2026
WEATHER_SAMPLE = FIXTURES / "weather_sample.csv"  # station SMA, 3 hours on 24.11.2026
STOPS_SAMPLE = FIXTURES / "stops_sample.csv"  # the stops of the train sample, one without place
META_STATIONS_SAMPLE = FIXTURES / "meta_stations_sample.csv"  # KLO, LAE, SMA, UEB
META_INVENTORY_SAMPLE = FIXTURES / "meta_inventory_sample.csv"  # what those four measure

# Days of the fake train sources (fakes.FakeTrainSource): where each one can be found
RECENT = date(2026, 11, 24)  # on the dataset page; November isn't archived
ARCHIVED = date(2026, 10, 15)  # in the October archive
NOT_ARCHIVED = date(2026, 9, 1)  # neither on the page nor in an archive


def write_train_day(folder: Path, day: date) -> Path:
    """The train sample as the raw CSV of `day` in folder (`<day>_istdaten.csv`)."""
    folder.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy(TRAINS_SAMPLE, folder / download.train_file_name(day)))


def write_station_weather(folder: Path, station: str) -> Path:
    """The weather sample as the hourly file of another station (`ogd-smn_<station>_h_recent.csv`),
    with that station in every row: the same values, so a test can tell them apart only by the
    station column."""
    folder.mkdir(parents=True, exist_ok=True)
    text = WEATHER_SAMPLE.read_text(encoding="windows-1252")
    path = folder / f"ogd-smn_{station.lower()}_h_recent.csv"
    path.write_text(text.replace("\nSMA;", f"\n{station.upper()};"), encoding="windows-1252")
    return path


def write_station_meta(folder: Path) -> None:
    """The MeteoSwiss station list and inventory samples under their real names in folder."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(META_STATIONS_SAMPLE, folder / "ogd-smn_meta_stations.csv")
    shutil.copy(META_INVENTORY_SAMPLE, folder / "ogd-smn_meta_datainventory.csv")


def names(paths: Iterable[Path]) -> list[str]:
    """File names only, e.g. of `report.written`."""
    return [p.name for p in paths]


def warning_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The text of every WARNING logged during the test."""
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def info_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The text of every INFO message logged during the test (the package level must be INFO or
    lower, e.g. through a CLI run or debug_logs)."""
    return [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]


def debug_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The text of every DEBUG message logged during the test (needs debug_logs or -v)."""
    return [r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG]
