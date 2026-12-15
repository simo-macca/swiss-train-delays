# Overview

## Data flow

```text
trains:   data/raw/trains/<day>_istdaten.csv
            --trains.stage-->   data/staged/trains/<day>.parquet
            --trains.ingest-->  data/processed/trains/<day>.parquet
weather:  data/raw/weather/ogd-smn_<station>_h_<period>.csv
            --weather.ingest--> data/processed/weather/<station>_h_<period>.parquet

download: swiss-train-delays download {trains|weather|all}
            cli.py -> pipeline.py -> download.py, then trains.py / weather.py
            (cli.py also reads download.FIRST_V2_DAY, the default --from)
clean:    swiss-train-delays {trains|weather|all}
            cli.py -> trains.py / weather.py
join:     swiss-train-delays join
            cli.py -> joined.py: data/processed/trains/<day>.parquet + data/processed/weather/
            --> data/processed/joined/<day>.parquet
entry:    console script in pyproject.toml, or python -m swiss_train_delays (__main__.py -> cli.py)
```

The usage guide (`docs/guides/usage.md`) has the same flow as a Mermaid diagram, with the download sources; the README a simpler one.

## Modules

Details are in each module's docstring; this table says where to look.

| Module | Role | Main names |
| --- | --- | --- |
| `cli.py` (+ `__main__.py`) | the Typer command line; sets up logging (this package at INFO, or DEBUG with `-v/--verbose`; other libraries at WARNING; to stderr); joins after every run that wrote cleaned files (`_join_after`, `--no-join`); one run per data folder | `app`, `DATASETS`, `DEFAULT_FROM`, `_setup_logging`, `_fail` (exit code 2), `_log_written`, `main` |
| `pipeline.py` | download, then clean (`fetch_trains` split into named steps: days still to do, clean from staged, CSVs already there, download window; options keyword-only): trains with up to `workers` days in threads, the archive first and the dataset page only for months not archived yet (also for a day missing from the ZIP or an unreadable archive); ingest mode `each` / `end` / `none`; skips what is done, reports what isn't available, deletes train CSVs unless `keep_raw`; logs downloads (INFO) and what a run survives (WARNING) | `fetch_trains`, `fetch_weather`, `Report`, `INGEST_MODES`, `WORKERS` |
| `download.py` | the sources: archive days by HTTP range requests, daily files from the dataset page (BeautifulSoup) or the CKAN API (the page if the CKAN API fails or lists nothing), weather from the STAC API with ETag | `FIRST_V2_DAY`, `archive_day`, `NotArchived`, `list_daily_files`, `download_day`, `station_files`, `hourly_files`, `download_if_changed` |
| `http_client.py` | generic HTTP: one shared `httpx` client, tenacity retries (each logged as a warning), `.part` files, range reads | `client`, `retrying`, `fetch_bytes`, `download_file`, `save_chunks`, `RangeReader`, `DownloadError`, `LocalWriteError`, `stop_downloads` |
| `trains.py` | stage a daily CSV (all train rows, text) and clean it: Zurich S-Bahn (`S`, `SN`) at Zürich stations, Swiss stops only, 7-digit stop ID, local time to UTC, English names, delay label (`>= 3` min, confirmed arrivals, -15 min to +6 h), flags, deterministic sort | `stage`, `ingest`, `ingest_all`, `COLUMNS`, `OUTPUT_COLUMNS`, `SBAHN_CATEGORIES`, `DELAY_RANGE_MIN`, `summary`, `SUMMARY_CHECKS` |
| `weather.py` | clean an hourly station CSV: header check, typed parameters with English names and units, UTC interval of each hour, no duplicate hours | `ingest`, `ingest_all`, `PARAMETERS`, `summary`, `SUMMARY_CHECKS` |
| `joined.py` | each cleaned train day plus the weather of each row's hour: the hour of the scheduled arrival (scheduled departure at a first stop), the station from a `StationRule` (today `SingleStation`, option A; B or C are other rules), a left join on (`weather_station`, `weather_hour`) that keeps every row once, `has_weather` marking the rows that found weather; logs the days still waiting for weather; where two weather files cover an hour, `recent` wins. The table analysis reads | `join_all`, `join_day`, `hourly_weather`, `StationRule`, `SingleStation`, `summary`, `SUMMARY_CHECKS` |
| `settings.py` | settings from shell variables or `.env` (shell first); the CKAN key as `SecretStr` | `Settings` |
| `common.py` | shared helpers | `DatasetModule` (Protocol of a dataset module), `RAW_DIR`, `STAGED_DIR`, `PROCESSED_DIR`, `FULL_TABLE_ROWS`, `find_files`, `write_parquet`, `print_table`, `exclusive_lock` |

## Folder map

- `src/swiss_train_delays/`: the package, see Modules above.
- `tests/`: pytest tests, one file per module; `tests/fixtures/` holds tiny hand-made CSV samples (guide: `tests/fixtures/README.md`); `tests/samples.py` the sample paths, days and small helpers; `tests/fakes.py` the fake train source and the data folders of a test; `tests/conftest.py` runs each test in a temporary folder, blocks the network and provides the fixtures `server` (fake HTTP), `train_source` and `dirs`.
- `docs/`: index `docs/README.md`. Guides to this project: `docs/guides/usage.md` (commands, options, data layers, API key), `docs/guides/development.md` (hooks, checks, tests, mutation testing, layout). Reference, what was found online and in the files, no references to the project code: all under `docs/reference/`: data sources (`data/`), their download APIs (`api/`), one generic description per type of file (`file-formats/`).
- `data/raw/<dataset>/`, `data/staged/trains/`, `data/processed/<dataset>/` (`trains`, `weather`), `data/processed/joined/`: git-ignored data; the CLI command name is the subfolder name (`join` writes `joined/`).
- `notebooks/`: the user's local exploration notebooks, git-ignored (not part of the project).
- `.github/workflows/ci.yml`: GitHub Actions CI on every push and pull request: lock check (`uv sync --locked`), then `uv run poe check` (ruff, format check, pyright, read-only markdownlint, pytest with at least 90% coverage; the list is the poe task in `pyproject.toml`).
- `.claude/rules/`: rules for Claude, loaded when matching files are touched: `python.md` (what all Python code must look like: idioms, layout, typing, tool settings), `python-tests.md` (test conventions, for `tests/` only), `python-practice.md` (how to work: dependencies, uv workflow, changing a quality gate, keeping `personal/python-practices/` current; loaded for the config files).
- `.claude/agents/explore-data.md`: project agent for data questions, read-only over `data/processed/joined/` and `data/processed/weather/` (Polars lazy scans or DuckDB); reports each number with its query, group sizes and the open choices.
- `.pre-commit-config.yaml`: git hooks (file checks, ruff, markdownlint, a guard against `data/` and `personal/`; pytest on push). `.markdownlint-cli2.yaml`: Markdown lint rules.
- `personal/`: the user's own files, git-ignored and never committed (`NOTES.md` and `ROADMAP.md` were removed from the whole history): `personal/NOTES.md`, the user's decisions and why (newest first, with an index), open questions, answers to the user's questions. `personal/python-practices/`: a guide to common Python practice, measured against this project.
- `.claude/context/decisions.md`: technical details of each decision, linked to its `personal/NOTES.md` entry.
- `README.md`: the front page, kept short: what the project is, status, how it works, quick start, data and their licences, development in brief, licence; links to the guides for details. `LICENSE`: MIT.
- `personal/ROADMAP.md`: the planned steps with order, reasons and status.
