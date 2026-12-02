import logging
import shutil
from datetime import date
from pathlib import Path

import httpx
import pytest

from swiss_train_delays import download, http_client, pipeline

FIXTURES = Path(__file__).parent / "fixtures"
TRAINS_SAMPLE = FIXTURES / "trains_sample.csv"
WEATHER_SAMPLE = FIXTURES / "weather_sample.csv"

RECENT = date(2026, 11, 24)  # "on the dataset page", November not archived
ARCHIVED = date(2026, 10, 15)  # "in the October archive"
NOT_ARCHIVED = date(2026, 9, 1)  # month without archive


@pytest.fixture
def fake_trains_source(monkeypatch):
    """Stub the train sources: every 'download' copies the sample CSV; records the days."""
    calls = []

    def download_day(url, out_dir, day):
        calls.append(("page", day))
        out_dir.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy(TRAINS_SAMPLE, out_dir / download.train_file_name(day)))

    def archive_day(day, out_dir):
        if (day.year, day.month) != (ARCHIVED.year, ARCHIVED.month):
            raise download.NotArchived("HTTP 404")
        calls.append(("archive", day))
        if day != ARCHIVED:
            return None
        out_dir.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy(TRAINS_SAMPLE, out_dir / download.train_file_name(day)))

    monkeypatch.setattr(download, "list_daily_files", lambda: {RECENT: "https://x/day.csv"})
    monkeypatch.setattr(download, "download_day", download_day)
    monkeypatch.setattr(download, "archive_day", archive_day)
    return calls


def test_each_day_is_cleaned_right_after_download(fake_trains_source, tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    report = pipeline.fetch_trains(ARCHIVED, ARCHIVED, raw, out, keep_raw=True)
    report2 = pipeline.fetch_trains(RECENT, RECENT, raw, out)

    assert fake_trains_source == [("archive", ARCHIVED), ("page", RECENT)]
    assert [p.name for p in report.written + report2.written] == [
        "2026-10-15.parquet",
        "2026-11-24.parquet",
    ]
    assert (raw / "2026-10-15_istdaten.csv").exists()  # --keep-raw
    assert not (raw / "2026-11-24_istdaten.csv").exists()  # deleted by default


def test_archive_is_preferred_and_a_missing_archive_asked_once_per_month(monkeypatch, tmp_path):
    october = [date(2026, 10, 30), date(2026, 10, 31)]  # archived and still on the dataset page
    november = [date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 3)]  # only on the page
    calls = []

    def copy_sample(out_dir, day):
        out_dir.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy(TRAINS_SAMPLE, out_dir / download.train_file_name(day)))

    def archive_day(day, out_dir):
        calls.append(("archive", day))
        if day.month == 11:
            raise download.NotArchived("HTTP 404")
        return copy_sample(out_dir, day)

    def download_day(url, out_dir, day):
        calls.append(("page", day))
        return copy_sample(out_dir, day)

    on_page = dict.fromkeys(october + november, "https://x/day.csv")
    monkeypatch.setattr(download, "list_daily_files", lambda: on_page)
    monkeypatch.setattr(download, "archive_day", archive_day)
    monkeypatch.setattr(download, "download_day", download_day)
    raw, out = tmp_path / "raw", tmp_path / "out"
    report = pipeline.fetch_trains(october[0], november[-1], raw, out, workers=1)

    assert len(report.written) == 5 and report.missing == []
    assert [c for c in calls if c[1].month == 10] == [("archive", d) for d in october]
    assert [c for c in calls if c[1].month == 11] == [
        ("archive", november[0]),  # 404: November isn't archived, not asked again
        *[("page", d) for d in november],
    ]


def test_unreadable_archive_falls_back_to_the_dataset_page(
    fake_trains_source, monkeypatch, tmp_path
):
    def broken(day, out_dir):
        raise http_client.DownloadError("ZIP is damaged")

    monkeypatch.setattr(download, "archive_day", broken)
    report = pipeline.fetch_trains(RECENT, RECENT, tmp_path / "raw", tmp_path / "out")
    assert fake_trains_source == [("page", RECENT)] and report.missing == []


def test_stopping_run_does_not_fall_back_to_the_dataset_page(
    fake_trains_source, monkeypatch, tmp_path
):
    def stopped(day, out_dir):
        http_client.stop_downloads.set()  # as after Ctrl-C: the archive read stops mid-file
        raise http_client.DownloadError("stopped while writing")

    monkeypatch.setattr(download, "archive_day", stopped)
    try:
        report = pipeline.fetch_trains(RECENT, RECENT, tmp_path / "raw", tmp_path / "out")
    finally:
        http_client.stop_downloads.clear()
    assert fake_trains_source == [] and report.missing == ["2026-11-24"]  # no 660 MB download


