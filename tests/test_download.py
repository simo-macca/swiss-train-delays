import io
import json
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest
from samples import debug_messages, warning_messages

from swiss_train_delays import download, http_client

ZIP_URL = download.archive_url(2026, 10)
DAILY_URL = (
    "https://data.opentransportdata.swiss/dataset/x/resource/y/download/2026-11-24_istdaten.csv"
)


def month_zip(days: dict[str, bytes], compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    """A small archive like ist-daten-v2-2026-10.zip: one `<day>_IstDaten.csv` per day."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as z:
        for day, content in days.items():
            z.writestr(f"{day}_IstDaten.csv", content)
    return buffer.getvalue()


def damaged_member(zip_bytes: bytes, content: bytes) -> bytes:
    """The ZIP with one byte of a stored member's content changed: its CRC no longer matches."""
    start = zip_bytes.index(content)
    return zip_bytes[:start] + bytes([content[0] ^ 0xFF]) + zip_bytes[start + 1 :]


def test_daily_files_from_page_and_ckan():
    html = f'<a href="{DAILY_URL}">2026-11-24_IstDaten.csv</a> <a href="/other.csv">x</a>'
    assert download.daily_files_from_page(html) == {date(2026, 11, 24): DAILY_URL}

    # as the real portal answers: name per language (seen 2026-12-01), plain identifier
    per_language = dict.fromkeys(("de", "en", "fr", "it"), "2026-11-24_IstDaten.csv")
    resources = [
        {"name": per_language, "identifier": "2026-11-24_IstDaten.csv", "url": DAILY_URL},
        {"name": "2026-11-25_IstDaten.csv", "url": DAILY_URL.replace("11-24", "11-25")},
        {"identifier": "2026-11-26_istdaten.csv", "url": DAILY_URL.replace("11-24", "11-26")},
        {  # every language empty: the identifier is used
            "name": {"de": "", "en": ""},
            "identifier": "2026-11-28_IstDaten.csv",
            "url": DAILY_URL.replace("11-24", "11-28"),
        },
        {"name": {"de": "readme.pdf"}, "url": "https://x/readme.pdf"},
        {"name": "2026-11-27_IstDaten.csv"},  # no url: skipped
        {"name": "latest_istdaten.csv", "url": "https://x/latest"},  # no date: skipped
        {},
    ]
    assert download.daily_files_from_ckan({"result": {"resources": resources}}) == {
        date(2026, 11, 24): DAILY_URL,
        date(2026, 11, 25): DAILY_URL.replace("11-24", "11-25"),
        date(2026, 11, 26): DAILY_URL.replace("11-24", "11-26"),
        date(2026, 11, 28): DAILY_URL.replace("11-24", "11-28"),
    }


def test_list_daily_files_uses_ckan_only_with_a_key(server, monkeypatch):
    server.files[download.DATASET_PAGE] = f'<a href="{DAILY_URL}">'.encode()
    resources = [{"name": {"de": "2026-11-25_IstDaten.csv"}, "url": DAILY_URL}]
    server.files[download.CKAN_PACKAGE] = json.dumps({"result": {"resources": resources}}).encode()

    monkeypatch.delenv("OTD_CKAN_KEY", raising=False)
    assert list(download.list_daily_files()) == [date(2026, 11, 24)]  # from the page

    monkeypatch.setenv("OTD_CKAN_KEY", "secret")
    assert list(download.list_daily_files()) == [date(2026, 11, 25)]  # from the API
    assert server.requests[-1].headers["Authorization"] == "Bearer secret"
    assert server.requests[-1].headers["User-Agent"] == http_client.USER_AGENT


def test_debug_log_names_the_listing_source_but_never_the_key(server, monkeypatch, debug_logs):
    server.files[download.DATASET_PAGE] = b""
    server.files[download.CKAN_PACKAGE] = json.dumps({"result": {"resources": []}}).encode()
    monkeypatch.delenv("OTD_CKAN_KEY", raising=False)
    download.list_daily_files()
    monkeypatch.setenv("OTD_CKAN_KEY", "secret-key-123")
    download.list_daily_files()
    assert debug_messages(debug_logs) == [
        "listing the daily files from the dataset page (no OTD_CKAN_KEY)",
        "listing the daily files with the CKAN API (OTD_CKAN_KEY is set)",
    ]
    assert "secret-key-123" not in debug_logs.text


def test_ckan_key_is_not_sent_to_another_host_on_redirect(server, monkeypatch):
    elsewhere = "https://elsewhere.example/package.json"
    server.redirects[download.CKAN_PACKAGE] = elsewhere
    resources = [{"name": "2026-11-24_IstDaten.csv", "url": DAILY_URL}]
    server.files[elsewhere] = json.dumps({"result": {"resources": resources}}).encode()
    monkeypatch.setenv("OTD_CKAN_KEY", "secret")
    assert list(download.list_daily_files()) == [date(2026, 11, 24)]  # the CKAN answer
    assert str(server.requests[-1].url) == elsewhere
    assert "Authorization" not in server.requests[-1].headers


def test_archive_day_is_read_out_of_the_zip(server, tmp_path):
    server.files[ZIP_URL] = month_zip({"2026-10-01": b"day one", "2026-10-02": b"day two"})

    assert download.archive_day(date(2026, 10, 2), tmp_path) == tmp_path / "2026-10-02_istdaten.csv"
    assert (tmp_path / "2026-10-02_istdaten.csv").read_bytes() == b"day two"
    assert download.archive_day(date(2026, 10, 3), tmp_path) is None  # not in the ZIP
    assert all("Range" in r.headers for r in server.requests)  # never the whole ZIP


@pytest.mark.parametrize(
    ("archive", "error", "message"),
    [
        pytest.param(None, download.NotArchived, "HTTP 404", id="month not archived"),
        pytest.param(
            b"not a zip file", http_client.DownloadError, "File is not a zip file", id="not a ZIP"
        ),
        pytest.param(
            damaged_member(month_zip({"2026-10-01": b"day one"}, zipfile.ZIP_STORED), b"day one"),
            http_client.DownloadError,
            "2026-10-01_IstDaten.csv is damaged",
            id="damaged day inside the ZIP",
        ),
    ],
)
def test_unreadable_archive_raises(server, tmp_path, archive, error, message):
    if archive is not None:
        server.files[ZIP_URL] = archive
    with pytest.raises(error, match=message):
        download.archive_day(date(2026, 10, 1), tmp_path)
    assert not (tmp_path / "2026-10-01_istdaten.csv").exists()  # nothing half-written


def test_archive_server_error_is_a_download_error_after_retries(server, tmp_path):
    server.fail_next = [500] * http_client.RETRIES
    with pytest.raises(http_client.DownloadError, match="HTTP 500") as error:
        download.archive_day(date(2026, 10, 1), tmp_path)
    assert not isinstance(error.value, download.NotArchived)  # a 500 is not "not archived"
    assert len(server.requests) == http_client.RETRIES


def test_server_without_range_support_is_rejected_before_reading(monkeypatch):
    class NeverRead(httpx.SyncByteStream):
        def __iter__(self):
            raise AssertionError("the whole archive must not be read")

    def ignore_range(request):  # answers 200 with the whole file
        return httpx.Response(200, stream=NeverRead())

    monkeypatch.setattr(
        http_client, "_client", http_client.new_client(httpx.MockTransport(ignore_range))
    )
    with pytest.raises(http_client.DownloadError, match="range requests"):
        download.archive_day(date(2026, 10, 1), Path("unused"))


def test_hourly_files_picks_recent_and_needed_decades():
    names = [
        "ogd-smn_klo_h_recent.csv",  # another station first: skipped, the list goes on
        "ogd-smn_sma_h_recent.csv",
        "ogd-smn_sma_h_now.csv",
        "ogd-smn_sma_h_historical_2010-2019.csv",
        "ogd-smn_sma_h_historical_2020-2029.csv",
        "ogd-smn_sma_d_recent.csv",
        "ogd-smn_sma_t_recent.csv",
    ]
    files = {n: f"https://x/{n}" for n in names}
    chosen = download.hourly_files(files, "SMA", 2025)
    assert chosen["ogd-smn_sma_h_recent.csv"] == files["ogd-smn_sma_h_recent.csv"]  # with its URL
    assert sorted(chosen) == [
        "ogd-smn_sma_h_historical_2020-2029.csv",
        "ogd-smn_sma_h_recent.csv",
    ]


def test_download_if_changed_uses_the_etag(server, tmp_path):
    url, out = "https://x/ogd-smn_sma_h_recent.csv", tmp_path / "ogd-smn_sma_h_recent.csv"
    server.files[url], server.etags[url] = b"v1", '"abc"'

    assert download.download_if_changed(url, out) is True
    assert (tmp_path / "ogd-smn_sma_h_recent.csv.etag").read_text() == '"abc"'
    assert download.download_if_changed(url, out) is False  # 304: unchanged
    assert server.requests[-1].headers["If-None-Match"] == '"abc"'

    server.files[url], server.etags[url] = b"v2", '"def"'
    assert download.download_if_changed(url, out) is True
    assert out.read_bytes() == b"v2"


def test_relative_links_on_the_page_are_found():
    html = '<a href="/dataset/x/resource/y/download/2026-11-24_istdaten.csv">day</a>'
    assert download.daily_files_from_page(html) == {date(2026, 11, 24): DAILY_URL}


def test_download_day_writes_the_raw_file_of_the_day(server, tmp_path):
    server.files[DAILY_URL] = b"a;b\n"
    path = download.download_day(DAILY_URL, tmp_path, date(2026, 11, 24))
    assert path == tmp_path / "2026-11-24_istdaten.csv"
    assert path.read_bytes() == b"a;b\n"


def test_station_files_lists_the_assets_of_the_station(server):
    url = download.STAC_ITEM.format("sma")
    assets = {"ogd-smn_sma_h_recent.csv": {"href": "https://x/recent.csv"}}
    server.files[url] = json.dumps({"assets": assets}).encode()
    assert download.station_files("SMA") == {"ogd-smn_sma_h_recent.csv": "https://x/recent.csv"}


def test_file_without_etag_is_downloaded_every_time(server, tmp_path):
    url, out = "https://x/ogd-smn_sma_h_recent.csv", tmp_path / "ogd-smn_sma_h_recent.csv"
    server.files[url] = b"v1"
    assert download.download_if_changed(url, out) is True
    assert download.download_if_changed(url, out) is True  # nothing to compare with
    assert not (tmp_path / "ogd-smn_sma_h_recent.csv.etag").exists()
    assert "If-None-Match" not in server.requests[-1].headers


@pytest.mark.parametrize(
    ("name", "day"),
    [
        pytest.param(
            {"de": "readme.pdf", "en": "2026-11-24_IstDaten.csv"}, date(2026, 11, 24), id="en wins"
        ),
        pytest.param(
            {"de": "", "fr": "2026-11-25_IstDaten.csv"}, date(2026, 11, 25), id="first set"
        ),
        pytest.param({"de": "", "en": ""}, None, id="all empty: skipped"),
    ],
)
def test_per_language_name_picks_english_else_the_first_one_set(name, day):
    resources = [{"name": name, "url": DAILY_URL}]
    files = download.daily_files_from_ckan({"result": {"resources": resources}})
    assert files == ({day: DAILY_URL} if day else {})


def test_only_links_count_on_the_dataset_page():
    html = f'<link rel="alternate" href="{DAILY_URL}"><area href="{DAILY_URL}">'
    assert download.daily_files_from_page(html) == {}


@pytest.mark.parametrize(
    ("ckan_answer", "reason"),
    [
        pytest.param(401, "not usable (Client error '401 Unauthorized'", id="key wrong or expired"),
        pytest.param(
            b'{"result": {}}', "not usable ('resources')", id="answer in an unexpected form"
        ),
        pytest.param(
            b'{"result": {"resources": []}}', "listed no daily files", id="lists no daily file"
        ),
    ],
)
def test_failing_ckan_api_falls_back_to_the_dataset_page(
    server, monkeypatch, caplog, ckan_answer, reason
):
    server.files[download.DATASET_PAGE] = f'<a href="{DAILY_URL}">'.encode()
    if isinstance(ckan_answer, int):
        server.fail_next = [ckan_answer]
    else:
        server.files[download.CKAN_PACKAGE] = ckan_answer
    monkeypatch.setenv("OTD_CKAN_KEY", "secret-key-123")
    assert list(download.list_daily_files()) == [date(2026, 11, 24)]  # from the page
    [warning] = warning_messages(caplog)
    assert warning.startswith(f"CKAN API {reason}")  # the reason, so the cause can be fixed
    assert warning.endswith("using the dataset page instead")
    assert "secret-key-123" not in caplog.text


def test_archive_day_logs_its_size_at_debug(server, tmp_path, debug_logs):
    server.files[ZIP_URL] = month_zip({"2026-10-02": b"x" * 2_000_000})  # compresses to ~0 MB
    download.archive_day(date(2026, 10, 2), tmp_path)
    message = "2026-10-02_IstDaten.csv: 0.0 MB in the ZIP, 2.0 MB unpacked"
    assert message in debug_messages(debug_logs)


def test_deleted_file_is_downloaded_again_although_its_etag_is_kept(server, tmp_path):
    url, out = "https://x/ogd-smn_sma_h_recent.csv", tmp_path / "ogd-smn_sma_h_recent.csv"
    server.files[url], server.etags[url] = b"v1", '"abc"'
    download.download_if_changed(url, out)
    out.unlink()  # the CSV is gone, its .etag stays
    assert download.download_if_changed(url, out) is True
    assert out.read_bytes() == b"v1"
    assert "If-None-Match" not in server.requests[-1].headers  # a 304 would leave no file


@pytest.mark.parametrize(
    ("first_year", "decades"),
    [
        pytest.param(2015, ["2010-2019", "2020-2029"], id="two decades"),
        pytest.param(2020, ["2020-2029"], id="first year of a decade"),
        pytest.param(2029, ["2020-2029"], id="last year of a decade"),
        pytest.param(2030, [], id="after the history: only recent"),
    ],
)
def test_hourly_files_covers_every_year_from_the_first_one(first_year, decades):
    names = [f"ogd-smn_sma_h_historical_{d}.csv" for d in ("2010-2019", "2020-2029")]
    files = {n: f"https://x/{n}" for n in [*names, "ogd-smn_sma_h_recent.csv"]}
    expected = [f"ogd-smn_sma_h_historical_{d}.csv" for d in decades] + ["ogd-smn_sma_h_recent.csv"]
    assert sorted(download.hourly_files(files, "sma", first_year)) == sorted(expected)


def test_server_error_on_the_station_list_is_not_an_unknown_station(server):
    server.fail_next = [500] * http_client.RETRIES
    with pytest.raises(httpx.HTTPStatusError) as error:
        download.station_files("sma")
    assert not isinstance(error.value, download.UnknownStation)  # reported, not a typo


def test_unknown_station_is_its_own_error(server):
    with pytest.raises(download.UnknownStation, match="MeteoSwiss has no station 'XYZ'"):
        download.station_files("XYZ")  # the STAC item answers 404


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        pytest.param(b"<html>maintenance</html>", "the answer is not JSON", id="not JSON"),
        pytest.param(b'{"id": "sma"}', "unexpected answer", id="no assets"),
        pytest.param(b'{"assets": {"a.csv": {}}}', "unexpected answer", id="asset without href"),
    ],
)
def test_station_answer_in_an_unexpected_form_is_a_download_error(server, answer, message):
    server.files[download.STAC_ITEM.format("sma")] = answer
    with pytest.raises(http_client.DownloadError, match=message):
        download.station_files("sma")


