"""Filter daily IstDaten CSVs to Zurich S-Bahn trains and write them as Parquet.

Layers, one file per day:

- data/raw/trains/<day>_istdaten.csv: the downloaded file, all of Switzerland (430-690 MB).
- data/staged/trains/<day>.parquet: every train row with every column still as text (~2 MB),
  written by `stage`. A new region or label rule can be applied to it again in seconds, without
  downloading the raw files again.
- data/processed/trains/<day>.parquet: Zurich S-Bahn trains, typed and labelled (~0.3 MB).

Run it through the command line in `swiss_train_delays.cli`.

ingest_all processes the files one after another, so memory use stays that of one day. It stops
at the first file that fails (e.g. a forecast time without seconds: the format allows it, but
none has appeared so far); files already written stay.

Steps, all on a lazy Polars query (the ~660 MB CSV is never loaded completely):

1. Read every column as a string: type inference breaks on foreign stop IDs like
   "1300142LUINO1". Columns that older files lack (SLOID before 2025-10-13) are added empty.
2. Normalise the stop ID (BPUIC field) to the 7-digit stop code.
3. Keep S-Bahn trains (day and night, SBAHN_CATEGORIES) whose journey calls at least one
   station in ZURICH_STATIONS (a small region to start with, which can grow later), and of
   those journeys only the Swiss stops.
4. Parse dates, times and booleans; convert the times from Swiss local time to UTC, the time
   zone of the weather data.
5. Rename the columns to English.
6. Add the delay label: arrival delay in minutes and `is_delayed` (>= 3 min), only for
   confirmed ("REAL") arrivals at stops where the train stopped (not cancelled, not passed
   through), with known times and a plausible delay (see add_delay_label). Flags say why a
   label is missing: has_clock_change_time, is_implausible_delay.
"""

import re
from pathlib import Path

import polars as pl

from swiss_train_delays.common import PROCESSED_DIR, STAGED_DIR, find_files, write_parquet

OUT_DIR = PROCESSED_DIR / "trains"
STAGED_DAY_DIR = STAGED_DIR / "trains"
STAGED_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}\.parquet$")  # data/staged/trains/<day>.parquet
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

KEY_COLUMNS = ("operating_day", "journey_id", "stop_id")
LABEL_COLUMNS = ("arr_delay_min", "is_delayed")
FLAG_COLUMNS = ("has_clock_change_time", "is_implausible_delay")  # why a label is missing
SUMMARY_CHECKS = ("clock_change_rows", "implausible_delays")  # days worth a look (summary)
# Output: key columns, then the COLUMNS order, then the label, then the flags
OUTPUT_COLUMNS = (
    *KEY_COLUMNS,
    *(c for c in COLUMNS.values() if c not in KEY_COLUMNS),
    *LABEL_COLUMNS,
    *FLAG_COLUMNS,
)

# Columns missing in older files: SLOID only exists from 2025-10-13 on (21 instead of 22 columns
# from 2025-07-13, the first v2 day, to 2025-10-12).
OPTIONAL_COLUMNS = ("SLOID",)

BOOL_COLUMNS = ("ZUSATZFAHRT_TF", "FAELLT_AUS_TF", "DURCHFAHRT_TF")
SCHEDULED_FORMAT = "%d.%m.%Y %H:%M"  # minute precision
ACTUAL_FORMAT = "%d.%m.%Y %H:%M:%S"  # second precision
TIME_COLUMNS = ("ANKUNFTSZEIT", "AN_PROGNOSE", "ABFAHRTSZEIT", "AB_PROGNOSE")
LOCAL_TIME_ZONE = "Europe/Zurich"  # assumed: the source doesn't document a time zone

DELAY_THRESHOLD_MIN = 3  # a stop counts as delayed at >= 3 min late
# Plausible arrival delays: outside this range the time is a data error
# (e.g. dated a day off) and the arrival gets no label; the row stays, flagged.
DELAY_RANGE_MIN = (-15, 6 * 60)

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
SBAHN_CATEGORIES = ("S", "SN")

