"""Command line (Typer): download the raw files and clean them into Parquet.

    uv run swiss-train-delays download trains --from 2026-10-01 --to 2026-10-31
    uv run swiss-train-delays download weather --from 2025-07-01
    uv run swiss-train-delays download all --from 2025-07-01
    uv run swiss-train-delays trains data/raw/trains/2026-11-24_istdaten.csv
    uv run swiss-train-delays trains --all
    uv run swiss-train-delays weather --all
    uv run swiss-train-delays all

`download` fetches the files (download.py) and by default cleans each one right after it arrives
(`--ingest each`; or `end`, `none`; see pipeline.py). The other commands only clean files that
are already on disk: raw files in <raw-dir>/<dataset>/ and the staged train copies in
<staged-dir>/trains/; the output goes to <out-dir>/<dataset>/. Each run prints a summary table
per dataset. Settings such as OTD_CKAN_KEY come from the shell or a local .env (settings.py).

Output: the result (files written, summary tables, counts) goes to stdout; progress and
warnings are logged to stderr with the time (see _setup_logging); errors stop with exit code 2.
"""

import logging
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import Annotated, NoReturn

import typer

from swiss_train_delays import pipeline, trains, weather
from swiss_train_delays.common import (
    PROCESSED_DIR,
    RAW_DIR,
    STAGED_DIR,
    AlreadyRunning,
    exclusive_lock,
    print_table,
)

LOCK_FILE = ".run.lock"  # in --raw-dir: one run at a time (download or clean) per data folder

# Each dataset module has FILE_PATTERN, ingest(path, out_dir, staged_dir),
# ingest_all(raw_dir, out_dir, staged_dir) and summary(paths); the command name is also the name
# of its raw, staged and output subfolders.
DATASETS: dict[str, ModuleType] = {"trains": trains, "weather": weather}


# Choices for the command line, built from their source so they can't drift apart
Dataset = StrEnum("Dataset", {name: name for name in [*DATASETS, "all"]})
IngestMode = StrEnum("IngestMode", {mode: mode for mode in pipeline.INGEST_MODES})
DEFAULT_INGEST = IngestMode("each")


app = typer.Typer(
    name="swiss-train-delays",
    help="Download the raw train and weather files and clean them into Parquet.",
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


@app.callback()
def _setup_logging() -> None:
    """Runs before every subcommand (`<command> ...`, also `<command> --help`): log this
    package's messages (INFO and up) to stderr.

    Other libraries only show warnings: httpx logs every request at INFO, which for range
    requests would be one line per 8 MB. basicConfig does nothing when logging already has
    handlers (e.g. under pytest); the package level is set every time.
    """
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("swiss_train_delays").setLevel(logging.INFO)


def _fail(message: str) -> NoReturn:
    """Print an error like a usage error and stop with exit code 2."""
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=2)


@contextmanager
def _one_run_at_a_time(raw_dir: Path) -> Iterator[None]:
    """Hold the lock on the data folder for the whole command, or stop with a clear message.

    Only taking the lock is guarded here; errors of the command itself pass through unchanged.
    """
    with ExitStack() as stack:
        try:
            stack.enter_context(exclusive_lock(raw_dir / LOCK_FILE))
        except AlreadyRunning as e:
            _fail(str(e))
        except OSError as e:  # e.g. the lock file can't be created in a read-only folder
            _fail(f"can't lock {raw_dir}: {e}")
        yield


def _clean(name: str, csv: Path | None, raw_dir: Path, staged_dir: Path, out_dir: Path) -> None:
    """Clean one file (csv) or all files of one dataset, print what was written and the summary."""
    dataset = DATASETS[name]
    try:
        if csv is None:
            out_paths = dataset.ingest_all(raw_dir / name, out_dir / name, staged_dir / name)
        else:
            out_paths = [dataset.ingest(csv, out_dir / name, staged_dir / name)]
    except FileNotFoundError as e:  # no matching files, missing folder or CSV
        _fail(str(e))
    for out_path in out_paths:
        typer.echo(f"wrote {out_path}")
    print_table(dataset.summary(out_paths))


def _add_clean_command(name: str) -> None:
    """Register `trains` / `weather`: clean one CSV, or everything with --all."""
    pattern = DATASETS[name].FILE_PATTERN

    def command(
        csv: Annotated[Path | None, typer.Argument(help=f"One {pattern} file.")] = None,
        all_files: Annotated[bool, typer.Option("--all", help=f"Every {pattern} file.")] = False,
        raw_dir: RawDir = RAW_DIR,
        staged_dir: StagedDir = STAGED_DIR,
        out_dir: OutDir = PROCESSED_DIR,
    ) -> None:
        if (csv is None) == (not all_files):
            _fail("give either one CSV file or --all")
        if csv is not None and raw_dir != RAW_DIR:
            _fail("--raw-dir only works with --all or the all command")
        with _one_run_at_a_time(raw_dir):
            _clean(name, csv, raw_dir, staged_dir, out_dir)

    app.command(name, help=f"Clean {name} files into Parquet.")(command)


for _name in DATASETS:
    _add_clean_command(_name)


@app.command("all", help="Clean every file of every dataset under --raw-dir.")
def clean_all(
    raw_dir: RawDir = RAW_DIR, staged_dir: StagedDir = STAGED_DIR, out_dir: OutDir = PROCESSED_DIR
) -> None:
    with _one_run_at_a_time(raw_dir):
        for name in DATASETS:
            _clean(name, None, raw_dir, staged_dir, out_dir)


@app.command(help="Download raw files, then clean them.")
def download(
    dataset: Annotated[Dataset, typer.Argument(help="What to download.")],
    start: Annotated[
        datetime,
        typer.Option("--from", formats=["%Y-%m-%d"], metavar="YYYY-MM-DD", help="First day."),
    ],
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
    station: Annotated[str, typer.Option(help="MeteoSwiss station.")] = "sma",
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
) -> None:
    first = start.date()
    last = end.date() if end else date.today() - timedelta(days=1)
    if last < first:
        _fail("--to is before --from")
    with _one_run_at_a_time(raw_dir):
        _download(
            dataset,
            first,
            last,
            station,
            ingest,
            keep_raw,
            force,
            workers,
            raw_dir,
            staged_dir,
            out_dir,
        )


def _download(
    dataset: Dataset,
    first: date,
    last: date,
    station: str,
    ingest: IngestMode,
    keep_raw: bool,
    force: bool,
    workers: int,
    raw_dir: Path,
    staged_dir: Path,
    out_dir: Path,
) -> None:
    """Download (and clean) each chosen dataset, then print its summary."""
    for name in DATASETS if dataset == "all" else [dataset.value]:
        if name == "trains":
            report = pipeline.fetch_trains(
                first,
                last,
                raw_dir / name,
                out_dir / name,
                ingest.value,
                keep_raw,
                force,
                staged_dir / name,
                workers,
            )
        else:
            report = pipeline.fetch_weather(
                station, first.year, raw_dir / name, out_dir / name, ingest.value, force
            )
        for out_path in report.written:
            typer.echo(f"wrote {out_path}")
        if report.written:
            print_table(DATASETS[name].summary(report.written))
        typer.echo(
            f"{name}: {len(report.downloaded)} downloaded, {len(report.written)} cleaned, "
            f"{len(report.skipped)} already there, {len(report.missing)} not available"
            + (f" ({', '.join(report.missing)})" if report.missing else "")
        )


def main() -> None:
    """Entry point of the `swiss-train-delays` command and of `python -m swiss_train_delays`."""
    app()
