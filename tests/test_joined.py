import logging
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from samples import TRAINS_SAMPLE, WEATHER_SAMPLE, debug_messages, names

from swiss_train_delays import joined, trains, weather

# The weather sample covers 24.11.2026 06:00-09:00 UTC (stamps 07:00, 08:00, 09:00, end of the
# hour). Train sample (tests/fixtures/README.md): s12 runs 06:01-06:55 UTC, s-rules 07:00-07:15
# UTC, so both have weather; s-midnight (23:10 UTC) and sn1 (21.11) have none; s-dst has no time.


@pytest.fixture
def processed(tmp_path: Path) -> Path:
    """Like data/processed: the cleaned train sample as one day, the cleaned weather sample."""
    out = tmp_path / "processed"
    cleaned = trains.ingest(TRAINS_SAMPLE, out / "trains")
    cleaned.rename(cleaned.with_name("2026-11-24.parquet"))
    raw = Path(shutil.copy(WEATHER_SAMPLE, tmp_path / "ogd-smn_sma_h_recent.csv"))
    weather.ingest(raw, out / "weather")  # -> sma_h_recent.parquet, as a real download
    return out


def join_sample(processed: Path, rule: joined.StationRule | None = None) -> pl.DataFrame:
    [path] = joined.join_all(
        processed / "trains", processed / "weather", processed / "joined", rule
    )
    return pl.read_parquet(path)


def journey(df: pl.DataFrame, journey_id: str) -> pl.DataFrame:
    return df.filter(pl.col("journey_id") == journey_id)


def test_every_train_row_stays_once_in_order_with_the_weather_added(processed):
    train_day = pl.read_parquet(processed / "trains" / "2026-11-24.parquet")
    df = join_sample(processed)
    assert df.select(train_day.columns).equals(train_day)  # nothing lost, nothing duplicated
    assert df.columns[train_day.width :] == [
        "weather_station_precipitation",
        "weather_station_temperature",
        "weather_station_pressure",
        "weather_station_wind",
        "weather_station_foehn",
        "weather_station_snow",
        "weather_station_radiation",
        "weather_station_soil",
        "weather_hour",
        "has_weather",
        *joined.PARAMETER_COLUMNS,
    ]
    assert df.schema["weather_hour"] == pl.Datetime("us", "UTC")


def test_scheduled_arrival_or_first_departure_picks_the_hour(processed):
    s12 = journey(join_sample(processed), "test:s12")
    first, stadelhofen = s12.head(2).iter_rows(named=True)
    # Winterthur: no arrival, departs 07:01 local = 06:01 UTC; Stadelhofen arrives 06:20 UTC
    assert first["arr_scheduled"] is None
    six_utc = datetime(2026, 11, 24, 6, 0, tzinfo=UTC)
    assert first["weather_hour"] == stadelhofen["weather_hour"] == six_utc
    for column in joined.STATION_COLUMNS:  # SingleStation: one station for every group
        assert set(s12[column]) == {"SMA"}


def at(hour: int, minute: int) -> datetime:
    return datetime(2026, 11, 24, hour, minute, tzinfo=UTC)


@pytest.mark.parametrize(
    ("arrival", "departure", "hour"),
    [
        pytest.param(at(6, 55), at(6, 57), at(6, 0), id="late in the hour: the hour it started"),
        pytest.param(at(6, 59), at(7, 0), at(6, 0), id="arrival and departure differ: arrival"),
        pytest.param(None, at(7, 10), at(7, 0), id="first stop: departure"),
        pytest.param(at(7, 30), None, at(7, 0), id="last stop: arrival"),
        pytest.param(None, None, None, id="no scheduled time: no hour"),
    ],
)
def test_train_hour_is_the_hour_of_the_scheduled_arrival_else_departure(arrival, departure, hour):
    utc = pl.Datetime("us", "UTC")
    rows = pl.DataFrame(
        {"arr_scheduled": [arrival], "dep_scheduled": [departure]},
        schema={"arr_scheduled": utc, "dep_scheduled": utc},
    )
    assert rows.select(joined.train_hour()).item() == hour


def test_weather_values_come_from_the_row_of_that_hour(processed):
    df = join_sample(processed)
    seven_utc = datetime(2026, 11, 24, 7, tzinfo=UTC)
    hourly = clean_weather().filter(pl.col("interval_start") == seven_utc)
    rules = journey(df, "test:s-rules")  # 08:00-08:15 local = 07:00-07:15 UTC
    assert rules["precipitation_sum_mm"].to_list() == [hourly["precipitation_sum_mm"].item()] * 6
    assert rules["precipitation_sum_mm"][0] == 0.4  # the second hour of the weather sample


