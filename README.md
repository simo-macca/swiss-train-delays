# swiss-train-delays

Personal portfolio project: predicting train delays in the Zurich S-Bahn area from Swiss open data
(actual train times plus weather).

Current stage: project setup and a first look at the data. No modelling yet.

## Data sources

| Dataset | Source | Used file |
|---|---|---|
| Actual data v2 ("Ist-Daten"): scheduled and actual times of every stop of every public transport journey in Switzerland, one CSV per day | [opentransportdata.swiss dataset](https://data.opentransportdata.swiss/dataset/ist-daten-v2), [cookbook](https://opentransportdata.swiss/en/cookbook/actual-data/) | `data/raw/2026-11-24_istdaten.csv` |
| MeteoSwiss SwissMetNet automatic weather stations, hourly values, station SMA (Zürich / Fluntern) | [MeteoSwiss open data docs](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations), [parameter list](https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_parameters.csv) | `data/raw/ogd-smn_sma_h_recent.csv` |

Data files are never committed (`data/` is git-ignored). Download them into `data/raw/` by hand.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 if needed.

```bash
uv sync
uv run pre-commit install
```

The second command installs git hooks (see `.pre-commit-config.yaml`): every commit runs ruff and
some file checks and refuses files under `data/`; every push runs the tests.

## Usage

Filter one daily IstDaten file to Zurich S-Bahn trains and write Parquet to `data/processed/`:

```bash
uv run python -m swiss_train_delays.ingest data/raw/2026-11-24_istdaten.csv
```

Checks:

```bash
uv run ruff check . && uv run ruff format --check . && uv run pytest
```

Or all hooks at once: `uv run pre-commit run --all-files`.

## Layout

```
data/raw/         downloaded source files (git-ignored)
data/processed/   Parquet written by the ingest script (git-ignored)
notebooks/        local exploration notebooks (git-ignored)
src/swiss_train_delays/  Python package (ingest script)
tests/            pytest tests with tiny hand-made fixtures
NOTES.md          findings and open questions about the data
```
