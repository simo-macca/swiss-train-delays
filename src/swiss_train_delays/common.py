"""Helpers shared by the dataset modules (`trains`, `stops`, `weather`): folders, files, writing."""

import logging
import shutil
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

import polars as pl

logger = logging.getLogger(__name__)

RAW_DIR = Path("data/raw")  # downloaded source files, one subfolder per dataset
STAGED_DIR = Path("data/staged")  # compact copies of the raw files (trains only), per dataset
PROCESSED_DIR = Path("data/processed")  # Parquet output, one subfolder per dataset
FULL_TABLE_ROWS = 20  # a longer summary table shows only the rows to check (print_table)


class DatasetModule(Protocol):
    """What the command line needs from a dataset module (`trains`, `stops`, `weather`).

    The module name is also the name of its subfolders in data/raw, data/staged and
    data/processed. A dataset without a staged layer accepts `staged_dir` and ignores it.
    """

    @property
    def FILE_PATTERN(self) -> str:  # a module constant: raw file names, shown in messages
        ...

    # Positional-only (`/`): the modules name their first parameter differently (path, csv_path)
    def ingest(
        self, path: str | Path, out_dir: str | Path, staged_dir: str | Path | None = None, /
    ) -> Path: ...

    def ingest_all(
        self, raw_dir: str | Path, out_dir: str | Path, staged_dir: str | Path | None = None, /
    ) -> list[Path]: ...

    def summary(self, parquet_paths: list[Path], /) -> pl.DataFrame: ...

    @property
    def SUMMARY_CHECKS(self) -> tuple[str, ...]:  # summary columns where above 0 means "look"
        ...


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
    """Write a DataFrame, or stream a LazyFrame, to out_path; create the folder if needed.

    Written into a hidden temporary folder next to out_path and moved into place when complete,
    so an interrupted or failed run (Ctrl-C, full disk, a bad value) never leaves a truncated
    file that looks finished. On failure the whole temporary folder is removed: Polars' writer
    threads can still create their file a moment after the error is raised (see _remove_dir).
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=f".{out_path.name}.", dir=out_path.parent))
    try:
        tmp_file = tmp_dir / out_path.name
        if isinstance(data, pl.LazyFrame):
            data.sink_parquet(tmp_file)
        else:
            data.write_parquet(tmp_file)
        tmp_file.replace(out_path)
    finally:
        _remove_dir(tmp_dir)
    return out_path


def _remove_dir(path: Path, attempts: int = 50, wait_s: float = 0.02) -> None:
    """Remove a folder even while another thread is still writing into it.

    After a failed sink, Polars' writer threads can create or finish a file in the folder while
    it is being removed, so one rmtree can leave it behind; try again until it is gone (at most
    attempts x wait_s, 1 s by default). Only a failed write ever needs a second attempt. A folder
    that can't be removed at all (e.g. permissions) stays, with a warning.
    """
    for _ in range(attempts):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(wait_s)
    logger.warning("could not remove the temporary folder %s; delete it by hand", path)


def print_table(df: pl.DataFrame, checks: Sequence[str] = ()) -> None:
    """Print a summary table: file names not cut, no Polars shape line.

    Up to FULL_TABLE_ROWS rows it is printed in full. A longer one (a download of many days)
    shows only the rows where one of the `checks` columns is above 0, after a line that says
    so; without `checks` it is printed in full too. It counts rows, not files: the weather
    summary has one row per file and station.
    """
    if checks and df.height > FULL_TABLE_ROWS:
        flagged = df.filter(pl.any_horizontal(pl.col(c) > 0 for c in checks))
        which = " or ".join(checks)
        if flagged.is_empty():
            print(f"{df.height} rows, none with {which} above 0")
            return
        print(f"{df.height} rows, only the {flagged.height} with {which} above 0:")
        df = flagged
    with pl.Config(
        tbl_rows=-1, tbl_width_chars=140, fmt_str_lengths=60, tbl_hide_dataframe_shape=True
    ):
        print(df)


class AlreadyRunning(Exception):
    """Another run holds the lock on the same data folder."""


@contextmanager
def exclusive_lock(lock_path: Path) -> Iterator[None]:
    """Let only one run at a time work on a data folder (two runs would write the same files).

    Uses an OS file lock (fcntl.flock), which is released when the run ends, also after a crash
    or Ctrl-C, so a leftover lock file never blocks the next run. On a system without fcntl
    (Windows) the run goes ahead without the lock.
    """
    try:
        import fcntl
    except ImportError:  # Windows: no flock
        yield
        return
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            logger.debug("holding the run lock %s", lock_path)
        except BlockingIOError as e:
            raise AlreadyRunning(
                f"another run is already working on {lock_path.parent} "
                "(wait for it to finish, or stop it)"
            ) from e
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
