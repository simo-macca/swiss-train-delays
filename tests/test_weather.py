import shutil
from collections.abc import Sequence
from datetime import UTC, datetime

import polars as pl
import pytest
from samples import WEATHER_SAMPLE

from swiss_train_delays.weather import (
    EXPECTED_HEADER,
    GROUPS,
    PARAMETERS,
    SUMMARY_CHECKS,
    clean,
    group_columns,
    ingest_all,
    read_weather,
    summary,
)


def test_clean_types_names_and_utc_interval():
    df = clean(read_weather(WEATHER_SAMPLE))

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
    df = clean(read_weather(WEATHER_SAMPLE))
    last = df.row(2, named=True)
    assert last["snow_depth_cm"] is None
    assert last["wind_speed_mean_kmh"] is None
    # Parameters not measured at the station are empty columns
    assert df["soil_temp_5cm_c"].null_count() == df.height


@pytest.mark.parametrize(
    ("header", "message"),
    [
        pytest.param(
            [*EXPECTED_HEADER, "new_param"], r"missing \[\], extra \['new_param'\]", id="extra"
        ),
        pytest.param(EXPECTED_HEADER[:-1], r"missing \['tso020hs'\], extra \[\]", id="missing"),
        pytest.param(
            [EXPECTED_HEADER[1], EXPECTED_HEADER[0], *EXPECTED_HEADER[2:]],
            "columns in an unexpected order",
            id="order",
        ),
    ],
)
def test_unexpected_header_fails(tmp_path, header: Sequence[str], message: str):
    bad = tmp_path / "ogd-smn_sma_h_recent.csv"
    bad.write_text(";".join(header) + "\n")
    with pytest.raises(ValueError, match=message):
        read_weather(bad)


def test_non_numeric_value_fails():
    raw = read_weather(WEATHER_SAMPLE).with_columns(pl.lit("n/a").alias("tre200h0"))
    with pytest.raises(pl.exceptions.InvalidOperationError):
        clean(raw)


def test_duplicate_hour_fails():
    raw = read_weather(WEATHER_SAMPLE)
    # names the station and the hour (end), so the row can be found in the file
    duplicate = r"duplicate hours: \[\('SMA', datetime\.datetime\(2026, 11, 24, 8, 0,"
    with pytest.raises(ValueError, match=duplicate):
        clean(pl.concat([raw, raw.head(1)]))


def test_ingest_names_output_after_station_and_period(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    shutil.copy(WEATHER_SAMPLE, raw / "ogd-smn_sma_h_recent.csv")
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
    raw = read_weather(WEATHER_SAMPLE)
    # second station with only the first and last hour: one hour missing in between
    klo = raw.filter(pl.col("reference_timestamp") != "24.11.2026 08:00").with_columns(
        station_abbr=pl.lit("KLO")
    )
    both = clean(pl.concat([raw, klo]))
    assert both["station"].to_list() == ["KLO"] * 2 + ["SMA"] * 3  # by station, then hour
    path = tmp_path / "two_stations.parquet"
    both.write_parquet(path)
    only_sma = tmp_path / "a_one_station.parquet"
    clean(raw).write_parquet(only_sma)

    s = summary([path, only_sma])
    first, last = datetime(2026, 11, 24, 7, tzinfo=UTC), datetime(2026, 11, 24, 9, tzinfo=UTC)
    assert s.rows() == [  # by file, then station
        ("a_one_station.parquet", "SMA", 3, first, last, 0, 9),
        ("two_stations.parquet", "KLO", 2, first, last, 1, 9),
        ("two_stations.parquet", "SMA", 3, first, last, 0, 9),
    ]
    assert s.columns == [
        "file",
        "station",
        "rows",
        "first_end_utc",
        "last_end_utc",
        "missing_hours",
        "empty_parameters",
    ]
    assert set(SUMMARY_CHECKS) <= set(s.columns)  # what a long table filters on


def test_every_parameter_is_in_exactly_one_group():
    grouped = [code for _, codes in GROUPS.values() for code in codes]
    assert sorted(grouped) == sorted(PARAMETERS)
    for key, codes in GROUPS.values():
        assert key in codes  # the key parameter belongs to its own group


def test_group_columns_are_the_english_names():
    assert group_columns("precipitation") == ("precipitation_sum_mm",)
    assert group_columns("foehn") == ("foehn_minutes",)
