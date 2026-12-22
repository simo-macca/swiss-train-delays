import logging
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
from samples import (
    STOPS_SAMPLE,
    TRAINS_SAMPLE,
    WEATHER_SAMPLE,
    debug_messages,
    info_messages,
    names,
    warning_messages,
    write_station_meta,
    write_station_weather,
)
from typer.testing import CliRunner, Result

from swiss_train_delays import cli, download, joined, pipeline, trains, weather
from swiss_train_delays.common import exclusive_lock

runner = CliRunner()


def run(*args: str | Path) -> Result:
    """Run the command line like `swiss-train-delays <args>`; returns the result."""
    return runner.invoke(cli.app, [str(a) for a in args])


def plain_text(result: Result) -> str:
    """The output as plain words: without colour codes (Typer adds them on GitHub Actions), the
    frame of its error box and line breaks, so a message can be found wherever it wrapped."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    text = re.sub(r"[│╭╮╰╯─]", " ", text)
    return " ".join(text.split())


@pytest.fixture
def raw_dir(tmp_path):
    """Like data/raw/: one train day in trains/, the service-point list in stops/, and in
    weather/ the hourly files of SMA and KLO (the stations the sample stops need) and
    MeteoSwiss' station list and inventory."""
    raw = tmp_path / "raw"
    (raw / "trains").mkdir(parents=True)
    (raw / "stops").mkdir()
    shutil.copy(TRAINS_SAMPLE, raw / "trains" / "2026-11-24_istdaten.csv")
    shutil.copy(STOPS_SAMPLE, raw / "stops" / "actual-date-swiss-service-point.csv")
    write_station_weather(raw / "weather", "SMA")
    write_station_weather(raw / "weather", "KLO")
    write_station_meta(raw / "weather")
    return raw


@dataclass
class FakePipeline:
    """Stands in for the pipeline's fetch functions: records each call as
    (name, args, options) and returns the Report stored under the name (default: empty)."""

    calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = field(default_factory=list)
    reports: dict[str, pipeline.Report] = field(default_factory=dict)

    def function(self, name: str) -> Callable[..., pipeline.Report]:
        def fetch(*args, **options) -> pipeline.Report:
            self.calls.append((name, args, options))
            return self.reports.get(name, pipeline.Report())

        return fetch


@pytest.fixture
def fake_pipeline(monkeypatch) -> FakePipeline:
    """The pipeline replaced by a FakePipeline; the station check before a weather download
    finds every station (a test that needs another answer patches cli.station_files). Nothing
    is cleaned, so a weather download without --station falls back to SMA alone."""
    fake = FakePipeline()
    for name in ("fetch_trains", "fetch_stops", "fetch_weather_meta", "fetch_weather"):
        monkeypatch.setattr(pipeline, name, fake.function(name))
    monkeypatch.setattr(cli, "station_files", lambda station: {})
    return fake


def test_all_writes_one_folder_per_dataset_then_joins(raw_dir, tmp_path):
    out = tmp_path / "processed"
    result = run("all", "--raw-dir", raw_dir, "--out-dir", out)

    assert result.exit_code == 0, result.output
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.parquet")) == [
        "joined/2026-11-24.parquet",  # joined automatically at the end
        "stations/stop_stations.parquet",  # the nearest stations, picked for the join
        "stops/service_points.parquet",
        "trains/2026-11-24.parquet",
        "weather/klo_h_recent.parquet",
        "weather/sma_h_recent.parquet",
    ]
    assert f"joined: 1 days in {out / 'joined'}" in result.output
    assert "share_delayed" in result.output  # the train summary was printed
    # the train day was also kept as a compact staged copy (default data/staged, in tmp_path)
    assert names((tmp_path / "data" / "staged" / "trains").iterdir()) == ["2026-11-24.parquet"]


