import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest
from samples import TRAINS_SAMPLE, names  # its test journeys: tests/fixtures/README.md

from swiss_train_delays.trains import (
    SUMMARY_CHECKS,
    filter_zurich_sbahn,
    ingest,
    ingest_all,
    local_to_utc,
    normalise_stop_id,
    read_istdaten,
    stage,
    summary,
)


@pytest.fixture
def cleaned(tmp_path: Path) -> pl.DataFrame:
    """The train sample, cleaned. Once per test, not once per module: mutmut links a function
    only to the tests that run it, so with a shared fixture only the first test would be run
    against the mutants of trains.clean."""
    return pl.read_parquet(ingest(TRAINS_SAMPLE, tmp_path / "cleaned"))


def journey(df: pl.DataFrame, journey_id: str) -> pl.DataFrame:
    """The rows of one test journey, e.g. "test:s12" (S12 Winterthur - Zürich - Brugg)."""
    return df.filter(pl.col("journey_id") == journey_id)


def sample_variant(tmp_path: Path, name: str, replace: dict[str, str]) -> Path:
    """The train sample with some text replaced, written as tmp_path/name."""
    text = TRAINS_SAMPLE.read_text(encoding="utf-8")
    for old, new in replace.items():
        assert old in text, f"{old!r} is not in the sample"
        text = text.replace(old, new)
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def stop_row(
    journey_id: str,
    bpuic: str,
    name: str,
    arr: str,
    dep: str,
    product: str = "Zug",
    flags: str = "false",
) -> str:
    """One IstDaten row on 24.11.2026: an S-Bahn stop with scheduled times only ("07:24" or "")."""

    def time(t: str) -> str:
        return f"24.11.2026 {t}" if t else ""

    return ";".join(
        [
            *("24.11.2026", journey_id, "85:11", "SBB", "SBB", product, "1", "S1", "", "S"),
            *(flags, flags, bpuic, name, time(arr), "", "", time(dep), "", "", flags, ""),
        ]
    )


def write_day(tmp_path: Path, rows: list[str]) -> Path:
    """A daily CSV with the sample's header and the given rows."""
    header = TRAINS_SAMPLE.read_text(encoding="utf-8").splitlines()[0]
    path = tmp_path / "2026-11-24_istdaten.csv"
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("bpuic", "stop_id"),
    [
        pytest.param("8503000", 8503000, id="7 digits"),
        pytest.param("850300301", 8503003, id="9 digits: stop + 2-digit suffix"),
        pytest.param("ch:1:sloid:3000:0:1", 8503000, id="Swiss SLOID without the 85 prefix"),
        pytest.param("ch:1:sloid:91000", 8591000, id="Swiss SLOID, 5-digit number"),
        pytest.param("ch:1:sloid:1300133:0:5", 1300133, id="foreign SLOID with a full code"),
        pytest.param("ch:1:sloid:99999", 8599999, id="largest Swiss SLOID number (5 digits)"),
        pytest.param("ch:1:sloid:100000", 100000, id="6 digits: taken as a full code"),
        pytest.param("ch:1:sloid:99999999999", None, id="too long for a stop code"),
        pytest.param("85030001", None, id="8 digits: no known format"),
        pytest.param("1300142LUINO1", None, id="unknown foreign format"),
        pytest.param(None, None, id="empty"),
    ],
)
def test_normalise_stop_id_handles_all_bpuic_formats(bpuic: str | None, stop_id: int | None):
    raw = pl.Series("bpuic", [bpuic], dtype=pl.String)
    assert pl.select(normalise_stop_id(pl.lit(raw))).item() == stop_id


