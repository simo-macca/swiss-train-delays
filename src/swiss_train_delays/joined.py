"""Join every cleaned train row with the weather of the hour of its scheduled time.

Output: data/processed/joined/<day>.parquet, one file per train day: every column of
data/processed/trains/<day>.parquet, then `weather_station`, `weather_hour` and the weather
parameters of data/processed/weather (English names with units, e.g. `precipitation_sum_mm`).
Run it through the command line: `swiss-train-delays join` (see `swiss_train_delays.cli`).

How a row finds its weather (why: NOTES.md):

1. Its hour: the scheduled arrival, or the scheduled departure at the first stop of a journey
   (no arrival there), truncated to the hour (UTC). A weather row covers interval_start <= t <
   interval_end and the intervals are whole hours, so that is an equality join on
   `weather_hour = interval_start`. Rows without any scheduled time (clock-change hours) get no
   hour and no weather.
2. Its station: a StationRule adds `weather_station`. Today every row gets one station
   (SingleStation, option A). A regional summary of several stations (option B) or the nearest
   station of each stop (option C) are other rules, together with the weather they need; the
   join itself doesn't change.
3. A left join on (`weather_station`, `weather_hour`): every train row stays, exactly once
   (at most one weather row per station and hour is enforced). Hours that MeteoSwiss hasn't
   published yet keep empty weather; `summary` counts them.

Days are joined one after another, so memory use stays that of one day. A rerun rebuilds every
day, because the current-year weather file changes daily, and removes joined days whose train
day no longer exists.
"""

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import polars as pl

from swiss_train_delays import trains, weather
from swiss_train_delays.common import PROCESSED_DIR, find_files, write_parquet

logger = logging.getLogger(__name__)

OUT_DIR = PROCESSED_DIR / "joined"
TRAINS_DIR = trains.OUT_DIR
WEATHER_DIR = weather.OUT_DIR
DEFAULT_STATION = "SMA"  # Zürich / Fluntern, the only station so far (NOTES.md, Q5)
KEY_COLUMNS = ["weather_station", "weather_hour"]
PARAMETER_COLUMNS = [name for name, _ in weather.PARAMETERS.values()]  # added by the join
# Cleaned weather files: <station>_h_<period>.parquet, e.g. sma_h_recent.parquet
WEATHER_FILE = re.compile(r"^[a-z0-9]+_h_.+\.parquet$", re.IGNORECASE)


class StationRule(Protocol):
    """Which weather station each train row takes its weather from."""

    @property
    def stations(self) -> list[str]:
        """The stations whose hourly weather the rule needs (MeteoSwiss abbreviations)."""
        ...

    def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
        """The rows with a `weather_station` column added."""
        ...


@dataclass(frozen=True)
class SingleStation:
    """Option A: every row takes the weather of one station."""

    station: str = DEFAULT_STATION

    @property
    def stations(self) -> list[str]:
        return [self.station.upper()]

    def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
        return rows.with_columns(weather_station=pl.lit(self.station.upper()))


def is_weather_parquet(name: str) -> bool:
    """A cleaned hourly weather file (`<station>_h_<period>.parquet`)."""
    return WEATHER_FILE.match(name) is not None


def output_name(trains_path: Path) -> str:
    """A joined day keeps the file name of its train day (`<YYYY-MM-DD>.parquet`)."""
    return trains_path.name


def train_hour() -> pl.Expr:
    """The hour (UTC) whose weather a row gets: scheduled arrival, else scheduled departure."""
    return pl.coalesce("arr_scheduled", "dep_scheduled").dt.truncate("1h").alias("weather_hour")


def hourly_weather(weather_dir: str | Path) -> pl.LazyFrame:
    """One row per station and hour: `weather_station`, `weather_hour` and the parameters.

    Reads every cleaned weather file in weather_dir, all stations (a few MB per station and
    year). Where two files cover the same hour (the current-year file and the history decade
    around a new year), the current-year (`recent`) file wins: it holds the latest corrections.
    """
    paths = find_files(weather_dir, is_weather_parquet, "<station>_h_<period>.parquet")
    frames = [
        pl.scan_parquet(p).select(
            pl.col("station").alias("weather_station"),
            pl.col("interval_start").alias("weather_hour"),
            *PARAMETER_COLUMNS,
            pl.lit(0 if "_h_recent" in p.name else 1).alias("_priority"),
        )
        for p in paths
    ]
    return (
        pl.concat(frames)
        .sort("weather_station", "weather_hour", "_priority")
        .unique(subset=KEY_COLUMNS, keep="first", maintain_order=True)
        .drop("_priority")
    )


