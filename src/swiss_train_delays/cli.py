"""Command line (Typer): download the raw files (trains, stops, weather), clean them into Parquet.

    uv run swiss-train-delays download trains --from 2026-10-01 --to 2026-10-31
    uv run swiss-train-delays download stops
    uv run swiss-train-delays download weather --from 2025-07-01
    uv run swiss-train-delays download all          (from 2025-07-13, the first v2 day)
    uv run swiss-train-delays trains data/raw/trains/2026-11-24_istdaten.csv
    uv run swiss-train-delays trains --all
    uv run swiss-train-delays weather --all
    uv run swiss-train-delays all
    uv run swiss-train-delays join
    uv run swiss-train-delays join --station SMA    (one station for every row)

`download` fetches the files (download.py) and by default cleans each one right after it arrives
(`--ingest each`; or `end`, `none`; see pipeline.py). The other commands only clean files that
are already on disk: raw files in <raw-dir>/<dataset>/ and the staged train copies in
<staged-dir>/trains/; the output goes to <out-dir>/<dataset>/. Each run prints a summary table
per dataset. `join` adds the weather of each train row's hour to every cleaned train day
(<out-dir>/joined/; see joined.py): by default each stop gets the nearest station for each kind
of value (stations.py, from the cleaned stops and MeteoSwiss' station list), with --station one
station for every row. Settings such as OTD_CKAN_KEY come from the shell or a
local .env (settings.py).

Output: the result (summary tables, counts) goes to stdout; progress and warnings are logged to
stderr with the time (see _setup_logging), each file written at DEBUG (-v); errors stop with exit
code 2. A long summary table shows only the rows worth a look (common.print_table).
"""

import logging
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import datetime, time, timedelta
from enum import StrEnum
from pathlib import Path
from time import perf_counter
from typing import Annotated, NoReturn

import httpx
import typer

from swiss_train_delays import joined, pipeline, stations, stops, trains, weather
from swiss_train_delays.common import (
    PROCESSED_DIR,
    RAW_DIR,
    STAGED_DIR,
    AlreadyRunning,
    DatasetModule,
    exclusive_lock,
    print_table,
)
from swiss_train_delays.download import FIRST_V2_DAY, UnknownStation, station_files
from swiss_train_delays.http_client import DownloadError

logger = logging.getLogger(__name__)
PACKAGE_LOGGER = "swiss_train_delays"  # parent of every module logger of the package
LOCK_FILE = ".run.lock"  # in --raw-dir: one run at a time (download or clean) per data folder

# The command name is also the name of the dataset's raw, staged and output subfolders
# Stops come before weather: `download weather` picks its stations from the cleaned stops.
DATASETS: dict[str, DatasetModule] = {"trains": trains, "stops": stops, "weather": weather}


# Choices for the command line. Written out so type checkers and editors know the values;
# tests/test_cli.py checks that they match DATASETS and pipeline.INGEST_MODES.
class Dataset(StrEnum):
    trains = "trains"
    stops = "stops"
    weather = "weather"
    all = "all"


class IngestMode(StrEnum):
    each = "each"
    end = "end"
    none = "none"


DEFAULT_INGEST = IngestMode.each
DEFAULT_FROM = datetime.combine(FIRST_V2_DAY, time())  # download --from: the whole v2 history


app = typer.Typer(
    name="swiss-train-delays",
    help="Download the raw train, stop and weather files and clean them into Parquet.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_show_locals=False,  # never print local variables (e.g. the API key)
)

# Options shared by every command (Typer reads type, default and help from the annotations)
RawDir = Annotated[
    Path,
    typer.Option(help="Raw files: input of --all / all, download target; one subfolder each."),
]
StagedDir = Annotated[
    Path, typer.Option(help="Compact copies of the train files; one subfolder per dataset.")
]
OutDir = Annotated[Path, typer.Option(help="Output root; one subfolder per dataset.")]
NoJoin = Annotated[
    bool,
    typer.Option(
        "--no-join",
        help="Don't join trains with weather afterwards (otherwise done with the nearest "
        "stations when files were written; one station: the join command).",
    ),
]


