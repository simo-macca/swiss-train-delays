"""Command line: download the raw files and clean them into Parquet.

    uv run python -m swiss_train_delays download trains --from 2026-10-01 --to 2026-10-31
    uv run python -m swiss_train_delays download weather --from 2025-07-01
    uv run python -m swiss_train_delays download all --from 2025-07-01
    uv run python -m swiss_train_delays trains data/raw/trains/2026-11-24_istdaten.csv
    uv run python -m swiss_train_delays trains --all
    uv run python -m swiss_train_delays weather --all
    uv run python -m swiss_train_delays all

`download` fetches the files (see download.py) and by default cleans each one right after it
arrives (`--ingest each`; or `end`, `none`; see pipeline.py). The other commands only clean
files that are already in data/raw/.

Input for --all / all comes from <raw-dir>/<dataset>/ (default data/raw/trains/ and
data/raw/weather/), output goes to <out-dir>/<dataset>/ (default data/processed/trains/ and
data/processed/weather/).
Each run prints a summary table per dataset.
"""

import argparse
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType

from swiss_train_delays import pipeline, trains, weather
from swiss_train_delays.common import (
    PROCESSED_DIR,
    RAW_DIR,
    STAGED_DIR,
    load_env_file,
    print_table,
)

# Each dataset module has FILE_PATTERN, ingest(path, out_dir, staged_dir),
# ingest_all(raw_dir, out_dir, staged_dir) and summary(paths); the command name is also the name
# of its raw, staged and output subfolders.
DATASETS: dict[str, ModuleType] = {"trains": trains, "weather": weather}


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m swiss_train_delays",
        description="Clean the raw train and weather files into Parquet.",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--raw-dir",
        type=Path,
        default=RAW_DIR,
        help="raw files: input of --all / all, target of download; one subfolder per dataset",
    )
    common.add_argument(
        "--out-dir", type=Path, default=PROCESSED_DIR, help="output root; one subfolder per dataset"
    )
    common.add_argument(
        "--staged-dir",
        type=Path,
        default=STAGED_DIR,
        help="compact copies of the train files; one subfolder per dataset",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, dataset in DATASETS.items():
        sub = commands.add_parser(name, parents=[common], help=f"clean {name} files")
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("csv", type=Path, nargs="?", help=f"one {dataset.FILE_PATTERN} file")
        source.add_argument("--all", action="store_true", help=f"every {dataset.FILE_PATTERN} file")
    commands.add_parser("all", parents=[common], help="every file of every dataset under --raw-dir")

    dl = commands.add_parser(
        "download", parents=[common], help="download raw files, then clean them"
    )
    dl.add_argument("dataset", choices=[*DATASETS, "all"])
    dl.add_argument(
        "--from", dest="start", type=date.fromisoformat, required=True, help="first day, YYYY-MM-DD"
    )
    dl.add_argument(
        "--to",
        dest="end",
        type=date.fromisoformat,
        default=date.today() - timedelta(days=1),
        help="last day (default: yesterday); weather always goes up to now",
    )
    dl.add_argument("--station", default="sma", help="MeteoSwiss station (default: sma)")
    dl.add_argument("--ingest", choices=pipeline.INGEST_MODES, default="each")
    dl.add_argument(
        "--keep-raw",
        action="store_true",
        help="keep the train CSVs (default: delete each one once its Parquet exists)",
    )
    dl.add_argument("--force", action="store_true", help="download again what already exists")
    dl.add_argument(
        "--workers",
        type=positive_int,
        default=pipeline.WORKERS,
        help=f"train days downloaded at the same time (default: {pipeline.WORKERS})",
    )
    return parser


def run_download(name: str, args: argparse.Namespace) -> None:
    """Download (and clean) one dataset, then print the summary and what was skipped/missing."""
    raw_dir, out_dir = args.raw_dir / name, args.out_dir / name
    if name == "trains":
        report = pipeline.fetch_trains(
            args.start,
            args.end,
            raw_dir,
            out_dir,
            args.ingest,
            args.keep_raw,
            args.force,
            args.staged_dir / name,
            args.workers,
        )
    else:
        report = pipeline.fetch_weather(
            args.station, args.start.year, raw_dir, out_dir, args.ingest, args.force
        )
    for out_path in report.written:
        print(f"wrote {out_path}")
    if report.written:
        print_table(DATASETS[name].summary(report.written))
    print(
        f"{name}: {len(report.downloaded)} downloaded, {len(report.written)} cleaned, "
        f"{len(report.skipped)} already there, {len(report.missing)} not available"
        + (f" ({', '.join(report.missing)})" if report.missing else "")
    )


def run(name: str, args: argparse.Namespace) -> list[Path]:
    """Clean one file or all files of one dataset, print what was written and the summary."""
    dataset, out_dir, staged_dir = DATASETS[name], args.out_dir / name, args.staged_dir / name
    if args.command == "all" or args.all:
        out_paths = dataset.ingest_all(args.raw_dir / name, out_dir, staged_dir)
    else:
        out_paths = [dataset.ingest(args.csv, out_dir, staged_dir)]
    for out_path in out_paths:
        print(f"wrote {out_path}")
    print_table(dataset.summary(out_paths))
    return out_paths


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    load_env_file()  # e.g. OTD_CKAN_KEY from a local .env (see .env.example)
    if args.command == "download":
        if args.end < args.start:
            parser.error("--to is before --from")
        for name in DATASETS if args.dataset == "all" else [args.dataset]:
            run_download(name, args)
        return

    single_file = args.command != "all" and not args.all
    if single_file and args.raw_dir != RAW_DIR:
        parser.error("--raw-dir only works with --all or the all command")

    try:
        for name in DATASETS if args.command == "all" else [args.command]:
            run(name, args)
    except FileNotFoundError as e:  # no matching files, missing folder or CSV
        parser.error(str(e))
