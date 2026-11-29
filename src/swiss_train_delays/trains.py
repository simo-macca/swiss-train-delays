"""Filter daily IstDaten CSVs to Zurich S-Bahn trains and write them as Parquet.

Output: data/processed/trains/<day>.parquet (e.g. 2026-11-24.parquet). Run it through the
command line in `swiss_train_delays.cli` (`uv run python -m swiss_train_delays trains ...`).

ingest_all processes the files one after another, so memory use stays that of one day. It stops
at the first file that fails (e.g. a clock-change day); files already written stay.

Steps, all on a lazy Polars query (the ~670 MB CSV is never loaded completely):

1. Read every column as a string: type inference breaks on foreign stop IDs like
   "1300142LUINO1".
2. Normalize the stop ID (BPUIC field) to the 7-digit stop code.
3. Keep S-Bahn trains (day and night, SBAHN_CATEGORIES) whose journey calls at least one
   station in ZURICH_STATIONS, and of those journeys only the Swiss stops (region decided
   2026-11-25, night S-Bahn added 2026-11-26, see NOTES.md).
4. Parse dates, times and booleans; convert the times from Swiss local time to UTC, the time
   zone of the weather data.
5. Rename the columns to English.
6. Add the delay label: arrival delay in minutes and `is_delayed` (>= 3 min), only for
   confirmed ("REAL") arrivals at stops that were not cancelled.
"""

from pathlib import Path

import polars as pl

from swiss_train_delays.common import PROCESSED_DIR, find_files, write_parquet

OUT_DIR = PROCESSED_DIR / "trains"
FILE_SUFFIX = "_istdaten.csv"  # daily files: <YYYY-MM-DD>_istdaten.csv (any case)
FILE_PATTERN = f"*{FILE_SUFFIX}"  # shown in messages and the command line help

# German source column -> English output column. The output also gets `stop_id` (normalised
# BPUIC). PRODUKT_ID is dropped: after filtering it is always "Zug" (train).
COLUMNS: dict[str, str] = {
    "BETRIEBSTAG": "operating_day",
    "FAHRT_BEZEICHNER": "journey_id",
    "BETREIBER_ID": "operator_id",
    "BETREIBER_ABK": "operator_abbr",
    "BETREIBER_NAME": "operator_name",
    "LINIEN_ID": "line_id",
    "LINIEN_TEXT": "line",
    "UMLAUF_ID": "circulation_id",
    "VERKEHRSMITTEL_TEXT": "service_category",
    "ZUSATZFAHRT_TF": "is_extra_journey",
    "FAELLT_AUS_TF": "is_cancelled",
    "BPUIC": "bpuic_raw",
    "HALTESTELLEN_NAME": "stop_name",
    "ANKUNFTSZEIT": "arr_scheduled",
    "AN_PROGNOSE": "arr_actual",
    "AN_PROGNOSE_STATUS": "arr_status",
    "ABFAHRTSZEIT": "dep_scheduled",
    "AB_PROGNOSE": "dep_actual",
    "AB_PROGNOSE_STATUS": "dep_status",
    "DURCHFAHRT_TF": "is_pass_through",
    "SLOID": "sloid",
}

BOOL_COLUMNS = ["ZUSATZFAHRT_TF", "FAELLT_AUS_TF", "DURCHFAHRT_TF"]
SCHEDULED_FORMAT = "%d.%m.%Y %H:%M"  # minute precision
ACTUAL_FORMAT = "%d.%m.%Y %H:%M:%S"  # second precision
TIME_COLUMNS = ["ANKUNFTSZEIT", "AN_PROGNOSE", "ABFAHRTSZEIT", "AB_PROGNOSE"]
LOCAL_TIME_ZONE = "Europe/Zurich"  # assumed: the source doesn't document a time zone

DELAY_THRESHOLD_MIN = 3  # a stop counts as delayed at >= 3 min late

