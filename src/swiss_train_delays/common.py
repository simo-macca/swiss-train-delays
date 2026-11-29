"""Helpers shared by the dataset modules (`trains`, `weather`): folders, file lookup, writing."""

from collections.abc import Callable
from pathlib import Path

import polars as pl

RAW_DIR = Path("data/raw")  # downloaded source files, one subfolder per dataset
PROCESSED_DIR = Path("data/processed")  # Parquet output, one subfolder per dataset


def find_files(raw_dir: str | Path, matches: Callable[[str], bool], what: str) -> list[Path]:
    """Files in raw_dir whose name `matches`, sorted by name; fail if there are none.

    `what` describes the expected files in the error message, e.g. "*_istdaten.csv".
    """
    raw_dir = Path(raw_dir)
    if not raw_dir.is_dir():
        raise FileNotFoundError(f"folder {raw_dir} not found (expected {what} files there)")
    files = sorted(p for p in raw_dir.iterdir() if p.is_file() and matches(p.name))
    if not files:
        raise FileNotFoundError(f"no {what} files in {raw_dir}")
    return files


def write_parquet(data: pl.DataFrame | pl.LazyFrame, out_path: Path) -> Path:
    """Write a DataFrame, or stream a LazyFrame, to out_path; create the folder if needed."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, pl.LazyFrame):
        data.sink_parquet(out_path)
    else:
        data.write_parquet(out_path)
    return out_path


def print_table(df: pl.DataFrame) -> None:
    """Print a summary table in full: all rows, file names not cut."""
    with pl.Config(tbl_rows=-1, tbl_width_chars=140, fmt_str_lengths=60):
        print(df)
