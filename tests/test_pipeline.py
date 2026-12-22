import logging
import re
import shutil
import threading
from datetime import date
from pathlib import Path

import httpx
import pytest
from fakes import Dirs
from samples import (
    ARCHIVED,
    NOT_ARCHIVED,
    RECENT,
    STOPS_SAMPLE,
    WEATHER_SAMPLE,
    debug_messages,
    info_messages,
    names,
    warning_messages,
    write_train_day,
)

from swiss_train_delays import download, http_client, pipeline, trains

NOVEMBER = [date(2026, 11, d) for d in range(1, 31)]  # not archived in the fake source


def fetch_trains(start: date, end: date, dirs: Dirs, **options) -> pipeline.Report:
    """pipeline.fetch_trains with the test's raw and output folders."""
    return pipeline.fetch_trains(start, end, dirs.raw, dirs.out, **options)


class TestFetchTrains:
    def test_each_day_is_cleaned_right_after_download(self, train_source, dirs):
        archived = fetch_trains(ARCHIVED, ARCHIVED, dirs, keep_raw=True)
        recent = fetch_trains(RECENT, RECENT, dirs)

        assert train_source.calls == [("archive", ARCHIVED), ("archive", RECENT), ("page", RECENT)]
        assert train_source.page_urls == [train_source.url(RECENT)]  # the URL listed for the day
        assert names(archived.written + recent.written) == [
            "2026-10-15.parquet",
            "2026-11-24.parquet",
        ]
        assert (dirs.raw / "2026-10-15_istdaten.csv").exists()  # keep_raw
        assert not (dirs.raw / "2026-11-24_istdaten.csv").exists()  # deleted by default

    def test_archive_is_preferred_and_a_missing_archive_asked_once_per_month(
        self, train_source, dirs
    ):
        october = [date(2026, 10, 30), date(2026, 10, 31)]  # archived and still on the page
        november = NOVEMBER[:3]  # only on the page
        train_source.archived = set(october)
        train_source.on_page = set(october + november)

        report = fetch_trains(october[0], november[-1], dirs, workers=1)

        assert len(report.written) == 5
        assert report.missing == []
        assert train_source.downloads("archive") == [*october, november[0]]  # 404 once
        assert train_source.downloads("page") == november
        # the first November day: archive asked first, then the page
        assert train_source.calls[2:4] == [("archive", november[0]), ("page", november[0])]

    def test_unreadable_archive_falls_back_to_the_dataset_page(self, train_source, dirs, caplog):
        train_source.archive_error = http_client.DownloadError("ZIP is damaged")
        report = fetch_trains(RECENT, RECENT, dirs)
        assert train_source.calls == [("archive", RECENT), ("page", RECENT)]
        assert report.missing == []
        assert warning_messages(caplog) == [
            "archive not readable for 2026-11-24, using the dataset page: ZIP is damaged"
        ]

    def test_stopping_run_does_not_fall_back_to_the_dataset_page(self, train_source, dirs):
        def stop(source: str, day: date) -> None:
            http_client.stop_downloads.set()  # as after Ctrl-C: the archive read stops mid-file

        train_source.before = stop
        train_source.archive_error = http_client.DownloadError("stopped while writing")
        try:
            report = fetch_trains(RECENT, RECENT, dirs)
        finally:
            http_client.stop_downloads.clear()
        assert train_source.downloads("page") == []  # no 660 MB download after the stop
        assert report.missing == ["2026-11-24"]

    def test_done_days_are_skipped_and_unavailable_days_reported(self, train_source, dirs, caplog):
        fetch_trains(ARCHIVED, ARCHIVED, dirs)

        report = fetch_trains(ARCHIVED, date(2026, 10, 16), dirs)
        assert report.skipped == ["2026-10-15"]  # its Parquet exists
        assert report.missing == ["2026-10-16"]  # not in the archive, not on the page
        assert warning_messages(caplog) == [
            "not available: 2026-10-16: not on the dataset page or in the archive"
        ]

        report = fetch_trains(NOT_ARCHIVED, NOT_ARCHIVED, dirs)
        assert report.missing == ["2026-09-01"]
        assert report.written == []

    def test_raw_csv_already_there_is_only_cleaned(self, train_source, dirs):
        write_train_day(dirs.raw, RECENT)
        report = fetch_trains(RECENT, RECENT, dirs)
        assert train_source.calls == []  # nothing downloaded
        assert names(report.written) == ["2026-11-24.parquet"]
        assert not (dirs.raw / "2026-11-24_istdaten.csv").exists()  # deleted once cleaned

    def test_ingest_end_reports_files_in_date_order(self, train_source, dirs, caplog):
        first, second = NOVEMBER[:2]
        train_source.on_page = {first, second}
        # The first day's download waits until the run has handled the second one (its
        # "downloaded" log line), so the downloads always finish in reverse date order.
        second_handled = threading.Event()

        class SetWhenLogged(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                if "2026-11-02_istdaten.csv" in record.getMessage():
                    second_handled.set()

        def first_waits(source: str, day: date) -> None:
            if source == "page" and day == first:
                assert second_handled.wait(5), "the second day was never handled"

        caplog.set_level(logging.INFO, logger="swiss_train_delays")
        handler = SetWhenLogged()
        logging.getLogger("swiss_train_delays.pipeline").addHandler(handler)
        train_source.before = first_waits
        try:
            report = fetch_trains(first, second, dirs, ingest="end", workers=2)
        finally:
            logging.getLogger("swiss_train_delays.pipeline").removeHandler(handler)
        assert names(report.written) == ["2026-11-01.parquet", "2026-11-02.parquet"]

    @pytest.mark.parametrize(
        ("options", "expected"),
        [
            pytest.param({}, "2026-11-24: downloaded and cleaned (raw file deleted)", id="deleted"),
            pytest.param(
                {"keep_raw": True}, "2026-11-24: downloaded to {csv} and cleaned", id="kept"
            ),
            pytest.param({"ingest": "none"}, "2026-11-24: downloaded to {csv}", id="not-cleaned"),
        ],
    )
    def test_download_line_says_where_the_raw_file_is(
        self, train_source, dirs, caplog, options, expected
    ):
        caplog.set_level(logging.INFO, logger="swiss_train_delays")  # as cli._setup_logging does
        fetch_trains(RECENT, RECENT, dirs, **options)
        csv = dirs.raw / "2026-11-24_istdaten.csv"
        assert info_messages(caplog) == [  # what is about to happen, then the finished day
            "trains 2026-11-24 to 2026-11-24: 1 days, 0 already done, 1 to do",
            "downloading 1 train days, up to 4 at a time (each is logged when it is finished)",
            expected.format(csv=csv),
        ]

    def test_cleaning_at_the_end_is_announced(self, train_source, dirs, debug_logs):
        fetch_trains(RECENT, RECENT, dirs, ingest="end")
        assert info_messages(debug_logs)[-1] == "cleaning 1 files"

    def test_ingest_modes_end_and_none(self, train_source, tmp_path):
        raw = tmp_path / "raw"
        report = pipeline.fetch_trains(RECENT, RECENT, raw, tmp_path / "end", ingest="end")
        assert names(report.written) == ["2026-11-24.parquet"]

        report = pipeline.fetch_trains(ARCHIVED, ARCHIVED, raw, tmp_path / "none", ingest="none")
        assert report.written == []
        assert report.downloaded == [raw / "2026-10-15_istdaten.csv"]
        assert (raw / "2026-10-15_istdaten.csv").exists()  # nothing cleaned, nothing deleted

        with pytest.raises(ValueError, match="ingest must be one of"):
            pipeline.fetch_trains(RECENT, RECENT, raw, tmp_path, ingest="later")

    def test_failed_day_is_reported_and_the_run_continues(self, train_source, dirs, caplog):
        caplog.set_level(logging.INFO, logger="swiss_train_delays")  # as cli._setup_logging does
        other = date(2026, 11, 25)
        train_source.on_page = {RECENT, other}
        train_source.fail = {RECENT: http_client.DownloadError("HTTP 403: signed URL expired")}

        report = fetch_trains(RECENT, other, dirs)

        assert report.missing == ["2026-11-24"]
        assert names(report.written) == ["2026-11-25.parquet"]
        assert warning_messages(caplog) == [
            "not available: 2026-11-24: HTTP 403: signed URL expired"
        ]
        assert "2026-11-25: downloaded and cleaned (raw file deleted)" in caplog.messages  # INFO

    def test_dataset_page_down_still_uses_the_archive(self, train_source, dirs, caplog):
        train_source.page_down = True
        report = fetch_trains(ARCHIVED, ARCHIVED, dirs)
        assert names(report.written) == ["2026-10-15.parquet"]
        assert warning_messages(caplog) == [
            "dataset page not available, trying the archive only: connection refused"
        ]
        # a day the archive doesn't have yet: reported, not a crash
        assert fetch_trains(RECENT, RECENT, dirs).missing == ["2026-11-24"]

    def test_force_downloads_again_and_raw_is_deleted_with_end(self, train_source, dirs):
        fetch_trains(RECENT, RECENT, dirs)
        report = fetch_trains(RECENT, RECENT, dirs, ingest="end", force=True)
        assert train_source.downloads("page") == [RECENT, RECENT]
        assert names(report.written) == ["2026-11-24.parquet"]
        assert not (dirs.raw / "2026-11-24_istdaten.csv").exists()

    def test_disk_full_stops_the_run(self, train_source, dirs):
        train_source.fail = {RECENT: http_client.LocalWriteError("no space left on device")}
        with pytest.raises(http_client.LocalWriteError):
            fetch_trains(RECENT, RECENT, dirs)

    def test_staged_copy_is_kept_and_used_to_clean_again(self, train_source, dirs):
        fetch_trains(RECENT, RECENT, dirs, staged_dir=dirs.staged)
        assert (dirs.staged / "2026-11-24.parquet").exists()
        assert not (dirs.raw / "2026-11-24_istdaten.csv").exists()  # raw deleted, staged kept

        (dirs.out / "2026-11-24.parquet").unlink()  # e.g. after a rule change
        train_source.calls.clear()
        report = fetch_trains(RECENT, RECENT, dirs, staged_dir=dirs.staged)
        assert train_source.calls == []  # cleaned from the staged copy, no download
        assert names(report.written) == ["2026-11-24.parquet"]

    def test_day_without_staged_copy_is_downloaded_again(self, train_source, dirs):
        fetch_trains(RECENT, RECENT, dirs)  # older run, without the staged layer
        train_source.calls.clear()
        fetch_trains(RECENT, RECENT, dirs, staged_dir=dirs.staged)
        assert train_source.downloads("page") == [RECENT]
        assert (dirs.staged / "2026-11-24.parquet").exists()

    @pytest.mark.parametrize("keep_raw", [False, True], ids=["deleted", "kept with --keep-raw"])
    def test_raw_csv_left_over_is_deleted_when_cleaned_from_staged_unless_kept(
        self, train_source, dirs, keep_raw
    ):
        fetch_trains(RECENT, RECENT, dirs, keep_raw=True, staged_dir=dirs.staged)
        (dirs.out / "2026-11-24.parquet").unlink()
        fetch_trains(RECENT, RECENT, dirs, staged_dir=dirs.staged, keep_raw=keep_raw)
        assert (dirs.raw / "2026-11-24_istdaten.csv").exists() == keep_raw

    def test_raw_csv_already_there_is_kept_with_keep_raw(self, train_source, dirs):
        write_train_day(dirs.raw, RECENT)
        report = fetch_trains(RECENT, RECENT, dirs, keep_raw=True)
        assert names(report.written) == ["2026-11-24.parquet"]
        assert (dirs.raw / "2026-11-24_istdaten.csv").exists()

    def test_without_ingest_a_day_with_its_csv_or_staged_copy_is_done(self, train_source, dirs):
        write_train_day(dirs.raw, RECENT)  # only the raw CSV
        csv = write_train_day(dirs.raw, ARCHIVED)
        trains.stage(csv, dirs.staged)
        csv.unlink()  # only the staged copy
        for day in (RECENT, ARCHIVED):
            report = fetch_trains(day, day, dirs, ingest="none", staged_dir=dirs.staged)
            assert report.skipped == [day.isoformat()]
            assert report.written == []
        assert train_source.calls == []

    def test_debug_log_names_what_is_cleaned_without_download(self, train_source, dirs, debug_logs):
        write_train_day(dirs.raw, RECENT)
        fetch_trains(RECENT, RECENT, dirs, keep_raw=True, staged_dir=dirs.staged)
        (dirs.out / "2026-11-24.parquet").unlink()
        fetch_trains(RECENT, RECENT, dirs, staged_dir=dirs.staged)
        messages = debug_messages(debug_logs)
        assert f"2026-11-24: raw CSV already in {dirs.raw}, only cleaning" in messages
        assert "2026-11-24: cleaning again from its staged copy, no download" in messages
        started = "trains 2026-11-24 to 2026-11-24: 1 days, 0 already done, 1 to do"
        assert info_messages(debug_logs) == [  # nothing about a download
            started,
            "1 train days already downloaded, only cleaning",
            started,
            "cleaning 1 train days from their staged copies",
        ]

    def test_debug_log_explains_each_decision(self, train_source, dirs, debug_logs):
        november = NOVEMBER[:2]
        train_source.on_page = set(november)
        fetch_trains(ARCHIVED, ARCHIVED, dirs, keep_raw=True)  # done before
        assert "2026-10-15: read out of the monthly archive" in debug_messages(debug_logs)
        debug_logs.clear()

        fetch_trains(ARCHIVED, november[-1], dirs, workers=1)

        assert info_messages(debug_logs)[0] == (
            "trains 2026-10-15 to 2026-11-02: 19 days, 1 already done, 18 to do"
        )
        messages = debug_messages(debug_logs)
        assert "dataset page: 2 daily files, 2026-11-01 to 2026-11-02" in messages
        assert "2026-10-16: not in its month's archive" in messages
        assert messages.count("2026-11 isn't archived yet: its days come from the page") == 1
        assert "2026-11-01: downloading the whole file from the dataset page" in messages
        out, csv = dirs.out / "2026-11-01.parquet", dirs.raw / "2026-11-01_istdaten.csv"
        [cleaned] = [m for m in messages if m.startswith("cleaned 2026-11-01_istdaten.csv")]
        pattern = rf"cleaned 2026-11-01_istdaten\.csv -> {re.escape(str(out))} in (.+) s"
        took = re.fullmatch(pattern, cleaned)
        assert took
        assert float(took.group(1)) < 60  # seconds, not a timestamp
        assert f"deleted the raw file {csv}" in messages

    def test_exactly_workers_downloads_run_at_the_same_time(self, train_source, dirs):
        days = NOVEMBER[:10]
        train_source.on_page = set(days)
        both_started = threading.Barrier(2, timeout=5)  # breaks if the two never overlap
        active, peak, lock = 0, 0, threading.Lock()

        def count(source: str, day: date) -> None:
            nonlocal active, peak
            if source != "page":
                return
            with lock:
                active += 1
                peak = max(peak, active)
            if day in days[:2]:
                both_started.wait()  # the first two days are downloaded together
            with lock:
                active -= 1

        train_source.before = count
        report = fetch_trains(days[0], days[-1], dirs, workers=2)
        assert peak == 2
        assert len(report.written) == 10
        assert names(report.written) == sorted(names(report.written))


class TestFetchWeather:
    NAME = "ogd-smn_sma_h_recent.csv"

    @pytest.fixture
    def changed(self, monkeypatch) -> list[bool]:
        """Fake STAC source with one hourly file; each download answers the next value of the
        returned list (True: changed on the server, False: unchanged)."""
        answers: list[bool] = []

        def download_if_changed(url: str, out_path: Path) -> bool:
            assert url == f"https://x/sma/{self.NAME}"  # the URL listed for the station asked
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(WEATHER_SAMPLE, out_path)
            return answers.pop(0)

        monkeypatch.setattr(
            download,
            "station_files",
            lambda station: {self.NAME: f"https://x/{station}/{self.NAME}"},
        )
        monkeypatch.setattr(download, "download_if_changed", download_if_changed)
        return answers

    def test_cleaned_when_changed_or_not_cleaned_yet(self, changed, dirs, debug_logs):
        changed += [True, False, False]

        first = pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out)
        assert names(first.written) == ["sma_h_recent.parquet"]
        assert f"downloaded {dirs.raw / self.NAME}" in debug_logs.messages
        assert (dirs.raw / self.NAME).exists()  # kept: its ETag tells if it changed next time
        second = pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out)  # unchanged, cleaned
        assert second.written == []
        assert second.skipped == [self.NAME]
        assert debug_messages(debug_logs)[-1] == (
            f"{self.NAME}: unchanged on the server and already cleaned"
        )

        (dirs.out / "sma_h_recent.parquet").unlink()
        third = pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out)  # unchanged, no Parquet
        assert names(third.written) == ["sma_h_recent.parquet"]

    def test_ingest_end_cleans_and_keeps_the_raw_file(self, changed, dirs):
        changed += [True]
        report = pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out, ingest="end")
        assert names(report.written) == ["sma_h_recent.parquet"]
        assert (dirs.raw / self.NAME).exists()  # weather files are never deleted

    def test_force_forgets_the_etag_and_none_only_downloads(self, monkeypatch, dirs):
        etag = dirs.raw / (self.NAME + ".etag")
        etag_seen: list[bool] = []

        def download_if_changed(url: str, out_path: Path) -> bool:
            etag_seen.append(etag.exists())
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(WEATHER_SAMPLE, out_path)
            etag.write_text('"v1"')
            return True

        monkeypatch.setattr(
            download, "station_files", lambda station: {self.NAME: "https://x/" + self.NAME}
        )
        monkeypatch.setattr(download, "download_if_changed", download_if_changed)

        pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out, force=True)  # no ETag yet: fine
        etag.unlink()
        report = pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out, ingest="none")
        assert names(report.downloaded) == [self.NAME]
        assert report.written == []  # not cleaned
        pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out, force=True)
        assert etag_seen == [False, False, False]  # force deleted the saved ETag before asking

    def test_station_without_hourly_files_is_reported_by_pattern(self, monkeypatch, dirs, caplog):
        monkeypatch.setattr(download, "station_files", lambda station: {"other.csv": "https://x"})
        report = pipeline.fetch_weather("XYZ", 2025, dirs.raw, dirs.out)
        assert report.missing == ["ogd-smn_xyz_h_*.csv"]
        assert report.written == []
        assert warning_messages(caplog) == ["no hourly files for station XYZ"]

    def test_debug_log_names_the_files_and_why_one_is_skipped(self, changed, dirs, debug_logs):
        changed += [True, False]
        pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out, ingest="none")
        pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out, ingest="none")  # unchanged
        assert debug_messages(debug_logs) == [
            f"station sma from 2025: {self.NAME}",
            f"station sma from 2025: {self.NAME}",
            f"{self.NAME}: unchanged on the server, not cleaned (ingest none)",
        ]

    def test_station_list_not_available_is_reported_not_raised(self, monkeypatch, dirs, caplog):
        def down(station: str) -> dict[str, str]:
            raise httpx.ConnectError("connection refused")

        monkeypatch.setattr(download, "station_files", down)
        report = pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out)
        assert report.missing == ["ogd-smn_sma_h_*.csv"]
        assert report.written == []
        assert warning_messages(caplog) == [
            "not available: the file list of station sma: connection refused"
        ]

    def test_file_not_available_is_reported_and_the_others_still_cleaned(
        self, monkeypatch, dirs, caplog
    ):
        history = "ogd-smn_sma_h_historical_2020-2029.csv"
        files = {name: "https://x/" + name for name in (history, self.NAME)}

        def download_if_changed(url: str, out_path: Path) -> bool:
            if out_path.name == history:
                raise http_client.DownloadError("HTTP 503 after 4 attempts")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(WEATHER_SAMPLE, out_path)
            return True

        monkeypatch.setattr(download, "station_files", lambda station: files)
        monkeypatch.setattr(download, "download_if_changed", download_if_changed)
        report = pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out)
        assert report.missing == [history]
        assert names(report.written) == ["sma_h_recent.parquet"]
        assert warning_messages(caplog) == [f"not available: {history}: HTTP 503 after 4 attempts"]

    def test_disk_error_while_downloading_weather_stops_the_run(self, monkeypatch, dirs):
        def disk_full(url: str, out_path: Path) -> bool:
            raise http_client.LocalWriteError("no space left on device")

        monkeypatch.setattr(
            download, "station_files", lambda station: {self.NAME: "https://x/" + self.NAME}
        )
        monkeypatch.setattr(download, "download_if_changed", disk_full)
        with pytest.raises(http_client.LocalWriteError):
            pipeline.fetch_weather("sma", 2025, dirs.raw, dirs.out)


