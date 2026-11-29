"""Command line: clean the raw files of one dataset, or of all, into Parquet.

    uv run python -m swiss_train_delays trains data/raw/trains/2026-11-24_istdaten.csv
    uv run python -m swiss_train_delays trains --all
    uv run python -m swiss_train_delays weather --all
    uv run python -m swiss_train_delays all

Input for --all / all comes from <raw-dir>/<dataset>/ (default data/raw/trains/ and
data/raw/weather/), output goes to <out-dir>/<dataset>/ (default data/processed/trains/ and
data/processed/weather/).
Each run prints a summary table per dataset.
"""

import argparse
from pathlib import Path
from types import ModuleType

from swiss_train_delays import trains, weather
from swiss_train_delays.common import PROCESSED_DIR, RAW_DIR, print_table

# Each dataset module has FILE_PATTERN, ingest(csv, out_dir), ingest_all(raw_dir, out_dir) and
# summary(paths); the command name is also the name of its input and output subfolders.
DATASETS: dict[str, ModuleType] = {"trains": trains, "weather": weather}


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
        help="input root for --all / all; one subfolder per dataset",
    )
    common.add_argument(
        "--out-dir", type=Path, default=PROCESSED_DIR, help="output root; one subfolder per dataset"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, dataset in DATASETS.items():
        sub = commands.add_parser(name, parents=[common], help=f"clean {name} files")
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("csv", type=Path, nargs="?", help=f"one {dataset.FILE_PATTERN} file")
        source.add_argument("--all", action="store_true", help=f"every {dataset.FILE_PATTERN} file")
    commands.add_parser("all", parents=[common], help="every file of every dataset under --raw-dir")
    return parser


def run(name: str, args: argparse.Namespace) -> list[Path]:
    """Clean one file or all files of one dataset, print what was written and the summary."""
    dataset, out_dir = DATASETS[name], args.out_dir / name
    if args.command == "all" or args.all:
        out_paths = dataset.ingest_all(args.raw_dir / name, out_dir)
    else:
        out_paths = [dataset.ingest(args.csv, out_dir)]
    for out_path in out_paths:
        print(f"wrote {out_path}")
    print_table(dataset.summary(out_paths))
    return out_paths


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    single_file = args.command != "all" and not args.all
    if single_file and args.raw_dir != RAW_DIR:
        parser.error("--raw-dir only works with --all or the all command")

    try:
        for name in DATASETS if args.command == "all" else [args.command]:
            run(name, args)
    except FileNotFoundError as e:  # no matching files, missing folder or CSV
        parser.error(str(e))
