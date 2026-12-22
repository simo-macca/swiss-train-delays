# Overview

## Data flow

```text
trains:   data/raw/trains/<day>_istdaten.csv
            --trains.stage-->   data/staged/trains/<day>.parquet
            --trains.ingest-->  data/processed/trains/<day>.parquet
stops:    data/raw/stops/actual-date-swiss-service-point.csv
            --stops.ingest-->   data/processed/stops/service_points.parquet
weather:  data/raw/weather/ogd-smn_<station>_h_<period>.csv
            --weather.ingest--> data/processed/weather/<station>_h_<period>.parquet
          data/raw/weather/ogd-smn_meta_{stations,datainventory}.csv (read as they are)
stations: processed trains (stop ids) + processed stops + the two meta CSVs
            --stations.build--> data/processed/stations/stop_stations.parquet

download: swiss-train-delays download {trains|stops|weather|all}
            cli.py -> pipeline.py -> download.py, then trains.py / stops.py / weather.py;
            weather without --station: meta CSVs, stations.build, then every needed station
            (cli.py also reads download.FIRST_V2_DAY, the default --from)
clean:    swiss-train-delays {trains|stops|weather|all}
            cli.py -> trains.py / stops.py / weather.py
join:     swiss-train-delays join [--station X]
            cli.py -> stations.build -> joined.py (NearestStation; SingleStation with --station):
            data/processed/trains/<day>.parquet + data/processed/weather/
            --> data/processed/joined/<day>.parquet
entry:    console script in pyproject.toml, or python -m swiss_train_delays (__main__.py -> cli.py)
```

The usage guide (`docs/guides/usage.md`) has the same flow as a Mermaid diagram, with the download sources; the README a simpler one.

## Modules

Details are in each module's docstring; this table says where to look.

| Module | Role | Main names |
| --- | --- | --- |
| `cli.py` (+ `__main__.py`) | the Typer command line; sets up logging (this package at INFO, or DEBUG with `-v/--verbose`; other libraries at WARNING; to stderr); joins after every run that wrote cleaned files with the nearest stations (`_join_after`, `_nearest_rule`, `--no-join`); logs `started` and a command's run time (`_duration`); `download weather` without `--station` fetches every station the stops need (`_fetch_weather`); one run per data folder | `app`, `DATASETS`, `DEFAULT_FROM`, `_setup_logging`, `_fail` (exit code 2), `_log_written`, `_nearest_rule`, `_fetch_weather`, `main` |
| `pipeline.py` | download, then clean (`fetch_trains` split into named steps: days still to do, clean from staged, CSVs already there, download window; options keyword-only): trains with up to `workers` days in threads, the archive first and the dataset page only for months not archived yet (also for a day missing from the ZIP or an unreadable archive); ingest mode `each` / `end` / `none`; skips what is done, reports what isn't available, deletes train CSVs unless `keep_raw`; logs each phase before it starts and each download (INFO), and what a run survives (WARNING) | `fetch_trains`, `fetch_stops`, `fetch_weather_meta`, `fetch_weather`, `Report`, `INGEST_MODES`, `WORKERS` |
| `download.py` | the sources: archive days by HTTP range requests, daily files from the dataset page (BeautifulSoup) or the CKAN API (the page if the CKAN API fails or lists nothing), the service-point list from its dataset page, weather from the STAC API and the two metadata CSVs at fixed URLs, with ETag | `FIRST_V2_DAY`, `archive_day`, `NotArchived`, `list_daily_files`, `download_day`, `service_points_url`, `WEATHER_META_FILES`, `station_files`, `hourly_files`, `download_if_changed` |
| `http_client.py` | generic HTTP: one shared `httpx` client, tenacity retries (each logged as a warning), `.part` files, range reads | `client`, `retrying`, `fetch_bytes`, `download_file`, `save_chunks`, `RangeReader`, `DownloadError`, `LocalWriteError`, `stop_downloads` |
| `trains.py` | stage a daily CSV (all train rows, text) and clean it: Zurich S-Bahn (`S`, `SN`) at Zürich stations, Swiss stops only, 7-digit stop ID, local time to UTC, English names, delay label (`>= 3` min, confirmed arrivals, -15 min to +6 h), flags, deterministic sort | `stage`, `ingest`, `ingest_all`, `COLUMNS`, `OUTPUT_COLUMNS`, `SBAHN_CATEGORIES`, `DELAY_RANGE_MIN`, `summary`, `SUMMARY_CHECKS` |
| `weather.py` | clean an hourly station CSV: header check, typed parameters with English names and units, UTC interval of each hour, no duplicate hours; the kinds of value (groups) with their key parameter | `ingest`, `ingest_all`, `PARAMETERS`, `GROUPS`, `group_columns`, `summary`, `SUMMARY_CHECKS` |
| `stops.py` | clean the service-point list: stop number, name, LV95 place, height (0 = not recorded, so null), no duplicate numbers | `ingest`, `ingest_all`, `COLUMNS`, `OUT_NAME`, `summary`, `SUMMARY_CHECKS` |
| `stations.py` | pick, for each stop of the train data and group, the nearest station that measures the group's key parameter since the first train day and still does, within 250 m of height, and the next nearest as its fallback (`rank` 1 and 2); reads the MeteoSwiss station list and inventory as they are | `build`, `nearest`, `measured_groups`, `read_stations`, `needed`, `MAX_HEIGHT_DIFF_M`, `STATIONS_PER_GROUP`, `MissingInput` |
| `joined.py` | each cleaned train day plus the weather of each row's hour: the hour of the scheduled arrival (scheduled departure at a first stop), candidate stations per group from a `StationRule` (`NearestStation`, option C, the CLI default, nearest then fallback; `SingleStation`, option A), one left join per group and candidate on (its station, `weather_hour`) that keeps every row once, each hour's values from the first candidate with any, `has_weather` marking the rows that found any weather; logs the days still waiting for weather; where two weather files cover an hour, `recent` wins. The table analysis reads | `join_all`, `join_day`, `hourly_weather`, `StationRule`, `NearestStation`, `SingleStation`, `candidate_column`, `STATION_COLUMNS`, `summary`, `SUMMARY_CHECKS` |
| `settings.py` | settings from shell variables or `.env` (shell first); the CKAN key as `SecretStr` | `Settings` |
| `common.py` | shared helpers | `DatasetModule` (Protocol of a dataset module), `RAW_DIR`, `STAGED_DIR`, `PROCESSED_DIR`, `FULL_TABLE_ROWS`, `find_files`, `write_parquet`, `print_table`, `exclusive_lock` |

