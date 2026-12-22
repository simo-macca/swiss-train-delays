# swiss-train-delays

[![CI](https://github.com/simo-macca/swiss-train-delays/actions/workflows/ci.yml/badge.svg)](https://github.com/simo-macca/swiss-train-delays/actions/workflows/ci.yml)

Predicting train delays in the Zurich S-Bahn area from Swiss open data: the actual arrival and departure times of every train, joined with the weather of the hour.

A personal portfolio project in Python 3.14 with Polars, managed with uv.

## Status

| Step | Status |
| --- | --- |
| Setup: uv, ruff, pyright, pytest, pre-commit, poe tasks, CI | done |
| Data pipeline: download, clean (region, time zone and label rules) and join trains and weather | done |
| Explore the data, simple baselines ([findings](docs/analysis/what-makes-trains-late.md)) | done |
| Define the prediction problem | next |
| Model | not started |
| Planned timetable ([GTFS](docs/reference/api/gtfs-realtime.md)), presentation (GitHub Pages) | later |

The pipeline covers every Zurich S-Bahn train since 13.07.2025 (the first day of the current data format) and the hourly weather since 2020 of the weather stations nearest to its stops (28, plus 9 as fallbacks for their gaps), up to the last run.

## First findings

Before any model: trains are late in the rush hours and about twice as often in rain, 10% of the line sections (with 23% of the trains) start half of the delays, and a late train usually stays late for a while. Charts, method and limits: [what makes Zurich S-Bahn trains late?](docs/analysis/what-makes-trains-late.md)

## How it works

```mermaid
flowchart LR
    otd["opentransportdata.swiss<br/>actual train times"] --> trains["clean: Zurich S-Bahn,<br/>UTC times, delay label"]
    meteo["MeteoSwiss<br/>hourly weather"] --> weather["clean: typed,<br/>English names, UTC"]
    sp["opentransportdata.swiss<br/>service points"] --> near["nearest station and fallback<br/>per stop and value"]
    trains --> joined["joined: every train stop<br/>+ weather of its hour"]
    near --> joined
    weather --> joined
```

1. **Download** each day of train data (from the monthly archive, or the dataset page for recent days), the place of every stop, and the hourly weather of the stations nearest to the stops.
2. **Clean** the trains: keep the S-Bahn trains that call at a station in the city of Zürich or at the airport, convert times to UTC, label each confirmed arrival as delayed (3 minutes or more) or not.
3. **Join** every train stop with the weather of its scheduled hour, each kind of value (rain, temperature, wind, ...) from the nearest station that measures it (the next nearest for the hours it lacks), ready for analysis in `data/processed/joined/`.

## Quick start

Requires [uv](https://docs.astral.sh/uv/), which also installs Python 3.14 if needed.

```bash
uv sync
```

```bash
uv run swiss-train-delays download all
```

The second command downloads, cleans and joins the whole history (about 20-30 minutes the first time, measured on 2026-12-01, mostly download time); running it again only fetches what is new. No account or API key is needed.

| Command | What it does |
| --- | --- |
| `uv run swiss-train-delays download {trains\|stops\|weather\|all}` | download, clean and join |
| `uv run swiss-train-delays {trains\|stops\|weather\|all}` | clean files already downloaded, then join |
| `uv run swiss-train-delays join` | join trains with weather again |

Every option, the data layers on disk and the optional API key: [usage guide](docs/guides/usage.md).

## Data

| Dataset | Source | Licence |
| --- | --- | --- |
| Actual data v2 ("IstDaten"): scheduled and actual times of every stop of every public transport journey in Switzerland with real-time data, one file per day | [opentransportdata.swiss](https://data.opentransportdata.swiss/dataset/ist-daten-v2) | [terms of use](https://opentransportdata.swiss/en/terms-of-use/), source: opentransportdata.swiss |
| Service points: number, place and height of every Swiss stop | [opentransportdata.swiss](https://data.opentransportdata.swiss/dataset/service-point-v2) | [terms of use](https://opentransportdata.swiss/en/terms-of-use/), source: opentransportdata.swiss |
| SwissMetNet automatic weather stations, hourly values of the stations nearest to the stops | [MeteoSwiss](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations) | CC BY 4.0, source: MeteoSwiss |

What each dataset contains, how to download it and what its files look like: [documentation](docs/README.md).

## Development

```bash
uv run pre-commit install
```

```bash
uv run poe check
```

`uv run poe check` runs every check, the same command CI runs: ruff, the type check (pyright), a Markdown check and the tests with at least 90% coverage. `uv run poe mutation` runs the tests, then mutation testing, and lists the mutants no test caught. The git hooks run ruff and a Markdown check on every commit and the tests on every push. Details, mutation testing and the project layout: [development guide](docs/guides/development.md).

## Licence

The code is under the [MIT licence](LICENSE). The data belongs to its publishers and is used under their terms: raw train data from opentransportdata.swiss, weather data "Source: MeteoSwiss".
