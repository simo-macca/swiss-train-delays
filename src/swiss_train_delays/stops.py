"""Clean the service-point list of opentransportdata.swiss: where each stop is.

Output: data/processed/stops/service_points.parquet, one row per stop: `stop_id` (the 7-digit
stop code, the same as `stop_id` in the train data), `stop_name`, `lv95_east_m`, `lv95_north_m`
(Swiss LV95 coordinates in metres) and `height_m` (metres above sea level). The weather join
uses it to find the weather stations nearest to each stop (see `swiss_train_delays.stations`).
Run it through the command line: `swiss-train-delays stops` (see `swiss_train_delays.cli`).

Steps (one CSV of about 27 MB with every Swiss service point valid today, read lazily):

1. Read every column as a string (UTF-8, `;`-separated) and check that the needed columns are
   there; the file has about 56 columns and only five are used, so other columns may change.
2. Cast the stop number to Int32 and the coordinates and height to Float64 (strict: a value
   that isn't a number fails instead of turning into null; empty fields become null). A height
   of 0 becomes null: about a quarter of the list has 0, which means "not recorded" (the lowest
   point of Switzerland is 193 m), and a stop at 0 m would find every weather station too high.
3. Rename to English and fail on a stop number that appears twice.

Today's list is used for the whole history: stops rarely move, and every stop in the train
data since 2025-07-13 was in it when this was written.
"""

import re
from pathlib import Path

import polars as pl

from swiss_train_delays.common import PROCESSED_DIR, find_files, write_parquet

OUT_DIR = PROCESSED_DIR / "stops"
OUT_NAME = "service_points.parquet"
# The file of the dataset service-point-v2 with the service points valid today
FILE_PATTERN = "actual-date-swiss-service-point.csv"  # shown in messages and the command help
SERVICE_POINT_FILE = re.compile(r"^actual-date-swiss-service-point\.csv$", re.IGNORECASE)
SUMMARY_CHECKS = ("without_coordinates",)  # stops worth a look (summary)

# Source column -> (output column, Polars type)
COLUMNS: dict[str, tuple[str, type[pl.DataType]]] = {
    "number": ("stop_id", pl.Int32),
    "designationOfficial": ("stop_name", pl.String),
    "lv95East": ("lv95_east_m", pl.Float64),
    "lv95North": ("lv95_north_m", pl.Float64),
    "height": ("height_m", pl.Float64),
}


def is_service_points_csv(name: str) -> bool:
    """The service-point list of today (`actual-date-swiss-service-point.csv`)."""
    return bool(SERVICE_POINT_FILE.match(name))


def read_service_points(path: str | Path) -> pl.LazyFrame:
    """Scan the CSV with every column as a string; fail if a needed column is missing."""
    raw = pl.scan_csv(path, separator=";", infer_schema=False)
    missing = [c for c in COLUMNS if c not in raw.collect_schema().names()]
    if missing:
        raise ValueError(f"{path}: needed columns missing: {missing}")
    return raw


def clean(raw: pl.LazyFrame) -> pl.DataFrame:
    """Cast, rename and sort by stop; fail on a stop number that appears twice."""
    df = (
        raw.select(
            # strict cast: a value that isn't a number fails instead of turning into null
            pl.col(source).cast(dtype).alias(name)
            for source, (name, dtype) in COLUMNS.items()
        )
        .filter(pl.col("stop_id").is_not_null())
        .with_columns(height_m=pl.when(pl.col("height_m") != 0).then("height_m"))
        .sort("stop_id")
        .collect()
    )
    duplicates = df.filter(pl.col("stop_id").is_duplicated())["stop_id"].unique().sort()
    if duplicates.len():
        raise ValueError(f"stop numbers listed twice: {duplicates.to_list()}")
    return df


def ingest(
    csv_path: str | Path, out_dir: str | Path = OUT_DIR, staged_dir: str | Path | None = None
) -> Path:
    """Clean the service-point CSV into `service_points.parquet` in out_dir.

    `staged_dir` is accepted for the same interface as `trains` and ignored: the cleaned file
    is small and the raw file is kept.
    """
    return write_parquet(clean(read_service_points(csv_path)), Path(out_dir) / OUT_NAME)


def ingest_all(
    raw_dir: str | Path, out_dir: str | Path = OUT_DIR, staged_dir: str | Path | None = None
) -> list[Path]:
    """Clean the service-point CSV in raw_dir (e.g. data/raw/stops).

    `staged_dir` is ignored (see `ingest`).
    """
    return [
        ingest(csv, out_dir) for csv in find_files(raw_dir, is_service_points_csv, FILE_PATTERN)
    ]


def summary(parquet_paths: list[Path]) -> pl.DataFrame:
    """One row per file: stops, stops without coordinates, the lowest and highest stop."""
    return pl.concat(
        pl.scan_parquet(p).select(
            pl.lit(p.name).alias("file"),
            pl.len().alias("stops"),
            (pl.col("lv95_east_m").is_null() | pl.col("lv95_north_m").is_null())
            .sum()
            .alias("without_coordinates"),
            pl.col("height_m").min().alias("lowest_m"),
            pl.col("height_m").max().alias("highest_m"),
        )
        for p in parquet_paths
    ).collect()
