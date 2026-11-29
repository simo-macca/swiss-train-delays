# swiss-train-delays

Personal portfolio project: predicting train delays in the Zurich S-Bahn area from Swiss open data (actual train times plus weather).

Current stage: project setup and a first look at the data. No modelling yet.

## Data sources

| Dataset | Source | Used file |
| --- | --- | --- |
| Actual data v2 ("Ist-Daten"): scheduled and actual times of every stop of every public transport journey in Switzerland, one CSV per day | [opentransportdata.swiss dataset](https://data.opentransportdata.swiss/dataset/ist-daten-v2), [cookbook](https://opentransportdata.swiss/en/cookbook/actual-data/) | `data/raw/2026-11-24_istdaten.csv` |
| MeteoSwiss SwissMetNet automatic weather stations, hourly values, station SMA (Zürich / Fluntern) | [MeteoSwiss open data docs](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations), [parameter list](https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_parameters.csv) | `data/raw/ogd-smn_sma_h_recent.csv` |

Details on both datasets, their download APIs and the structure of their files: [`docs/`](docs/README.md).

Data files are never committed (`data/` is git-ignored). Download them into `data/raw/` by hand.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 if needed.

```bash
uv sync
uv run pre-commit install
```

The second command installs git hooks (see `.pre-commit-config.yaml`): every commit runs ruff, a Markdown style check (markdownlint, which also fixes what it can) and some file checks and refuses files under `data/`; every push runs the tests. When a hook changes a file, the commit stops: review the change, add the file again and commit.

## Usage

Filter one daily IstDaten file to Zurich S-Bahn trains and write Parquet to `data/processed/`:

```bash
uv run python -m swiss_train_delays.ingest data/raw/2026-11-24_istdaten.csv
```

Or every daily file in `data/raw/` (`*_istdaten.csv`, one after another; other CSVs like the weather file are skipped):

```bash
uv run python -m swiss_train_delays.ingest --all
```

Both print a summary table, one row per file (rows, journeys, stations, labelled arrivals, share delayed). With `--all` the run stops at the first file that fails; files already written stay. Options: `--raw-dir` (folder for `--all`, default `data/raw`) and `--out-dir` (default `data/processed`).

Clean the hourly weather file(s) the same way (types, English column names with units, UTC interval of each hour) and write Parquet to `data/processed/`:

```bash
uv run python -m swiss_train_delays.weather data/raw/ogd-smn_sma_h_recent.csv
```

```bash
uv run python -m swiss_train_delays.weather --all
```

`--all` takes every hourly station file (`ogd-smn_*_h_*.csv`) in `data/raw/`. The summary shows rows, first and last hour, missing hours and completely empty parameters per file and station.

Checks:

```bash
uv run ruff check . && uv run ruff format --check . && uv run pre-commit run markdownlint-cli2 --all-files && uv run pytest
```

Or all hooks at once: `uv run pre-commit run --all-files`. On GitHub, every push and pull request runs the four checks above (`.github/workflows/ci.yml`); there, a fix markdownlint would make fails the run instead of being committed.

## Status

| Step | Status | Where |
| --- | --- | --- |
| Project setup (uv, ruff, pytest, pre-commit) | done | `pyproject.toml`, `.pre-commit-config.yaml` |
| CI: lint, format check, Markdown lint, tests on GitHub | done | `.github/workflows/ci.yml` |
| GitHub Pages deploy | later | |
| First look at both datasets | done | [`docs/files/`](docs/files/) |
| Region, time zone, delay label decided | done | [`NOTES.md`](NOTES.md) |
| Ingest IstDaten days to Parquet (region filter, UTC, label; one file or `--all`) | done | `src/swiss_train_delays/ingest.py` |
| Documentation of data sources and APIs | done | [`docs/`](docs/README.md) |
| Download IstDaten automatically | not started | [`docs/api/opentransportdata-downloads.md`](docs/api/opentransportdata-downloads.md) |
| Clean hourly weather to Parquet (types, English names, UTC interval; one file or `--all`) | done | `src/swiss_train_delays/weather.py` |
| Download weather automatically | not started | [`docs/api/meteoswiss-stac.md`](docs/api/meteoswiss-stac.md) |
| Join trains with weather (UTC hour) | not started | |
| Planned timetable / missing journeys | not started | [`docs/api/gtfs-realtime.md`](docs/api/gtfs-realtime.md) |
| Model, database, dashboard | not started | |

## Layout

```text
data/raw/         downloaded source files (git-ignored)
data/processed/   Parquet written by the ingest script (git-ignored)
docs/             data sources, APIs and file types
notebooks/        local exploration notebooks (git-ignored)
src/swiss_train_delays/  Python package (ingest.py for trains, weather.py for weather)
tests/            pytest tests with tiny hand-made fixtures
NOTES.md          decisions and why, open questions, questions and answers
```
