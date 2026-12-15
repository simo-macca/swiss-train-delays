"""Clean hourly MeteoSwiss station CSVs and write them as Parquet.

Output: data/processed/weather/<station>_h_<period>.parquet (e.g. sma_h_recent.parquet).
Run it through the command line: `swiss-train-delays weather` (see `swiss_train_delays.cli`).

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

import re
from pathlib import Path

import polars as pl

from swiss_train_delays.common import PROCESSED_DIR, find_files, write_parquet

OUT_DIR = PROCESSED_DIR / "weather"
FILE_PREFIX = "ogd-smn_"
# Hourly station files: ogd-smn_<station>_h_<period>.csv, e.g. ogd-smn_sma_h_recent.csv
FILE_PATTERN = "ogd-smn_*_h_*.csv"  # shown in messages and the command line help
HOURLY_FILE = re.compile(r"^ogd-smn_[a-z0-9]+_h_.+\.csv$", re.IGNORECASE)

TIMESTAMP_FORMAT = "%d.%m.%Y %H:%M"  # UTC, end of the hour
SUMMARY_CHECKS = ("missing_hours",)  # files worth a look (summary)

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

EXPECTED_HEADER = ("station_abbr", "reference_timestamp", *PARAMETERS)

# Kinds of value, each measured by its own sensors: group -> (key parameter, its parameters).
# Many stations measure only some groups (Uetliberg only sunshine), so the join can take each
# group from a different station; a station counts as measuring a group when it measures the
# key parameter. Every parameter belongs to exactly one group.
GROUPS: dict[str, tuple[str, tuple[str, ...]]] = {
    "precipitation": ("rre150h0", ("rre150h0",)),
    "temperature": (  # air temperature and humidity at 2 m (same screen), plus 5 cm over grass
        "tre200h0",
        (
            *("tre200h0", "tre200hn", "tre200hx", "tre005h0", "tre005hn"),
            *("ure200h0", "pva200h0", "tde200h0"),
        ),
    ),
    "pressure": ("prestah0", ("prestah0", "pp0qffh0", "pp0qnhh0", "ppz700h0", "ppz850h0")),
    "wind": (
        "fu3010h1",
        (
            *("fkl010h1", "dkl010h0", "fkl010h0", "fu3010h0"),
            *("fu3010h1", "fkl010h3", "fu3010h3", "fve010h0"),
        ),
    ),
    "foehn": ("wcc006h0", ("wcc006h0",)),  # foehn index: computed only at some stations
    "snow": ("htoauths", ("htoauths",)),
    "radiation": (  # sunshine, radiation and the evaporation computed from them
        "sre000h0",
        ("gre000h0", "oli000h0", "olo000h0", "osr000h0", "ods000h0", "sre000h0", "erefaoh0"),
    ),
    "soil": ("tso010hs", ("tso005hs", "tso010hs", "tso020hs")),
}


def group_columns(group: str) -> tuple[str, ...]:
    """The output column names of a group's parameters, e.g. `("precipitation_sum_mm",)`."""
    return tuple(PARAMETERS[code][0] for code in GROUPS[group][1])


def is_hourly_csv(name: str) -> bool:
    """An hourly station file; not daily (`_d_`) or 10-minute (`_t_`) files, not train data."""
    return bool(HOURLY_FILE.match(name))


def output_name(csv_path: Path) -> str:
    """`ogd-smn_sma_h_recent.csv` -> `sma_h_recent.parquet`; other names keep their stem."""
    stem = csv_path.stem.removeprefix(FILE_PREFIX)
    return f"{stem}.parquet"


def read_weather(path: str | Path) -> pl.DataFrame:
    """Read one hourly station CSV with every column as a string; fail on an unexpected header."""
    raw = pl.read_csv(path, separator=";", encoding="windows-1252", infer_schema=False)

    if tuple(raw.columns) != EXPECTED_HEADER:  # a list never equals a tuple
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


def ingest(
    csv_path: str | Path, out_dir: str | Path = OUT_DIR, staged_dir: str | Path | None = None
) -> Path:
    """Clean one hourly station CSV and write it as `<station>_h_<period>.parquet` into out_dir.

    `staged_dir` is accepted for the same interface as `trains` and ignored: the weather files
    are small (~1 MB per station and year) and kept as they are.
    """
    csv_path = Path(csv_path)
    return write_parquet(clean(read_weather(csv_path)), Path(out_dir) / output_name(csv_path))


def ingest_all(
    raw_dir: str | Path, out_dir: str | Path = OUT_DIR, staged_dir: str | Path | None = None
) -> list[Path]:
    """Clean every hourly station file in raw_dir (e.g. data/raw/weather), sorted by name.

    `staged_dir` is ignored (see `ingest`).
    """
    return [ingest(csv, out_dir) for csv in find_files(raw_dir, is_hourly_csv, FILE_PATTERN)]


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
