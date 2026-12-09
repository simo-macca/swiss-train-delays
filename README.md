# swiss-train-delays

Personal portfolio project: predicting train delays in the Zurich S-Bahn area from Swiss open data (actual train times plus weather).

**Stage:** the data pipeline is done: Zurich S-Bahn trains since 13.07.2025 (the first IstDaten v2 day) and the hourly weather since 2020 are downloaded, cleaned and joined (each train row with the weather of its hour), up to the last run. Next: explore with the real volume. No model yet.

## Quick start

Requires [uv](https://docs.astral.sh/uv/); uv installs Python 3.14 if needed. `uv sync` installs everything, including jupyter for the notebooks; to leave jupyter out, set `UV_NO_GROUP=notebooks` in the environment (a flag on `uv sync` alone is undone by the next `uv run`).

```bash
uv sync
```

```bash
uv run swiss-train-delays download all
```

The first command installs the dependencies and the `swiss-train-delays` command; the second downloads the whole history, cleans it into Parquet and joins every train row with the weather of its hour (19-29 min for the full history on 2026-12-01, mostly download time; faster since days are read from the archive first). Running it again only fetches what is still missing and joins again.

**For analysis and the model, read only `data/processed/joined/`:** it holds every cleaned train row with its weather. The other folders are the steps that lead to it.

## How the data flows

```mermaid
flowchart LR
    archive["Monthly archive ZIP<br/>(one day ~50 MB)"] --> rawT
    page["Dataset page / CKAN API<br/>(days not archived yet)"] --> rawT
    stac["MeteoSwiss STAC API"] --> rawW
    rawT["data/raw/trains<br/>daily CSV, deleted once cleaned"] -- stage --> staged["data/staged/trains<br/>all train rows, as text"]
    staged -- clean --> procT["data/processed/trains<br/>Zurich S-Bahn, typed, labelled"]
    rawW["data/raw/weather<br/>hourly station CSV"] -- clean --> procW["data/processed/weather<br/>typed, English names, UTC"]
    procT -- join --> joinedJ["data/processed/joined<br/>train rows + weather of their hour"]
    procW -- join --> joinedJ
```

| Layer | Content | Size |
| --- | --- | --- |
| `data/raw/trains/<day>_istdaten.csv` | the downloaded file: all of Switzerland, all modes; deleted once cleaned | 430-690 MB per day (~660 MB on a weekday) |
| `data/staged/trains/<day>.parquet` | every train row, every column still as text; kept | ~2 MB per day |
| `data/processed/trains/<day>.parquet` | Zurich S-Bahn trains, UTC times, delay label | ~0.3 MB per day |
| `data/raw/weather/ogd-smn_<station>_h_<period>.csv` | hourly values of one station; kept | ~1 MB per station and year |
| `data/processed/weather/<station>_h_<period>.parquet` | typed parameters with English names and units, UTC interval of each hour | ~0.35 MB per station and year (about a third of the CSV) |
| `data/processed/joined/<day>.parquet` | every row of the cleaned train day plus `weather_station`, `weather_hour`, `has_weather` and the 34 weather parameters of that hour; **the table to read** | ~0.4 MB per day |

- **Why a staged layer:** after a new region or label rule, `trains --all` rebuilds every day from it in seconds, without downloading again. Weather has none: its raw files are small and kept.
- **Terms:** "clean" turns a raw or staged file into the processed Parquet; in the code and in the `--ingest` option the same step is called `ingest`.
- **Data never goes into git** (`data/` is git-ignored). Files downloaded by hand into `data/raw/trains/` or `data/raw/weather/` are cleaned the same way.

## Data sources

| Dataset | Source | Downloaded by |
| --- | --- | --- |
| Actual data v2 ("Ist-Daten"): scheduled and actual times of every stop of every public transport journey in Switzerland, one CSV per day | [opentransportdata.swiss dataset](https://data.opentransportdata.swiss/dataset/ist-daten-v2), [cookbook](https://opentransportdata.swiss/en/cookbook/actual-data/) | `download trains`: every day since 13.07.2025 (the first v2 day) |
| MeteoSwiss SwissMetNet automatic weather stations, hourly values, station SMA (Zürich / Fluntern) | [MeteoSwiss open data docs](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations), [parameter list](https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_parameters.csv) | `download weather`: the current year and the history decades covering `--from` (since 2020 by default) |

Details on both datasets, their download APIs and the structure of their files: [`docs/`](docs/README.md).

## Usage

Everything runs through one command, `swiss-train-delays` (`uv run python -m swiss_train_delays` is the same). `uv run swiss-train-delays --help` lists the subcommands, `uv run swiss-train-delays download --help` their options.

### Download and clean

```bash
uv run swiss-train-delays download trains --from 2026-10-01 --to 2026-10-31
```

- **Trains:** every day from `--from` (default: 2025-07-13, the first IstDaten v2 day, so the whole history) to `--to` (default: yesterday). A day of an archived month is read out of the monthly ZIP (~50 MB, ~2 s); a day of a month not archived yet comes from the dataset page as the whole CSV (~660 MB, ~15 s).
- **Weather:** the hourly files of `--station` covering `--from` until now. A file is only downloaded again when it changed on the server (its ETag is kept next to it as `.etag`).
- **Skipped and missing days:** days whose Parquet already exists are skipped. Days that aren't published (yet) or fail after 4 attempts are listed as not available, with a warning, and the run goes on; running the same command again fetches only what is still missing. The same holds for weather: a station file list or a file that can't be downloaded (server unreachable, an error page instead of data) is listed as not available, with a warning, and the run goes on. A station MeteoSwiss doesn't know (e.g. a typo in `--station`) stops the run with an error before anything is downloaded, also with `download all`; a disk error stops it too.

| Option | Default | What it does |
| --- | --- | --- |
| `--from` / `--to` | `--from`: 2025-07-13 (first v2 day); `--to`: yesterday | first and last day (`YYYY-MM-DD`); weather always goes up to now |
| `--ingest` | `each` | `each`: clean each file right after its download; `end`: download everything, then clean; `none`: only download |
| `--keep-raw` | off | keep the train CSVs; by default each is deleted once its Parquet exists, so at most `--workers` + 1 raw days are on disk (with `--ingest none` they are always kept) |
| `--force` | off | download again what already exists |
| `--workers` | 4 | train days downloaded at the same time |
| `--station` | `sma` | MeteoSwiss station |
| `--no-join` | off | don't join trains with weather at the end (otherwise done whenever the run wrote cleaned files) |
| `--raw-dir` / `--staged-dir` / `--out-dir` | `data/raw`, `data/staged`, `data/processed` | root folders; each dataset has its own subfolder |

- **Output:** the result (summary tables, counts) goes to stdout; a table longer than 20 rows shows only the files worth a look (e.g. train days with implausible delays), each file written is listed with `-v`; progress and warnings are logged to stderr with the time, e.g. `21:06:23 WARNING not available: 2026-11-24: ...`. So `> result.txt` keeps only the result.
- **Debug messages:** `-v` / `--verbose`, given before the command (`uv run swiss-train-delays -v download trains --from ...`), also logs why the run does what it does: which days are already done, whether a day comes from the archive or the dataset page, which months aren't archived yet, what is unchanged on the server, how long each cleaning takes. Each line then names its module. The API key never appears.
- **One run at a time:** a second `download` or clean command on the same `--raw-dir` stops at once with "another run is already working on ...", because two runs would write the same files. The lock (`<raw-dir>/.run.lock`) is released when a run ends, also after a crash or Ctrl-C (macOS and Linux; on Windows runs aren't locked).

### Clean files already downloaded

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
| `trains <csv>` or `trains --all` | `data/raw/trains/<YYYY-MM-DD>_istdaten.csv` (staged first); with `--all` also every staged day in `data/staged/trains/` | `data/processed/trains/<YYYY-MM-DD>.parquet` |
| `weather <csv>` or `weather --all` | `data/raw/weather/ogd-smn_<station>_h_<period>.csv` | `data/processed/weather/<station>_h_<period>.parquet` |
| `all` | both | both |

- **Summary:** each run prints a table per dataset. Trains, per day: rows, journeys, stations, labelled arrivals, share delayed, rows in a clock-change hour, implausible delays. Weather, per file: rows, first and last hour, missing hours, empty parameters.
- **One file at a time:** memory use stays that of one file. The run stops at the first file that fails; files already written stay.
- **Then joined:** like `download`, each of these commands joins trains with weather at the end; `--no-join` skips it.
- **Options:** `--raw-dir` (only with `--all` and `all`), `--staged-dir`, `--out-dir` and `--no-join`, as for `download`. Other files in these folders are skipped.

### Join trains with weather

`download` and the clean commands join automatically at the end whenever they wrote cleaned files (`--no-join` skips it). On its own, e.g. after choosing another station or to rebuild offline:

```bash
uv run swiss-train-delays join
```

- **What:** every cleaned train day in `data/processed/trains/` gets the weather of each row's hour from `data/processed/weather/`, written to `data/processed/joined/<day>.parquet`. The train rows stay exactly as they are, in the same order; the weather columns are added at the end.
- **Which hour:** the scheduled arrival, or the scheduled departure at the first stop of a journey (it has no arrival). The scheduled time, because a prediction made in advance only knows that one.
- **Which station:** `--station` (default `SMA`, Zürich / Fluntern) for every row; its hourly files must be downloaded (`download weather --station ...`). The code takes the station from a rule, so a regional summary of several stations or the nearest station per stop can be added later without changing the join.
- **Empty weather:** `has_weather` is true when the row got at least one weather value; an hour the station sent with every value empty counts as no weather. It is false for rows without a scheduled time (clock-change hours, never joinable), hours after the station's last published hour (the last hours before a run; a later run fills them) and gaps in the station's history (never filled). These rows stay in the file with empty weather columns, so `joined` keeps every train row; filter with `has_weather`. The summary counts them per day (`without_time`, `weather_missing`), and each run logs the days concerned by cause, e.g. `2026-12-04: 513 rows wait for weather not published yet`.
- **Rebuilt every time:** all days are joined again on each run (about 8 s), because the current-year weather file changes daily; nothing can be out of date after a run, so there is no "is this day stale?" check. Joined days whose train day was deleted are removed. Options: `--station`, `--out-dir` (reads its `trains/` and `weather/`, writes `joined/`). The automatic join uses the default station, SMA.
- **Why keep all three layers:** `processed/weather` holds every hour and station (also those no train uses) and is the input of every re-join; `processed/trains` makes a re-join with another station take seconds and lets the join be checked against its input (rows in = rows out). Together they add about 150 MB.

### API key (optional)

Without a key everything works: the daily files are found through the links on the dataset page. With a key their list comes from the CKAN API, which returns JSON instead of a web page. To get and use one:

1. Register at <https://api-manager.opentransportdata.swiss/> with your email, surname, first name and a password (at least 12 characters, with a number and a special character).
2. Create an application.
3. Choose the **CKAN** API ("read more", then "access with this plan") and add it to your application ("Select an App"). One key per API.
4. In the project folder, copy the template and put the key after `OTD_CKAN_KEY=`:

   ```bash
   cp .env.example .env
   ```

5. Run the download as usual; the key is read from `.env` automatically (with [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)) and never shows up in logs or error messages. `.env` is git-ignored and must never be committed; a variable already set in your shell wins over `.env`.

Limits per key (from the provider): 50 requests per minute and 20,000 per day; a run makes one CKAN request. If the CKAN API fails (e.g. a key that is wrong or expired) or lists no daily file, the run uses the dataset page instead and says so in a warning; the key never appears in the output.

## Development

Install the git hooks once per clone:

```bash
uv run pre-commit install
```

- **On every commit:** ruff (lint and format), a Markdown style check (markdownlint, which also fixes what it can), some file checks, and a guard that refuses files under `data/` and `personal/`. When a hook changes a file, the commit stops: review the change, add the file again and commit.
- **On every push:** the tests.
- **On GitHub:** every push and pull request runs the same checks, the type check with pyright and the tests with coverage (`.github/workflows/ci.yml`); there, a fix markdownlint would make fails the run instead of being committed.

All checks by hand:

```bash
uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pre-commit run markdownlint-cli2 --all-files && uv run pytest --cov
```

Or all hooks at once: `uv run pre-commit run --all-files`.

Test coverage: `uv run pytest --cov` runs the tests and lists, per module, the lines and branches no test reaches; it fails below 90% (settings in `pyproject.toml`, `[tool.coverage]`). A plain `uv run pytest` skips the measurement. For a browsable report: `uv run pytest --cov --cov-report=html`, then open `htmlcov/index.html`.

Mutation testing checks how good the tests are, not only how much they run: it makes small deliberate bugs in `src/` (e.g. `<` instead of `<=`) and runs the tests against each one. A bug no test notices ("survived") points at a weak test or a missing corner case. It runs the tests thousands of times, so it is run by hand now and then (before merging a big change, after writing many tests), not in CI or the hooks; settings in `pyproject.toml` (`[tool.mutmut]`), its working folder `mutants/` is git-ignored. A "timeout" counts as caught: the bug made a test hang. mutmut's default way of starting its workers (fork) breaks Polars and makes every test that uses it time out, so the project uses `process_isolation = "forkserver"`; if many mutants of one module time out at once, check that first. On a Mac, mutants that only change the case of a file name survive (the disk ignores case); they are harmless.

```bash
uv run mutmut run
```

```bash
uv run mutmut results
```

`uv run mutmut browse` shows each surviving bug next to the code. Not every survivor needs a test: some change nothing that matters (e.g. an HTTP header name in another case, which HTTP ignores); the last run's judgements are in `.claude/context/decisions.md` (2026-12-08, test audit).

## Status

| Phase | Status | Details |
| --- | --- | --- |
| Setup: uv, ruff, pytest, pre-commit, CI | done | `pyproject.toml`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml` |
| Data: first look, region, time zone and label rules | done | [`docs/files/`](docs/files/) |
| Pipeline: download and clean both datasets, staged layer, one command | done | `src/swiss_train_delays/` |
| Join trains with weather | done | `src/swiss_train_delays/joined.py` |
| Explore, define the prediction problem, model | not started | - |
| Planned timetable, presentation (GitHub Pages) | later | [`docs/api/gtfs-realtime.md`](docs/api/gtfs-realtime.md) |

## Layout

```text
src/swiss_train_delays/
  cli.py          the swiss-train-delays command
  pipeline.py     download, then clean
  download.py     the sources: archive, dataset page, MeteoSwiss
  http_client.py  shared HTTP client, retries, safe file writes
  trains.py       stage and clean train days
  weather.py      clean hourly weather files
  common.py       shared helpers: folders, writing Parquet, run lock
  settings.py     API key from the shell or .env
  joined.py       train rows + weather of their hour
tests/            pytest tests with tiny hand-made fixtures
docs/             data sources, APIs and file types
data/             raw/, staged/, processed/ (git-ignored)
notebooks/        local exploration notebooks (git-ignored)
personal/         the author's own notes (git-ignored)
```

## Licence

MIT, see [`LICENSE`](LICENSE). The data comes from opentransportdata.swiss and MeteoSwiss under their own terms of use.