SWISS_MIN, SWISS_MAX = 8_500_000, 8_599_999  # Swiss stop codes start with country code 85


def is_daily_csv(name: str) -> bool:
    """A daily IstDaten file (`*_istdaten.csv`, any case); not e.g. the MeteoSwiss weather file."""
    return name.lower().endswith(FILE_SUFFIX)


def is_staged_day(name: str) -> bool:
    """A staged train day: `<YYYY-MM-DD>.parquet`."""
    return STAGED_FILE.match(name) is not None


def output_name(csv_path: Path) -> str:
    """`2026-11-24_istdaten.csv` -> `2026-11-24.parquet`; other names keep their stem."""
    stem = csv_path.name[: -len(FILE_SUFFIX)] if is_daily_csv(csv_path.name) else csv_path.stem
    return f"{stem}.parquet"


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
    October) become null instead of being guessed; `clean` flags them.
    """
    return local.dt.replace_time_zone(
        LOCAL_TIME_ZONE, ambiguous="null", non_existent="null"
    ).dt.convert_time_zone("UTC")


def read_istdaten(path: str | Path) -> pl.LazyFrame:
    """Lazily scan one day, raw CSV or staged Parquet, with every column as a string.

    Columns that older files don't have (OPTIONAL_COLUMNS) are added as empty, so every day
    produces the same output columns.
    """
    if Path(path).suffix == ".parquet":
        lazy = pl.scan_parquet(path)
    else:
        lazy = pl.scan_csv(path, separator=";", infer_schema=False, encoding="utf8")
    present = lazy.collect_schema().names()  # reads only the header
    missing = [c for c in OPTIONAL_COLUMNS if c not in present]
    return lazy.with_columns(pl.lit(None, pl.String).alias(c) for c in missing)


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


def add_delay_label() -> list[pl.Expr]:
    """Arrival delay in minutes (`arr_delay_min`) and the flag `is_implausible_delay`.

    The delay is null unless the arrival is a usable label:
    - confirmed: status REAL (PROGNOSE, GESCHAETZT and UNBEKANNT were never measured);
    - the train really stopped: not cancelled and not passed through (late trains skip stops to
      catch up, so a pass-through is a consequence of the delay);
    - both times known: null in a clock-change hour (the source gives no time zone, so the
      repeated or missing hour can't be placed);
    - plausible: within DELAY_RANGE_MIN; outside it the time is a data error (e.g. dated a day
      off) and the row is flagged `is_implausible_delay`.
    """
    delay = (pl.col("arr_actual") - pl.col("arr_scheduled")).dt.total_seconds(fractional=True) / 60
    stopped = (
        (pl.col("arr_status") == "REAL") & ~pl.col("is_cancelled") & ~pl.col("is_pass_through")
    )
    plausible = delay.is_between(*DELAY_RANGE_MIN)
    return [
        pl.when(stopped & plausible).then(delay).alias("arr_delay_min"),
        (stopped & ~plausible).fill_null(False).alias("is_implausible_delay"),
    ]


def clean(filtered: pl.LazyFrame) -> pl.LazyFrame:
    """Parse types, convert times to UTC, rename columns to English and add the delay label.

    Columns: OUTPUT_COLUMNS.

    Rows are sorted by journey and then by scheduled time (arrival, or departure at the first
    stop), with departure time and stop as tie-breakers, so the same input always gives the same
    file: joins and the streaming engine don't guarantee the CSV order. Rows without any
    scheduled time (clock-change hours) come last in their journey.
    """
    typed = filtered.with_columns(
        pl.col("BETRIEBSTAG").str.strptime(pl.Date, "%d.%m.%Y"),
        pl.col("ANKUNFTSZEIT", "ABFAHRTSZEIT").str.strptime(pl.Datetime("us"), SCHEDULED_FORMAT),
        pl.col("AN_PROGNOSE", "AB_PROGNOSE").str.strptime(pl.Datetime("us"), ACTUAL_FORMAT),
        # The cookbook says null means false
        *[(pl.col(c) == "true").fill_null(False) for c in BOOL_COLUMNS],
    )
    # A local time that is set but has no UTC equivalent lies in a clock-change hour
    in_clock_change = [
        pl.col(c).is_not_null() & local_to_utc(pl.col(c)).is_null() for c in TIME_COLUMNS
    ]
    utc = typed.with_columns(
        pl.any_horizontal(in_clock_change).alias("has_clock_change_time"),
        local_to_utc(pl.col(TIME_COLUMNS)),
    )
    return (
        utc.rename(COLUMNS)
        .with_columns(add_delay_label())
        .with_columns(is_delayed=pl.col("arr_delay_min") >= DELAY_THRESHOLD_MIN)
        .select(OUTPUT_COLUMNS)
        .sort(
            "operating_day",
            "journey_id",
            pl.coalesce("arr_scheduled", "dep_scheduled"),
            # tie-breakers: two stops of a journey can share the scheduled minute (diversions)
            "dep_scheduled",
            "stop_id",
            "bpuic_raw",
            nulls_last=True,
        )
    )


def stage(csv_path: str | Path, staged_dir: str | Path = STAGED_DAY_DIR) -> Path:
    """Keep every train row of one daily CSV, all columns as text, as `<day>.parquet`.

    About 2 MB per day (1.9 MB measured for a 433 MB CSV); the input of every later cleaning.
    """
    csv_path = Path(csv_path)
    trains_only = read_istdaten(csv_path).filter(pl.col("PRODUKT_ID") == "Zug")
    return write_parquet(trains_only, Path(staged_dir) / output_name(csv_path))


def ingest(
    path: str | Path, out_dir: str | Path = OUT_DIR, staged_dir: str | Path | None = None
) -> Path:
    """Clean one day (raw CSV or staged Parquet) and write it as `<day>.parquet` into out_dir.

    With staged_dir, a raw CSV is staged first and cleaned from its staged copy.
    """
    path = Path(path)
    if staged_dir is not None and is_daily_csv(path.name):
        path = stage(path, staged_dir)
    lazy = clean(filter_zurich_sbahn(read_istdaten(path)))
    return write_parquet(lazy, Path(out_dir) / output_name(path))


def ingest_all(
    raw_dir: str | Path, out_dir: str | Path = OUT_DIR, staged_dir: str | Path | None = None
) -> list[Path]:
    """Clean every day, in date order.

    Without staged_dir: every daily CSV in raw_dir. With staged_dir: first stage the CSVs found
    in raw_dir (if any), then clean every staged day; this rebuilds the whole output from the
    compact layer, without the raw files.
    """
    if staged_dir is None:
        return [ingest(csv, out_dir) for csv in find_files(raw_dir, is_daily_csv, FILE_PATTERN)]
    raw_dir, staged_dir = Path(raw_dir), Path(staged_dir)
    if raw_dir.is_dir():
        for csv in sorted(p for p in raw_dir.iterdir() if is_daily_csv(p.name)):
            stage(csv, staged_dir)
    if not staged_dir.is_dir() or not any(is_staged_day(p.name) for p in staged_dir.iterdir()):
        raise FileNotFoundError(
            f"no {FILE_PATTERN} files in {raw_dir} and no staged days in {staged_dir}"
        )
    days = find_files(staged_dir, is_staged_day, "<YYYY-MM-DD>.parquet")
    return [ingest(day, out_dir) for day in days]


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
            pl.col("has_clock_change_time").sum().alias("clock_change_rows"),
            pl.col("is_implausible_delay").sum().alias("implausible_delays"),
        )
        for p in parquet_paths
    ).collect()
