"""Join every cleaned train row with the weather of the hour of its scheduled time.

Output: data/processed/joined/<day>.parquet, one file per train day: every column of
data/processed/trains/<day>.parquet, then one station column per kind of value
(`weather_station_precipitation`, `weather_station_temperature`, ...: `weather.GROUPS`),
`weather_hour`, `has_weather` and the weather parameters of data/processed/weather (English
names with units, e.g. `precipitation_sum_mm`). This is the table to read for analysis and the
model. The command line runs it after every download or cleaning that wrote files, or on its
own: `swiss-train-delays join` (see `swiss_train_delays.cli`).

How a row finds its weather, and why:

1. Its hour: the scheduled arrival, or the scheduled departure at the first stop of a journey
   (no arrival there), truncated to the hour (UTC). Scheduled, not actual: a prediction made in
   advance knows only the scheduled time, so the actual time would leak the answer. A weather
   row covers interval_start <= t < interval_end and the intervals are whole hours, so that is
   an equality join on `weather_hour = interval_start`. Rows without any scheduled time
   (clock-change hours) get no hour and no weather.
2. Its stations: a StationRule gives each row, per kind of value (group), its candidate
   stations in order (`candidate_column`), because many stations measure only some groups.
   NearestStation (option C, the command line's default) gives each stop the nearest station
   that measures the group and the next nearest as a fallback (`swiss_train_delays.stations`);
   SingleStation (option A) gives every row one station for everything, e.g. Zürich /
   Fluntern. A regional summary (option B) would be another rule.
3. Per group, one left join per candidate on (its station, `weather_hour`); the row takes the
   group's values from the first candidate with any value of the group in that hour, so all
   values of a group come from one station, and `weather_station_<group>` names it (the first
   candidate when none has a value). The fallback covers a station's outage; the values of an
   hour can therefore come from different stations on different rows of one stop. Every train
   row stays, exactly once (at most one weather row per station and hour is enforced).
   `has_weather` says whether the row got any weather value (at least one parameter of any
   group; an hour a station recorded as all empty counts as no weather for that group). Rows
   without keep empty weather: rows without a scheduled time (never joinable), hours
   MeteoSwiss hasn't published yet at any candidate (a later run fills them) and hours missing
   at every candidate (never filled). Each run logs the days with such rows; `summary` counts
   them.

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
SUMMARY_CHECKS = ("without_time", "weather_missing")  # days worth a look (summary)
DEFAULT_STATION = "SMA"  # Zürich / Fluntern: the station of SingleStation by default
# One column per group: the station that group's values come from
STATION_COLUMNS = tuple(f"weather_station_{group}" for group in weather.GROUPS)
MAIN_STATION_COLUMN = "weather_station_precipitation"  # names the cause of missing weather
PARAMETER_COLUMNS = tuple(name for name, _ in weather.PARAMETERS.values())  # added by the join
ADDED_COLUMNS = (*STATION_COLUMNS, "weather_hour", "has_weather", *PARAMETER_COLUMNS)
# Cleaned weather files: <station>_h_<period>.parquet, e.g. sma_h_recent.parquet
WEATHER_FILE = re.compile(r"^[a-z0-9]+_h_.+\.parquet$", re.IGNORECASE)


class MissingInput(FileNotFoundError):
    """An input of the join is missing (no cleaned train days, no weather, or no weather of a
    station the rule needs). Raised before anything is written."""


CANDIDATE_COLUMN = "_station_{}_{}"  # group, rank: also built in NearestStation.assign


def candidate_column(group: str, rank: int) -> str:
    """The temporary column with a row's rank-th candidate station for group (1: first choice)."""
    return CANDIDATE_COLUMN.format(group, rank)


class StationRule(Protocol):
    """Which weather stations each train row may take each group of its weather from, in
    order: the join takes each hour from the first one with a value."""

    @property
    def stations(self) -> list[str]:
        """The stations whose hourly weather the rule needs (MeteoSwiss abbreviations)."""
        ...

    @property
    def depth(self) -> int:
        """How many candidates per group the rule gives (1: no fallback)."""
        ...

    def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
        """The rows with `candidate_column(group, rank)` added for every group and rank from 1
        to depth (null: no station)."""
        ...


@dataclass(frozen=True)
class SingleStation:
    """Option A: every row takes all its weather from one station."""

    station: str = DEFAULT_STATION

    @property
    def stations(self) -> list[str]:
        return [self.station.upper()]

    @property
    def depth(self) -> int:
        return 1

    def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
        return rows.with_columns(
            pl.lit(self.station.upper()).alias(candidate_column(g, 1)) for g in weather.GROUPS
        )