def test_trains_all_rebuilds_from_the_staged_layer_without_raw_files(raw_dir, tmp_path):
    out, staged = tmp_path / "processed", tmp_path / "staged"
    args = ["--raw-dir", raw_dir, "--out-dir", out, "--staged-dir", staged]
    assert run("trains", "--all", *args).exit_code == 0
    (raw_dir / "trains" / "2026-11-24_istdaten.csv").unlink()
    (out / "trains" / "2026-11-24.parquet").unlink()

    result = run("trains", "--all", *args)  # no raw CSV left: cleaned from the staged copy
    assert result.exit_code == 0, result.output
    assert (out / "trains" / "2026-11-24.parquet").exists()


def test_join_adds_the_weather_and_prints_the_summary(raw_dir, tmp_path):
    out = tmp_path / "processed"
    assert run("all", "--raw-dir", raw_dir, "--out-dir", out).exit_code == 0
    result = run("join", "--raw-dir", raw_dir, "--out-dir", out)
    assert result.exit_code == 0, result.output
    assert names((out / "joined").iterdir()) == ["2026-11-24.parquet"]
    assert "with_weather" in result.output
    assert result.stdout.splitlines()[-1] == f"joined: 1 days in {out / 'joined'}"


@pytest.mark.parametrize(
    ("options", "airport_rain"),
    [
        pytest.param([], "KLO", id="default: nearest station"),
        pytest.param(["--station", "sma"], "SMA", id="--station: one for every row"),
    ],
)
def test_join_takes_the_nearest_station_unless_one_is_given(
    raw_dir, tmp_path, options, airport_rain
):
    out = tmp_path / "processed"
    assert run("all", "--raw-dir", raw_dir, "--out-dir", out, "--no-join").exit_code == 0
    result = run("join", *options, "--raw-dir", raw_dir, "--out-dir", out)
    assert result.exit_code == 0, result.output
    df = pl.read_parquet(out / "joined" / "2026-11-24.parquet")
    airport = df.filter(pl.col("stop_name") == "Zürich Flughafen")  # Kloten is nearer than SMA
    assert airport["weather_station_precipitation"].to_list() == [airport_rain]
    hb = df.filter(pl.col("stop_name") == "Zürich HB")
    assert set(hb["weather_station_precipitation"]) == {"SMA"}


def test_join_without_stops_names_the_missing_input(raw_dir, tmp_path):
    out = tmp_path / "processed"
    cleaned = run("trains", "--all", "--raw-dir", raw_dir, "--out-dir", out, "--no-join")
    assert cleaned.exit_code == 0
    result = run("join", "--raw-dir", raw_dir, "--out-dir", out)
    assert result.exit_code == 2
    assert "service_points.parquet" in result.output


def test_join_with_a_station_not_downloaded_gives_an_error(raw_dir, tmp_path):
    out = tmp_path / "processed"
    assert run("all", "--raw-dir", raw_dir, "--out-dir", out).exit_code == 0
    result = run("join", "--station", "XYZ", "--out-dir", out)
    assert result.exit_code == 2
    assert "no hourly weather for station XYZ" in result.output


def test_one_dataset_one_file(raw_dir, tmp_path, caplog):
    out = tmp_path / "processed"
    csv = raw_dir / "weather" / "ogd-smn_sma_h_recent.csv"
    result = run("-v", "weather", csv, "--out-dir", out)
    assert result.exit_code == 0, result.output
    assert names(out.rglob("*.parquet")) == ["sma_h_recent.parquet"]
    # each file written is a debug message, not a result line; the table names the file
    assert f"wrote {out / 'weather' / 'sma_h_recent.parquet'}" in debug_messages(caplog)
    assert "wrote" not in result.stdout
    assert "sma_h_recent.parquet" in result.stdout
    assert "shape:" not in result.stdout  # the Polars shape line is hidden