# Region anchor: the 23 train stations named "Zürich ..." (the City of Zürich plus Zürich
# Flughafen); the same 23 in every daily file from 2026-11-20 to 2026-11-25. A journey belongs to
# the region if it calls at one.
ZURICH_STATIONS: dict[int, str] = {
    8503000: "Zürich HB",
    8503001: "Zürich Altstetten",
    8503003: "Zürich Stadelhofen",
    8503004: "Zürich Tiefenbrunnen",
    8503006: "Zürich Oerlikon",
    8503007: "Zürich Seebach",
    8503008: "Zürich Affoltern",
    8503009: "Zürich Wollishofen",
    8503010: "Zürich Enge",
    8503011: "Zürich Wiedikon",
    8503015: "Zürich Wipkingen",
    8503016: "Zürich Flughafen",
    8503020: "Zürich Hardbrücke",
    8503051: "Zürich Binz",
    8503052: "Zürich Friesenberg",
    8503053: "Zürich Schweighof",
    8503054: "Zürich Triemli",
    8503086: "Zürich Brunau",
    8503087: "Zürich Saalsporthalle",
    8503090: "Zürich Selnau",
    8503091: "Zürich Giesshübel",
    8503093: "Zürich Manegg",
    8503094: "Zürich Leimbach",
}

# Service categories counted as S-Bahn: day S-Bahn and the night S-Bahn of weekend nights
SBAHN_CATEGORIES = ["S", "SN"]

SWISS_MIN, SWISS_MAX = 8_500_000, 8_599_999  # Swiss stop codes start with country code 85


def normalise_stop_id(bpuic: pl.Expr) -> pl.Expr:
    """Map the BPUIC field to the 7-digit stop code (Int32), or null if the format is unknown.

    - 7 digits ("8503000"): unchanged.
    - 9 digits ("850300301"): the first 7; the last 2 are an undocumented sub-location (platform).
    - SLOID ("ch:1:sloid:3000:0:1"): the number after "sloid:". Swiss SLOIDs omit the "85" prefix
      (3000 -> 8503000); numbers with 6+ digits are taken as complete foreign codes (1300133).
    - Anything else (e.g. "1300142LUINO1"): null.
    """
    numeric = bpuic.str.extract(r"^(\d{7})(?:\d{2})?$", 1).cast(pl.Int32)
    # strict=False: an implausibly long number becomes null instead of failing the whole file
    sloid_number = bpuic.str.extract(r"^ch:1:sloid:(\d+)", 1).cast(pl.Int32, strict=False)
    from_sloid = (
        pl.when(sloid_number < 100_000).then(sloid_number + SWISS_MIN).otherwise(sloid_number)
    )
    return pl.coalesce(numeric, from_sloid)


def local_to_utc(local: pl.Expr) -> pl.Expr:
    """Read naive Swiss local times as Europe/Zurich and convert them to UTC.

    Times that don't exist (the skipped hour in March) or exist twice (the repeated hour in
    October) raise an error instead of being guessed: how to treat them is still open.
    """
    return local.dt.replace_time_zone(LOCAL_TIME_ZONE).dt.convert_time_zone("UTC")


def read_istdaten(path: str | Path) -> pl.LazyFrame:
    """Lazily scan one daily IstDaten CSV with every column as a string."""
    return pl.scan_csv(path, separator=";", infer_schema=False, encoding="utf8")


def filter_zurich_sbahn(raw: pl.LazyFrame) -> pl.LazyFrame:
    """Keep the Swiss stops of S-Bahn train journeys that call at a station in ZURICH_STATIONS."""
    sbahn = raw.filter(
        pl.col("PRODUKT_ID") == "Zug", pl.col("VERKEHRSMITTEL_TEXT").is_in(SBAHN_CATEGORIES)
    ).with_columns(normalise_stop_id(pl.col("BPUIC")).alias("stop_id"))

    journey_key = ["BETRIEBSTAG", "FAHRT_BEZEICHNER"]
    zurich_journeys = (
        sbahn.filter(pl.col("stop_id").is_in(list(ZURICH_STATIONS))).select(journey_key).unique()
    )
    return sbahn.join(zurich_journeys, on=journey_key, how="semi").filter(
        pl.col("stop_id").is_between(SWISS_MIN, SWISS_MAX)
    )