@dataclass(frozen=True)
class NearestStation:
    """Option C: each stop takes each group from the stations `stations.build` picked for it,
    nearest first (one row per `stop_id`, `group` and `rank` with its `station`). A stop or
    group without a pick gets no station, so empty weather."""

    picked: pl.DataFrame

    @classmethod
    def from_file(cls, path: str | Path) -> NearestStation:
        """The picks of a stop_stations.parquet (`swiss_train_delays.stations`)."""
        return cls(pl.read_parquet(path).select("stop_id", "group", "rank", "station"))

    @property
    def stations(self) -> list[str]:
        return sorted(self.picked["station"].unique())

    @property
    def depth(self) -> int:
        return max(self.picked["rank"].cast(pl.Int64).to_list(), default=1)

    def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
        named = self.picked.with_columns(
            pl.format(CANDIDATE_COLUMN, "group", "rank").alias("candidate")
        )
        wide = named.pivot(on="candidate", index="stop_id", values="station")
        columns = [candidate_column(g, r) for g in weather.GROUPS for r in range(1, self.depth + 1)]
        missing = pl.lit(None, pl.String)
        wide = wide.lazy().select(
            "stop_id", *[pl.col(c) if c in wide.columns else missing.alias(c) for c in columns]
        )
        return rows.join(wide, on="stop_id", how="left", validate="m:1", maintain_order="left")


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
    """One row per station and hour: `weather_station`, `weather_hour`, `has_weather` (any
    parameter) and the parameters.

    Reads every cleaned weather file in weather_dir, all stations (a few MB per station and
    year). Where two files cover the same hour (the current-year file and the history decade
    around a new year), the current-year (`recent`) file wins: it holds the latest corrections.
    """
    paths = find_files(weather_dir, is_weather_parquet, "<station>_h_<period>.parquet")
    frames = [
        pl.scan_parquet(p).select(
            pl.col("station").alias("weather_station"),
            pl.col("interval_start").alias("weather_hour"),
            pl.any_horizontal(pl.col(PARAMETER_COLUMNS).is_not_null()).alias("has_weather"),
            *PARAMETER_COLUMNS,
            pl.lit(0 if "_h_recent" in p.name else 1).alias("_priority"),
        )
        for p in paths
    ]
    return (
        pl.concat(frames)
        .sort("weather_station", "weather_hour", "_priority")
        .unique(subset=["weather_station", "weather_hour"], keep="first", maintain_order=True)
        .drop("_priority")
    )


def stations_in(hourly: pl.LazyFrame) -> set[str]:
    """The stations that have any weather in `hourly`."""
    return set(hourly.select(pl.col("weather_station").unique()).collect().to_series())


