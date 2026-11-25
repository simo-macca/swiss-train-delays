from pathlib import Path

import polars as pl

from swiss_train_delays.ingest import filter_zurich_sbahn, ingest, normalise_stop_id, read_istdaten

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
    # The foreign stop of the S12 is dropped, the other four stops stay in order
    assert out["stop_id"].to_list() == [8506000, 8503003, 8503000, 8500309]


def test_ingest_writes_typed_parquet(tmp_path):
    out_path = ingest(SAMPLE, tmp_path)
    assert out_path == tmp_path / "istdaten_sample_zurich_sbahn.parquet"

    df = pl.read_parquet(out_path)
    assert df.columns[:3] == ["operating_day", "journey_id", "stop_id"]
    assert df.schema["operating_day"] == pl.Date
    for col in ["arr_scheduled", "arr_actual", "dep_scheduled", "dep_actual"]:
        assert df.schema[col] == pl.Datetime("us")
    for col in ["is_extra_journey", "is_cancelled", "is_pass_through"]:
        assert df.schema[col] == pl.Boolean

    first, stadelhofen, _, brugg = df.iter_rows(named=True)
    assert first["arr_scheduled"] is None  # first stop has no arrival
    assert stadelhofen["bpuic_raw"] == "850300301"
    assert (stadelhofen["arr_actual"] - stadelhofen["arr_scheduled"]).total_seconds() == 250
    assert brugg["is_cancelled"] and brugg["arr_actual"] is None