def test_done_days_are_skipped_and_unavailable_days_reported(fake_trains_source, tmp_path, caplog):
    raw, out = tmp_path / "raw", tmp_path / "out"
    pipeline.fetch_trains(ARCHIVED, ARCHIVED, raw, out)
    fake_trains_source.clear()

    report = pipeline.fetch_trains(ARCHIVED, date(2026, 10, 16), raw, out)
    assert report.skipped == ["2026-10-15"]  # its Parquet exists
    assert report.missing == ["2026-10-16"]  # not in the (fake) archive
    assert "not available: 2026-10-16: not on the dataset page or in the archive" in caplog.text

    report = pipeline.fetch_trains(NOT_ARCHIVED, NOT_ARCHIVED, raw, out)
    assert report.missing == ["2026-09-01"] and report.written == []


def test_raw_csv_already_there_is_only_cleaned(fake_trains_source, tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    shutil.copy(TRAINS_SAMPLE, raw / "2026-11-24_istdaten.csv")

    report = pipeline.fetch_trains(RECENT, RECENT, raw, out)
    assert fake_trains_source == []  # nothing downloaded
    assert [p.name for p in report.written] == ["2026-11-24.parquet"]
    assert not (raw / "2026-11-24_istdaten.csv").exists()  # deleted once cleaned, by default


def test_ingest_end_reports_files_in_date_order(monkeypatch, tmp_path):
    import threading
    import time

    first, second = date(2026, 11, 1), date(2026, 11, 2)
    second_done = threading.Event()

    def download_day(url, out_dir, day):
        if day == first:  # finishes after the second day
            second_done.wait(5)
            time.sleep(0.05)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = Path(shutil.copy(TRAINS_SAMPLE, out_dir / download.train_file_name(day)))
        if day == second:
            second_done.set()
        return path

    def not_archived(day, out_dir):
        raise download.NotArchived("HTTP 404")

    monkeypatch.setattr(download, "list_daily_files", lambda: {first: "u1", second: "u2"})
    monkeypatch.setattr(download, "archive_day", not_archived)
    monkeypatch.setattr(download, "download_day", download_day)
    raw, out = tmp_path / "raw", tmp_path / "out"
    report = pipeline.fetch_trains(first, second, raw, out, ingest="end", workers=2)
    assert [p.name for p in report.written] == ["2026-11-01.parquet", "2026-11-02.parquet"]


def test_ingest_modes_end_and_none(fake_trains_source, tmp_path):
    raw = tmp_path / "raw"
    report = pipeline.fetch_trains(RECENT, RECENT, raw, tmp_path / "end", ingest="end")
    assert [p.name for p in report.written] == ["2026-11-24.parquet"]

    report = pipeline.fetch_trains(ARCHIVED, ARCHIVED, raw, tmp_path / "none", ingest="none")
    assert report.written == [] and report.downloaded == [raw / "2026-10-15_istdaten.csv"]
    assert (raw / "2026-10-15_istdaten.csv").exists()  # nothing cleaned, so nothing deleted

    with pytest.raises(ValueError):
        pipeline.fetch_trains(RECENT, RECENT, raw, tmp_path, ingest="later")


def test_weather_is_cleaned_when_changed_or_not_cleaned_yet(monkeypatch, tmp_path):
    name = "ogd-smn_sma_h_recent.csv"
    changed = [True, False, False]

    def download_if_changed(url, out_path):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(WEATHER_SAMPLE, out_path)
        return changed.pop(0)

    monkeypatch.setattr(download, "station_files", lambda station: {name: "https://x/" + name})
    monkeypatch.setattr(download, "download_if_changed", download_if_changed)
    raw, out = tmp_path / "raw", tmp_path / "out"

    first = pipeline.fetch_weather("sma", 2025, raw, out)
    assert [p.name for p in first.written] == ["sma_h_recent.parquet"]
    second = pipeline.fetch_weather("sma", 2025, raw, out)  # unchanged, already cleaned
    assert second.written == [] and second.skipped == [name]

    (out / "sma_h_recent.parquet").unlink()
    third = pipeline.fetch_weather("sma", 2025, raw, out)  # unchanged, but Parquet missing
    assert [p.name for p in third.written] == ["sma_h_recent.parquet"]


def test_failed_day_is_reported_and_the_run_continues(
    fake_trains_source, monkeypatch, tmp_path, caplog
):
    caplog.set_level(logging.INFO, logger="swiss_train_delays")  # as cli._setup_logging does
    other = date(2026, 11, 25)
    monkeypatch.setattr(
        download, "list_daily_files", lambda: {RECENT: "https://x/1", other: "https://x/2"}
    )
    real = download.download_day

    def flaky(url, out_dir, day):
        if day == RECENT:
            raise http_client.DownloadError("HTTP 403: signed URL expired")
        return real(url, out_dir, day)

    monkeypatch.setattr(download, "download_day", flaky)
    report = pipeline.fetch_trains(RECENT, other, tmp_path / "raw", tmp_path / "out")
    assert report.missing == ["2026-11-24"]
    assert [p.name for p in report.written] == ["2026-11-25.parquet"]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["not available: 2026-11-24: HTTP 403: signed URL expired"]
    assert any(r.getMessage().startswith("downloaded ") for r in caplog.records)  # INFO


def test_dataset_page_down_still_uses_the_archive(
    fake_trains_source, monkeypatch, tmp_path, caplog
):
    caplog.set_level(logging.INFO, logger="swiss_train_delays")

    def page_down():
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(download, "list_daily_files", page_down)
    report = pipeline.fetch_trains(ARCHIVED, ARCHIVED, tmp_path / "raw", tmp_path / "out")
    assert [p.name for p in report.written] == ["2026-10-15.parquet"]
    assert "dataset page not available" in caplog.text


def test_force_downloads_again_and_raw_is_deleted_with_end(fake_trains_source, tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    pipeline.fetch_trains(RECENT, RECENT, raw, out)
    report = pipeline.fetch_trains(RECENT, RECENT, raw, out, ingest="end", force=True)
    assert fake_trains_source == [("page", RECENT), ("page", RECENT)]
    assert [p.name for p in report.written] == ["2026-11-24.parquet"]
    assert not (raw / "2026-11-24_istdaten.csv").exists()


def test_disk_full_stops_the_run(fake_trains_source, monkeypatch, tmp_path):
    def disk_full(url, out_dir, day):
        raise http_client.LocalWriteError("no space left on device")

    monkeypatch.setattr(download, "download_day", disk_full)
    with pytest.raises(http_client.LocalWriteError):
        pipeline.fetch_trains(RECENT, RECENT, tmp_path / "raw", tmp_path / "out")


def test_staged_copy_is_kept_and_used_to_clean_again(fake_trains_source, tmp_path):
    raw, out, staged = tmp_path / "raw", tmp_path / "out", tmp_path / "staged"
    pipeline.fetch_trains(RECENT, RECENT, raw, out, staged_dir=staged)
    assert (staged / "2026-11-24.parquet").exists()
    assert not (raw / "2026-11-24_istdaten.csv").exists()  # raw deleted, staged copy kept

    (out / "2026-11-24.parquet").unlink()  # e.g. after a rule change
    fake_trains_source.clear()
    report = pipeline.fetch_trains(RECENT, RECENT, raw, out, staged_dir=staged)
    assert fake_trains_source == []  # cleaned from the staged copy, no download
    assert [p.name for p in report.written] == ["2026-11-24.parquet"]


def test_day_without_staged_copy_is_downloaded_again(fake_trains_source, tmp_path):
    raw, out, staged = tmp_path / "raw", tmp_path / "out", tmp_path / "staged"
    pipeline.fetch_trains(RECENT, RECENT, raw, out)  # older run, without staged layer
    fake_trains_source.clear()
    pipeline.fetch_trains(RECENT, RECENT, raw, out, staged_dir=staged)
    assert fake_trains_source == [("page", RECENT)]
    assert (staged / "2026-11-24.parquet").exists()


def test_raw_csv_left_over_is_deleted_when_cleaned_from_staged(fake_trains_source, tmp_path):
    raw, out, staged = tmp_path / "raw", tmp_path / "out", tmp_path / "staged"
    pipeline.fetch_trains(RECENT, RECENT, raw, out, keep_raw=True, staged_dir=staged)
    (out / "2026-11-24.parquet").unlink()
    pipeline.fetch_trains(RECENT, RECENT, raw, out, staged_dir=staged)
    assert not (raw / "2026-11-24_istdaten.csv").exists()


def test_at_most_workers_downloads_run_at_the_same_time(monkeypatch, tmp_path):
    import threading
    import time

    days = [date(2026, 11, d) for d in range(1, 11)]
    active, peak, lock = 0, 0, threading.Lock()

    def slow_download(url, out_dir, day):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.01)
        with lock:
            active -= 1
        out_dir.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy(TRAINS_SAMPLE, out_dir / download.train_file_name(day)))

    def not_archived(day, out_dir):
        raise download.NotArchived("HTTP 404")

    monkeypatch.setattr(download, "list_daily_files", lambda: {d: "https://x" for d in days})
    monkeypatch.setattr(download, "archive_day", not_archived)
    monkeypatch.setattr(download, "download_day", slow_download)
    report = pipeline.fetch_trains(days[0], days[-1], tmp_path / "raw", tmp_path / "out", workers=2)
    assert peak <= 2 and len(report.written) == 10
    assert [p.name for p in report.written] == sorted(p.name for p in report.written)


def test_station_without_hourly_files_is_reported_by_pattern(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(download, "station_files", lambda station: {"other.csv": "https://x"})
    report = pipeline.fetch_weather("XYZ", 2025, tmp_path / "raw", tmp_path / "out")
    assert report.missing == ["ogd-smn_xyz_h_*.csv"] and report.written == []
    assert "no hourly files for station XYZ" in caplog.text
