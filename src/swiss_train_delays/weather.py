"""Clean hourly MeteoSwiss station CSVs and write them as Parquet.

Usage:
    uv run python -m swiss_train_delays.weather data/raw/ogd-smn_sma_h_recent.csv
    uv run python -m swiss_train_delays.weather --all    # every ogd-smn_*_h_*.csv in data/raw/

Steps (the files are small, ~1 MB per station and year, so they are read in one go):

1. Read every column as a string (Windows-1252, `;`-separated) and check that the header is
   exactly the expected one, so a changed file format fails loudly instead of silently.
2. Cast each parameter to its documented type (`Integer` or `Float` in MeteoSwiss'
   ogd-smn_meta_parameters.csv); empty fields become null.
3. Parse `reference_timestamp` as UTC. It marks the end of the hour, so `interval_end` is the
   stamp and `interval_start` one hour earlier; a train time t belongs to the row with
   interval_start <= t < interval_end.
4. Rename the columns to English with the unit in the name, sort by station and time, and fail
   on duplicate hours.
"""

import argparse
from pathlib import Path

import polars as pl

TIMESTAMP_FORMAT = "%d.%m.%Y %H:%M"  # UTC, end of the hour

# MeteoSwiss parameter code -> (English column name with unit, Polars type).
# Names and units from ogd-smn_meta_parameters.csv; Int32 where the list says "Integer".
PARAMETERS: dict[str, tuple[str, type[pl.DataType]]] = {
    "tre200h0": ("air_temp_2m_mean_c", pl.Float64),
    "tre200hn": ("air_temp_2m_min_c", pl.Float64),
    "tre200hx": ("air_temp_2m_max_c", pl.Float64),
    "tre005h0": ("air_temp_5cm_mean_c", pl.Float64),
    "tre005hn": ("air_temp_5cm_min_c", pl.Float64),
    "ure200h0": ("rel_humidity_2m_mean_pct", pl.Float64),
    "pva200h0": ("vapour_pressure_2m_mean_hpa", pl.Float64),
    "tde200h0": ("dew_point_2m_mean_c", pl.Float64),
    "prestah0": ("pressure_station_qfe_mean_hpa", pl.Float64),
    "pp0qffh0": ("pressure_sea_level_qff_mean_hpa", pl.Float64),
    "pp0qnhh0": ("pressure_sea_level_qnh_mean_hpa", pl.Float64),
    "ppz700h0": ("geopotential_700hpa_mean_gpm", pl.Float64),
    "ppz850h0": ("geopotential_850hpa_mean_gpm", pl.Float64),
    "fkl010h1": ("gust_1s_max_ms", pl.Float64),
    "dkl010h0": ("wind_direction_mean_deg", pl.Int32),
    "fkl010h0": ("wind_speed_mean_ms", pl.Float64),
    "fu3010h0": ("wind_speed_mean_kmh", pl.Float64),
    "fu3010h1": ("gust_1s_max_kmh", pl.Float64),
    "fkl010h3": ("gust_3s_max_ms", pl.Float64),
    "fu3010h3": ("gust_3s_max_kmh", pl.Float64),
    "wcc006h0": ("foehn_minutes", pl.Int32),  # foehn index: minutes of foehn in the hour
    "fve010h0": ("wind_speed_vector_mean_ms", pl.Float64),
    "rre150h0": ("precipitation_sum_mm", pl.Float64),
    "htoauths": ("snow_depth_cm", pl.Int32),
    "gre000h0": ("global_radiation_mean_wm2", pl.Int32),
    "oli000h0": ("longwave_in_mean_wm2", pl.Int32),
    "olo000h0": ("longwave_out_mean_wm2", pl.Int32),
    "osr000h0": ("shortwave_reflected_mean_wm2", pl.Int32),
    "ods000h0": ("diffuse_radiation_mean_wm2", pl.Int32),
    "sre000h0": ("sunshine_sum_min", pl.Int32),
    "erefaoh0": ("reference_evaporation_sum_mm", pl.Float64),  # listed as mm/h, = mm per hour
    "tso005hs": ("soil_temp_5cm_c", pl.Float64),
    "tso010hs": ("soil_temp_10cm_c", pl.Float64),
    "tso020hs": ("soil_temp_20cm_c", pl.Float64),
}

EXPECTED_HEADER = ["station_abbr", "reference_timestamp", *PARAMETERS]


