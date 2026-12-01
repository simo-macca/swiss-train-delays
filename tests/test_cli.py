import shutil
from pathlib import Path

import pytest

from swiss_train_delays.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def raw_dir(tmp_path):
    """Like data/raw/: one train day in trains/, one hourly weather file in weather/."""
    raw = tmp_path / "raw"
    (raw / "trains").mkdir(parents=True)
    (raw / "weather").mkdir()
    shutil.copy(FIXTURES / "trains_sample.csv", raw / "trains" / "2026-11-24_istdaten.csv")
    shutil.copy(FIXTURES / "weather_sample.csv", raw / "weather" / "ogd-smn_sma_h_recent.csv")
    return raw


def test_all_writes_one_folder_per_dataset(raw_dir, tmp_path, capsys):
    out = tmp_path / "processed"
    main(["all", "--raw-dir", str(raw_dir), "--out-dir", str(out)])

    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.parquet")) == [
        "trains/2026-11-24.parquet",
        "weather/sma_h_recent.parquet",
    ]
    assert "share_delayed" in capsys.readouterr().out  # the train summary was printed
    # the train day was also kept as a compact staged copy (default data/staged, in tmp_path)
    assert [p.name for p in (tmp_path / "data" / "staged" / "trains").iterdir()] == [
        "2026-11-24.parquet"
    ]


def test_trains_all_rebuilds_from_the_staged_layer_without_raw_files(raw_dir, tmp_path):
    out, staged = tmp_path / "processed", tmp_path / "staged"
    args = ["--raw-dir", str(raw_dir), "--out-dir", str(out), "--staged-dir", str(staged)]
    main(["trains", "--all", *args])
    (raw_dir / "trains" / "2026-11-24_istdaten.csv").unlink()
    (out / "trains" / "2026-11-24.parquet").unlink()

    main(["trains", "--all", *args])  # no raw CSV left: cleaned from the staged copy
    assert (out / "trains" / "2026-11-24.parquet").exists()


def test_one_dataset_one_file(raw_dir, tmp_path):
    out = tmp_path / "processed"
    main(["weather", str(raw_dir / "weather" / "ogd-smn_sma_h_recent.csv"), "--out-dir", str(out)])
    assert [p.name for p in out.rglob("*.parquet")] == ["sma_h_recent.parquet"]


@pytest.mark.parametrize(
    "argv",
    [
        [],  # no command
        ["trains"],  # neither a CSV nor --all
        ["trains", "x.csv", "--all"],  # both
        ["trains", "x.csv", "--raw-dir", "elsewhere"],  # --raw-dir without --all
        ["download", "trains"],  # --from missing
        ["download", "trains", "--from", "2026-11-02", "--to", "2026-11-01"],  # --to before --from
        ["download", "trains", "--from", "2026-11-01", "--workers", "0"],
    ],
)
def test_bad_arguments_exit(argv):
    with pytest.raises(SystemExit):
        main(argv)


def test_missing_folder_or_files_give_an_error_message(raw_dir, capsys):
    for f in (raw_dir / "trains").iterdir():
        f.unlink()
    with pytest.raises(SystemExit):
        main(["trains", "--all", "--raw-dir", str(raw_dir)])  # trains/ is empty
    assert "no *_istdaten.csv files" in capsys.readouterr().err

    with pytest.raises(SystemExit):
        main(["weather", "--all", "--raw-dir", str(raw_dir / "nowhere")])  # no weather/ folder
    assert "weather not found (expected ogd-smn_*_h_*.csv files there)" in capsys.readouterr().err


def test_download_keeps_raw_only_when_asked():
    from swiss_train_delays.cli import build_parser

    base = ["download", "trains", "--from", "2026-11-01"]
    assert build_parser().parse_args(base).keep_raw is False
    assert build_parser().parse_args([*base, "--keep-raw"]).keep_raw is True