def test_rows_without_time_or_published_weather_keep_empty_weather(processed):
    df = join_sample(processed)
    dst = journey(df, "test:s-dst")  # clock-change hour: no scheduled time
    assert dst["weather_hour"].null_count() == 2
    assert dst["air_temp_2m_mean_c"].null_count() == 2
    late = journey(df, "test:s-midnight")  # 23:10 UTC: no weather in the sample for that hour
    assert late["weather_hour"].null_count() == 0
    assert late["air_temp_2m_mean_c"].null_count() == 2


def test_has_weather_marks_the_rows_that_found_their_weather(processed):
    df = join_sample(processed)
    assert df["has_weather"].sum() == 12
    assert df.filter(pl.col("has_weather"))["air_temp_2m_mean_c"].null_count() == 0
    assert set(df.filter(~pl.col("has_weather"))["journey_id"]) == {
        "test:s-dst",  # no scheduled time
        "test:s-midnight",  # 23:10 UTC, outside the weather sample
        "test:sn1",  # 21.11, outside the weather sample
    }


def test_hour_with_only_empty_values_counts_as_no_weather(processed):
    # the station sent its 06:00 UTC row with every parameter empty (an outage)
    outage = clean_weather().with_columns(
        [
            pl.when(pl.col("interval_start") == at(6, 0)).then(None).otherwise(pl.col(c)).alias(c)
            for c in joined.PARAMETER_COLUMNS
        ]
    )
    outage.write_parquet(processed / "weather" / "sma_h_recent.parquet")
    df = join_sample(processed)
    s12 = journey(df, "test:s12")  # 06:01-06:55 UTC
    assert s12["has_weather"].to_list() == [False] * 6
    assert joined.summary([processed / "joined" / "2026-11-24.parquet"])["with_weather"][0] == 6


def test_days_still_waiting_for_weather_are_logged(processed, caplog):
    caplog.set_level(logging.INFO, logger="swiss_train_delays")
    join_sample(processed)
    assert caplog.messages == [
        "joining 1 train days with the weather of 1 stations",
        "2026-11-24: 2 rows wait for weather not published yet",  # s-midnight, after 08:00 UTC
        "2026-11-24: 2 rows have no weather for their hour (a gap)",  # sn1, before the weather
    ]


def test_day_with_all_its_weather_logs_nothing(processed, caplog):
    # SMA's first weather row repeated for every hour of 20-26.11: every timed row finds weather
    hours = pl.datetime_range(
        at(0, 0) - timedelta(days=4), at(0, 0) + timedelta(days=2), "1h", eager=True
    )
    every_hour = (
        clean_weather()
        .head(1)
        .drop("interval_start", "interval_end")
        .join(pl.DataFrame({"interval_start": hours}), how="cross")
        .with_columns(interval_end=pl.col("interval_start") + timedelta(hours=1))
    )
    every_hour.write_parquet(processed / "weather" / "sma_h_recent.parquet")
    caplog.set_level(logging.INFO, logger="swiss_train_delays")
    df = join_sample(processed)
    assert df["has_weather"].sum() == 16  # all but the 2 rows without a scheduled time
    assert not [m for m in caplog.messages if "wait for weather" in m or "no weather" in m]


def test_summary_counts_rows_with_and_without_weather(processed):
    [path] = joined.join_all(processed / "trains", processed / "weather", processed / "joined")
    summary = joined.summary([path])
    assert set(joined.SUMMARY_CHECKS) <= set(summary.columns)  # what a long table filters on
    assert summary.row(0, named=True) == {
        "file": "2026-11-24.parquet",
        "rows": 18,
        "with_weather": 12,  # s12 (6) and s-rules (6)
        "without_time": 2,  # s-dst
        "weather_missing": 4,  # s-midnight and sn1: hours outside the weather sample
        "stations": 1,
    }


def test_history_file_fills_hours_the_recent_file_lacks(processed):
    # sn1 runs on 21.11 around 00:10-00:35 UTC: only a history file covers that hour
    night = datetime(2026, 11, 21, 0, tzinfo=UTC)
    history = (
        clean_weather()
        .head(1)
        .with_columns(interval_start=pl.lit(night), interval_end=pl.lit(night + timedelta(hours=1)))
        .with_columns(air_temp_2m_mean_c=pl.lit(-3.0))
    )
    history.write_parquet(processed / "weather" / "sma_h_historical_2020-2029.parquet")
    sn1 = journey(join_sample(processed), "test:sn1")
    assert sn1["air_temp_2m_mean_c"].to_list() == [-3.0, -3.0]
    assert sn1["has_weather"].all()


