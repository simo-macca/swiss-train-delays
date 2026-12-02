# Overview

## Data flow

```text
data/raw/trains/<day>_istdaten.csv --trains.stage--> data/staged/trains/<day>.parquet --trains.ingest--> data/processed/trains/<day>.parquet
data/raw/weather/ogd-smn_<station>_h_<period>.csv  --weather.py-->  data/processed/weather/<station>_h_<period>.parquet

download: swiss-train-delays download {trains|weather|all}  (cli.py -> pipeline.py -> download.py, then trains.py / weather.py)
clean:    swiss-train-delays {trains|weather|all}  (console script in pyproject.toml, or python -m swiss_train_delays via __main__.py -> cli.py)
```

## Folder map

- `src/swiss_train_delays/trains.py`: `stage` keeps every train row of a daily CSV, all columns as text, as compact Parquet in `data/staged/trains/` (about 2 MB per day); `ingest` cleans a day from a raw CSV or a staged copy (with `staged_dir`, a CSV is staged first), `ingest_all` with `staged_dir` rebuilds every staged day. It reads one daily IstDaten CSV lazily (or with `ingest_all` every `*_istdaten.csv` in `data/raw/trains/`, one after another), keeps S-Bahn trains (categories `S` and `SN`, day and night) that call at a Zürich station (City of Zürich plus Zürich Flughafen) and only their Swiss stops, normalises the stop ID to the 7-digit BPUIC, parses times and converts them from Swiss local time to UTC, renames columns to English, adds the delay label (`arr_delay_min`, `is_delayed` at >= 3 min, only for confirmed arrivals where the train stopped, with known times and a delay within -15 min to +6 h; flags `has_clock_change_time`, `is_implausible_delay`), sorts by journey and time, writes Parquet.
- `src/swiss_train_delays/weather.py`: reads one hourly MeteoSwiss station CSV (or with `ingest_all` every `ogd-smn_*_h_*.csv` in `data/raw/weather/`), checks the header, casts every parameter to its documented type, parses the UTC time stamp into `interval_start` / `interval_end` (the stamp is the end of the hour), renames the parameters to English names with units (`PARAMETERS`), sorts, fails on duplicate hours, writes Parquet.
- `src/swiss_train_delays/download.py`: fetching raw files over HTTP with one shared `httpx` client (connections reused, User-Agent, redirects followed) and tenacity retries (`retrying`), `.part` files and `LocalWriteError` for disk errors: train days read out of the monthly archive ZIP with HTTP range requests (`RangeReader`, `archive_day`, one day per call so days can run in parallel; `NotArchived` when the month has no ZIP yet), or the daily files of the dataset page (links read with BeautifulSoup) or the CKAN API (`OTD_CKAN_KEY`, read through `settings.Settings`), weather files from the STAC API with ETag checks (`download_if_changed`).
- `src/swiss_train_delays/pipeline.py`: `fetch_trains` / `fetch_weather` download (trains: up to `workers` days at once in threads, the archive first and the dataset page only for months not archived yet, asked once per month, also for a day missing from the ZIP or an unreadable archive) and then clean in the main thread (trains via the staged layer when `staged_dir` is given; a day with a staged copy but no output is only cleaned again) with the dataset modules' `ingest`: each file right after it arrives (`each`), all at the end (`end`) or not at all (`none`); skip what is already done, report what isn't available, delete the train CSVs once cleaned unless `keep_raw`. Logs each download (INFO) and what the run survives (WARNING) through `logging`; returns a `Report`.
- `src/swiss_train_delays/settings.py`: `Settings` (pydantic-settings): values from shell variables or a local `.env`, shell first (read when `download.list_daily_files` needs the key); `otd_ckan_key` as `SecretStr` (hidden in logs and tracebacks).
- `src/swiss_train_delays/common.py`: shared helpers: default folders (`RAW_DIR`, `STAGED_DIR`, `PROCESSED_DIR`), `find_files`, `write_parquet`, `print_table`, `exclusive_lock` (one run per data folder, download or clean; OS file lock). Dataset-specific constants stay in their module.
- `src/swiss_train_delays/cli.py` and `__main__.py`: the command line, built with Typer (`app`): `trains` / `weather` (one CSV or `--all`), `all`, and `download {trains|weather|all}`; sets up logging (`_setup_logging`: this package at INFO, other libraries at WARNING, to stderr); each dataset is registered in `cli.DATASETS`. Installed as `swiss-train-delays` (`main`).
- `docs/`: what was found online and in the files, no references to the project code: data sources (`docs/data/`), their download APIs (`docs/api/`), one generic description per type of file (`docs/files/`). Index: `docs/README.md`.
- `notebooks/`: the user's local exploration notebooks, git-ignored (not part of the project).
- `.github/workflows/ci.yml`: GitHub Actions CI (lock check, ruff, format check, markdownlint, pytest) on every push and pull request.
- `.pre-commit-config.yaml`: git hooks (file checks, ruff, markdownlint, `data/` guard; pytest on push). `.markdownlint-cli2.yaml`: Markdown lint rules.
- `tests/`: pytest tests; `tests/fixtures/` holds tiny hand-made CSV samples.
- `data/raw/<dataset>/`, `data/processed/<dataset>/` (`trains`, `weather`): git-ignored data; the CLI command name is the subfolder name on both sides.
- `NOTES.md`: the user's decisions and why, open questions, answers to the user's questions.
- `README.md`: setup, usage and the project status table.
- `ROADMAP.md`: the planned steps with order, reasons and status.
