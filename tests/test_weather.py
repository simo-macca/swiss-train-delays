import shutil
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from swiss_train_delays.weather import (
    EXPECTED_HEADER,
    clean,
    ingest_all,
    read_weather,
    summary,
)

SAMPLE = Path(__file__).parent / "fixtures" / "weather_sample.csv"


def test_clean_types_names_and_utc_interval():
    df = clean(read_weather(SAMPLE))

    assert df.columns[:3] == ["station", "interval_start", "interval_end"]
    assert df.width == 3 + len(EXPECTED_HEADER) - 2  # station, 2 times, 34 parameters
    assert df.schema["interval_end"] == pl.Datetime("us", "UTC")
    assert df.schema["air_temp_2m_mean_c"] == pl.Float64
    assert df.schema["snow_depth_cm"] == pl.Int32  # "Integer" in the parameter list

    # Sorted by time; the stamp is the end of the hour, the start is one hour earlier
    assert df["interval_end"].to_list() == [
        datetime(2026, 11, 24, h, 0, tzinfo=UTC) for h in (7, 8, 9)
    ]
    second = df.row(1, named=True)
    assert second["interval_start"] == datetime(2026, 11, 24, 7, 0, tzinfo=UTC)
    assert second["precipitation_sum_mm"] == 0.4
    assert second["sunshine_sum_min"] == 12


def test_empty_fields_become_null():
    df = clean(read_weather(SAMPLE))
    last = df.row(2, named=True)
    assert last["snow_depth_cm"] is None and last["wind_speed_mean_kmh"] is None
    # Parameters not measured at the station are empty columns
    assert df["soil_temp_5cm_c"].null_count() == df.height


def test_unexpected_header_fails(tmp_path):
    bad = tmp_path / "ogd-smn_sma_h_recent.csv"
    bad.write_text(";".join([*EXPECTED_HEADER, "new_param"]) + "\n")
    with pytest.raises(ValueError, match="extra \\['new_param'\\]"):
        read_weather(bad)


def test_non_numeric_value_fails():
    raw = read_weather(SAMPLE).with_columns(pl.lit("n/a").alias("tre200h0"))
    with pytest.raises(pl.exceptions.InvalidOperationError):
        clean(raw)


def test_duplicate_hour_fails():
    raw = read_weather(SAMPLE)
    with pytest.raises(ValueError, match="duplicate hours"):
        clean(pl.concat([raw, raw.head(1)]))


def test_ingest_names_output_after_station_and_period(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    shutil.copy(SAMPLE, raw / "ogd-smn_sma_h_recent.csv")
    for name in [
        "ogd-smn_sma_d_recent.csv",  # daily, not hourly
        "ogd-smn_sma_t_now.csv",  # 10 minutes, not hourly
        "2026-11-24_istdaten.csv",  # train data
    ]:
        (raw / name).touch()

    out = ingest_all(raw, tmp_path / "out")
    assert out == [tmp_path / "out" / "sma_h_recent.parquet"]
    assert pl.read_parquet(out[0]).height == 3


def test_ingest_all_fails_without_hourly_files(tmp_path):
    (tmp_path / "2026-11-24_istdaten.csv").touch()
    with pytest.raises(FileNotFoundError):
        ingest_all(tmp_path)


def test_summary_counts_missing_hours_per_station(tmp_path):
    raw = read_weather(SAMPLE)
    # second station with only the first and last hour: one hour missing in between
    klo = raw.filter(pl.col("reference_timestamp") != "24.11.2026 08:00").with_columns(
        station_abbr=pl.lit("KLO")
    )
    path = tmp_path / "two_stations.parquet"
    clean(pl.concat([raw, klo])).write_parquet(path)

    s = summary([path])
    assert s.select("station", "rows", "missing_hours", "empty_parameters").rows() == [
        ("KLO", 2, 1, 9),
        ("SMA", 3, 0, 9),
    ]
