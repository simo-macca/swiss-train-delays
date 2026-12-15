# Downloading IstDaten: opentransportdata.swiss files, CKAN API and archive

How to get the daily train files ([../data/istdaten.md](../data/istdaten.md)) without clicking.

## At a glance

| Way | Key | Covers | Best for |
| --- | --- | --- | --- |
| [Direct file download](#1-direct-file-download-no-key) | no | the days listed on the dataset page (about the last 50) | a few recent days, with the file URL taken from the page |
| [CKAN API](#2-ckan-api-needs-a-key) | yes | the same days, as JSON | finding the daily file URLs without parsing a web page |
| [Monthly archive](#3-monthly-archive-no-key) | no | every archived month since July 2025 (v2); the current month only once it is archived | older days; one day can be read out of a ZIP with range requests |

There are three ways, from simplest to most robust.

## 1. Direct file download (no key)

Every daily file has a fixed URL on the dataset page:

```text
https://data.opentransportdata.swiss/dataset/2091d9b2-8012-4d70-bf90-214ee6a9b458/resource/<resource-uuid>/download/<YYYY-MM-DD>_istdaten.csv
```

- `2091d9b2-...` is the dataset (`ist-daten-v2`); `<resource-uuid>` is different for every day and can't be derived from the date. Look it up on the dataset page (<https://data.opentransportdata.swiss/dataset/ist-daten-v2>, which on 2026-11-25 linked 50 daily files) or with the CKAN API (section 2).
- Tried: the URL answers with `302` to a signed storage URL that expires after 60 seconds, so follow redirects (`curl -L`) and start the download right away. No key needed. A `HEAD` request on the signed URL gets `403`; use `GET`.
- File data needs no registration (terms of use, section 2). The limits page lists no limit for file downloads.

```bash
curl -L -A "my-client" -o 2026-11-24_istdaten.csv \
  "https://data.opentransportdata.swiss/dataset/2091d9b2-8012-4d70-bf90-214ee6a9b458/resource/e34bf533-d604-4cd7-9024-d5b509f9606e/download/2026-11-24_istdaten.csv"
```

## 2. CKAN API (needs a key)

CKAN is the catalogue software behind data.opentransportdata.swiss. Its API returns the metadata of a dataset as JSON, including the download URL of every daily file.

- Base URL: `https://api.opentransportdata.swiss/ckan-api/`
- `package_show?id=ist-daten-v2`: dataset metadata; `result.resources` is the list of files, each with `url` (the download URL from section 1), the file name in `identifier` (`2026-11-30_IstDaten.csv`) and in `name` / `title`, which are objects with one string per language (`{"de": "2026-11-30_IstDaten.csv", "en": ..., "fr": ..., "it": ...}`), plus e.g. `byte_size` and `last_modified`. Tried on 2026-12-01 with a key: 50 resources, newest 2026-11-30.
- `package_list`: names of all datasets.
- Metadata of all datasets also as DCAT: <https://data.opentransportdata.swiss/catalog.xml>.
- Auth: header `Authorization: Bearer <key>`. Tried without a key: `401`. The standard CKAN path `https://data.opentransportdata.swiss/api/3/action/...` answered `403`.
- Limits: 50 requests per minute and 20,000 per day per key. The cookbook asks to use it for occasional queries, not frequent full scans.

### Getting a key

1. Register at <https://api-manager.opentransportdata.swiss/> (email, surname, first name, password with at least 12 characters, a number and a special character).
2. Create an application, pick the API ("CKAN": "read more", then "access with this plan") and add it to the application ("Select an App"). One key per API.
3. Keep the key secret: store it in an environment variable or a git-ignored `.env` file, never in code.

Every request should also send a `User-Agent` (any value), allow redirects and may send `Accept-Encoding: gzip, br, deflate`.

```bash
curl -L -A "my-client" -H "Authorization: Bearer $OTD_CKAN_KEY" \
  "https://api.opentransportdata.swiss/ckan-api/package_show?id=ist-daten-v2"
```

## 3. Monthly archive (no key)

Older days are bundled per month as ZIP files:

```text
https://archive.opentransportdata.swiss/istdaten/<year>/ist-daten-v2-<year>-<month>.zip
```

- The archive page loads its listing from `https://archive.opentransportdata.swiss/istdaten.php` (HTML with links and sizes).
- v2 archives start with `ist-daten-v2-2025-07.zip`, whose first day is 2025-07-13 (19 days in July 2025); for 2025 there are also v1 archives (`ist-daten-2025-01.zip` ...), and the oldest are `2018/18_01.zip` and `2016+2017/16+17-unvollstaendig.zip` ("incomplete").
- The archive server supports HTTP range requests (`Range: bytes=...` answered with 206 Partial Content), so one day can be read out of a ZIP without downloading the whole month (tried on 2026-09-15).
- A month that isn't archived yet answers HTTP 404 (tried on 2026-12-02: `ist-daten-v2-2026-12.zip` 404, `ist-daten-v2-2026-11.zip` available).
- Size: `ist-daten-v2-2026-10.zip` is 1.45 GB; unzipped that is roughly 30 daily CSVs of ~660 MB, about 20 GB. Extract one day at a time (`unzip <zip> <file>`) if disk space is short.

## Other datasets: the service-point list

The same ways work for other datasets of the portal. The service-point list ([../data/service-points.md](../data/service-points.md)) has a stable file name, so its link is found on its dataset page (<https://data.opentransportdata.swiss/dataset/service-point-v2>) as the one ending in `/download/actual-date-swiss-service-point.csv`, or with CKAN `package_show?id=service-point-v2`. Tried on 2026-12-15: the link answers with `302` to a signed storage URL, like the daily files, and the file carries an `ETag`, so a client can ask with `If-None-Match` and get `304` while it is unchanged.

## Example in Python (standard library only, untested)

```python
import json
import os
import shutil
import urllib.request
from pathlib import Path

CKAN = "https://api.opentransportdata.swiss/ckan-api/package_show?id=ist-daten-v2"
HEADERS = {"User-Agent": "my-client"}


def daily_file_urls() -> dict[str, str]:
    """Map 'YYYY-MM-DD' to the download URL of that day's IstDaten file."""
    key = os.environ["OTD_CKAN_KEY"]
    req = urllib.request.Request(CKAN, headers={**HEADERS, "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req) as resp:
        resources = json.load(resp)["result"]["resources"]
    # `name` is an object with one string per language; `identifier` is the plain file name
    return {
        r["identifier"][:10]: r["url"]
        for r in resources
        if (r.get("identifier") or "").lower().endswith("_istdaten.csv")
    }


def download(url: str, out_path: Path) -> Path:
    """Stream a file to disk (urllib follows the redirect to the signed URL)."""
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req) as resp, open(out_path, "wb") as f:
        shutil.copyfileobj(resp, f)
    return out_path
```

The publication time of the daily file is not documented.

## Sources

Official pages, read and tried 2026-11-25:

- Ways to access the data: <https://opentransportdata.swiss/en/cookbook/>
- API keys: <https://opentransportdata.swiss/en/cookbook/development-miscellaneous-cookbook/howto-access-apis/>
- CKAN API: <https://opentransportdata.swiss/en/cookbook/development-miscellaneous-cookbook/verwendung-des-ckan-api/>
- Limits: <https://opentransportdata.swiss/en/limits-and-costs/>
- Archive: <https://archive.opentransportdata.swiss/actual_data_archive.htm>
- Service status: <https://status.opentransportdata.swiss/>