@app.callback()
def _setup_logging(
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose",
            "-v",
            help="Also show debug messages: where each day comes from, what is skipped and why, "
            "how long cleaning takes. Goes before the command: swiss-train-delays -v download ...",
        ),
    ] = False,
) -> None:
    """Runs before every subcommand (`<command> ...`, also `<command> --help`): log this
    package's messages (INFO and up, DEBUG too with --verbose) to stderr.

    Other libraries only show warnings, also with --verbose: httpx logs every request at INFO,
    which for range requests would be one line per 8 MB. With --verbose each line also names
    its module. basicConfig does nothing when logging already has handlers (e.g. under pytest);
    the package level is set every time.
    """
    name = "%(name)s: " if verbose else ""
    logging.basicConfig(
        level=logging.WARNING,
        format=f"%(asctime)s %(levelname)s {name}%(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger(PACKAGE_LOGGER).setLevel(logging.DEBUG if verbose else logging.INFO)


def _log_written(paths: list[Path]) -> None:
    """Each file written, at DEBUG: with hundreds of days one line per file is noise, and the
    summary table already names every file (or says how many)."""
    for path in paths:
        logger.debug("wrote %s", path)


def _fail(message: str) -> NoReturn:
    """Print an error like a usage error and stop with exit code 2."""
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=2)


@contextmanager
def _one_run_at_a_time(raw_dir: Path) -> Iterator[None]:
    """Hold the lock on the data folder for the whole command, or stop with a clear message.

    Only taking the lock is guarded here; errors of the command itself pass through unchanged.
    Logs `started` once the lock is held and, for a command that ends without an error, how long
    it took (both INFO, e.g. `done in 6 min 43 s`).
    """
    with ExitStack() as stack:
        try:
            stack.enter_context(exclusive_lock(raw_dir / LOCK_FILE))
        except AlreadyRunning as e:
            _fail(str(e))
        except OSError as e:  # e.g. the lock file can't be created in a read-only folder
            _fail(f"can't lock {raw_dir}: {e}")
        logger.info("started")
        start = perf_counter()
        yield
        logger.info("done in %s", _duration(perf_counter() - start))  # only if nothing failed


def _duration(seconds: float) -> str:
    """A run's length for people: `18 s`, `6 min 43 s`, `1 h 05 min`."""
    total = round(seconds)
    if total < 60:
        return f"{total} s"
    minutes, secs = divmod(total, 60)
    if minutes < 60:
        return f"{minutes} min {secs} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def _clean(
    name: str, csv: Path | None, raw_dir: Path, staged_dir: Path, out_dir: Path
) -> list[Path]:
    """Clean one file (csv) or all files of one dataset, print the summary; returns the files
    written."""
    dataset = DATASETS[name]
    logger.info("cleaning %s: %s", name, csv or "every file")
    try:
        if csv is None:
            out_paths = dataset.ingest_all(raw_dir / name, out_dir / name, staged_dir / name)
        else:
            out_paths = [dataset.ingest(csv, out_dir / name, staged_dir / name)]
    except FileNotFoundError as e:  # no matching files, missing folder or CSV
        _fail(str(e))
    _log_written(out_paths)
    print_table(dataset.summary(out_paths), dataset.SUMMARY_CHECKS)
    return out_paths


def _nearest_rule(raw_dir: Path, out_dir: Path) -> joined.NearestStation:
    """Pick the nearest stations of every stop again (stations.build) and return them as the
    join's rule. Raises stations.MissingInput when trains, stops or the station list are
    missing."""
    path = stations.build(
        out_dir / "trains", out_dir / "stops", raw_dir / "weather", out_dir / "stations"
    )
    return joined.NearestStation.from_file(path)


def _join_after(raw_dir: Path, out_dir: Path) -> None:
    """Join trains with weather after a run that wrote cleaned files, with the nearest stations.

    A missing input (no cleaned trains or stops, no station list, or no weather of a station
    yet) is not an error of the run that just succeeded: it is logged as a warning and the join
    is skipped. Any other error (also a file error during the join) stops the command.
    """
    try:
        rule = _nearest_rule(raw_dir, out_dir)
        written = joined.join_all(out_dir / "trains", out_dir / "weather", out_dir / "joined", rule)
    except (joined.MissingInput, stations.MissingInput) as e:
        logger.warning("join skipped: %s", e)
        return
    typer.echo(f"joined: {len(written)} days in {out_dir / 'joined'}")


