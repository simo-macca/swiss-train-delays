# Decisions

Newest first.

## 2026-12-02: archive first for train days (user)

- `pipeline.fetch_trains` reads a day out of the monthly archive when the month is archived and uses the dataset page only otherwise (also when the archive can't be read). Before, every day still listed on the dataset page (the last ~50) was downloaded from there as the whole CSV, also when the archive already had it. Measured on 2026-12-02: an archive day ~2.2 s and ~50 MB, a page day ~15 s and ~660 MB; 4 November days took 62 s from the page and 8.5 s from the archive, with identical output. `download.NotArchived` (HTTP 404) marks a month without ZIP, which is then asked only once per run.
- `tests/conftest.py` blocks the network in every test (`no_network`: the shared client's transport raises). One pipeline test had reached the real archive server once the November archive existed.

## 2026-12-02: logging for progress and warnings (user)

- `pipeline.py` logs instead of printing: each download at INFO, a day not available or the dataset page down at WARNING. `cli._setup_logging` (Typer callback) configures it: stderr, `HH:MM:SS LEVEL message`, this package at INFO, other libraries at WARNING (httpx logs every request at INFO, one line per 8 MB range request). Why: the Python logging guide uses print for a command's result and logging for events while it runs; levels can be filtered, lines get a time (runs take hours), the library no longer writes to the console itself, and tests can check messages with `caplog`.
- Stays printed (stdout): the files written, the summary tables (`common.print_table`) and the final count line, i.e. the command's result. `cli._fail` keeps `typer.echo(err=True)`: a usage error before exit code 2, the CLI convention.

## 2026-12-02: pydantic-settings for .env (user)

- `settings.Settings` (pydantic-settings) replaces the own `.env` parser `common.load_env_file` and the CLI callback that ran it. Reasons: the standard way instead of own parsing code, `SecretStr` keeps the key out of logs and tracebacks, and later settings get one typed place. pydantic was already installed through Typer; pydantic-settings adds python-dotenv. Shell variables still win over `.env`, also an empty one; an empty value means no key (a validator, not `env_ignore_empty`, which would let `.env` win over an empty shell variable). Alternatives considered: python-dotenv alone (~781 M downloads last month against ~525 M for pydantic-settings, but no typing or hidden secret), `uv run --env-file` (has to be passed on every run).

## 2026-12-01: deterministic row order

- `trains.clean` sorts by operating day, journey, scheduled time, then `dep_scheduled`, `stop_id`, `bpuic_raw`, all with nulls last (so rows without a scheduled time, in clock-change hours, end their journey), and the same input always gives the same Parquet file.

## 2026-12-01: one download run at a time

- `download` and the clean commands hold `common.exclusive_lock` on `<raw-dir>/.run.lock` (fcntl.flock, released by the OS when the process ends). Two simultaneous runs had written the same raw CSV and produced a mixed-up file (2025-10-17). fcntl is Unix-only (macOS, Linux CI) and imported inside the function: on Windows the package works without the lock.

## 2026-12-01: Typer for the command line (user)

- `cli.py` uses Typer (0.29, bundles its Click core and brings rich and pydantic) instead of argparse: options are type-hinted parameters (dates, enums, `--workers` min 1), help is formatted, tests use `CliRunner`. Click is used more overall (PyPI, last month: ~1.13 B downloads against ~310 M for Typer, partly because other tools, Typer included, depend on it), but for a typed Python 3.12 project Typer is the common modern choice and needs less code.
- `pretty_exceptions_show_locals=False` so an error never prints local variables such as the API key.

## 2026-12-01: console script (user)

- `[project.scripts] swiss-train-delays = "swiss_train_delays.cli:main"`; `__main__.py` stays for `python -m swiss_train_delays`.

## 2026-12-01: .env for the API key (user)

- A local `.env` (git-ignored) holds the key; shell variables win. `.env.example` documents `OTD_CKAN_KEY`. First read by an own parser (`common.load_env_file`), replaced on 2026-12-02 by pydantic-settings (see above).

## 2026-12-01: HTTP libraries and parallel downloads (user)

- `httpx` (one shared client, connection reuse), `tenacity` (retries) and `beautifulsoup4` (links on the dataset page) replace urllib, the own retry loop and the regex over raw HTML. Chosen as the most used libraries for each job (PyPI, last month: httpx ~835 M, tenacity ~423 M, beautifulsoup4 ~322 M downloads).
- Train days are downloaded by `--workers` threads (default 4) and cleaned one at a time in the main thread. Measured on 4 archive days: 9 s with 1 worker, 8 s with 4; the main gain came from reusing the connection (about 2.2 s per archive day, against 5-6 s with urllib).
- Parquet is written into a hidden temporary folder and moved into place (`common.write_parquet`), because Polars' writer threads can create the file after a failure is raised.

## 2026-12-01: staged train layer (user)

- New layer `data/staged/trains/<day>.parquet`: every train row (`PRODUKT_ID = Zug`) with every column as text, zstd Parquet (~2 MB per day, measured 1.9 MB on 2026-09-20 against a 433 MB CSV). Cleaning reads it; `trains --all` rebuilds the whole output from it in seconds. All trains of Switzerland, not only the region, so a bigger region or other categories need no new download.
- Why: raw train CSVs are now deleted by default, so without this layer every rule change would mean downloading the history again.

## 2026-11-30: optional SLOID column

- `trains.read_istdaten` adds columns from `OPTIONAL_COLUMNS` (`SLOID`, missing before 2025-10-13) as empty strings, so every day has the same output columns.

## 2026-11-30: download pipeline (ROADMAP step 3)

- `download.py` (network) and `pipeline.py` (download + ingest) are separate from the dataset modules; standard library only (urllib), no new dependency (replaced by httpx, tenacity and beautifulsoup4 on 2026-12-01).
- Train days: dataset page (no key) or CKAN API when `OTD_CKAN_KEY` is set; older days read out of the monthly archive ZIP with HTTP range requests (the archive server supports them), one day (~50 MB) at a time instead of the whole month (~1.5 GB) (replaced on 2026-12-02: archive first, see above).
- Default `--ingest each`: clean each file right after its download; `--delete-raw` was opt-in at first (raw files kept unless asked), replaced on 2026-12-01 by deleting by default with `--keep-raw` to opt out.
- Weather: STAC asset list, `recent` plus the history decades covering `--from`; ETag kept in `<file>.etag` for conditional downloads.
- User-Agent is a generic `open-data-downloader/1.0` (no personal or project details sent).

## 2026-11-29: label rules (user, option A for all three)

- Clock-change hours: `local_to_utc` uses `ambiguous="null"`, `non_existent="null"`; rows flagged `has_clock_change_time`, no label.
- Implausible delays: no label outside `DELAY_RANGE_MIN = (-15, 360)` minutes (lower limit -10 at first, -15 from 2026-11-29 by the user); rows flagged `is_implausible_delay`.
- Pass-through stops: no label (`is_pass_through`).

## 2026-11-29: roadmap (user)

- `ROADMAP.md` holds the planned steps, their order, reasons and status; next is step 2, the label rules (clock change, implausible delays, pass-through).

## 2026-11-29: raw files per dataset (user)

- Raw files moved to `data/raw/trains/` and `data/raw/weather/`, mirroring `data/processed/<dataset>/`. `--raw-dir` is the root; `--all` / `all` look in `<raw-dir>/<dataset>/`.

## 2026-11-29: one module per dataset, one command (user)

- Renamed `ingest.py` -> `trains.py` (tests `test_trains.py`, fixture `trains_sample.csv`) so trains and weather have the same structure.
- One command with subcommands (`python -m swiss_train_delays trains|weather|all`) in `cli.py` instead of a command per module.
- Shared code in `common.py` (folders, file lookup, writing Parquet, printing tables); dataset constants stay in their module.
- Output in one folder per dataset: `data/processed/trains/<day>.parquet`, `data/processed/weather/<station>_h_<period>.parquet`, so a whole dataset can be read with one glob.

## 2026-11-29: weather to Parquet (user)

- `weather.py` cleans hourly station CSVs like `ingest.py` does for trains: all columns read as strings and cast explicitly, English column names (with the unit as suffix), UTC times, Parquet in `data/processed/`.
- All 34 parameters are kept, also the ones empty at SMA: which ones are empty depends on the station.
- The UTC stamp marks the end of the hour, so each row gets `interval_start` (stamp - 1 h) and `interval_end`; a train time t joins the row with `interval_start <= t < interval_end`.
- Read eagerly (`pl.read_csv`, Windows-1252): the files are ~1 MB per station and year, and Polars' lazy CSV reader only supports UTF-8.

## 2026-11-26: Markdown style (user)

- One paragraph or list item per line in every Markdown file; no wrapping at a fixed width.
- `markdownlint-cli2` v0.24.2 in pre-commit with `--fix` (corrects what it can) and in CI (`uv run pre-commit run markdownlint-cli2 --all-files`, fails on any change). Config `.markdownlint-cli2.yaml`: all default rules, MD013 (line length) off, styles pinned (ATX headings, `-` bullets, 2-space nesting, fenced code with backticks, `*` emphasis, `**` strong), duplicate headings allowed in different sections.

## 2026-11-26: night S-Bahn (user)

- The region filter keeps categories `S` and `SN` (`trains.SBAHN_CATEGORIES`, then in `ingest.py`): the Zürich night S-Bahn of weekend nights is part of the network.

## 2026-11-26: CI (user)

- GitHub Actions workflow `.github/workflows/ci.yml`: `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest` on every push and pull request. Actions pinned to exact versions (checkout v7.0.1, setup-uv v10.4.0, uv 0.13.6). GitHub Pages deploy later.

## 2026-11-26: documentation layout (user)

- `docs/`: only what was found online and in the downloaded files, no references to the project code; `docs/files/` describes each type of file generically (changed the same day from one description per downloaded file).
- `NOTES.md`: only decisions and why, open questions, questions and answers.
- Project status table in `README.md`. `.gitignore` anchors `/data/` and `/notebooks/` to the repo root so `docs/data/` is tracked.

## 2026-11-25: pre-commit (user)

- `pre-commit` framework (dev dependency) with pre-commit-hooks, ruff (`ruff-check` without auto-fix, `ruff-format`; same version as `pyproject.toml`), a local guard against `data/` files and `pytest` on pre-push.

## 2026-11-25: region, time zone and delay label (user)

- Region: only S-Bahn lines that reach Zürich (City or Flughafen); grow later.
- Train times are read as `Europe/Zurich` and stored in UTC, the time zone of the weather data.
- Delay label: arrival delay, delayed at >= 3 min, only for `REAL` arrivals at stops not canceled; unconfirmed times are noise. Clock-change hours raise an error until decided (superseded 2026-11-29: they become null, no label).

## 2026-11-25: setup decisions (user)

- The git email stays under `authors` in `pyproject.toml`.
- Exploration notebooks are personal scratch work: `notebooks/` is git-ignored and kept locally only.

## 2026-11-25: project setup

- uv + `pyproject.toml`, src layout, package `swiss_train_delays`.
- Runtime deps: polars, duckdb. Dev deps: jupyter, ruff, pytest (pytest added for the tests); pre-commit added later the same day.
- Region filter for ingest is a proposal pending the user's decision (see `NOTES.md`); superseded by the region decision above.
