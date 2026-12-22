"""Pick the weather stations of each stop: the nearest ones that measure each kind of value.

Output: data/processed/stations/stop_stations.parquet, one row per stop of the train data, kind
of value (`weather.GROUPS`: precipitation, temperature, pressure, wind, foehn, snow, radiation,
soil) and rank: `stop_id`, `group`, `rank` (1 the nearest, 2 the next as its fallback, up to
STATIONS_PER_GROUP), `station` (MeteoSwiss abbreviation, upper case), `distance_km` and
`height_diff_m` (station minus stop). The weather join reads it through
`joined.NearestStation`; `swiss-train-delays download weather` downloads the stations it names.

Inputs:

- the stops of the cleaned train days (`stop_id` of data/processed/trains/<day>.parquet);
- their coordinates and height: data/processed/stops/service_points.parquet (`stops.py`);
- the MeteoSwiss station list `ogd-smn_meta_stations.csv` (LV95 coordinates, height) and data
  inventory `ogd-smn_meta_datainventory.csv` (per station and parameter: measured since, until),
  both small Windows-1252 CSVs in data/raw/weather, read as they are.

How a station is picked for a stop and a group, and why:

1. The station measures the group's key parameter (`weather.GROUPS`), since the first train day
   or earlier and still today (no end date): a station that starts later would leave the first
   months empty, one that stopped has no current weather. Many stations measure only some
   groups (Uetliberg only sunshine), hence a station per group.
2. Its height is within MAX_HEIGHT_DIFF_M of the stop's: a hilltop station measures stronger
   wind and different rain and temperature than the valley line below it. 250 m keeps
   Zürich / Fluntern (604 m) for central Zurich (about 400 m) and leaves out Lägern (845 m)
   and Uetliberg (854 m) for the stops below them. A stop without a height skips this check.
3. Of those, the nearest by straight-line distance in LV95 (metres east and north). A stop
   without coordinates gets no station: its rows keep empty weather.
4. The next nearest of those is kept as a fallback (rank 2): when the nearest station has no
   value of the group in an hour (an outage), the join takes that hour from the fallback.
   One fallback per group: it is usually within about 15 km, while a second one would often
   be 30 km or more away (far more for snow, foehn and soil, which few stations measure), for
   hours when two neighbouring stations fail together.
"""

import logging
from datetime import date, datetime, time
from pathlib import Path

import polars as pl

from swiss_train_delays import joined, stops, trains, weather
from swiss_train_delays.common import PROCESSED_DIR, RAW_DIR, find_files, write_parquet
from swiss_train_delays.download import FIRST_V2_DAY

logger = logging.getLogger(__name__)

OUT_DIR = PROCESSED_DIR / "stations"
OUT_NAME = "stop_stations.parquet"
META_DIR = RAW_DIR / "weather"  # downloaded next to the hourly station files
META_STATIONS = "ogd-smn_meta_stations.csv"
META_INVENTORY = "ogd-smn_meta_datainventory.csv"
MAX_HEIGHT_DIFF_M = 250.0  # station and stop at most this far apart in height (see above)
STATIONS_PER_GROUP = 2  # the nearest and one fallback (see above)
META_ENCODING = "windows-1252"  # like the hourly files
INVENTORY_TIME_FORMAT = "%d.%m.%Y %H:%M"
DEFAULT_STATION = joined.DEFAULT_STATION  # always downloaded: the single-station join uses it


class MissingInput(FileNotFoundError):
    """An input is missing: no cleaned train days, no stop coordinates or no station list."""


def read_stations(path: str | Path) -> pl.DataFrame:
    """The station list: `station`, `station_name`, `lv95_east_m`, `lv95_north_m`, `height_m`."""
    return pl.read_csv(path, separator=";", encoding=META_ENCODING, infer_schema=False).select(
        pl.col("station_abbr").str.to_uppercase().alias("station"),
        pl.col("station_name"),
        pl.col("station_coordinates_lv95_east").cast(pl.Float64).alias("lv95_east_m"),
        pl.col("station_coordinates_lv95_north").cast(pl.Float64).alias("lv95_north_m"),
        pl.col("station_height_masl").cast(pl.Float64).alias("height_m"),
    )


def measured_groups(inventory_path: str | Path, first_day: date = FIRST_V2_DAY) -> pl.DataFrame:
    """(`station`, `group`) for every group whose key parameter a station has measured since
    first_day or earlier and still measures (no `data_till`)."""
    keys = {key: group for group, (key, _) in weather.GROUPS.items()}
    since = pl.col("data_since").str.strptime(pl.Datetime("us"), INVENTORY_TIME_FORMAT)
    inventory = pl.read_csv(
        inventory_path, separator=";", encoding=META_ENCODING, infer_schema=False
    )
    return (
        inventory.filter(
            pl.col("parameter_shortname").is_in(list(keys)),
            pl.col("data_till").is_null(),
            since <= datetime.combine(first_day, time()),
        )
        .select(
            pl.col("station_abbr").str.to_uppercase().alias("station"),
            pl.col("parameter_shortname").replace_strict(keys).alias("group"),
        )
        .unique()
    )


