import os

import polars as pl
import pytest

from swiss_train_delays.common import (
    AlreadyRunning,
    exclusive_lock,
    load_env_file,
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
    assert [p.name for p in out.parent.iterdir()] == ["day.parquet"]


def test_env_file_sets_missing_variables_only(tmp_path, monkeypatch):
    # a copy of the environment, restored after the test (nothing leaks into other tests)
    monkeypatch.setattr(os, "environ", {"ALREADY_SET": "from shell"})
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n"
        'OTD_CKAN_KEY="abc123"\n'
        "ALREADY_SET=from file\n"
        "EMPTY=\n"
        "export EXPORTED=yes\n"
        "WITH_COMMENT=value  # my note\n"
        "QUOTED_HASH='a#b'\n"
        "\n"
    )
    assert load_env_file(env) == ["OTD_CKAN_KEY", "EXPORTED", "WITH_COMMENT", "QUOTED_HASH"]
    assert os.environ == {
        "ALREADY_SET": "from shell",
        "OTD_CKAN_KEY": "abc123",
        "EXPORTED": "yes",
        "WITH_COMMENT": "value",
        "QUOTED_HASH": "a#b",
    }
    assert load_env_file(tmp_path / "missing.env") == []


def test_only_one_run_can_hold_the_lock(tmp_path):
    lock = tmp_path / "raw" / ".download.lock"
    with exclusive_lock(lock):
        with pytest.raises(AlreadyRunning, match="already working"):
            with exclusive_lock(lock):
                pass
    with exclusive_lock(lock):  # free again once the first run ended
        pass
