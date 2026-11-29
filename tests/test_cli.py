import shutil
from pathlib import Path

import pytest

from swiss_train_delays.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def raw_dir(tmp_path):
    """A raw folder with one train day and one hourly weather file."""
    raw = tmp_path / "raw"
    raw.mkdir()
    shutil.copy(FIXTURES / "trains_sample.csv", raw / "2026-11-24_istdaten.csv")
    shutil.copy(FIXTURES / "weather_sample.csv", raw / "ogd-smn_sma_h_recent.csv")
    return raw


def test_all_writes_one_folder_per_dataset(raw_dir, tmp_path, capsys):
    out = tmp_path / "processed"
    main(["all", "--raw-dir", str(raw_dir), "--out-dir", str(out)])

    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.parquet")) == [
        "trains/2026-11-24.parquet",
        "weather/sma_h_recent.parquet",
    ]
    assert "share_delayed" in capsys.readouterr().out  # the train summary was printed


def test_one_dataset_one_file(raw_dir, tmp_path):
    out = tmp_path / "processed"
    main(["weather", str(raw_dir / "ogd-smn_sma_h_recent.csv"), "--out-dir", str(out)])
    assert [p.name for p in out.rglob("*.parquet")] == ["sma_h_recent.parquet"]


@pytest.mark.parametrize(
    "argv",
    [
        [],  # no command
        ["trains"],  # neither a CSV nor --all
        ["trains", "x.csv", "--all"],  # both
        ["trains", "x.csv", "--raw-dir", "elsewhere"],  # --raw-dir without --all
    ],
)
def test_bad_arguments_exit(argv):
    with pytest.raises(SystemExit):
        main(argv)


def test_missing_files_give_an_error_message(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(["all", "--raw-dir", str(tmp_path)])  # empty folder
    assert "no *_istdaten.csv files" in capsys.readouterr().err