def read_weather(path: str | Path) -> pl.DataFrame:
    """Read one hourly station CSV with every column as a string; fail on an unexpected header."""
    raw = pl.read_csv(path, separator=";", encoding="windows-1252", infer_schema=False)

    if raw.columns != EXPECTED_HEADER:
        missing = [c for c in EXPECTED_HEADER if c not in raw.columns]
        extra = [c for c in raw.columns if c not in EXPECTED_HEADER]

        if not missing and not extra:
            raise ValueError(f"{path}: columns in an unexpected order: {raw.columns}")

        raise ValueError(f"{path}: unexpected header (missing {missing}, extra {extra})")

    return raw


def clean(raw: pl.DataFrame) -> pl.DataFrame:
    """Cast types, add the UTC interval, rename to English and sort; fail on duplicate hours."""
    end = pl.col("reference_timestamp").str.strptime(pl.Datetime("us", "UTC"), TIMESTAMP_FORMAT)
    df = raw.select(
        pl.col("station_abbr").alias("station"),
        (end - pl.duration(hours=1)).alias("interval_start"),
        end.alias("interval_end"),
        # strict cast: a value that isn't a number fails instead of turning into null
        *[pl.col(code).cast(dtype).alias(name) for code, (name, dtype) in PARAMETERS.items()],
    ).sort("station", "interval_end")
    duplicates = df.filter(pl.struct("station", "interval_end").is_duplicated())
    if duplicates.height:
        raise ValueError(f"duplicate hours: {duplicates.select('station', 'interval_end').rows()}")
    return df


def ingest(csv_path: str | Path, out_dir: str | Path = "data/processed") -> Path:
    """Clean one hourly station CSV and write `<csv stem>.parquet` into out_dir."""
    csv_path, out_dir = Path(csv_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{csv_path.stem}.parquet"
    clean(read_weather(csv_path)).write_parquet(out_path)
    return out_path


def hourly_csvs(raw_dir: str | Path) -> list[Path]:
    """The hourly station files in raw_dir (`ogd-smn_<station>_h_<period>.csv`), sorted."""
    return sorted(Path(raw_dir).glob("ogd-smn_*_h_*.csv"))


def ingest_all(raw_dir: str | Path, out_dir: str | Path = "data/processed") -> list[Path]:
    """Clean every hourly station file in raw_dir; return the Parquet paths."""
    csvs = hourly_csvs(raw_dir)

    if not csvs:
        raise FileNotFoundError(f"no ogd-smn_*_h_*.csv files in {raw_dir}")

    return [ingest(csv, out_dir) for csv in csvs]


def summary(parquet_paths: list[Path]) -> pl.DataFrame:
    """One row per file and station: rows, time range, missing hours, completely empty parameters.

    Missing hours are counted per station: hours between the first and the last one without a row.
    """
    params = [name for name, _ in PARAMETERS.values()]
    per_station = [
        pl.scan_parquet(p)
        .group_by("station")
        .agg(
            pl.len().alias("rows"),
            pl.col("interval_end").min().alias("first_end_utc"),
            pl.col("interval_end").max().alias("last_end_utc"),
            pl.sum_horizontal(pl.col(params).null_count() == pl.len()).alias("empty_parameters"),
        )
        .with_columns(
            missing_hours=(pl.col("last_end_utc") - pl.col("first_end_utc")).dt.total_hours()
            + 1
            - pl.col("rows"),
            file=pl.lit(p.name),
        )
        .select(
            "file",
            "station",
            "rows",
            "first_end_utc",
            "last_end_utc",
            "missing_hours",
            "empty_parameters",
        )
        for p in parquet_paths
    ]
    return pl.concat(per_station).sort("file", "station").collect()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Clean hourly MeteoSwiss station CSVs and write Parquet."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("csv", type=Path, nargs="?", help="one hourly station CSV")
    source.add_argument("--all", action="store_true", help="every ogd-smn_*_h_*.csv in --raw-dir")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"), help="used with --all")
    parser.add_argument("--out-dir", type=Path, default=Path("data/processed"))
    args = parser.parse_args()

    if args.raw_dir != parser.get_default("raw_dir") and not args.all:
        parser.error("--raw-dir only works with --all")

    if args.all:
        out_paths = ingest_all(args.raw_dir, args.out_dir)
    else:
        out_paths = [ingest(args.csv, args.out_dir)]

    for out_path in out_paths:
        print(f"wrote {out_path}")

    with pl.Config(tbl_rows=-1, tbl_width_chars=140, fmt_str_lengths=60):
        print(summary(out_paths))


if __name__ == "__main__":
    main()
