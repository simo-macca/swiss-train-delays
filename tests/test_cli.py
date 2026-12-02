import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from swiss_train_delays import cli, pipeline
from swiss_train_delays.common import exclusive_lock

FIXTURES = Path(__file__).parent / "fixtures"
runner = CliRunner()


def run(*args: str | Path) -> Result:
    """Run the command line like `swiss-train-delays <args>`; returns the result."""
    return runner.invoke(cli.app, [str(a) for a in args])


@pytest.fixture
def raw_dir(tmp_path):
    """Like data/raw/: one train day in trains/, one hourly weather file in weather/."""
    raw = tmp_path / "raw"
    (raw / "trains").mkdir(parents=True)
    (raw / "weather").mkdir()
    shutil.copy(FIXTURES / "trains_sample.csv", raw / "trains" / "2026-11-24_istdaten.csv")
    shutil.copy(FIXTURES / "weather_sample.csv", raw / "weather" / "ogd-smn_sma_h_recent.csv")
    return raw


def test_all_writes_one_folder_per_dataset(raw_dir, tmp_path):
    out = tmp_path / "processed"
    result = run("all", "--raw-dir", raw_dir, "--out-dir", out)

    assert result.exit_code == 0, result.output
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.parquet")) == [
        "trains/2026-11-24.parquet",
        "weather/sma_h_recent.parquet",
    ]
    assert "share_delayed" in result.output  # the train summary was printed
    # the train day was also kept as a compact staged copy (default data/staged, in tmp_path)
    assert [p.name for p in (tmp_path / "data" / "staged" / "trains").iterdir()] == [
        "2026-11-24.parquet"
    ]


def test_trains_all_rebuilds_from_the_staged_layer_without_raw_files(raw_dir, tmp_path):
    out, staged = tmp_path / "processed", tmp_path / "staged"
    args = ["--raw-dir", raw_dir, "--out-dir", out, "--staged-dir", staged]
    assert run("trains", "--all", *args).exit_code == 0
    (raw_dir / "trains" / "2026-11-24_istdaten.csv").unlink()
    (out / "trains" / "2026-11-24.parquet").unlink()

    result = run("trains", "--all", *args)  # no raw CSV left: cleaned from the staged copy
    assert result.exit_code == 0, result.output
    assert (out / "trains" / "2026-11-24.parquet").exists()


def test_one_dataset_one_file(raw_dir, tmp_path):
    out = tmp_path / "processed"
    result = run("weather", raw_dir / "weather" / "ogd-smn_sma_h_recent.csv", "--out-dir", out)
    assert result.exit_code == 0, result.output
    assert [p.name for p in out.rglob("*.parquet")] == ["sma_h_recent.parquet"]


@pytest.mark.parametrize(
    "args",
    [
        ["trains"],  # neither a CSV nor --all
        ["trains", "x.csv", "--all"],  # both
        ["trains", "x.csv", "--raw-dir", "elsewhere"],  # --raw-dir without --all
        ["download", "trains"],  # --from missing
        ["download", "trains", "--from", "2026-11-02", "--to", "2026-11-01"],  # --to before --from
        ["download", "trains", "--from", "2026-11-01", "--workers", "0"],
        ["download", "trains", "--from", "01.11.2026"],  # wrong date format
        ["download", "buses", "--from", "2026-11-01"],  # unknown dataset
    ],
)
def test_bad_arguments_exit_with_code_2(args):
    assert run(*args).exit_code == 2


def test_choices_match_their_source():
    assert [d.value for d in cli.Dataset] == [*cli.DATASETS, "all"]
    assert [m.value for m in cli.IngestMode] == list(pipeline.INGEST_MODES)


def test_no_arguments_shows_the_help():
    result = run()
    assert result.exit_code == 2
    assert "download" in result.output and "trains" in result.output


def test_missing_folder_or_files_give_an_error_message(raw_dir):
    for f in (raw_dir / "trains").iterdir():
        f.unlink()
    result = run("trains", "--all", "--raw-dir", raw_dir)  # trains/ is empty, nothing staged
    assert result.exit_code == 2 and "no *_istdaten.csv files" in result.output

    result = run("weather", "--all", "--raw-dir", raw_dir / "nowhere")  # no weather/ folder
    assert result.exit_code == 2
    assert "weather not found (expected ogd-smn_*_h_*.csv files there)" in result.output


def test_download_passes_the_options_to_the_pipeline(monkeypatch, tmp_path):
    calls = []

    def fake_fetch_trains(*args, **options):
        calls.append((args, options))
        return pipeline.Report()

    monkeypatch.setattr(pipeline, "fetch_trains", fake_fetch_trains)
    result = run(
        "download", "trains", "--from", "2026-11-01", "--to", "2026-11-03",
        "--keep-raw", "--workers", "2", "--ingest", "end",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    (start, end, _raw, _out), options = calls[0]
    assert (str(start), str(end)) == ("2026-11-01", "2026-11-03")
    assert {k: options[k] for k in ("ingest", "keep_raw", "force", "workers")} == {
        "ingest": "end", "keep_raw": True, "force": False, "workers": 2
    }  # fmt: skip
    assert "trains: 0 downloaded" in result.output


def test_second_run_on_the_same_folder_stops(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "fetch_trains", lambda *args, **options: pipeline.Report())
    raw = tmp_path / "raw"
    with exclusive_lock(raw / cli.LOCK_FILE):  # a first run is still going
        result = run("download", "trains", "--from", "2026-11-01", "--raw-dir", raw)
        assert result.exit_code == 2 and "already working" in result.output
        result = run("trains", "--all", "--raw-dir", raw)  # cleaning is locked too
        assert result.exit_code == 2 and "already working" in result.output