def test_recent_file_wins_where_two_weather_files_cover_the_same_hour(processed):
    history = clean_weather().with_columns(precipitation_sum_mm=pl.lit(99.0))
    history.write_parquet(processed / "weather" / "sma_h_historical_2020-2029.parquet")
    df = join_sample(processed)
    assert 99.0 not in df["precipitation_sum_mm"].to_list()  # sma_h_recent's values are kept
    assert df.height == 18  # and no row is duplicated


@dataclass(frozen=True)
class StationPerStop:
    """A rule like option C: each stop takes the weather of its own station."""

    by_stop: dict[int, str]

    @property
    def stations(self) -> list[str]:
        return sorted({*self.by_stop.values(), "SMA"})  # SMA: every stop not in the table

    depth = 1

    def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
        return rows.with_columns(
            first_choice(pl.col("stop_id").replace_strict(self.by_stop, default="SMA"))
        )


def first_choice(station: pl.Expr) -> list[pl.Expr]:
    """station as every group's only candidate, as a rule's assign adds it."""
    return [station.alias(joined.candidate_column(g, 1)) for g in weather.GROUPS]


def test_another_station_rule_joins_each_row_with_its_station(processed):
    klo = clean_weather().with_columns(station=pl.lit("KLO"), air_temp_2m_mean_c=pl.lit(-5.0))
    klo.write_parquet(processed / "weather" / "klo_h_recent.parquet")
    rule = StationPerStop({8503003: "KLO"})  # Zürich Stadelhofen -> Kloten, the rest SMA

    df = join_sample(processed, rule)
    by_stop = journey(df, "test:s12").select(
        "stop_name", "weather_station_temperature", "air_temp_2m_mean_c", "precipitation_sum_mm"
    )
    stadelhofen = by_stop.filter(pl.col("stop_name") == "Zürich Stadelhofen").row(0)
    assert stadelhofen[1:3] == ("KLO", -5.0)  # its own station's weather, 06:00 UTC
    assert joined.summary([processed / "joined" / "2026-11-24.parquet"])["stations"][0] == 2
    others = by_stop.filter(pl.col("stop_name") != "Zürich Stadelhofen")
    assert set(others["weather_station_temperature"]) == {"SMA"}
    sma_six = clean_weather().filter(pl.col("interval_start") == at(6, 0))
    for column in ["air_temp_2m_mean_c", "precipitation_sum_mm"]:  # SMA's row of 06:00 UTC
        assert others[column].eq_missing(sma_six[column].item()).all()


def test_rule_that_assigns_a_station_without_weather_is_an_error(processed):
    class ForgetfulRule:  # lists SMA, but sends Zürich HB to a station never downloaded
        @property
        def stations(self) -> list[str]:
            return ["SMA"]

        depth = 1

        def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
            station = (
                pl.when(pl.col("stop_id") == 8503000).then(pl.lit("XYZ")).otherwise(pl.lit("SMA"))
            )
            return rows.with_columns(first_choice(station))

    with pytest.raises(ValueError, match="the station rule gave rows a station without") as error:
        join_sample(processed, ForgetfulRule())
    assert str(error.value).startswith(
        "the station rule gave rows a station without weather: "
        f"no hourly weather for station XYZ in {processed / 'weather'} "
    )


def test_row_without_a_station_gets_empty_weather(processed, caplog):
    caplog.set_level(logging.INFO, logger="swiss_train_delays")

    class PartialTable:  # like option C with a stop missing from its table
        @property
        def stations(self) -> list[str]:
            return ["SMA"]

        depth = 1

        def assign(self, rows: pl.LazyFrame) -> pl.LazyFrame:
            station = pl.when(pl.col("stop_id") != 8503000).then(pl.lit("SMA"))  # HB: no station
            return rows.with_columns(first_choice(station))

    [path] = joined.join_all(
        processed / "trains", processed / "weather", processed / "joined", PartialTable()
    )
    hb = journey(pl.read_parquet(path), "test:s-rules").filter(pl.col("stop_id") == 8503000)
    assert hb["weather_station_precipitation"].to_list() == [None]
    assert hb["air_temp_2m_mean_c"].to_list() == [None]
    summary = joined.summary([path]).row(0, named=True)
    assert (summary["with_weather"], summary["weather_missing"]) == (10, 6)  # 2 HB rows moved
    # HB on s12, s-rules and sn1 have no station; s-midnight waits; sn1's Winterthur is a gap
    assert caplog.messages == [
        "joining 1 train days with the weather of 1 stations",
        "2026-11-24: 2 rows wait for weather not published yet",
        "2026-11-24: 1 rows have no weather for their hour (a gap)",
        "2026-11-24: 3 rows have no weather station",
    ]