def test_one_train_file_is_staged_first(raw_dir, tmp_path):
    csv = raw_dir / "trains" / "2026-11-24_istdaten.csv"
    staged = tmp_path / "staged"
    result = run("trains", csv, "--staged-dir", staged, "--out-dir", tmp_path / "out", "--no-join")
    assert result.exit_code == 0, result.output
    assert names((staged / "trains").iterdir()) == ["2026-11-24.parquet"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        pytest.param(["trains"], "give either one CSV file or --all", id="neither CSV nor --all"),
        pytest.param(["trains", "x.csv", "--all"], "give either one CSV file or --all", id="both"),
        pytest.param(
            ["trains", "x.csv", "--raw-dir", "elsewhere"],
            "--raw-dir only works with --all",
            id="--raw-dir without --all",
        ),
        pytest.param(
            ["download", "trains", "--from", "2026-11-02", "--to", "2026-11-01"],
            "--to (2026-11-01) is before --from (2026-11-02)",
            id="--to before --from",
        ),
        pytest.param(
            ["download", "trains", "--to", "2025-07-12"],
            "--to (2025-07-12) is before --from (2025-07-13)",
            id="--to before the default --from",
        ),
        pytest.param(
            ["download", "trains", "--to", "2026-11-01", "--workers", "0"],
            "Invalid value for '--workers'",
            id="no workers",
        ),
        pytest.param(
            ["download", "trains", "--from", "01.11.2026"],
            "Invalid value for '--from'",
            id="wrong date format",
        ),
        pytest.param(["download", "buses"], "buses", id="unknown dataset"),
    ],
)
def test_bad_arguments_exit_with_code_2_and_name_the_problem(args, message):
    result = run(*args)
    assert result.exit_code == 2
    assert message in plain_text(result)


def test_choices_match_their_source():
    assert [d.value for d in cli.Dataset] == [*cli.DATASETS, "all"]
    assert [m.value for m in cli.IngestMode] == list(pipeline.INGEST_MODES)


def test_no_arguments_shows_the_help():
    result = run()
    assert result.exit_code == 2
    assert "download" in result.output
    assert "trains" in result.output


def test_missing_folder_or_files_give_an_error_message(raw_dir):
    for f in (raw_dir / "trains").iterdir():
        f.unlink()
    result = run("trains", "--all", "--raw-dir", raw_dir)  # trains/ is empty, nothing staged
    assert result.exit_code == 2
    assert "no *_istdaten.csv files" in result.output
    assert result.stderr.startswith("Error: no *_istdaten.csv files")  # on stderr, not stdout
    assert result.stdout == ""

    result = run("weather", "--all", "--raw-dir", raw_dir / "nowhere")  # no weather/ folder
    assert result.exit_code == 2
    assert "weather not found (expected ogd-smn_*_h_*.csv files there)" in result.output