def test_filter_keeps_swiss_stops_of_sbahn_journeys_through_zurich():
    out = filter_zurich_sbahn(read_istdaten(TRAINS_SAMPLE)).collect()

    # Dropped: Bern S1 (no Zürich stop), IC (not S-Bahn), bus (not a train) and a cancelled
    # single-row journey without category. Kept: the night S-Bahn SN1 (category SN) and an
    # S-Bahn whose line is only "S" (no number), as some SBB journeys are written.
    assert sorted(out["FAHRT_BEZEICHNER"].unique()) == [
        "test:s-dst",
        "test:s-midnight",
        "test:s-rules",
        "test:s12",
        "test:sn1",
    ]
    # The foreign stop of the S12 is dropped, the other six stops stay in order
    s12_stops = out.filter(pl.col("FAHRT_BEZEICHNER") == "test:s12")["stop_id"].to_list()
    assert s12_stops == [8506000, 8503003, 8503000, 8503020, 8503001, 8500309]


def test_ingest_writes_typed_parquet(tmp_path):
    out_path = ingest(TRAINS_SAMPLE, tmp_path)
    assert out_path == tmp_path / "trains_sample.parquet"

    df = pl.read_parquet(out_path)
    assert df.columns[:3] == ["operating_day", "journey_id", "stop_id"]
    assert df.schema["operating_day"] == pl.Date
    for col in ["arr_scheduled", "arr_actual", "dep_scheduled", "dep_actual"]:
        assert df.schema[col] == pl.Datetime("us", "UTC")
    for col in ["is_extra_journey", "is_cancelled", "is_pass_through"]:
        assert df.schema[col] == pl.Boolean

    first, stadelhofen, *_, brugg = journey(df, "test:s12").iter_rows(named=True)
    assert first["arr_scheduled"] is None  # first stop has no arrival
    assert stadelhofen["bpuic_raw"] == "850300301"
    # 07:20 Swiss winter time (CET, UTC+1) is 06:20 UTC
    assert stadelhofen["arr_scheduled"] == datetime(2026, 11, 24, 6, 20, tzinfo=UTC)
    assert brugg["is_cancelled"]
    assert brugg["arr_actual"] is None


def test_delay_label_only_for_confirmed_arrivals(cleaned):
    s12 = journey(cleaned, "test:s12")
    labels = s12.select("stop_name", "arr_status", "arr_delay_min", "is_delayed").rows()
    assert labels == [
        ("Winterthur", None, None, None),  # first stop: no arrival
        ("Zürich Stadelhofen", "REAL", 250 / 60, True),
        ("Zürich HB", "REAL", 3.0, True),  # exactly 3 min counts as delayed
        ("Zürich Hardbrücke", "PROGNOSE", None, None),  # 5 min, but never confirmed
        ("Zürich Altstetten", "REAL", 179 / 60, False),  # 2:59 is not delayed
        ("Brugg AG", "UNBEKANNT", None, None),  # cancelled
    ]


def test_journey_after_midnight_keeps_its_operating_day(cleaned):
    oerlikon, flughafen = journey(cleaned, "test:s-midnight").iter_rows(named=True)
    # Operating day 24.11, but the times are on the calendar day 25.11 (local)
    assert oerlikon["operating_day"] == flughafen["operating_day"] == date(2026, 11, 24)
    assert oerlikon["line"] == "S"
    # 25.11 00:10 CET is still 24.11 23:10 UTC
    assert flughafen["arr_scheduled"] == datetime(2026, 11, 24, 23, 10, tzinfo=UTC)
    assert flughafen["arr_delay_min"] == 4.5
    assert flughafen["is_delayed"]


def test_night_sbahn_is_kept(cleaned):
    df = journey(cleaned, "test:sn1")
    assert df["service_category"].to_list() == ["SN", "SN"]
    assert df["stop_name"].to_list() == ["Zürich HB", "Winterthur"]
    assert df["arr_delay_min"].to_list() == [None, 1.0]