def nearest(
    stop_points: pl.DataFrame,
    station_list: pl.DataFrame,
    measured: pl.DataFrame,
    max_height_diff_m: float = MAX_HEIGHT_DIFF_M,
    count: int = STATIONS_PER_GROUP,
) -> pl.DataFrame:
    """For each stop (`stop_id`, `lv95_east_m`, `lv95_north_m`, `height_m`) and group, the
    `count` nearest stations that measure the group within the height limit, ranked from 1
    (see the module docstring).

    Stops without coordinates get no rows; a group with fewer stations within the limit gets
    fewer ranks (none if no station measures it). Ties in distance go to the station
    abbreviation first in order.
    """
    candidates = station_list.join(measured, on="station").select(
        "station",
        "group",
        pl.col("lv95_east_m").alias("_east"),
        pl.col("lv95_north_m").alias("_north"),
        pl.col("height_m").alias("_height"),
    )
    located = stop_points.filter(
        pl.col("lv95_east_m").is_not_null() & pl.col("lv95_north_m").is_not_null()
    ).select("stop_id", "lv95_east_m", "lv95_north_m", "height_m")
    distance_m = (
        (pl.col("lv95_east_m") - pl.col("_east")) ** 2
        + (pl.col("lv95_north_m") - pl.col("_north")) ** 2
    ).sqrt()
    height_diff = pl.col("_height") - pl.col("height_m")
    return (
        located.join(candidates, how="cross")
        .with_columns(distance_km=distance_m / 1000, height_diff_m=height_diff)
        .filter(pl.col("height_m").is_null() | (height_diff.abs() <= max_height_diff_m))
        .sort("stop_id", "group", "distance_km", "station")
        .with_columns(rank=pl.int_range(1, pl.len() + 1, dtype=pl.UInt8).over("stop_id", "group"))
        .filter(pl.col("rank") <= count)
        .select("stop_id", "group", "rank", "station", "distance_km", "height_diff_m")
    )


def train_stop_ids(trains_dir: str | Path) -> pl.DataFrame:
    """The distinct `stop_id`s of every cleaned train day in trains_dir."""
    days = find_files(trains_dir, trains.is_staged_day, "<YYYY-MM-DD>.parquet")
    return (
        pl.scan_parquet(days)
        .select(pl.col("stop_id").drop_nulls().unique())
        .collect()
        .sort("stop_id")
    )


def build(
    trains_dir: str | Path = trains.OUT_DIR,
    stops_dir: str | Path = stops.OUT_DIR,
    meta_dir: str | Path = META_DIR,
    out_dir: str | Path = OUT_DIR,
) -> Path:
    """Pick the stations of every stop in the cleaned train days and write stop_stations.parquet.

    Raises MissingInput (before writing) when an input is missing. Stops of the train data that
    the service-point list doesn't have are logged as a warning (their rows get no weather).
    """
    logger.info("picking the nearest weather stations of every stop")
    try:
        stop_ids = train_stop_ids(trains_dir)
        stop_points = pl.read_parquet(Path(stops_dir) / stops.OUT_NAME)
        station_list = read_stations(Path(meta_dir) / META_STATIONS)
        measured = measured_groups(Path(meta_dir) / META_INVENTORY)
    except FileNotFoundError as e:
        raise MissingInput(str(e)) from e
    wanted = stop_ids.join(stop_points, on="stop_id", how="left")
    unknown = wanted.filter(pl.col("lv95_east_m").is_null())["stop_id"].to_list()
    if unknown:
        logger.warning("no coordinates for %d stops (no weather): %s", len(unknown), unknown)
    picked = nearest(wanted, station_list, measured)
    first = picked.filter(pl.col("rank") == 1)["station"].unique()
    logger.debug(
        "%d stops, %d nearest stations and %d more as fallbacks: %s",
        stop_ids.height,
        first.len(),
        picked["station"].n_unique() - first.len(),
        ", ".join(sorted(picked["station"].unique())),
    )
    return write_parquet(picked, Path(out_dir) / OUT_NAME)


def needed(path: str | Path) -> list[str]:
    """The stations a stop_stations.parquet names (fallbacks included), plus DEFAULT_STATION,
    sorted."""
    picked = pl.read_parquet(path)["station"].unique().to_list()
    return sorted({*picked, DEFAULT_STATION})
