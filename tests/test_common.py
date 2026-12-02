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


def test_only_one_run_can_hold_the_lock(tmp_path):
    lock = tmp_path / "raw" / ".download.lock"
    with exclusive_lock(lock):
        with pytest.raises(AlreadyRunning, match="already working"):
            with exclusive_lock(lock):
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
    assert len(attempts) == 2 and not folder.exists()


def test_remove_dir_gives_up_with_a_warning(monkeypatch, tmp_path, caplog):
    folder = tmp_path / ".day.parquet.tmp"
    folder.mkdir()
    monkeypatch.setattr(common.shutil, "rmtree", lambda path, ignore_errors=False: None)
    common._remove_dir(folder, attempts=3, wait_s=0)  # returns, doesn't raise
    assert folder.exists()
    assert warning_messages(caplog) == [
        f"could not remove the temporary folder {folder}; delete it by hand"
    ]