def test_ingest_all_processes_only_daily_istdaten_files(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    shutil.copy(TRAINS_SAMPLE, raw / "2026-11-25_istdaten.csv")
    shutil.copy(TRAINS_SAMPLE, raw / "2026-11-24_IstDaten.csv")  # upper case, as on the page
    (raw / "ogd-smn_sma_h_recent.csv").write_text("station_abbr;reference_timestamp\n")

    out = ingest_all(raw, tmp_path / "out")
    assert {p.parent for p in out} == {tmp_path / "out"}
    # The weather file is skipped; files are processed in date order
    assert names(out) == [
        "2026-11-24.parquet",  # named after the day
        "2026-11-25.parquet",
    ]
    assert all(pl.read_parquet(p).height > 0 for p in out)


def test_ingest_all_fails_without_daily_files(tmp_path):
    (tmp_path / "ogd-smn_sma_h_recent.csv").write_text("station_abbr;reference_timestamp\n")
    with pytest.raises(FileNotFoundError, match=r"no \*_istdaten\.csv files in "):
        ingest_all(tmp_path)  # only a weather CSV: nothing to ingest


def test_label_rules_pass_through_and_implausible_delay(cleaned):
    df = journey(cleaned, "test:s-rules")
    cols = ["stop_name", "arr_delay_min", "is_delayed", "is_implausible_delay"]
    assert df.select(cols).rows() == [
        ("Zürich HB", None, None, False),  # first stop: no arrival
        ("Zürich Hardbrücke", None, None, False),  # passed through: 6 min late, but no label
        ("Zürich Altstetten", None, None, True),  # actual dated a day off: about -1440 min
        ("Zürich Wipkingen", 360.0, True, False),  # exactly +6 h: the bound is still plausible
        ("Zürich Wiedikon", -15.0, False, False),  # exactly 15 min early: still plausible
        ("Zürich Enge", None, None, True),  # 16 min early: implausible
    ]


def test_clock_change_hour_gets_no_label(cleaned):
    df = journey(cleaned, "test:s-dst")
    # 25.10.2026 02:10 and 02:30 local exist twice (clocks go back at 03:00)
    assert df["has_clock_change_time"].to_list() == [True, True]
    hb, oerlikon = df.iter_rows(named=True)
    assert hb["dep_scheduled"] is None  # 02:10 can't be placed in summer or winter time
    assert oerlikon["arr_scheduled"] is None
    assert oerlikon["arr_delay_min"] is None
    assert df["is_implausible_delay"].to_list() == [False, False]  # missing, not implausible


def test_summary_has_one_row_per_file_with_all_counts(tmp_path):
    s = summary([ingest(TRAINS_SAMPLE, tmp_path)])
    assert s.row(0, named=True) == {
        "file": "trains_sample.parquet",
        "rows": 18,  # s12 (6 Swiss stops), s-rules (6), s-midnight, sn1, s-dst (2 each)
        "journeys": 5,
        "stations": 11,
        "labelled_arrivals": 7,  # 3 in s12, 2 in s-rules, 1 each in s-midnight and sn1
        "share_delayed": 4 / 7,  # Stadelhofen, Zürich HB, Flughafen, Wipkingen
        "clock_change_rows": 2,  # s-dst
        "implausible_delays": 2,  # s-rules: dated a day off, 16 min early
    }
    assert set(SUMMARY_CHECKS) <= set(s.columns)  # what a long table filters on


def test_march_clock_change_hour_gets_no_label(tmp_path):
    # The s-dst journey moved to the March night: 29.03.2026 02:10 and 02:30 don't exist
    march = sample_variant(
        tmp_path,
        "2026-03-28_istdaten.csv",
        {"24.10.2026;": "28.03.2026;", "25.10.2026 02:": "29.03.2026 02:"},
    )
    df = journey(pl.read_parquet(ingest(march, tmp_path / "out")), "test:s-dst")
    assert df["operating_day"].to_list() == [date(2026, 3, 28)] * 2
    assert df["has_clock_change_time"].to_list() == [True, True]
    assert df["dep_scheduled"][0] is None
    assert df["arr_scheduled"][1] is None
    assert df["arr_delay_min"].to_list() == [None, None]


def test_forecast_time_without_seconds_fails_the_day(tmp_path):
    # The cookbook allows times without seconds; none in the full history
    # (personal/NOTES.md, 2026-12-08).
    # Today such a day stops with a clear error and writes nothing; this test records that.
    day = sample_variant(
        tmp_path,
        "2026-11-24_istdaten.csv",
        {"24.11.2026 07:20;24.11.2026 07:24:10": "24.11.2026 07:20;24.11.2026 07:24"},
    )
    with pytest.raises(pl.exceptions.InvalidOperationError, match="AN_PROGNOSE"):
        ingest(day, tmp_path / "out")
    assert list((tmp_path / "out").iterdir()) == []  # no file, no leftover temporary folder


def test_older_files_without_sloid_column_get_an_empty_one(tmp_path):
    # Files from 2025-07-13 to 2025-10-12 have 21 columns: everything but the last, SLOID
    old = tmp_path / "2025-08-01_istdaten.csv"
    lines = TRAINS_SAMPLE.read_text(encoding="utf-8").splitlines()
    old.write_text("\n".join(line.rsplit(";", 1)[0] for line in lines) + "\n", encoding="utf-8")
    assert "SLOID" not in old.read_text(encoding="utf-8").splitlines()[0]

    df = pl.read_parquet(ingest(old, tmp_path / "out"))
    new = pl.read_parquet(ingest(TRAINS_SAMPLE, tmp_path / "out_new"))
    assert df.schema == new.schema  # same output columns and types for every day
    assert df["sloid"].null_count() == df.height
    assert df.drop("sloid").equals(new.drop("sloid"))


def test_staged_copy_keeps_all_trains_and_cleans_the_same(tmp_path):
    raw = tmp_path / "2026-11-24_istdaten.csv"
    raw.write_bytes(TRAINS_SAMPLE.read_bytes())
    staged = stage(raw, tmp_path / "staged")
    assert staged == tmp_path / "staged" / "2026-11-24.parquet"

    kept = pl.read_parquet(staged)
    assert set(kept["PRODUKT_ID"]) == {"Zug"}  # the bus of the sample is dropped
    assert set(kept["FAHRT_BEZEICHNER"]) >= {"test:bern-s1", "test:ic"}  # all trains, any region
    assert all(dtype == pl.String for dtype in kept.schema.values())  # still raw text

    from_csv = pl.read_parquet(ingest(raw, tmp_path / "a"))
    from_staged = pl.read_parquet(ingest(staged, tmp_path / "b"))
    assert from_staged.equals(from_csv)


def test_row_order_does_not_depend_on_the_input_order(tmp_path):
    lines = TRAINS_SAMPLE.read_text(encoding="utf-8").splitlines()
    shuffled = tmp_path / "2026-11-24_istdaten.csv"
    shuffled.write_text("\n".join([lines[0], *reversed(lines[1:])]) + "\n", encoding="utf-8")
    # two stops of one journey with the same scheduled minute (as on diversion days)
    s12 = [line for line in lines if ";test:s12;" in line]
    # a second stop with the same scheduled arrival as Zürich HB, another stop code
    twin = (
        s12[2]
        .replace(";8503000;Zürich HB;", ";8503020;Zürich Hardbrücke (diverted);")
        .replace("ch:1:sloid:3000", "ch:1:sloid:3020")
    )
    tie_a, tie_b = tmp_path / "a_istdaten.csv", tmp_path / "b_istdaten.csv"
    tie_a.write_text("\n".join([lines[0], *s12, twin]) + "\n", encoding="utf-8")
    tie_b.write_text("\n".join([lines[0], twin, *reversed(s12)]) + "\n", encoding="utf-8")

    assert pl.read_parquet(ingest(shuffled, tmp_path / "a")).equals(
        pl.read_parquet(ingest(TRAINS_SAMPLE, tmp_path / "b"))
    )
    from_a = pl.read_parquet(ingest(tie_a, tmp_path / "c"))
    from_b = pl.read_parquet(ingest(tie_b, tmp_path / "d"))
    assert from_a.equals(from_b)
    # same scheduled minute: ordered by stop code (8503000 before 8503020)
    assert from_a["stop_id"].to_list()[2:4] == [8503000, 8503020]


def test_rows_are_sorted_by_day_journey_and_scheduled_time(cleaned):
    assert cleaned.select("journey_id", "stop_name").rows() == [
        ("test:s-dst", "Zürich HB"),  # operating day 24.10
        ("test:s-dst", "Zürich Oerlikon"),
        ("test:sn1", "Zürich HB"),  # 21.11
        ("test:sn1", "Winterthur"),
        ("test:s-midnight", "Zürich Oerlikon"),  # 24.11, journeys by id
        ("test:s-midnight", "Zürich Flughafen"),
        ("test:s-rules", "Zürich HB"),
        ("test:s-rules", "Zürich Hardbrücke"),
        ("test:s-rules", "Zürich Altstetten"),
        ("test:s-rules", "Zürich Wipkingen"),
        ("test:s-rules", "Zürich Wiedikon"),
        ("test:s-rules", "Zürich Enge"),
        ("test:s12", "Winterthur"),
        ("test:s12", "Zürich Stadelhofen"),
        ("test:s12", "Zürich HB"),
        ("test:s12", "Zürich Hardbrücke"),
        ("test:s12", "Zürich Altstetten"),
        ("test:s12", "Brugg AG"),
    ]


def test_stops_with_the_same_time_are_ordered_by_each_tie_breaker(tmp_path):
    # Written in the wrong order on purpose; each pair differs in one tie-breaker only
    rows = [
        stop_row("test:tie", "8503006", "no scheduled time", "", ""),
        stop_row("test:tie", "850301002", "same stop, track 2", "07:24", "07:50"),
        stop_row("test:tie", "850301001", "same stop, track 1", "07:24", "07:50"),
        stop_row("test:tie", "8503020", "stop 8503020", "07:24", "07:40"),
        stop_row("test:tie", "ch:1:sloid:3000", "stop 8503000", "07:24", "07:40"),
        stop_row("test:tie", "8503000", "leaves 07:30", "07:24", "07:30"),
        stop_row("test:tie", "8503020", "leaves 07:26", "07:24", "07:26"),
        stop_row("test:tie", "8503003", "arrives 07:20", "07:20", "07:59"),
    ]
    df = pl.read_parquet(ingest(write_day(tmp_path, rows), tmp_path / "out"))
    assert df["stop_name"].to_list() == [
        "arrives 07:20",  # the arrival counts, not the later departure
        "leaves 07:26",  # same arrival: the earlier departure first
        "leaves 07:30",
        "stop 8503000",  # same times: the lower stop code first
        "stop 8503020",
        "same stop, track 1",  # same stop: by the raw BPUIC
        "same stop, track 2",
        "no scheduled time",  # last in its journey
    ]


def test_only_trains_count_even_with_an_sbahn_category(tmp_path):
    rows = [
        stop_row("test:train", "8503000", "Zürich HB", "07:24", "07:26"),
        stop_row("test:bus", "8503000", "Zürich HB", "07:24", "07:26", product="Bus"),
    ]
    df = pl.read_parquet(ingest(write_day(tmp_path, rows), tmp_path / "out"))
    assert df["journey_id"].to_list() == ["test:train"]


def test_empty_flags_mean_false(tmp_path):
    rows = [stop_row("test:s", "8503000", "Zürich HB", "07:24", "07:26", flags="")]
    df = pl.read_parquet(ingest(write_day(tmp_path, rows), tmp_path / "out"))
    assert df.select("is_extra_journey", "is_cancelled", "is_pass_through").row(0) == (
        False,
        False,
        False,
    )


def test_local_to_utc_turns_clock_change_times_into_null():
    def convert(local: str):
        t = pl.lit(local).str.strptime(pl.Datetime("us"), "%Y-%m-%d %H:%M")
        return pl.select(local_to_utc(t)).item()

    assert convert("2026-07-01 12:00") == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)  # CEST
    assert convert("2026-10-25 02:30") is None  # exists twice (clocks go back)
    assert convert("2026-03-29 02:30") is None  # doesn't exist (clocks go forward)
