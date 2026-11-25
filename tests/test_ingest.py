from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from swiss_train_delays.ingest import (
    filter_zurich_sbahn,
    ingest,
    local_to_utc,
    normalise_stop_id,
    read_istdaten,
)

SAMPLE = Path(__file__).parent / "fixtures" / "istdaten_sample.csv"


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

    # Bern S1 (no Zürich stop), IC (not S-Bahn) and bus (not a train) are dropped
    assert out["FAHRT_BEZEICHNER"].unique().to_list() == ["test:s12"]
    # The foreign stop of the S12 is dropped, the other six stops stay in order
    assert out["stop_id"].to_list() == [8506000, 8503003, 8503000, 8503020, 8503001, 8500309]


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

    first, stadelhofen, *_, brugg = df.iter_rows(named=True)
    assert first["arr_scheduled"] is None  # first stop has no arrival
    assert stadelhofen["bpuic_raw"] == "850300301"
    # 07:20 Swiss winter time (CET, UTC+1) is 06:20 UTC
    assert stadelhofen["arr_scheduled"] == datetime(2026, 11, 24, 6, 20, tzinfo=UTC)
    assert brugg["is_cancelled"] and brugg["arr_actual"] is None


def test_delay_label_only_for_confirmed_arrivals(tmp_path):
    df = pl.read_parquet(ingest(SAMPLE, tmp_path))
    labels = df.select("stop_name", "arr_status", "arr_delay_min", "is_delayed").rows()
    assert labels == [
        ("Winterthur", None, None, None),  # first stop: no arrival
        ("Zürich Stadelhofen", "REAL", 250 / 60, True),
        ("Zürich HB", "REAL", 3.0, True),  # exactly 3 min counts as delayed
        ("Zürich Hardbrücke", "PROGNOSE", None, None),  # 5 min, but never confirmed
        ("Zürich Altstetten", "REAL", 179 / 60, False),  # 2:59 is not delayed
        ("Brugg AG", "UNBEKANNT", None, None),  # cancelled
    ]


def test_local_to_utc_refuses_to_guess_at_clock_changes():
    def convert(local: str) -> pl.DataFrame:
        t = pl.lit(local).str.strptime(pl.Datetime("us"), "%Y-%m-%d %H:%M")
        return pl.select(local_to_utc(t))

    assert convert("2026-07-01 12:00").item() == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)  # CEST
    with pytest.raises(pl.exceptions.ComputeError):
        convert("2026-10-25 02:30")  # exists twice (clocks go back)
    with pytest.raises(pl.exceptions.ComputeError):
        convert("2026-03-29 02:30")  # doesn't exist (clocks go forward)