## Folder map

- `src/swiss_train_delays/`: the package, see Modules above.
- `tests/`: pytest tests, one file per module; `tests/fixtures/` holds tiny hand-made CSV samples (guide: `tests/fixtures/README.md`); `tests/samples.py` the sample paths, days and small helpers; `tests/fakes.py` the fake train source and the data folders of a test; `tests/conftest.py` runs each test in a temporary folder, blocks the network and provides the fixtures `server` (fake HTTP), `train_source` and `dirs`.
- `docs/`: index `docs/README.md`. Findings for readers: `docs/analysis/what-makes-trains-late.md`. Guides to this project: `docs/guides/usage.md` (commands, options, data layers, API key), `docs/guides/development.md` (hooks, checks, tests, mutation testing, layout). Reference, what was found online and in the files, no references to the project code: all under `docs/reference/`: data sources (`data/`), their download APIs (`api/`), one generic description per type of file (`file-formats/`).
- `data/raw/<dataset>/`, `data/staged/trains/`, `data/processed/<dataset>/` (`trains`, `stops`, `weather`), `data/processed/stations/`, `data/processed/joined/`: git-ignored data; the CLI command name is the subfolder name (`join` writes `joined/`).
- `notebooks/`: the user's local exploration notebooks, git-ignored (not part of the project), except `delays_explained.ipynb`, the published summary behind `docs/analysis/what-makes-trains-late.md` (it also writes that page's charts to `docs/analysis/figures/`).
- `.github/workflows/ci.yml`: GitHub Actions CI on every push and pull request: lock check (`uv sync --locked`), then `uv run poe check` (ruff, format check, pyright, read-only markdownlint, pytest with at least 90% coverage; the list is the poe task in `pyproject.toml`).
- `.github/dependabot.yml`: monthly grouped update pull requests for `uv` and GitHub Actions (not the build backend or the pre-commit hooks).
- `.claude/rules/`: rules for Claude, loaded when matching files are touched: `python.md` (what all Python code must look like: idioms, layout, typing, tool settings), `python-tests.md` (test conventions, for `tests/` only), `python-practice.md` (how to work: dependencies, uv workflow, changing a quality gate, keeping `personal/python-practices/` current; loaded for the config files).
- `.claude/agents/explore-data.md`: project agent for data questions, read-only over `data/processed/joined/` and `data/processed/weather/` (Polars lazy scans or DuckDB); reports each number with its query, group sizes and the open choices.
- `.pre-commit-config.yaml`: git hooks (file checks, ruff, markdownlint, a guard against `data/` and `personal/`; pytest on push). `.markdownlint-cli2.yaml`: Markdown lint rules.
- `personal/`: the user's own files, git-ignored and never committed (`NOTES.md` and `ROADMAP.md` were removed from the whole history): `personal/NOTES.md`, the user's decisions and why (newest first, with an index), open questions, answers to the user's questions. `personal/python-practices/`: a guide to common Python practice, measured against this project.
- `.claude/context/decisions.md`: technical details of each decision, linked to its `personal/NOTES.md` entry.
- `README.md`: the front page, kept short: what the project is, status, how it works, quick start, data and their licences, development in brief, licence; links to the guides for details. `LICENSE`: MIT.
- `personal/ROADMAP.md`: the planned steps with order, reasons and status.
