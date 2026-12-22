# Documentation

Three kinds of pages: what the data shows, guides to this project, and reference notes on the data it uses.

## Analysis

What the data shows, with charts.

| Page | What it covers |
| --- | --- |
| [What makes Zurich S-Bahn trains late?](analysis/what-makes-trains-late.md) | when and where trains are late, how long delays last, the scores of simple prediction rules |

## Guides

How to run and work on this project.

| Page | What it covers |
| --- | --- |
| [Usage](guides/usage.md) | installation, every command and option, the data layers on disk, the optional API key |
| [Development](guides/development.md) | git hooks, checks, tests and coverage, mutation testing, project layout |

## Reference

What the data sources offer, independent of this project's code. The data source and API pages are written from the official documentation (read 2026-11-25; the service-point pages 2026-12-15) and were checked against the real services where they say "tried"; the file type pages come from inspecting real files.

### Data sources

| Page | What it covers |
| --- | --- |
| [IstDaten (train data)](reference/data/istdaten.md) | the actual train times of opentransportdata.swiss: columns, status values, stop IDs, times, known gaps, licence |
| [MeteoSwiss weather](reference/data/meteoswiss-weather.md) | the automatic weather stations: files, update times, UTC time stamps, parameters, station SMA, licence |
| [Service points](reference/data/service-points.md) | the official list of Swiss stops: stop numbers, place (LV95) and height, files, licence |

### APIs

| Page | What it covers |
| --- | --- |
| [opentransportdata.swiss downloads](reference/api/opentransportdata-downloads.md) | downloading the daily train files directly, through the CKAN API (key) or from the monthly archive; the service-point list |
| [MeteoSwiss STAC API](reference/api/meteoswiss-stac.md) | finding and downloading weather files (no key) |
| [GTFS and GTFS-Realtime](reference/api/gtfs-realtime.md) | the planned timetable and live delays (key) |

### File formats

The structure of each type of file as found in real files: columns, values and what to watch out for.

| Page | What it covers |
| --- | --- |
| [IstDaten daily CSV](reference/file-formats/istdaten-daily-csv.md) | one day of train data |
| [MeteoSwiss hourly station CSV](reference/file-formats/meteoswiss-smn-hourly-csv.md) | the hourly values of one weather station |
| [MeteoSwiss station list and data inventory CSV](reference/file-formats/meteoswiss-smn-meta-csv.md) | where each weather station is and what it measures since when |
| [Service-point list CSV](reference/file-formats/service-point-csv.md) | every Swiss service point with its place and height |

A new page here is added only for a new type of file, not for every download.