def stations_without_weather(
    stations: list[str] | set[str], available: set[str], weather_dir: Path
) -> str | None:
    """The error message if a station has no weather at all (not downloaded), else None: its
    rows would silently get empty weather otherwise."""
    missing = sorted(s for s in stations if s not in available)
    if not missing:
        return None
    return (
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

    Raises ValueError if the rule gives a row a station without any weather (`available`: the
    stations in `hourly`, worked out here if not given; weather_dir only names the folder in the
    message).
    A row the rule leaves without a station (null) gets empty weather for that group, like an
    hour not published yet; a row without any weather is counted under `weather_missing`.
    """
    train_columns = pl.scan_parquet(trains_path).collect_schema().names()
    rows = rule.assign(pl.scan_parquet(trains_path)).with_columns(train_hour())
    if available is None:
        available = stations_in(hourly)
    ranks = range(1, rule.depth + 1)
    candidates = [candidate_column(g, r) for g in weather.GROUPS for r in ranks]
    assigned = (
        rows.select(pl.concat_list(candidates).explode().drop_nulls().unique())
        .collect()
        .to_series()
    )
    if error := stations_without_weather(set(assigned), available, weather_dir):
        raise ValueError(f"the station rule gave rows a station without weather: {error}")
    # Only the day's hours and stations: each group joins the weather again, and the weather of
    # every station and year is far larger than one day (519 days before the fallback: 21 s
    # instead of 3 min)
    first, last = (
        rows.select(
            pl.col("weather_hour").min().alias("first"), pl.col("weather_hour").max().alias("last")
        )
        .collect()
        .row(0)
    )
    hourly = hourly.filter(
        pl.col("weather_hour").is_between(first, last),
        pl.col("weather_station").is_in(assigned.to_list()),
    )
    for group in weather.GROUPS:
        rows = _join_group(rows, hourly, group, ranks)
    has_any = pl.any_horizontal(f"_has_{group}" for group in weather.GROUPS).fill_null(False)
    return rows.with_columns(has_weather=has_any).select(*train_columns, *ADDED_COLUMNS)


def _join_group(rows: pl.LazyFrame, hourly: pl.LazyFrame, group: str, ranks: range) -> pl.LazyFrame:
    """Add group's values to rows: each candidate's hour joined under a suffix, then the values
    of the first candidate that has any (see the module docstring, item 3)."""
    columns = weather.group_columns(group)
    for rank in ranks:
        values = hourly.select(
            pl.col("weather_station").alias(candidate_column(group, rank)),
            "weather_hour",
            pl.any_horizontal(pl.col(columns).is_not_null()).alias(f"_has_{group}_{rank}"),
            *[pl.col(c).alias(f"{c}__{rank}") for c in columns],
        )
        rows = rows.join(
            values,
            on=[candidate_column(group, rank), "weather_hour"],
            how="left",
            validate="m:1",
            maintain_order="left",
        )
    has = [pl.col(f"_has_{group}_{rank}").fill_null(False) for rank in ranks]
    stations = [pl.col(candidate_column(group, r)) for r in ranks]
    return rows.with_columns(
        # no candidate with a value: still name the first, so the cause can be logged
        _first_with_values(has, stations, stations[0]).alias(f"weather_station_{group}"),
        pl.any_horizontal(has).alias(f"_has_{group}"),
        *[_first_with_values(has, [pl.col(f"{c}__{r}") for r in ranks]).alias(c) for c in columns],
    )


def _first_with_values(
    has: list[pl.Expr], values: list[pl.Expr], otherwise: pl.Expr | None = None
) -> pl.Expr:
    """values[i] of the first i whose has[i] is true, else otherwise (null if not given)."""
    chosen = pl.when(has[0]).then(values[0])
    for flag, value in zip(has[1:], values[1:], strict=True):
        chosen = chosen.when(flag).then(value)
    return chosen.otherwise(pl.lit(None) if otherwise is None else otherwise)


def join_all(
    trains_dir: str | Path = TRAINS_DIR,
    weather_dir: str | Path = WEATHER_DIR,
    out_dir: str | Path = OUT_DIR,
    rule: StationRule | None = None,
) -> list[Path]:
    """Join every cleaned train day in trains_dir, in date order; returns the files written.

    Raises MissingInput (before writing anything) when an input is missing.
    """
    rule = rule or SingleStation()
    weather_dir = Path(weather_dir)
    try:  # every input is checked before anything is written
        days = find_files(trains_dir, trains.is_staged_day, "<YYYY-MM-DD>.parquet")
        hourly = hourly_weather(weather_dir).collect().lazy()  # read once, reused for every day
    except FileNotFoundError as e:
        raise MissingInput(str(e)) from e
    available = stations_in(hourly)
    if error := stations_without_weather(rule.stations, available, weather_dir):
        raise MissingInput(error)
    logger.info(
        "joining %d train days with the weather of %d stations", len(days), len(rule.stations)
    )
    _remove_stale_days(Path(out_dir), {output_name(day) for day in days})
    written = [
        write_parquet(
            join_day(day, hourly, rule, weather_dir, available), Path(out_dir) / output_name(day)
        )
        for day in days
    ]
    _log_days_without_weather(written, _last_hours(hourly))
    return written


def _last_hours(hourly: pl.LazyFrame) -> pl.LazyFrame:
    """The last hour with weather of each station: what MeteoSwiss has published so far."""
    published = hourly.filter(pl.col("has_weather"))
    return published.group_by("weather_station").agg(pl.col("weather_hour").max().alias("_last"))


def _log_days_without_weather(paths: list[Path], last_hours: pl.LazyFrame) -> None:
    """Log each day with rows that have a scheduled time but no weather, by cause: an hour after
    the last published hour of the row's precipitation station (a later run fills it), a gap in
    that station's history (never filled), or a row the station rule gave no such station.
    Only the first candidate is looked at: a gap there whose fallback hasn't published the hour
    yet is logged as a gap, although a later run may fill it from the fallback."""
    no_weather = pl.col("weather_hour").is_not_null() & ~pl.col("has_weather")
    has_station = pl.col("weather_station").is_not_null()
    after_last = pl.col("_last").is_null() | (pl.col("weather_hour") > pl.col("_last"))
    for path in paths:
        waiting, gap, no_station = (
            pl.scan_parquet(path)
            .select(
                pl.col(MAIN_STATION_COLUMN).alias("weather_station"), "weather_hour", "has_weather"
            )
            .join(last_hours, on="weather_station", how="left")
            .select(
                (no_weather & has_station & after_last).sum().alias("waiting"),
                (no_weather & has_station & ~after_last).sum().alias("gap"),
                (no_weather & ~has_station).sum().alias("no_station"),
            )
            .collect()
            .row(0)
        )
        if waiting:
            logger.info("%s: %d rows wait for weather not published yet", path.stem, waiting)
        if gap:
            logger.info("%s: %d rows have no weather for their hour (a gap)", path.stem, gap)
        if no_station:
            logger.info("%s: %d rows have no weather station", path.stem, no_station)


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
    hours), rows with a time but no weather (not published yet, a gap at the station, or no
    station), and how many stations were used (any group)."""
    return pl.concat(
        pl.scan_parquet(p).select(
            pl.lit(p.name).alias("file"),
            pl.len().alias("rows"),
            pl.col("has_weather").sum().alias("with_weather"),
            pl.col("weather_hour").is_null().sum().alias("without_time"),
            (pl.col("weather_hour").is_not_null() & ~pl.col("has_weather"))
            .sum()
            .alias("weather_missing"),
            pl.concat_list(STATION_COLUMNS).explode().drop_nulls().n_unique().alias("stations"),
        )
        for p in parquet_paths
    ).collect()
