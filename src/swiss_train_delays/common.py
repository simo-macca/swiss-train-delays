"""Helpers shared by the dataset modules (`trains`, `weather`): folders, file lookup, writing."""

import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import polars as pl

RAW_DIR = Path("data/raw")  # downloaded source files, one subfolder per dataset
STAGED_DIR = Path("data/staged")  # compact copies of the raw files (trains only), per dataset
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
    """Write a DataFrame, or stream a LazyFrame, to out_path; create the folder if needed.

    Written into a hidden temporary folder next to out_path and moved into place when complete,
    so an interrupted or failed run (Ctrl-C, full disk, a bad value) never leaves a truncated
    file that looks finished. On failure the whole temporary folder is removed: Polars' writer
    threads can still create their file a moment after the error is raised.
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
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return out_path


def print_table(df: pl.DataFrame) -> None:
    """Print a summary table in full: all rows, file names not cut."""
    with pl.Config(tbl_rows=-1, tbl_width_chars=140, fmt_str_lengths=60):
        print(df)


def load_env_file(path: str | Path = ".env") -> list[str]:
    """Read `KEY=value` lines from a local, git-ignored .env file into the environment.

    Understands the usual forms: `KEY=value`, `export KEY=value`, `KEY="value"` / `KEY='value'`
    and `KEY=value  # comment`. Variables that are already set win; empty values, blank lines
    and comment lines are skipped. Returns the names that were set. No file, no-op.
    """
    path = Path(path)
    if not path.is_file():
        return []
    loaded = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = (part.strip() for part in line.split("=", 1))
        name = name.removeprefix("export ").strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]  # quoted: keep everything inside, also '#'
        else:
            value = value.split(" #", 1)[0].strip()  # unquoted: cut an inline comment
        if name and value and name not in os.environ:
            os.environ[name] = value
            loaded.append(name)
    return loaded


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
    with open(lock_path, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise AlreadyRunning(
                f"another run is already working on {lock_path.parent} "
                "(wait for it to finish, or stop it)"
            ) from e
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
