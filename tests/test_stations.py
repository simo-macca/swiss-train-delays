import shutil

import polars as pl
import pytest
from samples import (
    META_INVENTORY_SAMPLE,
    META_STATIONS_SAMPLE,
    STOPS_SAMPLE,
    TRAINS_SAMPLE,
    warning_messages,
)

from swiss_train_delays import stations, stops, trains, weather

HB, AIRPORT, BRUGG = 8503000, 8503016, 8500309


@pytest.fixture
def inputs(tmp_path):
    """Like data/: one cleaned train day, the cleaned stops, the station list and inventory."""
    out, meta = tmp_path / "processed", tmp_path / "raw" / "weather"
    trains.ingest(TRAINS_SAMPLE, out / "trains").rename(out / "trains" / "2026-11-24.parquet")
    stops.ingest(STOPS_SAMPLE, out / "stops")
    meta.mkdir(parents=True)
    shutil.copy(META_STATIONS_SAMPLE, meta / stations.META_STATIONS)
    shutil.copy(META_INVENTORY_SAMPLE, meta / stations.META_INVENTORY)
    return out, meta


def build(inputs) -> pl.DataFrame:
    out, meta = inputs
    path = stations.build(out / "trains", out / "stops", meta, out / "stations")
    return pl.read_parquet(path)


def pick(df: pl.DataFrame, stop_id: int, group: str, rank: int = 1) -> str | None:
    row = df.filter(pl.col("stop_id") == stop_id, pl.col("group") == group, pl.col("rank") == rank)
    return row["station"].item() if row.height else None


def test_station_list_is_read_with_its_accents_and_upper_case_names():
    df = stations.read_stations(META_STATIONS_SAMPLE)
    assert df.columns == ["station", "station_name", "lv95_east_m", "lv95_north_m", "height_m"]
    assert df.filter(pl.col("station") == "LAE")["station_name"].item() == "Lägern"


def test_a_station_measures_a_group_when_it_measures_its_key_parameter_since_the_start():
    measured = stations.measured_groups(META_INVENTORY_SAMPLE)
    groups = {s: set(measured.filter(pl.col("station") == s)["group"]) for s in ("SMA", "LAE")}
    # SMA's soil sensor stopped in 2007; it is the only one with a foehn index
    assert groups["SMA"] == set(weather.GROUPS) - {"soil"}
    # LAE's rain gauge starts in October 2025, after the first train day
    assert "precipitation" not in groups["LAE"]
    assert "temperature" in groups["LAE"]


def test_daily_parameters_are_not_key_parameters():
    measured = stations.measured_groups(META_INVENTORY_SAMPLE)
    assert measured.filter(pl.col("station") == "KLO").height == 7  # rre150d0 is not a group


def test_each_stop_gets_the_nearest_station_for_each_group(inputs):
    df = build(inputs)
    assert pick(df, HB, "precipitation") == "SMA"  # Fluntern is 2 km away, Kloten 11 km
    assert pick(df, AIRPORT, "precipitation") == "KLO"  # the airport is next to Kloten
    assert pick(df, HB, "soil") == "KLO"  # SMA measures no soil any more
    assert pick(df, AIRPORT, "foehn") == "SMA"  # only SMA has a foehn index


def test_the_next_nearest_station_is_the_fallback(inputs):
    df = build(inputs)
    assert pick(df, HB, "precipitation", rank=2) == "KLO"
    assert pick(df, AIRPORT, "precipitation", rank=2) == "SMA"
    assert pick(df, AIRPORT, "foehn", rank=2) is None  # only one station has a foehn index
    assert df["rank"].max() == stations.STATIONS_PER_GROUP


def test_hilltop_station_too_far_above_the_stop_is_left_out(inputs):
    df = build(inputs)
    # Uetliberg (854 m) is the nearest radiation station to Zürich Wiedikon (405 m)
    assert pick(df, 8503011, "radiation") == "SMA"
    assert "UEB" not in df["station"].to_list()
    assert "LAE" not in df["station"].to_list()
    # Brugg (352 m): SMA (604 m) is 252 m higher, so Brugg gets no foehn station at all
    assert pick(df, BRUGG, "foehn") is None


