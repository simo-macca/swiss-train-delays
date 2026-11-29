# swiss-train-delays

Personal portfolio project: predicting train delays in the Zurich S-Bahn area from Swiss open data (actual train times plus weather).

Current stage: project setup and a first look at the data. No modelling yet.

## Data sources

| Dataset | Source | Used file |
| --- | --- | --- |
| Actual data v2 ("Ist-Daten"): scheduled and actual times of every stop of every public transport journey in Switzerland, one CSV per day | [opentransportdata.swiss dataset](https://data.opentransportdata.swiss/dataset/ist-daten-v2), [cookbook](https://opentransportdata.swiss/en/cookbook/actual-data/) | `data/raw/trains/2026-11-24_istdaten.csv` |
| MeteoSwiss SwissMetNet automatic weather stations, hourly values, station SMA (Zürich / Fluntern) | [MeteoSwiss open data docs](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations), [parameter list](https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_parameters.csv) | `data/raw/weather/ogd-smn_sma_h_recent.csv` |

What comes next, in which order and why: [`ROADMAP.md`](ROADMAP.md).

Details on both datasets, their download APIs and the structure of their files: [`docs/`](docs/README.md).

Data files are never committed (`data/` is git-ignored). Download them by hand into one folder per dataset: `data/raw/trains/` for the IstDaten files, `data/raw/weather/` for the MeteoSwiss files.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 if needed.

```bash
uv sync
uv run pre-commit install
```

The second command installs git hooks (see `.pre-commit-config.yaml`): every commit runs ruff, a Markdown style check (markdownlint, which also fixes what it can) and some file checks and refuses files under `data/`; every push runs the tests. When a hook changes a file, the commit stops: review the change, add the file again and commit.

## Usage

One command cleans the raw files into Parquet, per dataset or all at once:

```bash
uv run python -m swiss_train_delays all
```

```bash
uv run python -m swiss_train_delays trains --all
```

```bash
uv run python -m swiss_train_delays weather data/raw/weather/ogd-smn_sma_h_recent.csv
```

| Command | Input | Output |
| --- | --- | --- |
| `trains <csv>` or `trains --all` | daily IstDaten files `data/raw/trains/<YYYY-MM-DD>_istdaten.csv` | `data/processed/trains/<YYYY-MM-DD>.parquet`: Zurich S-Bahn trains, UTC times, delay label |
| `weather <csv>` or `weather --all` | hourly station files `data/raw/weather/ogd-smn_<station>_h_<period>.csv` | `data/processed/weather/<station>_h_<period>.parquet`: typed parameters with English names and units, UTC interval of each hour |
| `all` | both | both |

Other files in these folders are skipped. Each run prints a summary table per dataset: for trains rows, journeys, stations, labelled arrivals, share delayed, rows in a clock-change hour and implausible delays per day; for weather rows, first and last hour, missing hours and completely empty parameters per file and station. Files are processed one after another, so memory use stays that of one file; the run stops at the first file that fails, files already written stay. Options: `--raw-dir` (input root for `--all` and `all`, default `data/raw`; each dataset has its own subfolder) and `--out-dir` (output root, default `data/processed`; each dataset gets its own subfolder).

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
| Ingest IstDaten days to Parquet (region filter, UTC, label; one file or `--all`) | done | `src/swiss_train_delays/trains.py` |
| Label rules: clock-change hours, implausible delays, pass-through stops | done | [`NOTES.md`](NOTES.md) |
| Documentation of data sources and APIs | done | [`docs/`](docs/README.md) |
| Download IstDaten automatically | not started | [`docs/api/opentransportdata-downloads.md`](docs/api/opentransportdata-downloads.md) |
| Clean hourly weather to Parquet (types, English names, UTC interval; one file or `--all`) | done | `src/swiss_train_delays/weather.py` |
| One command for both datasets, output folder per dataset | done | `src/swiss_train_delays/cli.py` |
| Download weather automatically (ROADMAP step 3, with the trains) | not started | [`docs/api/meteoswiss-stac.md`](docs/api/meteoswiss-stac.md) |
| Join trains with weather (UTC hour) | not started | |
| Planned timetable / missing journeys | not started (later) | [`docs/api/gtfs-realtime.md`](docs/api/gtfs-realtime.md) |
| Model, database, dashboard | not started | |

## Layout

```text
data/raw/         downloaded source files, trains/ and weather/ (git-ignored)
data/processed/   Parquet output, trains/ and weather/ (git-ignored)
docs/             data sources, APIs and file types
notebooks/        local exploration notebooks (git-ignored)
src/swiss_train_delays/  Python package: trains.py, weather.py, common.py (shared helpers), cli.py (the command)
tests/            pytest tests with tiny hand-made fixtures
NOTES.md          decisions and why, open questions, questions and answers
ROADMAP.md        next steps, their order and why
```