def _add_clean_command(name: str) -> None:
    """Register `trains` / `stops` / `weather`: clean one CSV, or everything with --all."""
    pattern = DATASETS[name].FILE_PATTERN

    def command(
        csv: Annotated[Path | None, typer.Argument(help=f"One {pattern} file.")] = None,
        all_files: Annotated[bool, typer.Option("--all", help=f"Every {pattern} file.")] = False,
        raw_dir: RawDir = RAW_DIR,
        staged_dir: StagedDir = STAGED_DIR,
        out_dir: OutDir = PROCESSED_DIR,
        no_join: NoJoin = False,
    ) -> None:
        if (csv is None) == (not all_files):
            _fail("give either one CSV file or --all")
        if csv is not None and raw_dir != RAW_DIR:
            _fail("--raw-dir only works with --all or the all command")
        with _one_run_at_a_time(raw_dir):
            written = _clean(name, csv, raw_dir, staged_dir, out_dir)
            if written and not no_join:
                _join_after(raw_dir, out_dir)

    app.command(name, help=f"Clean {name} files into Parquet, then join trains with weather.")(
        command
    )


for _name in DATASETS:
    _add_clean_command(_name)


@app.command("all", help="Clean every file of every dataset under --raw-dir, then join them.")
def clean_all(
    raw_dir: RawDir = RAW_DIR,
    staged_dir: StagedDir = STAGED_DIR,
    out_dir: OutDir = PROCESSED_DIR,
    no_join: NoJoin = False,
) -> None:
    with _one_run_at_a_time(raw_dir):
        written = [p for name in DATASETS for p in _clean(name, None, raw_dir, staged_dir, out_dir)]
        if written and not no_join:
            _join_after(raw_dir, out_dir)


@app.command(help="Add the weather of each train row's hour to every cleaned train day.")
def join(
    station: Annotated[
        str | None,
        typer.Option(
            help="One MeteoSwiss station for every train row (default: each stop gets the "
            "nearest station for each kind of value).",
            show_default=False,
        ),
    ] = None,
    raw_dir: Annotated[
        Path, typer.Option(help="Raw files: reads MeteoSwiss' station list in weather/.")
    ] = RAW_DIR,
    out_dir: Annotated[
        Path,
        typer.Option(
            help="Output root: reads its trains/, stops/ and weather/, writes stations/ and "
            "joined/."
        ),
    ] = PROCESSED_DIR,
) -> None:
    with _one_run_at_a_time(raw_dir):  # same lock as download and clean: they write out_dir
        try:
            rule = joined.SingleStation(station) if station else _nearest_rule(raw_dir, out_dir)
            written = joined.join_all(
                out_dir / "trains", out_dir / "weather", out_dir / "joined", rule
            )
        except (joined.MissingInput, stations.MissingInput, ValueError) as e:
            _fail(str(e))  # an input missing, a station without data
    _log_written(written)
    print_table(joined.summary(written), joined.SUMMARY_CHECKS)
    typer.echo(f"joined: {len(written)} days in {out_dir / 'joined'}")


