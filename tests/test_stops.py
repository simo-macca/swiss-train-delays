import shutil

import polars as pl
import pytest
from samples import STOPS_SAMPLE

from swiss_train_delays import stops


def test_service_points_become_one_row_per_stop_with_place_and_height(tmp_path):
    df = pl.read_parquet(stops.ingest(STOPS_SAMPLE, tmp_path))
    assert df.columns == ["stop_id", "stop_name", "lv95_east_m", "lv95_north_m", "height_m"]
    assert df.schema["stop_id"] == pl.Int32
    hb = df.filter(pl.col("stop_id") == 8503000).row(0, named=True)
    assert hb == {
        "stop_id": 8503000,
        "stop_name": "Zürich HB",
        "lv95_east_m": 2683189.6,
        "lv95_north_m": 1248066.0,
        "height_m": 407.7,
    }
    assert df["stop_id"].is_sorted()


def test_stop_without_coordinates_stays_with_empty_place(tmp_path):
    path = stops.ingest(STOPS_SAMPLE, tmp_path)
    df = pl.read_parquet(path)
    assert df.filter(pl.col("stop_id") == 8509999)["lv95_east_m"].to_list() == [None]
    summary = stops.summary([path]).row(0, named=True)
    assert summary["stops"] == 13
    assert summary["without_coordinates"] == 1
    assert (summary["lowest_m"], summary["highest_m"]) == (352.1, 441.7)


def test_missing_needed_column_is_an_error(tmp_path):
    text = STOPS_SAMPLE.read_text().replace("lv95North", "north")
    (tmp_path / "in.csv").write_text(text)
    with pytest.raises(ValueError, match=r"needed columns missing: \['lv95North'\]"):
        stops.ingest(tmp_path / "in.csv", tmp_path / "out")


def test_stop_number_listed_twice_is_an_error(tmp_path):
    lines = STOPS_SAMPLE.read_text().splitlines()
    (tmp_path / "in.csv").write_text("\n".join([*lines, lines[2]]) + "\n")
    with pytest.raises(ValueError, match=r"stop numbers listed twice: \[8503000\]"):
        stops.ingest(tmp_path / "in.csv", tmp_path / "out")


def test_coordinate_that_is_not_a_number_is_an_error(tmp_path):
    text = STOPS_SAMPLE.read_text().replace("2683189.6", "east")
    (tmp_path / "in.csv").write_text(text)
    with pytest.raises(pl.exceptions.InvalidOperationError):
        stops.ingest(tmp_path / "in.csv", tmp_path / "out")


def test_ingest_all_cleans_the_list_in_the_folder(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    shutil.copy(STOPS_SAMPLE, raw / "actual-date-swiss-service-point.csv")
    (raw / "other.csv").write_text("not the list")
    [path] = stops.ingest_all(raw, tmp_path / "out")
    assert path == tmp_path / "out" / "service_points.parquet"


def test_ingest_all_without_the_list_is_an_error(tmp_path):
    (tmp_path / "raw").mkdir()
    with pytest.raises(FileNotFoundError, match=r"actual-date-swiss-service-point\.csv"):
        stops.ingest_all(tmp_path / "raw", tmp_path / "out")


def test_height_zero_means_not_recorded(tmp_path):
    df = pl.read_parquet(stops.ingest(STOPS_SAMPLE, tmp_path))
    assert df.filter(pl.col("stop_id") == 8509998)["height_m"].to_list() == [None]