SERVICE_POINT_URL = (
    "https://data.opentransportdata.swiss/dataset/39e5/resource/f467/download/"
    "actual-date-swiss-service-point.csv"
)


FULL_SERVICE_POINT_URL = SERVICE_POINT_URL.replace("actual-date", "full")  # all versions


@pytest.mark.parametrize(
    "html",
    [
        pytest.param(
            f'<a href="{FULL_SERVICE_POINT_URL}">full</a> <a href="{SERVICE_POINT_URL}">today</a>',
            id="absolute-next-to-the-full-file",
        ),
        pytest.param(
            '<a href="/dataset/39e5/resource/f467/download/actual-date-swiss-service-point.csv">',
            id="relative",
        ),
    ],
)
def test_service_points_url_from_the_dataset_page(html):
    assert download.service_points_url_from_page(html) == SERVICE_POINT_URL


def test_page_without_the_service_point_link_is_an_error():
    with pytest.raises(http_client.DownloadError, match=r"no link to actual-date-swiss-service-p"):
        download.service_points_url_from_page('<a href="/other.csv">x</a>')


def test_service_points_url_reads_the_dataset_page(server):
    server.files[download.SERVICE_POINT_PAGE] = f'<a href="{SERVICE_POINT_URL}">x</a>'.encode()
    assert download.service_points_url() == SERVICE_POINT_URL