@app.command(help="Download raw files, clean them, then join trains with weather.")
def download(
    dataset: Annotated[Dataset, typer.Argument(help="What to download.")],
    start: Annotated[
        datetime,
        typer.Option(
            "--from",
            formats=["%Y-%m-%d"],
            metavar="YYYY-MM-DD",
            help=f"First day (default: {FIRST_V2_DAY}, the first IstDaten v2 day: all history).",
            show_default=False,
        ),
    ] = DEFAULT_FROM,
    end: Annotated[
        datetime | None,
        typer.Option(
            "--to",
            formats=["%Y-%m-%d"],
            metavar="YYYY-MM-DD",
            help="Last day (default: yesterday); weather always goes up to now.",
            show_default=False,
        ),
    ] = None,
    station: Annotated[
        str | None,
        typer.Option(
            help="One MeteoSwiss station (default: the stations nearest to the stops of the "
            "cleaned train days, plus SMA).",
            show_default=False,
        ),
    ] = None,
    ingest: Annotated[
        IngestMode, typer.Option(help="Clean each file after its download, all at the end, or not.")
    ] = DEFAULT_INGEST,
    keep_raw: Annotated[
        bool,
        typer.Option("--keep-raw", help="Keep the train CSVs (default: delete each once cleaned)."),
    ] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Download again what already exists.")
    ] = False,
    workers: Annotated[
        int, typer.Option(min=1, help="Train days downloaded at the same time.")
    ] = pipeline.WORKERS,
    raw_dir: RawDir = RAW_DIR,
    staged_dir: StagedDir = STAGED_DIR,
    out_dir: OutDir = PROCESSED_DIR,
    no_join: NoJoin = False,
) -> None:
    first = start.date()
    last = end.date() if end else datetime.now().astimezone().date() - timedelta(days=1)
    if last < first:
        _fail(f"--to ({last}) is before --from ({first})")
    names = list(DATASETS) if dataset == "all" else [dataset.value]
    if "weather" in names and station:
        _check_station(station)  # before hours of train downloads, not after
    with _one_run_at_a_time(raw_dir):
        cleaned = False  # join only when this run wrote cleaned files
        for name in names:
            if name == "trains":
                report = pipeline.fetch_trains(
                    first,
                    last,
                    raw_dir / name,
                    out_dir / name,
                    ingest=ingest.value,
                    keep_raw=keep_raw,
                    force=force,
                    staged_dir=staged_dir / name,
                    workers=workers,
                )
            elif name == "stops":
                report = pipeline.fetch_stops(
                    raw_dir / name, out_dir / name, ingest=ingest.value, force=force
                )
            else:
                report = _fetch_weather(
                    station, first.year, raw_dir, out_dir, ingest=ingest.value, force=force
                )
            _print_report(name, report)
            cleaned = cleaned or bool(report.written)
        if cleaned and not no_join:
            _join_after(raw_dir, out_dir)


def _fetch_weather(
    station: str | None, first_year: int, raw_dir: Path, out_dir: Path, *, ingest: str, force: bool
) -> pipeline.Report:
    """Download the hourly files of one station, or of every station the stops need.

    Without a station: the MeteoSwiss station list and inventory first, then the stations
    picked for the stops of the cleaned train days (stations.build), plus SMA. If the stops or
    trains aren't cleaned yet, only SMA, with a warning.
    """
    if station:
        names = [station]
        report = pipeline.Report()
    else:
        report = pipeline.fetch_weather_meta(raw_dir / "weather", force=force)
        try:
            names = stations.needed(
                stations.build(
                    out_dir / "trains", out_dir / "stops", raw_dir / "weather", out_dir / "stations"
                )
            )
        except stations.MissingInput as e:
            logger.warning("weather of %s only: %s", stations.DEFAULT_STATION, e)
            names = [stations.DEFAULT_STATION]
    logger.info("getting the weather of %d stations: %s", len(names), ", ".join(names))
    for name in names:
        one = pipeline.fetch_weather(
            name, first_year, raw_dir / "weather", out_dir / "weather", ingest=ingest, force=force
        )
        report.downloaded += one.downloaded
        report.skipped += one.skipped
        report.missing += one.missing
        report.written += one.written
    return report


def _check_station(station: str) -> None:
    """Stop at once if MeteoSwiss has no such station (a typo in --station). A station list
    that can't be fetched now is not an error here: the weather download reports it later."""
    try:
        station_files(station)
    except UnknownStation as e:
        _fail(str(e))
    except DownloadError, httpx.HTTPError:
        pass


def _print_report(name: str, report: pipeline.Report) -> None:
    """The summary table and one count line, e.g.
    `trains: 3 downloaded, 3 cleaned, 0 already there, 1 not available (2026-11-24)`. The files
    written aren't logged again here: the pipeline logged each one as it cleaned it."""
    if report.written:
        print_table(DATASETS[name].summary(report.written), DATASETS[name].SUMMARY_CHECKS)
    missing = f" ({', '.join(report.missing)})" if report.missing else ""
    typer.echo(
        f"{name}: {len(report.downloaded)} downloaded, {len(report.written)} cleaned, "
        f"{len(report.skipped)} already there, {len(report.missing)} not available{missing}"
    )


def main() -> None:
    """Entry point of the `swiss-train-delays` command and of `python -m swiss_train_delays`."""
    app()
