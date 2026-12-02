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

Data files are never committed (`data/` is git-ignored). The `download` command (below) fetches them into one folder per dataset: `data/raw/trains/` for the IstDaten files, `data/raw/weather/` for the MeteoSwiss files. Files downloaded by hand into these folders work too.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 if needed.

```bash
uv sync
uv run pre-commit install
```

The second command installs git hooks (see `.pre-commit-config.yaml`): every commit runs ruff, a Markdown style check (markdownlint, which also fixes what it can) and some file checks and refuses files under `data/`; every push runs the tests. When a hook changes a file, the commit stops: review the change, add the file again and commit.

## Usage

Everything runs through one command, `swiss-train-delays` (installed by `uv sync`; `uv run python -m swiss_train_delays` is the same). `uv run swiss-train-delays --help` lists the subcommands, `uv run swiss-train-delays download --help` their options (the command line is built with [Typer](https://typer.tiangolo.com/)).

### Download and clean

`download` fetches the raw files and cleans each one into Parquet right after it arrives:

```bash
uv run swiss-train-delays download all --from 2025-07-01
```

```bash
uv run swiss-train-delays download trains --from 2026-10-01 --to 2026-10-31
```

- **Trains:** every day from `--from` to `--to` (default: yesterday). Days are read out of the monthly archive ZIP one day at a time when the month is archived (~50 MB and ~2 s per day instead of ~1.5 GB per month); days of a month not archived yet come from the dataset page (the last ~50 days, the whole ~660 MB CSV each, ~15 s per day). Days whose Parquet already exists are skipped; days that aren't published (yet) or fail to download (after 4 attempts with growing waits) are listed as not available (with a warning) and the run goes on, so running the same command again fetches only what is still missing.
- **Weather:** the hourly files of `--station` (default `sma`) covering `--from` until now: the current year (`recent`) and the needed history decade. A file is only downloaded again when it changed on the server (its ETag is kept next to it as `.etag`).
- **Options:** `--ingest each` (default: clean each file right after its download), `end` (download everything, then clean) or `none` (only download); each train CSV is deleted once its Parquet exists (also CSVs that were already in `data/raw/trains/`), so a long history needs only a few raw days (at most `--workers` + 1, ~670 MB each) on disk at a time; `--keep-raw` keeps them (with `--ingest none` they are always kept); `--force` downloads again; `--workers` sets how many train days are downloaded at the same time (default 4); `--raw-dir` / `--staged-dir` / `--out-dir` as below.
- **Output:** the result (files written, summary tables, counts) goes to stdout; progress (each download) and warnings (a day not available, the dataset page down) are logged to stderr with the time, e.g. `21:06:23 WARNING not available: 2026-11-24: ...`. So `> result.txt` keeps only the result.
- **One run at a time:** while a `download` or a clean command works on a data folder, a second one on the same `--raw-dir` stops at once with "another run is already working on ..." (two runs would write the same files). The lock (`<raw-dir>/.run.lock`) is released when a run ends, also after a crash or Ctrl-C. It uses `fcntl` (macOS, Linux); on Windows runs aren't locked.
- **API key (optional):** with `OTD_CKAN_KEY` set, the list of daily files comes from the CKAN API instead of the dataset page's links; see [API key](#api-key-optional) below.

### API key (optional)

Without a key everything works: the recent train days are found through the links on the dataset page. With a key they come from the CKAN API, which returns JSON instead of a web page. To get and use one:

1. Register at <https://api-manager.opentransportdata.swiss/> with your email, surname, first name and a password (at least 12 characters, with a number and a special character).
2. Create an application.
3. Choose the **CKAN** API ("read more", then "access with this plan") and add it to your application ("Select an App"). One key per API.
4. In the project folder, copy the template and put the key after `OTD_CKAN_KEY=`:

   ```bash
   cp .env.example .env
   ```

5. Run the download as usual (e.g. `uv run swiss-train-delays download trains --from <yesterday>`); the key is read from `.env` automatically (with [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/); it never shows up in logs or error messages). `.env` is git-ignored and must never be committed; a variable already set in your shell wins over `.env`.

Limits per key (from the provider): 50 requests per minute and 20,000 per day; a run makes one CKAN request.

### Three data layers for trains

| Layer | Content | Size per day |
| --- | --- | --- |
| `data/raw/trains/<day>_istdaten.csv` | the downloaded file, all of Switzerland and all modes; deleted once cleaned | 430-670 MB |
| `data/staged/trains/<day>.parquet` | every train row, every column still as text; kept | ~2 MB |
| `data/processed/trains/<day>.parquet` | Zurich S-Bahn trains, typed and labelled | ~0.3 MB |

The staged layer makes changes cheap: after a new region or label rule, `trains --all` rebuilds every day from it in seconds, without downloading again. `download` writes it for every new day; a day downloaded before the layer existed is downloaded once more to create it. Weather has no staged layer: its raw files are small and kept.

### Clean files already in data/raw

One command cleans the raw files into Parquet, per dataset or all at once:

```bash
uv run swiss-train-delays all
```

```bash
uv run swiss-train-delays trains --all
```

```bash
uv run swiss-train-delays weather data/raw/weather/ogd-smn_sma_h_recent.csv
```

| Command | Input | Output |
| --- | --- | --- |
| `trains <csv>` or `trains --all` | daily IstDaten files `data/raw/trains/<YYYY-MM-DD>_istdaten.csv` (staged first), and with `--all` every staged day in `data/staged/trains/` | `data/processed/trains/<YYYY-MM-DD>.parquet`: Zurich S-Bahn trains, UTC times, delay label |
| `weather <csv>` or `weather --all` | hourly station files `data/raw/weather/ogd-smn_<station>_h_<period>.csv` | `data/processed/weather/<station>_h_<period>.parquet`: typed parameters with English names and units, UTC interval of each hour |
| `all` | both | both |

Other files in these folders are skipped. Each run prints a summary table per dataset: for trains rows, journeys, stations, labelled arrivals, share delayed, rows in a clock-change hour and implausible delays per day; for weather rows, first and last hour, missing hours and completely empty parameters per file and station. Files are processed one after another, so memory use stays that of one file; the run stops at the first file that fails, files already written stay. Options: `--raw-dir` (input root for `--all` and `all`, default `data/raw`; each dataset has its own subfolder), `--staged-dir` (default `data/staged`) and `--out-dir` (output root, default `data/processed`; each dataset gets its own subfolder).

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
| Download IstDaten automatically (dataset page or CKAN API, monthly archive) | done | `src/swiss_train_delays/download.py`, `pipeline.py` |
| Clean hourly weather to Parquet (types, English names, UTC interval; one file or `--all`) | done | `src/swiss_train_delays/weather.py` |
| One command for both datasets, output folder per dataset | done | `src/swiss_train_delays/cli.py` |
| Download weather automatically (STAC API, only changed files) | done | `src/swiss_train_delays/download.py`, `pipeline.py` |
| Join trains with weather (UTC hour) | not started | |
| Planned timetable / missing journeys | not started (later) | [`docs/api/gtfs-realtime.md`](docs/api/gtfs-realtime.md) |
| Model, database, dashboard | not started | |

## Layout

```text
data/raw/         downloaded source files, trains/ and weather/ (git-ignored)
data/staged/      compact copies of the train files, trains/ (git-ignored)
data/processed/   Parquet output, trains/ and weather/ (git-ignored)
docs/             data sources, APIs and file types
notebooks/        local exploration notebooks (git-ignored)
src/swiss_train_delays/  Python package: trains.py, weather.py, download.py, pipeline.py, common.py (shared helpers), settings.py (API key from the shell or `.env`), cli.py (the command)
tests/            pytest tests with tiny hand-made fixtures
NOTES.md          decisions and why, open questions, questions and answers
ROADMAP.md        next steps, their order and why
```
