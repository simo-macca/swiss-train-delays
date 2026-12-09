from pathlib import Path

import polars as pl
import pytest
from samples import names, warning_messages

from swiss_train_delays import common
from swiss_train_delays.common import (
    AlreadyRunning,
    exclusive_lock,
    write_parquet,
)


def test_write_parquet_leaves_no_truncated_file_on_failure(tmp_path):
    failing = pl.LazyFrame({"x": ["a"]}).select(pl.col("x").cast(pl.Int64))  # fails when run
    with pytest.raises(pl.exceptions.InvalidOperationError):
        write_parquet(failing, tmp_path / "day.parquet")
    assert list(tmp_path.iterdir()) == []  # no day.parquet and no temporary folder left


def test_write_parquet_writes_the_final_file(tmp_path):
    out = write_parquet(pl.DataFrame({"x": [1]}), tmp_path / "sub" / "day.parquet")
    assert pl.read_parquet(out)["x"].to_list() == [1]
    assert names(out.parent.iterdir()) == ["day.parquet"]


def test_write_parquet_writes_next_to_the_output(monkeypatch, tmp_path):
    # same folder, so the final move is a rename on one disk, never a half-copied file
    real_mkdtemp, made = common.tempfile.mkdtemp, []

    def mkdtemp(**options) -> str:
        made.append(real_mkdtemp(**options))
        return made[-1]

    monkeypatch.setattr(common.tempfile, "mkdtemp", mkdtemp)
    write_parquet(pl.DataFrame({"x": [1]}), tmp_path / "day.parquet")
    [tmp_dir] = made
    assert Path(tmp_dir).parent == tmp_path
    assert Path(tmp_dir).name.startswith(".day.parquet.")


@pytest.mark.parametrize(
    ("folder", "message"),
    [
        pytest.param(
            "missing", "folder {dir} not found (expected *.csv files there)", id="no folder"
        ),
        pytest.param(".", "no *.csv files in {dir}", id="no matching file"),
    ],
)
def test_find_files_says_what_it_expected(tmp_path, folder: str, message: str):
    folder_path = tmp_path / folder
    (tmp_path / "notes.txt").touch()
    with pytest.raises(FileNotFoundError) as error:
        common.find_files(folder_path, lambda name: name.endswith(".csv"), "*.csv")
    assert str(error.value) == message.format(dir=folder_path)


def test_print_table_shows_every_row_and_long_names(capsys):
    long_name = "ogd-smn_sma_h_historical_2020-2029_with_a_long_tail.parquet"  # 59 characters
    files = [long_name] + [f"day {i}" for i in range(29)]  # longer than FULL_TABLE_ROWS
    common.print_table(pl.DataFrame({"file": files}))  # no checks: always in full
    out = capsys.readouterr().out
    assert long_name in out
    assert "day 28" in out
    assert "…" not in out
    assert "shape" not in out


def summary_table(rows: int, flagged: dict[int, int]) -> pl.DataFrame:
    """A summary with `rows` files; the check column `bad` is above 0 in the rows of `flagged`."""
    return pl.DataFrame(
        {
            "file": [f"day {i:02}" for i in range(rows)],
            "bad": [flagged.get(i, 0) for i in range(rows)],
            "other": [0] * rows,
        }
    )


def test_print_table_in_full_up_to_the_limit(capsys):
    common.print_table(summary_table(common.FULL_TABLE_ROWS, {3: 1}), ("bad", "other"))
    out = capsys.readouterr().out
    assert f"day {common.FULL_TABLE_ROWS - 1:02}" in out
    assert "files" not in out


def test_long_table_shows_only_the_rows_to_check(capsys):
    rows = common.FULL_TABLE_ROWS + 1
    common.print_table(summary_table(rows, {3: 1, 17: 2}), ("bad", "other"))
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"{rows} rows, only the 2 with bad or other above 0:"
    shown = [line for line in lines if line.startswith("│ day")]
    assert [line.split()[1:3] for line in shown] == [["day", "03"], ["day", "17"]]


def test_long_table_without_rows_to_check_is_one_line(capsys):
    rows = common.FULL_TABLE_ROWS + 1
    common.print_table(summary_table(rows, {}), ("bad",))
    assert capsys.readouterr().out == f"{rows} rows, none with bad above 0\n"


def test_only_one_run_can_hold_the_lock(tmp_path):
    lock = tmp_path / "raw" / ".run.lock"
    with (
        exclusive_lock(lock),
        pytest.raises(AlreadyRunning, match="already working"),
        exclusive_lock(lock),  # a second run while the first holds the lock
    ):
        pass
    with exclusive_lock(lock):  # free again once the first run ended
        pass


def test_remove_dir_tries_again_while_a_writer_is_still_busy(monkeypatch, tmp_path):
    folder = tmp_path / ".day.parquet.tmp"
    folder.mkdir()
    real_rmtree = common.shutil.rmtree
    attempts = []

    def busy_once(path, ignore_errors=False):  # the first removal is undone by a late writer
        attempts.append(path)
        if len(attempts) > 1:
            real_rmtree(path, ignore_errors=ignore_errors)

    monkeypatch.setattr(common.shutil, "rmtree", busy_once)
    common._remove_dir(folder, wait_s=0)
    assert len(attempts) == 2
    assert not folder.exists()


def test_remove_dir_gives_up_with_a_warning(monkeypatch, tmp_path, caplog):
    folder = tmp_path / ".day.parquet.tmp"
    folder.mkdir()

    def stuck(path, ignore_errors=False):  # e.g. no permission: rmtree raises unless told not to
        if not ignore_errors:
            raise PermissionError(f"can't remove {path}")

    monkeypatch.setattr(common.shutil, "rmtree", stuck)
    common._remove_dir(folder, attempts=3, wait_s=0)  # returns, doesn't raise
    assert folder.exists()
    assert warning_messages(caplog) == [
        f"could not remove the temporary folder {folder}; delete it by hand"
    ]