def test_distance_and_height_difference_are_kept(inputs):
    df = build(inputs)
    row = df.filter(
        pl.col("stop_id") == HB, pl.col("group") == "precipitation", pl.col("rank") == 1
    )
    assert row["distance_km"].item() == pytest.approx(2.06, abs=0.01)
    assert row["height_diff_m"].item() == pytest.approx(604.0 - 407.7)


@pytest.mark.parametrize(
    ("stop_height", "limit", "expected"),
    [
        pytest.param(400.0, stations.MAX_HEIGHT_DIFF_M, "LOW", id="default-skips-high"),
        pytest.param(400.0, 300.0, "HIGH", id="wider-takes-high"),
        pytest.param(None, stations.MAX_HEIGHT_DIFF_M, "HIGH", id="stop-without-height-no-check"),
    ],
)
def test_height_limit(stop_height, limit, expected):
    stop_points = pl.DataFrame(
        {"stop_id": [1], "lv95_east_m": [0.0], "lv95_north_m": [0.0], "height_m": [stop_height]},
        schema_overrides={"height_m": pl.Float64},
    )
    station_list = pl.DataFrame(
        {
            "station": ["HIGH", "LOW"],
            "station_name": ["high", "low"],
            "lv95_east_m": [1000.0, 5000.0],
            "lv95_north_m": [0.0, 0.0],
            "height_m": [700.0, 420.0],
        }
    )
    measured = pl.DataFrame({"station": ["HIGH", "LOW"], "group": ["snow", "snow"]})
    picked = stations.nearest(stop_points, station_list, measured, max_height_diff_m=limit)
    assert picked.filter(pl.col("rank") == 1)["station"].item() == expected


def test_stop_without_coordinates_gets_no_station_and_a_warning(inputs, caplog):
    out, _ = inputs
    df = pl.read_parquet(out / "stops" / stops.OUT_NAME)
    df.filter(pl.col("stop_id") != AIRPORT).write_parquet(out / "stops" / stops.OUT_NAME)
    picked = build(inputs)
    assert AIRPORT not in picked["stop_id"].to_list()
    assert warning_messages(caplog) == [f"no coordinates for 1 stops (no weather): [{AIRPORT}]"]


def test_only_the_stops_of_the_train_data_get_stations(inputs):
    df = build(inputs)
    assert 8509999 not in df["stop_id"].to_list()  # in the stop list, not in the train sample
    assert df["stop_id"].n_unique() == 11


@pytest.mark.parametrize(
    "only_klo", [pytest.param(False, id="sma-picked"), pytest.param(True, id="sma-not-picked")]
)
def test_needed_stations_include_sma(inputs, tmp_path, only_klo):
    out, meta = inputs
    path = stations.build(out / "trains", out / "stops", meta, out / "stations")
    if only_klo:
        path = tmp_path / "klo.parquet"
        pl.read_parquet(out / "stations" / stations.OUT_NAME).filter(
            pl.col("station") == "KLO"
        ).write_parquet(path)
    assert stations.needed(path) == ["KLO", "SMA"]


@pytest.mark.parametrize(
    "remove",
    [
        pytest.param("stops/service_points.parquet", id="no stops"),
        pytest.param("trains/2026-11-24.parquet", id="no train days"),
    ],
)
def test_missing_input_is_reported_before_writing(inputs, remove):
    out, meta = inputs
    (out / remove).unlink()
    with pytest.raises(stations.MissingInput):
        stations.build(out / "trains", out / "stops", meta, out / "stations")
    assert not (out / "stations").exists()


def test_missing_station_list_is_reported(inputs):
    out, meta = inputs
    (meta / stations.META_STATIONS).unlink()
    with pytest.raises(stations.MissingInput, match=r"ogd-smn_meta_stations\.csv"):
        stations.build(out / "trains", out / "stops", meta, out / "stations")
