# Downloading weather: the STAC API of data.geo.admin.ch

How to find and download the MeteoSwiss files ([../data/meteoswiss-weather.md](../data/meteoswiss-weather.md)) by code.

## At a glance

| | |
| --- | --- |
| What | a standard JSON API for catalogues of files (STAC) |
| Dataset | collection `ch.meteoschweiz.ogd-smn`; one item per station (e.g. `sma`), one asset per file |
| Key | none, no registration |
| Limits | no number documented; excessive frequency or volume is forbidden |
| Efficient re-downloads | `ETag` / `If-None-Match`: an unchanged file answers `304` with no body |

## How it works

STAC (SpatioTemporal Asset Catalog) is a standard JSON API for catalogues of files. It has three levels:

- **collection**: a dataset, here `ch.meteoschweiz.ogd-smn` (automatic weather stations);
- **item**: one station, id = lowercase station abbreviation, e.g. `sma`;
- **asset**: one file of the item, keyed by file name, with `href` (the download URL), `updated` and `file:checksum`.

No key, no registration. No numeric rate limit is documented, but the terms forbid excessive frequency or volume.

## Endpoints

Base URL `https://data.geo.admin.ch/api/stac/v1`.

| Request | Returns |
| --- | --- |
| `GET /collections` | all collections |
| `GET /collections/ch.meteoschweiz.ogd-smn` | the collection; its own assets are the three metadata CSVs (stations, parameters, data inventory) |
| `GET /collections/ch.meteoschweiz.ogd-smn/items?limit=...` | stations as a GeoJSON `FeatureCollection`, paged with a `next` link |
| `GET /collections/ch.meteoschweiz.ogd-smn/items/sma` | station SMA with its files |
| `GET /search?...` | search over collections (`bbox`, `datetime`, ...) |

Tried on 2026-11-25: `items/sma` returned 16 assets, e.g.

```json
"ogd-smn_sma_h_recent.csv": {
  "type": "text/csv",
  "href": "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/sma/ogd-smn_sma_h_recent.csv",
  "updated": "2026-11-25T03:19:58.524613Z",
  "file:checksum": "1220960d..."
}
```

The file URLs are stable (`https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/<station>/<file>`), so for a known file the API is only needed to discover files or check `updated`.

## Downloading efficiently

- Caching: the MeteoSwiss docs say files are cached for 2 hours (10-minute files for 10 seconds), but the hourly `recent` file was served with `cache-control: max-age=10` when tried.
- The file response has an `ETag` header. Send it back as `If-None-Match`; an unchanged file returns `304 Not Modified` with no body (tried: `304`, 0 bytes).
- On errors, retry with exponential backoff and jitter (<https://docs.geo.admin.ch/get-started/retry.html>).
- `recent` files are rebuilt in runs starting at 01:00 and 10:00 UTC (about an hour each). On 2026-11-25 the SMA hourly file was updated at 03:19 UTC and already contained 24.11, so the previous day is there in the morning; check `updated` instead of relying on a fixed time.

```bash
curl -s "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/sma"
curl -o ogd-smn_sma_h_recent.csv \
  "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/sma/ogd-smn_sma_h_recent.csv"
```

## Example in Python (standard library only, untested)

```python
import json
import shutil
import urllib.request
from pathlib import Path

ITEM = "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/{station}"


def asset_urls(station: str = "sma") -> dict[str, str]:
    """Map file name to download URL for one station."""
    with urllib.request.urlopen(ITEM.format(station=station)) as resp:
        return {name: a["href"] for name, a in json.load(resp)["assets"].items()}


def download(url: str, out_path: Path) -> Path:
    with urllib.request.urlopen(url) as resp, open(out_path, "wb") as f:
        shutil.copyfileobj(resp, f)
    return out_path


# hourly data for this year:
# download(asset_urls()["ogd-smn_sma_h_recent.csv"], Path("ogd-smn_sma_h_recent.csv"))
```

Past years are in `ogd-smn_sma_h_historical_<decade>.csv` (e.g. `_2020-2029`).

## Licence

CC BY 4.0, attribution "Source: MeteoSwiss".

## Sources

Official pages, read and tried 2026-11-25:

- MeteoSwiss download docs: <https://opendatadocs.meteoswiss.ch/general/download>
- STAC API docs: <https://www.geo.admin.ch/en/rest-interface-stac-api>
- API landing page: <https://data.geo.admin.ch/api/stac/v1/> (OpenAPI spec: <https://data.geo.admin.ch/api/stac/static/spec/v1/openapi.yaml>)
- Browser UI: <https://data.geo.admin.ch/browser/index.html#/collections/ch.meteoschweiz.ogd-smn>
- Example notebook by MeteoSwiss: <https://github.com/MeteoSwiss/opendata>