def test_download_trains_passes_the_options_to_the_pipeline(fake_pipeline, tmp_path):
    result = run(
        "download", "trains", "--from", "2026-11-01", "--to", "2026-11-03",
        "--keep-raw", "--workers", "2", "--ingest", "end", "--raw-dir", tmp_path / "raw",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    [(name, (start, end, raw, out), options)] = fake_pipeline.calls
    assert name == "fetch_trains"
    assert (str(start), str(end)) == ("2026-11-01", "2026-11-03")
    assert (raw, out) == (tmp_path / "raw" / "trains", cli.PROCESSED_DIR / "trains")
    assert options == {
        "ingest": "end", "keep_raw": True, "force": False,
        "staged_dir": cli.STAGED_DIR / "trains", "workers": 2,
    }  # fmt: skip
    assert "trains: 0 downloaded" in result.output


def test_to_before_the_default_from_names_both_days():
    result = run("download", "trains", "--to", "2025-07-12")
    assert result.exit_code == 2
    assert "--to (2025-07-12) is before --from (2025-07-13)" in result.output


def test_download_without_from_starts_at_the_first_v2_day(fake_pipeline):
    result = run("download", "all", "--to", "2026-11-24")
    assert result.exit_code == 0, result.output
    [(_, trains_args, _), _, _, (_, weather_args, _)] = fake_pipeline.calls
    assert trains_args[:2] == (date(2025, 7, 13), date(2026, 11, 24))  # first and last day
    assert weather_args[1] == 2025  # weather: from the year of that day


def test_download_weather_passes_station_year_and_options(fake_pipeline):
    result = run(
        "download", "weather", "--from", "2024-05-01", "--station", "KLO",
        "--force", "--ingest", "none",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    [(name, args, options)] = fake_pipeline.calls
    assert name == "fetch_weather"
    assert args == ("KLO", 2024, cli.RAW_DIR / "weather", cli.PROCESSED_DIR / "weather")
    assert options == {"ingest": "none", "force": True}


def test_download_all_runs_trains_stops_then_weather_and_reports_each(fake_pipeline, caplog):
    report = pipeline.Report(missing=["2026-11-23", "2026-11-24"])
    fake_pipeline.reports["fetch_trains"] = report
    fake_pipeline.reports["fetch_weather_meta"] = pipeline.Report(skipped=["a", "b"])
    result = run("download", "all", "--from", "2026-11-23", "--to", "2026-11-24")
    assert result.exit_code == 0, result.output
    assert [name for name, _, _ in fake_pipeline.calls] == [
        "fetch_trains",
        "fetch_stops",
        "fetch_weather_meta",
        "fetch_weather",
    ]
    assert result.output.splitlines() == [
        (
            "trains: 0 downloaded, 0 cleaned, 0 already there, 2 not available "
            "(2026-11-23, 2026-11-24)"
        ),
        "stops: 0 downloaded, 0 cleaned, 0 already there, 0 not available",
        "weather: 0 downloaded, 0 cleaned, 2 already there, 0 not available",
    ]
    # nothing cleaned (fake pipeline), so no stops to pick stations for: SMA only
    [warning] = warning_messages(caplog)
    assert warning.startswith("weather of SMA only: ")


def test_download_weather_takes_every_station_the_stops_need(fake_pipeline, raw_dir, tmp_path):
    out = tmp_path / "processed"
    assert run("all", "--raw-dir", raw_dir, "--out-dir", out, "--no-join").exit_code == 0
    result = run("download", "weather", "--raw-dir", raw_dir, "--out-dir", out, "--no-join")
    assert result.exit_code == 0, result.output
    assert [args[0] for name, args, _ in fake_pipeline.calls if name == "fetch_weather"] == [
        "KLO",
        "SMA",
    ]  # sorted; LAE and UEB are too high above the stops
    assert (out / "stations" / "stop_stations.parquet").exists()


@pytest.mark.parametrize("command", [["all"], ["trains", "--all"]], ids=["all", "trains --all"])
def test_no_join_skips_the_join(raw_dir, tmp_path, command):
    out = tmp_path / "processed"
    result = run(*command, "--raw-dir", raw_dir, "--out-dir", out, "--no-join")
    assert result.exit_code == 0, result.output
    assert not (out / "joined").exists()
    assert "joined:" not in result.output


@pytest.mark.parametrize(
    ("before", "missing"),
    [
        pytest.param([], "service_points.parquet", id="no stops"),
        pytest.param(["stops", "--all"], "weather", id="stops, but no weather"),
    ],
)
def test_cleaning_trains_without_an_input_skips_the_join_with_a_warning(
    raw_dir, tmp_path, caplog, before, missing
):
    out = tmp_path / "processed"
    if before:
        assert run(*before, "--raw-dir", raw_dir, "--out-dir", out, "--no-join").exit_code == 0
    result = run("trains", "--all", "--raw-dir", raw_dir, "--out-dir", out)
    assert result.exit_code == 0, result.output  # the cleaning itself succeeded
    assert not (out / "joined").exists()
    [message] = warning_messages(caplog)
    assert message.startswith("join skipped: ")
    assert missing in message


@pytest.mark.parametrize(
    ("command", "written_by", "joins"),
    [
        pytest.param(["download", "trains"], ["fetch_trains"], True, id="trains written: joins"),
        pytest.param(["download", "weather"], ["fetch_weather"], True, id="weather written"),
        pytest.param(["download", "all"], ["fetch_weather"], True, id="all, only weather new"),
        pytest.param(["download", "all"], [], False, id="nothing new: no join"),
        pytest.param(["download", "trains", "--ingest", "none"], [], False, id="nothing written"),
        pytest.param(["download", "trains", "--no-join"], ["fetch_trains"], False, id="--no-join"),
    ],
)
def test_download_joins_only_after_writing_files(
    fake_pipeline, monkeypatch, tmp_path, command, written_by, joins
):
    for name in written_by:  # a report with a written file (the summary needs a real one)
        dataset, sample = (
            (trains, TRAINS_SAMPLE) if name == "fetch_trains" else (weather, WEATHER_SAMPLE)
        )
        fake_pipeline.reports[name] = pipeline.Report(written=[dataset.ingest(sample, tmp_path)])
    calls = []
    monkeypatch.setattr(cli, "_nearest_rule", lambda raw_dir, out_dir: None)
    monkeypatch.setattr(joined, "join_all", lambda *args, **kwargs: calls.append(args) or [])
    result = run(*command, "--to", "2025-07-14")
    assert result.exit_code == 0, result.output
    assert bool(calls) == joins


def test_unexpected_error_in_the_automatic_join_stops_the_command(
    fake_pipeline, monkeypatch, tmp_path
):
    cleaned = trains.ingest(TRAINS_SAMPLE, tmp_path)
    fake_pipeline.reports["fetch_trains"] = pipeline.Report(written=[cleaned])

    def broken(*args, **kwargs):
        raise FileNotFoundError("a temporary file vanished while writing")  # not MissingInput

    monkeypatch.setattr(cli, "_nearest_rule", lambda raw_dir, out_dir: None)
    monkeypatch.setattr(joined, "join_all", broken)
    result = run("download", "trains", "--to", "2025-07-14")
    assert result.exit_code != 0
    assert isinstance(result.exception, FileNotFoundError)


def test_download_prints_the_summary_without_repeating_the_written_files(
    fake_pipeline, tmp_path, caplog
):
    cleaned = trains.ingest(TRAINS_SAMPLE, tmp_path / "out")  # a real cleaned file to summarise
    fake_pipeline.reports["fetch_trains"] = pipeline.Report(written=[cleaned])
    result = run("-v", "download", "trains", "--from", "2026-11-24", "--to", "2026-11-24")
    assert result.exit_code == 0, result.output
    # the pipeline logged each file as it cleaned it: no second "wrote" line per file
    assert not [m for m in debug_messages(caplog) if m.startswith("wrote ")]
    assert "share_delayed" in result.output
    assert "trains_sample.parquet" in result.output
    assert "trains: 0 downloaded, 1 cleaned" in result.output


@pytest.mark.parametrize(
    ("options", "level"),
    [pytest.param([], logging.INFO, id="default"), pytest.param(["-v"], logging.DEBUG, id="-v")],
)
def test_verbose_shows_the_package_debug_messages(fake_pipeline, caplog, options, level):
    result = run(*options, "download", "trains", "--from", "2026-11-24", "--to", "2026-11-24")
    assert result.exit_code == 0, result.output
    assert logging.getLogger(cli.PACKAGE_LOGGER).level == level
    lock_held = any(m.startswith("holding the run lock") for m in caplog.messages)
    assert lock_held == (level == logging.DEBUG)  # a debug message reaches the log only with -v


@pytest.mark.parametrize(("verbose", "names_module"), [(False, False), (True, True)])
def test_logging_setup_keeps_other_libraries_at_warning(monkeypatch, verbose, names_module):
    # As outside pytest: the root logger has no handler yet, so basicConfig really configures
    # (monkeypatch puts the real handler list and level back afterwards)
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "level", root.level)
    cli._setup_logging(verbose=verbose)
    assert root.level == logging.WARNING  # httpx and others: no line per request
    [handler] = root.handlers
    assert handler.formatter is not None
    assert ("%(name)s" in (handler.formatter._fmt or "")) == names_module


@pytest.mark.parametrize("dataset", ["weather", "all"])
def test_mistyped_station_stops_before_any_download(fake_pipeline, monkeypatch, tmp_path, dataset):
    def unknown(station: str) -> dict[str, str]:
        raise download.UnknownStation(f"MeteoSwiss has no station {station!r}")

    monkeypatch.setattr(cli, "station_files", unknown)
    raw = tmp_path / "raw"
    args = ["download", dataset, "--station", "smaa", "--to", "2026-11-24", "--raw-dir", raw]
    result = run(*args)
    assert result.exit_code == 2
    assert "MeteoSwiss has no station 'smaa'" in result.output
    assert fake_pipeline.calls == []  # not even the trains: checked first
    monkeypatch.setattr(cli, "station_files", lambda station: {})  # station fixed
    assert run(*args).exit_code == 0  # nothing left locked


def test_station_check_that_cannot_reach_the_server_lets_the_run_go_on(fake_pipeline, monkeypatch):
    def unreachable(station: str) -> dict[str, str]:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(cli, "station_files", unreachable)
    result = run("download", "all", "--station", "klo", "--to", "2026-11-24")
    assert result.exit_code == 0, result.output  # the weather download reports it itself
    assert [name for name, _, _ in fake_pipeline.calls] == [
        "fetch_trains",
        "fetch_stops",
        "fetch_weather",
    ]


def test_lock_that_cannot_be_created_gives_an_error(fake_pipeline, tmp_path):
    raw = tmp_path / "raw"
    raw.write_text("a file, not a folder")  # the lock file can't be created inside it
    result = run("download", "trains", "--to", "2026-11-01", "--raw-dir", raw)
    assert result.exit_code == 2
    assert f"can't lock {raw}" in result.output
    assert fake_pipeline.calls == []


def test_second_run_on_the_same_folder_stops(fake_pipeline, tmp_path):
    raw = tmp_path / "raw"
    with exclusive_lock(raw / cli.LOCK_FILE):  # a first run is still going
        result = run("download", "trains", "--to", "2026-11-01", "--raw-dir", raw)
        assert result.exit_code == 2
        assert "already working" in result.output
        result = run("trains", "--all", "--raw-dir", raw)  # cleaning is locked too
        assert result.exit_code == 2
        assert "already working" in result.output


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        pytest.param(18.4, "18 s", id="seconds"),
        pytest.param(59.6, "1 min 0 s", id="rounds-up-to-a-minute"),
        pytest.param(403, "6 min 43 s", id="minutes"),
        pytest.param(3900, "1 h 05 min", id="hours"),
    ],
)
def test_run_length_is_written_for_people(seconds, expected):
    assert cli._duration(seconds) == expected


