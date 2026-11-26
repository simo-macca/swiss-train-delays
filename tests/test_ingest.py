import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest

from swiss_train_delays.ingest import (
    filter_zurich_sbahn,
    ingest,
    ingest_all,
    local_to_utc,
    normalise_stop_id,
    read_istdaten,
)

SAMPLE = Path(__file__).parent / "fixtures" / "istdaten_sample.csv"


def s12(df: pl.DataFrame) -> pl.DataFrame:
    """The main test journey of the sample: S12 Winterthur - Zürich - Brugg."""
    return df.filter(pl.col("journey_id") == "test:s12")


def test_normalise_stop_id_handles_all_bpuic_formats():
    raw = pl.Series(
        "bpuic",
        [
            "8503000",  # 7 digits
            "850300301",  # 9 digits: stop + 2-digit suffix
            "ch:1:sloid:3000:0:1",  # Swiss SLOID without the 85 prefix
            "ch:1:sloid:91000",  # Swiss SLOID, 5-digit number
            "ch:1:sloid:1300133:0:5",  # foreign SLOID with a full code
            "1300142LUINO1",  # unknown foreign format
            None,
        ],
    )
    result = pl.select(normalise_stop_id(pl.lit(raw))).to_series().to_list()
    assert result == [8503000, 8503003, 8503000, 8591000, 1300133, None, None]


def test_filter_keeps_swiss_stops_of_sbahn_journeys_through_zurich():
    out = filter_zurich_sbahn(read_istdaten(SAMPLE)).collect()

    # Dropped: Bern S1 (no Zürich stop), IC (not S-Bahn), bus (not a train) and a cancelled
    # single-row journey without category. Kept: the night S-Bahn SN1 (category SN) and an
    # S-Bahn whose line is only "S" (no number), as some SBB journeys are written.
    assert sorted(out["FAHRT_BEZEICHNER"].unique()) == ["test:s-midnight", "test:s12", "test:sn1"]
    # The foreign stop of the S12 is dropped, the other six stops stay in order
    s12_stops = out.filter(pl.col("FAHRT_BEZEICHNER") == "test:s12")["stop_id"].to_list()
    assert s12_stops == [8506000, 8503003, 8503000, 8503020, 8503001, 8500309]


def test_ingest_writes_typed_parquet(tmp_path):
    out_path = ingest(SAMPLE, tmp_path)
    assert out_path == tmp_path / "istdaten_sample_zurich_sbahn.parquet"

    df = pl.read_parquet(out_path)
    assert df.columns[:3] == ["operating_day", "journey_id", "stop_id"]
    assert df.schema["operating_day"] == pl.Date
    for col in ["arr_scheduled", "arr_actual", "dep_scheduled", "dep_actual"]:
        assert df.schema[col] == pl.Datetime("us", "UTC")
    for col in ["is_extra_journey", "is_cancelled", "is_pass_through"]:
        assert df.schema[col] == pl.Boolean

    first, stadelhofen, *_, brugg = s12(df).iter_rows(named=True)
    assert first["arr_scheduled"] is None  # first stop has no arrival
    assert stadelhofen["bpuic_raw"] == "850300301"
    # 07:20 Swiss winter time (CET, UTC+1) is 06:20 UTC
    assert stadelhofen["arr_scheduled"] == datetime(2026, 11, 24, 6, 20, tzinfo=UTC)
    assert brugg["is_cancelled"] and brugg["arr_actual"] is None


def test_delay_label_only_for_confirmed_arrivals(tmp_path):
    df = s12(pl.read_parquet(ingest(SAMPLE, tmp_path)))
    labels = df.select("stop_name", "arr_status", "arr_delay_min", "is_delayed").rows()
    assert labels == [
        ("Winterthur", None, None, None),  # first stop: no arrival
        ("Zürich Stadelhofen", "REAL", 250 / 60, True),
        ("Zürich HB", "REAL", 3.0, True),  # exactly 3 min counts as delayed
        ("Zürich Hardbrücke", "PROGNOSE", None, None),  # 5 min, but never confirmed
        ("Zürich Altstetten", "REAL", 179 / 60, False),  # 2:59 is not delayed
        ("Brugg AG", "UNBEKANNT", None, None),  # cancelled
    ]


def test_journey_after_midnight_keeps_its_operating_day(tmp_path):
    df = pl.read_parquet(ingest(SAMPLE, tmp_path)).filter(pl.col("journey_id") == "test:s-midnight")
    oerlikon, flughafen = df.iter_rows(named=True)
    # Operating day 24.11, but the times are on the calendar day 25.11 (local)
    assert oerlikon["operating_day"] == flughafen["operating_day"] == date(2026, 11, 24)
    assert oerlikon["line"] == "S"
    # 25.11 00:10 CET is still 24.11 23:10 UTC
    assert flughafen["arr_scheduled"] == datetime(2026, 11, 24, 23, 10, tzinfo=UTC)
    assert flughafen["arr_delay_min"] == 4.5 and flughafen["is_delayed"]


def test_night_sbahn_is_kept(tmp_path):
    df = pl.read_parquet(ingest(SAMPLE, tmp_path)).filter(pl.col("journey_id") == "test:sn1")
    assert df["service_category"].to_list() == ["SN", "SN"]
    assert df["stop_name"].to_list() == ["Zürich HB", "Winterthur"]
    assert df["arr_delay_min"].to_list() == [None, 1.0]


def test_ingest_all_processes_only_daily_istdaten_files(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    shutil.copy(SAMPLE, raw / "2026-11-25_istdaten.csv")
    shutil.copy(SAMPLE, raw / "2026-11-24_IstDaten.csv")  # upper-case name as on the dataset page
    (raw / "ogd-smn_sma_h_recent.csv").write_text("station_abbr;reference_timestamp\n")

    out = ingest_all(raw, tmp_path / "out")
    # The weather file is skipped; files are processed in date order
    assert [p.name for p in out] == [
        "2026-11-24_IstDaten_zurich_sbahn.parquet",
        "2026-11-25_istdaten_zurich_sbahn.parquet",
    ]
    assert all(pl.read_parquet(p).height > 0 for p in out)


def test_ingest_all_fails_without_daily_files(tmp_path):
    (tmp_path / "ogd-smn_sma_h_recent.csv").write_text("station_abbr;reference_timestamp\n")
    with pytest.raises(FileNotFoundError):
        ingest_all(tmp_path)  # only a weather CSV: nothing to ingest


def test_local_to_utc_refuses_to_guess_at_clock_changes():
    def convert(local: str) -> pl.DataFrame:
        t = pl.lit(local).str.strptime(pl.Datetime("us"), "%Y-%m-%d %H:%M")
        return pl.select(local_to_utc(t))

    assert convert("2026-07-01 12:00").item() == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)  # CEST
    with pytest.raises(pl.exceptions.ComputeError):
        convert("2026-10-25 02:30")  # exists twice (clocks go back)
    with pytest.raises(pl.exceptions.ComputeError):
        convert("2026-03-29 02:30")  # doesn't exist (clocks go forward)