def picks(rows: list[tuple[int, str, str] | tuple[int, str, str, int]]) -> joined.NearestStation:
    """A NearestStation rule from (stop_id, group, station[, rank]) rows (rank 1 if left out),
    as stations.build writes them."""
    full = [(*row, 1) if len(row) == 3 else row for row in rows]
    return joined.NearestStation(
        pl.DataFrame(
            full,
            schema={
                "stop_id": pl.Int32,
                "group": pl.String,
                "station": pl.String,
                "rank": pl.UInt8,
            },
            orient="row",
        ).select("stop_id", "group", "rank", "station")
    )


def test_nearest_station_rule_takes_each_group_from_its_own_station(processed):
    klo = clean_weather().with_columns(station=pl.lit("KLO"), precipitation_sum_mm=pl.lit(7.5))
    klo.write_parquet(processed / "weather" / "klo_h_recent.parquet")
    hb, stadelhofen = 8503000, 8503003
    rule = picks(
        [
            (hb, "precipitation", "SMA"),
            (hb, "temperature", "SMA"),
            (stadelhofen, "precipitation", "KLO"),  # rain from Kloten
            (stadelhofen, "temperature", "SMA"),  # temperature from Fluntern
        ]
    )
    assert rule.stations == ["KLO", "SMA"]
    df = join_sample(processed, rule)
    row = journey(df, "test:s12").filter(pl.col("stop_id") == stadelhofen).row(0, named=True)
    assert row["weather_station_precipitation"] == "KLO"
    assert row["precipitation_sum_mm"] == 7.5
    assert row["weather_station_temperature"] == "SMA"
    sma_six = clean_weather().filter(pl.col("interval_start") == at(6, 0))
    assert row["air_temp_2m_mean_c"] == sma_six["air_temp_2m_mean_c"].item()
    assert row["weather_station_wind"] is None  # a group nobody picked: no station
    assert row["gust_1s_max_kmh"] is None
    assert row["has_weather"]  # any group with weather counts
    train_day = pl.read_parquet(processed / "trains" / "2026-11-24.parquet")
    assert df.select(train_day.columns).equals(train_day)  # every train row once, in order


def test_stop_without_picks_gets_no_station_and_no_weather(processed):
    rule = picks([(8503000, "precipitation", "SMA")])  # only Zürich HB is in the table
    df = join_sample(processed, rule)
    winterthur = journey(df, "test:s12").filter(pl.col("stop_name") == "Winterthur")
    assert winterthur["weather_station_precipitation"].to_list() == [None]
    assert winterthur["has_weather"].to_list() == [False]


def test_nearest_station_rule_reads_the_picks_of_a_file(tmp_path):
    path = tmp_path / "stop_stations.parquet"
    pl.DataFrame(
        {
            "stop_id": [1, 1],
            "group": ["snow", "snow"],
            "rank": [1, 2],
            "station": ["KLO", "SMA"],
            "distance_km": [2.0, 9.0],
        },
        schema_overrides={"stop_id": pl.Int32, "rank": pl.UInt8},
    ).write_parquet(path)
    rule = joined.NearestStation.from_file(path)
    assert rule.picked.columns == ["stop_id", "group", "rank", "station"]
    assert rule.stations == ["KLO", "SMA"]
    assert rule.depth == 2