def stations_in(hourly: pl.LazyFrame) -> set[str]:
    """The stations that have any weather in `hourly`."""
    return set(hourly.select(pl.col("weather_station").unique()).collect().to_series())


def check_stations(stations: list[str] | set[str], available: set[str], weather_dir: Path) -> None:
    """Fail when a station has no weather at all (not downloaded): its rows would silently get
    empty weather otherwise."""
    missing = sorted(s for s in stations if s not in available)
    if missing:
        raise FileNotFoundError(
            f"no hourly weather for station {', '.join(missing)} in {weather_dir} "
            "(download it with: swiss-train-delays download weather --station ...)"
        )


def join_day(
    trains_path: str | Path,
    hourly: pl.LazyFrame,
    rule: StationRule,
    weather_dir: Path = WEATHER_DIR,
    available: set[str] | None = None,
) -> pl.LazyFrame:
    """One cleaned train day with the weather of each row's hour (see the module docstring).

    Fails if the rule gives a row a station without any weather (`available`: the stations in
    `hourly`, worked out here if not given; weather_dir only names the folder in the message).
    A row the rule leaves without a station (null) gets empty weather, like an hour not
    published yet, and is counted under `weather_missing`.
    """
    rows = rule.assign(pl.scan_parquet(trains_path)).with_columns(train_hour())
    if available is None:
        available = stations_in(hourly)
    assigned = rows.select(pl.col("weather_station").drop_nulls().unique()).collect().to_series()
    check_stations(set(assigned), available, weather_dir)
    return rows.join(hourly, on=KEY_COLUMNS, how="left", validate="m:1", maintain_order="left")


def join_all(
    trains_dir: str | Path = TRAINS_DIR,
    weather_dir: str | Path = WEATHER_DIR,
    out_dir: str | Path = OUT_DIR,
    rule: StationRule | None = None,
) -> list[Path]:
    """Join every cleaned train day in trains_dir, in date order; returns the files written."""
    rule = rule or SingleStation()
    weather_dir = Path(weather_dir)
    days = find_files(trains_dir, trains.is_staged_day, "<YYYY-MM-DD>.parquet")
    hourly = hourly_weather(weather_dir).collect().lazy()  # read once, reused for every day
    available = stations_in(hourly)
    check_stations(rule.stations, available, weather_dir)  # fail before writing anything
    logger.debug("joining %d train days with the weather of %s", len(days), rule.stations)
    _remove_stale_days(Path(out_dir), {output_name(day) for day in days})
    return [
        write_parquet(
            join_day(day, hourly, rule, weather_dir, available), Path(out_dir) / output_name(day)
        )
        for day in days
    ]


def _remove_stale_days(out_dir: Path, keep: set[str]) -> None:
    """Delete joined days whose train day is gone (e.g. removed after a rule change)."""
    if not out_dir.is_dir():
        return
    for path in out_dir.iterdir():
        if trains.is_staged_day(path.name) and path.name not in keep:
            logger.debug("removing %s: its train day no longer exists", path)
            path.unlink()


def summary(parquet_paths: list[Path]) -> pl.DataFrame:
    """One row per file: rows, rows with weather, rows without a scheduled time (clock-change
    hours), rows whose hour has no weather yet (not published), and the station(s) used."""
    has_weather = pl.any_horizontal(pl.col(PARAMETER_COLUMNS).is_not_null())
    return pl.concat(
        pl.scan_parquet(p).select(
            pl.lit(p.name).alias("file"),
            pl.len().alias("rows"),
            has_weather.sum().alias("with_weather"),
            pl.col("weather_hour").is_null().sum().alias("without_time"),
            (pl.col("weather_hour").is_not_null() & ~has_weather).sum().alias("weather_missing"),
            pl.col("weather_station").unique().sort().str.join(", ").alias("stations"),
        )
        for p in parquet_paths
    ).collect()
