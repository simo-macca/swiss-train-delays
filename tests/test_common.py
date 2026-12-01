import polars as pl
import pytest

from swiss_train_delays.common import write_parquet


def test_write_parquet_leaves_no_truncated_file_on_failure(tmp_path):
    failing = pl.LazyFrame({"x": ["a"]}).select(pl.col("x").cast(pl.Int64))  # fails when run
    with pytest.raises(pl.exceptions.InvalidOperationError):
        write_parquet(failing, tmp_path / "day.parquet")
    assert list(tmp_path.iterdir()) == []  # no day.parquet and no temporary folder left


def test_write_parquet_writes_the_final_file(tmp_path):
    out = write_parquet(pl.DataFrame({"x": [1]}), tmp_path / "sub" / "day.parquet")
    assert pl.read_parquet(out)["x"].to_list() == [1]
    assert [p.name for p in out.parent.iterdir()] == ["day.parquet"]