def test_hour_missing_at_the_nearest_station_comes_from_the_fallback(processed):
    six = pl.col("interval_start") == at(6, 0)
    klo = clean_weather().with_columns(
        station=pl.lit("KLO"),
        precipitation_sum_mm=pl.when(six).then(None).otherwise(pl.lit(7.5)),  # outage at 06:00
    )
    klo.write_parquet(processed / "weather" / "klo_h_recent.parquet")
    hb, hardbruecke = 8503000, 8503020
    rule = picks(
        [
            (hb, "precipitation", "KLO", 1),
            (hb, "precipitation", "SMA", 2),  # its fallback
            (hardbruecke, "precipitation", "KLO", 1),  # no fallback
        ]
    )
    df = join_sample(processed, rule)
    hb_six = journey(df, "test:s12").filter(pl.col("stop_id") == hb).row(0, named=True)
    sma_six = clean_weather().filter(six)["precipitation_sum_mm"].item()
    assert hb_six["weather_station_precipitation"] == "SMA"  # names the station used
    assert hb_six["precipitation_sum_mm"] == sma_six
    hb_seven = journey(df, "test:s-rules").filter(pl.col("stop_id") == hb).row(0, named=True)
    assert hb_seven["weather_hour"] == at(7, 0)
    assert hb_seven["weather_station_precipitation"] == "KLO"  # the nearest has this hour
    assert hb_seven["precipitation_sum_mm"] == 7.5
    alone = journey(df, "test:s12").filter(pl.col("stop_id") == hardbruecke).row(0, named=True)
    assert alone["weather_station_precipitation"] == "KLO"  # none had a value: the first
    assert alone["precipitation_sum_mm"] is None
    train_day = pl.read_parquet(processed / "trains" / "2026-11-24.parquet")
    assert df.select(train_day.columns).equals(train_day)  # every train row once, in order


def test_missing_station_weather_is_an_error(processed):
    message = (
        f"no hourly weather for station XYZ in {processed / 'weather'} "
        "(download it with: swiss-train-delays download weather --station ...)"
    )
    with pytest.raises(joined.MissingInput) as error:
        join_sample(processed, joined.SingleStation("xyz"))
    assert str(error.value) == message


def test_station_name_is_case_insensitive(processed):
    df = join_sample(processed, joined.SingleStation("sma"))
    assert set(df["weather_station_precipitation"]) == {"SMA"}
    assert df["air_temp_2m_mean_c"].count() == 12


def test_join_all_needs_cleaned_train_days(tmp_path):
    with pytest.raises(joined.MissingInput, match="trains"):
        joined.join_all(tmp_path / "trains", tmp_path / "weather", tmp_path / "joined")
    (tmp_path / "trains").mkdir()
    with pytest.raises(joined.MissingInput, match=r"no <YYYY-MM-DD>\.parquet files in "):
        joined.join_all(tmp_path / "trains", tmp_path / "weather", tmp_path / "joined")


def test_join_all_needs_cleaned_weather(processed):
    for path in (processed / "weather").iterdir():
        path.unlink()
    with pytest.raises(joined.MissingInput, match=r"no <station>_h_<period>\.parquet files in "):
        join_sample(processed)


def test_joined_day_without_train_day_is_removed(processed, debug_logs):
    stale = processed / "joined" / "2026-11-01.parquet"  # its train day was deleted since
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    (processed / "joined" / "notes.txt").write_text("not a day")  # other files stay
    join_sample(processed)
    assert names(sorted((processed / "joined").iterdir())) == ["2026-11-24.parquet", "notes.txt"]
    assert debug_messages(debug_logs) == [
        f"removing {stale}: its train day no longer exists",
    ]


def test_join_day_on_its_own_finds_the_stations_itself(processed):
    hourly = joined.hourly_weather(processed / "weather")
    day = processed / "trains" / "2026-11-24.parquet"
    df = joined.join_day(day, hourly, joined.SingleStation()).collect()
    assert df.height == 18
    assert df["air_temp_2m_mean_c"].count() == 12


def test_train_day_without_rows_joins_to_an_empty_day(processed):
    day = processed / "trains" / "2026-11-24.parquet"
    full_schema = join_sample(processed).schema
    pl.read_parquet(day).head(0).write_parquet(day)  # e.g. a day with no S-Bahn data
    df = join_sample(processed)
    assert df.height == 0
    assert df.schema == full_schema  # same columns and types, no rows


def test_two_weather_rows_for_one_hour_are_an_error(processed):
    # hourly_weather keeps one row per station and hour; join_day checks it again
    hourly = joined.hourly_weather(processed / "weather")
    day = processed / "trains" / "2026-11-24.parquet"
    with pytest.raises(pl.exceptions.ComputeError, match="m:1 validation"):
        joined.join_day(day, pl.concat([hourly, hourly]), joined.SingleStation()).collect()


def test_output_keeps_the_day_name(processed):
    paths = joined.join_all(processed / "trains", processed / "weather", processed / "joined")
    assert names(paths) == ["2026-11-24.parquet"]


def clean_weather() -> pl.DataFrame:
    """The weather sample, cleaned (one row per hour, station SMA)."""
    return weather.clean(weather.read_weather(WEATHER_SAMPLE))