def clean(filtered: pl.LazyFrame) -> pl.LazyFrame:
    """Parse types, convert times to UTC, rename columns to English and add the delay label.

    Column order: key columns, then COLUMNS order, then arr_delay_min and is_delayed.

    Rows are sorted by journey and then by scheduled time (arrival, or departure at the first
    stop): joins and the streaming engine don't guarantee the CSV order.
    """
    typed = filtered.with_columns(
        pl.col("BETRIEBSTAG").str.strptime(pl.Date, "%d.%m.%Y"),
        pl.col("ANKUNFTSZEIT", "ABFAHRTSZEIT").str.strptime(pl.Datetime("us"), SCHEDULED_FORMAT),
        pl.col("AN_PROGNOSE", "AB_PROGNOSE").str.strptime(pl.Datetime("us"), ACTUAL_FORMAT),
        # The cookbook says null means false
        *[(pl.col(c) == "true").fill_null(False) for c in BOOL_COLUMNS],
    ).with_columns(local_to_utc(pl.col(TIME_COLUMNS)))
    key = ["operating_day", "journey_id", "stop_id"]
    rest = [c for c in COLUMNS.values() if c not in key]
    return (
        typed.rename(COLUMNS)
        .select(*key, *rest)
        .with_columns(add_delay_label())
        .with_columns(is_delayed=pl.col("arr_delay_min") >= DELAY_THRESHOLD_MIN)
        .sort("operating_day", "journey_id", pl.coalesce("arr_scheduled", "dep_scheduled"))
    )


def add_delay_label() -> pl.Expr:
    """Arrival delay in minutes, or null unless the arrival is confirmed and not cancelled.

    PROGNOSE, GESCHAETZT and UNBEKANNT times are never confirmed, so they get no label; a
    cancelled stop has no actual arrival. Implausible delays (see NOTES.md) are not fixed yet.
    """
    delay = (pl.col("arr_actual") - pl.col("arr_scheduled")).dt.total_seconds(fractional=True)
    confirmed = (pl.col("arr_status") == "REAL") & ~pl.col("is_cancelled")
    return pl.when(confirmed).then(delay / 60).alias("arr_delay_min")


def output_name(csv_path: Path) -> str:
    """`2026-11-24_istdaten.csv` -> `2026-11-24.parquet`; other names keep their stem."""
    stem = csv_path.name[: -len(FILE_SUFFIX)] if is_daily_csv(csv_path.name) else csv_path.stem
    return f"{stem}.parquet"


def ingest(csv_path: str | Path, out_dir: str | Path = OUT_DIR) -> Path:
    """Filter one daily CSV and write it as `<day>.parquet` into out_dir."""
    csv_path = Path(csv_path)
    lazy = clean(filter_zurich_sbahn(read_istdaten(csv_path)))
    return write_parquet(lazy, Path(out_dir) / output_name(csv_path))


def is_daily_csv(name: str) -> bool:
    """A daily IstDaten file (`*_istdaten.csv`, any case); not e.g. the MeteoSwiss weather file."""
    return name.lower().endswith(FILE_SUFFIX)


def ingest_all(raw_dir: str | Path, out_dir: str | Path = OUT_DIR) -> list[Path]:
    """Ingest every daily IstDaten file in raw_dir (e.g. data/raw/trains), in date order."""
    return [ingest(csv, out_dir) for csv in find_files(raw_dir, is_daily_csv, FILE_PATTERN)]


def summary(parquet_paths: list[Path]) -> pl.DataFrame:
    """One row per written file: rows, journeys, stations, labelled arrivals, share delayed."""
    return pl.concat(
        pl.scan_parquet(p).select(
            pl.lit(p.name).alias("file"),
            pl.len().alias("rows"),
            pl.col("journey_id").n_unique().alias("journeys"),
            pl.col("stop_id").n_unique().alias("stations"),
            pl.col("arr_delay_min").count().alias("labelled_arrivals"),
            pl.col("is_delayed").mean().alias("share_delayed"),
        )
        for p in parquet_paths
    ).collect()