class TestFetchStops:
    URL = "https://data.opentransportdata.swiss/dataset/x/download/actual-date-swiss-service-point.csv"

    @pytest.fixture
    def stops_server(self, server):
        """The dataset page links today's list; the list itself has an ETag."""
        server.files[download.SERVICE_POINT_PAGE] = f'<a href="{self.URL}">x</a>'.encode()
        server.files[self.URL] = STOPS_SAMPLE.read_bytes()
        server.etags[self.URL] = '"v1"'
        return server

    def test_downloaded_cleaned_then_skipped_while_unchanged(self, stops_server, dirs):
        first = pipeline.fetch_stops(dirs.raw, dirs.out)
        assert names(first.downloaded) == ["actual-date-swiss-service-point.csv"]
        assert names(first.written) == ["service_points.parquet"]
        second = pipeline.fetch_stops(dirs.raw, dirs.out)  # same ETag: 304
        assert second.written == []
        assert second.skipped == ["actual-date-swiss-service-point.csv"]
        (dirs.out / "service_points.parquet").unlink()
        third = pipeline.fetch_stops(dirs.raw, dirs.out)  # unchanged, but not cleaned any more
        assert names(third.written) == ["service_points.parquet"]

    def test_force_downloads_again(self, stops_server, dirs):
        pipeline.fetch_stops(dirs.raw, dirs.out)
        again = pipeline.fetch_stops(dirs.raw, dirs.out, force=True)
        assert names(again.downloaded) == ["actual-date-swiss-service-point.csv"]

    def test_ingest_none_only_downloads(self, stops_server, dirs):
        report = pipeline.fetch_stops(dirs.raw, dirs.out, ingest="none")
        assert names(report.downloaded) == ["actual-date-swiss-service-point.csv"]
        assert report.written == []
        assert pipeline.fetch_stops(dirs.raw, dirs.out, ingest="none").skipped == [
            "actual-date-swiss-service-point.csv"
        ]

    def test_page_not_found_reports_the_list_missing(self, server, dirs, caplog):
        report = pipeline.fetch_stops(dirs.raw, dirs.out)  # the fake server has no page: 404
        assert report.missing == ["actual-date-swiss-service-point.csv"]
        [warning] = warning_messages(caplog)
        assert warning.startswith("not available: actual-date-swiss-service-point.csv: ")


class TestFetchWeatherMeta:
    def test_both_files_downloaded_then_skipped_while_unchanged(self, server, dirs):
        for name in download.WEATHER_META_FILES:
            url = download.WEATHER_META_URL.format(name)
            server.files[url] = b"station_abbr;x\nSMA;1\n"
            server.etags[url] = '"v1"'
        first = pipeline.fetch_weather_meta(dirs.raw)
        assert names(first.downloaded) == list(download.WEATHER_META_FILES)
        assert first.written == []  # read as they are, never cleaned
        second = pipeline.fetch_weather_meta(dirs.raw)
        assert second.skipped == list(download.WEATHER_META_FILES)
        forced = pipeline.fetch_weather_meta(dirs.raw, force=True)
        assert names(forced.downloaded) == list(download.WEATHER_META_FILES)

    def test_file_not_on_the_server_is_reported_missing(self, server, dirs, caplog):
        report = pipeline.fetch_weather_meta(dirs.raw)  # the fake server has neither: 404
        assert report.missing == list(download.WEATHER_META_FILES)
        assert len(warning_messages(caplog)) == 2