def test_a_command_that_ends_well_logs_how_long_it_took(raw_dir, tmp_path, caplog):
    csv = raw_dir / "weather" / "ogd-smn_sma_h_recent.csv"
    result = run("weather", csv, "--out-dir", tmp_path / "processed", "--no-join")
    assert result.exit_code == 0, result.output
    assert re.fullmatch(r"done in \d+ s", caplog.messages[-1])


def test_a_command_that_fails_logs_no_run_length(tmp_path, caplog):
    result = run("weather", "--all", "--raw-dir", tmp_path / "empty")
    assert result.exit_code == 2
    assert not [m for m in caplog.messages if m.startswith("done in")]


def test_every_phase_of_a_clean_run_is_logged_before_it_starts(raw_dir, tmp_path, caplog):
    result = run("all", "--raw-dir", raw_dir, "--out-dir", tmp_path / "processed")
    assert result.exit_code == 0, result.output
    phases = ("started", "cleaning ", "picking ", "joining ")
    assert [m for m in info_messages(caplog) if m.startswith(phases)] == [
        "started",
        *(f"cleaning {name}: every file" for name in cli.DATASETS),
        "picking the nearest weather stations of every stop",
        "joining 1 train days with the weather of 2 stations",
    ]


def test_download_names_the_weather_stations_before_fetching_them(fake_pipeline, caplog):
    result = run("download", "weather", "--station", "KLO")
    assert result.exit_code == 0, result.output
    assert info_messages(caplog)[:2] == ["started", "getting the weather of 1 stations: KLO"]
