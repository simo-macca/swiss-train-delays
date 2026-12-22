# Usage

Everything runs through one command, `swiss-train-delays`; `uv run python -m swiss_train_delays` is the same. `uv run swiss-train-delays --help` lists the subcommands, and `--help` after a subcommand lists its options.

| Command | What it does |
| --- | --- |
| `download {trains\|stops\|weather\|all}` | download the raw files, clean each one right after it arrives, then join trains with weather |
| `trains`, `stops`, `weather`, `all` | clean files that are already downloaded, then join |
| `join` | join every cleaned train day with the weather of its hour, from the stations nearest to each stop |

## Contents

- [Installation](#installation)
- [Where the data goes](#where-the-data-goes)
- [Download and clean](#download-and-clean)
- [Clean files already downloaded](#clean-files-already-downloaded)
- [Join trains with weather](#join-trains-with-weather)
- [Output and logging](#output-and-logging)
- [API key (optional)](#api-key-optional)

## Installation

Requires [uv](https://docs.astral.sh/uv/), which also installs Python 3.14 if needed.

```bash
uv sync
```

This installs the dependencies, the development tools, jupyter and Altair (charts) for the notebooks and the `swiss-train-delays` command. To leave them out, set `UV_NO_GROUP=notebooks` in the environment: a `--no-group` flag on `uv sync` alone is undone by the next `uv run`, which installs the default groups again.

## Where the data goes

```mermaid
flowchart LR
    archive["Monthly archive ZIP<br/>(one day ~50 MB)"] --> rawT
    page["Dataset page / CKAN API<br/>(days not archived yet)"] --> rawT
    stac["MeteoSwiss STAC API"] --> rawW
    spPage["Service-point dataset page"] --> rawS
    rawT["data/raw/trains<br/>daily CSV, deleted once cleaned"] -- stage --> staged["data/staged/trains<br/>all train rows, as text"]
    staged -- clean --> procT["data/processed/trains<br/>Zurich S-Bahn, typed, labelled"]
    rawW["data/raw/weather<br/>hourly station CSV"] -- clean --> procW["data/processed/weather<br/>typed, English names, UTC"]
    rawS["data/raw/stops<br/>service-point list CSV"] -- clean --> procS["data/processed/stops<br/>stop places and heights"]
    procT -- pick --> stationsN["data/processed/stations<br/>nearest station and fallback<br/>per stop and value"]
    procS -- pick --> stationsN
    rawW -- "station list" --> stationsN
    procT -- join --> joinedJ["data/processed/joined<br/>train rows + weather of their hour"]
    stationsN -- join --> joinedJ
    procW -- join --> joinedJ
```

| Layer | Content | Size |
| --- | --- | --- |
| `data/raw/trains/<day>_istdaten.csv` | the downloaded file: all of Switzerland, all modes; deleted once cleaned | 430-690 MB per day (~660 MB on a weekday) |
| `data/staged/trains/<day>.parquet` | every train row, every column still as text; kept | ~2 MB per day |
| `data/processed/trains/<day>.parquet` | Zurich S-Bahn trains, UTC times, delay label | ~0.3 MB per day |
| `data/raw/weather/ogd-smn_<station>_h_<period>.csv` | hourly values of one station; kept | ~1 MB per station and year |
| `data/raw/weather/ogd-smn_meta_stations.csv`, `ogd-smn_meta_datainventory.csv` | MeteoSwiss' station list (place, height) and what each station measures since when; read as they are | ~0.15 MB and ~0.9 MB |
| `data/raw/stops/actual-date-swiss-service-point.csv` | every Swiss service point valid today, with its place and height; kept | ~27 MB |
| `data/processed/stops/service_points.parquet` | one row per stop: `stop_id`, name, LV95 place, height | ~1.3 MB |
| `data/processed/stations/stop_stations.parquet` | for each stop of the train data and kind of value, the nearest station and its fallback (`rank` 1 and 2), their distance and height difference | ~20 KB |
| `data/processed/weather/<station>_h_<period>.parquet` | typed parameters with English names and units, UTC interval of each hour | ~0.35 MB per station and year (about a third of the CSV) |
| `data/processed/joined/<day>.parquet` | every row of the cleaned train day plus one station column per kind of value (`weather_station_precipitation`, ...), `weather_hour`, `has_weather` and the 34 weather parameters of that hour; **the table to read** | ~0.65 MB per day |

- **Read `data/processed/joined/`** for analysis and the model; the other folders are the steps that lead to it. Analysis may also read `data/processed/weather/` for the weather of every hour, including hours without trains.
- **Why a staged layer:** after a new region or label rule, `trains --all` rebuilds every day from it in seconds, without downloading again. Weather has none: its raw files are small and kept.
- **Why keep all three processed layers:** `processed/weather` holds every hour and station (also those no train uses) and is the input of every re-join; `processed/trains` makes a re-join with another station take seconds and lets the join be checked against its input (rows in = rows out). Together they add about 150 MB.
- **Terms:** "clean" turns a raw or staged file into the processed Parquet; in the code and in the `--ingest` option the same step is called `ingest`.
- **Data never goes into git** (`data/` is git-ignored). Files downloaded by hand into `data/raw/trains/`, `data/raw/stops/` or `data/raw/weather/` are cleaned the same way.

## Download and clean

```bash
uv run swiss-train-delays download all
```

```bash
uv run swiss-train-delays download trains --from 2026-10-01 --to 2026-10-31
```

The first command downloads the whole history, cleans it into Parquet and joins every train row with the weather of its hour: 19-29 min for the full history on 2026-12-01, mostly download time, and faster since days are read from the archive first. Running it again only fetches what is still missing and joins again.

- **Trains:** every day from `--from` (default: 2025-07-13, the first IstDaten v2 day, so the whole history) to `--to` (default: yesterday). A day of an archived month is read out of the monthly ZIP (~50 MB, ~2 s); a day of a month not archived yet comes from the dataset page as the whole CSV (~660 MB, ~15 s).
- **Stops:** today's service-point list from its dataset page (about 27 MB, republished daily), downloaded again when it changed (ETag).
- **Weather:** first MeteoSwiss' station list and data inventory, then the hourly files of every station the join needs: the nearest stations of the stops in the cleaned train days and their fallbacks (see [Join](#join-trains-with-weather)) plus SMA: 37 stations on 2026-12-15 (28 nearest, 9 more as fallbacks). With `--station`, only that one; without cleaned trains or stops yet, only SMA, with a warning. For each station the current-year file (`recent`) and the history decades covering `--from` (since 2020 by default). A file is only downloaded again when it changed on the server (its ETag is kept next to it as `.etag`). `download all` runs trains, stops, then weather, so the stations follow the stops just cleaned.
- **Done and missing days:** days whose Parquet already exists are skipped. Days that aren't published (yet) or fail after 4 attempts are listed as not available, with a warning, and the run goes on; running the same command again fetches only what is still missing.
- **Weather problems:** a station file list or a file that can't be downloaded (server unreachable, an error page instead of data) is listed as not available, with a warning, and the run goes on.
- **Errors that stop the run:** a station MeteoSwiss doesn't know (e.g. a typo in `--station`) stops it before anything is downloaded, also with `download all`; a disk error stops it too.

| Option | Default | What it does |
| --- | --- | --- |
| `--from` / `--to` | `--from`: 2025-07-13 (first v2 day); `--to`: yesterday | first and last day (`YYYY-MM-DD`); weather always goes up to now |
| `--ingest` | `each` | `each`: clean each file right after its download; `end`: download everything, then clean; `none`: only download |
| `--keep-raw` | off | keep the train CSVs; by default each is deleted once its Parquet exists, so at most `--workers` + 1 raw days are on disk (with `--ingest none` they are always kept) |
| `--force` | off | download again what already exists |
| `--workers` | 4 | train days downloaded at the same time |
| `--station` | the stations the stops need, plus SMA | one MeteoSwiss station only |
| `--no-join` | off | don't join trains with weather at the end (otherwise done whenever the run wrote cleaned files) |
| `--raw-dir` / `--staged-dir` / `--out-dir` | `data/raw`, `data/staged`, `data/processed` | root folders; each dataset has its own subfolder |

## Clean files already downloaded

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
| `stops <csv>` or `stops --all` | `data/raw/stops/actual-date-swiss-service-point.csv` | `data/processed/stops/service_points.parquet` |
| `weather <csv>` or `weather --all` | `data/raw/weather/ogd-smn_<station>_h_<period>.csv` | `data/processed/weather/<station>_h_<period>.parquet` |
| `all` | all three, in that order; each needs its folder under `data/raw/` (a missing one stops the run, the datasets before it stay cleaned) | all three |

- **Summary:** each run prints a table per dataset. Trains, per day: rows, journeys, stations, labelled arrivals, share delayed, rows in a clock-change hour, implausible delays. Stops: stops, stops without coordinates, lowest and highest. Weather, per file: rows, first and last hour, missing hours, empty parameters.
- **One file at a time:** memory use stays that of one file. The run stops at the first file that fails; files already written stay.
- **Then joined:** like `download`, each of these commands joins trains with weather at the end; `--no-join` skips it.
- **Options:** `--raw-dir` (only with `--all` and `all`), `--staged-dir`, `--out-dir` and `--no-join`, as for `download`. Other files in these folders are skipped.

## Join trains with weather

`download` and the clean commands join automatically at the end whenever they wrote cleaned files. On its own, e.g. to rebuild offline or to use one station for every row:

```bash
uv run swiss-train-delays join
```

```bash
uv run swiss-train-delays join --station SMA
```

- **What:** every cleaned train day in `data/processed/trains/` gets the weather of each row's hour from `data/processed/weather/`, written to `data/processed/joined/<day>.parquet`. The train rows stay exactly as they are, in the same order; the weather columns are added at the end.
- **Which hour:** the scheduled arrival, or the scheduled departure at the first stop of a journey (it has no arrival). The scheduled time, because a prediction made in advance only knows that one.
- **Which station:** by default each stop takes each kind of value (precipitation, temperature and humidity, pressure, wind, foehn, snow, sunshine and radiation, soil) from the nearest MeteoSwiss station that measures it, because many stations measure only some of them. A station counts when it has measured that value since 2025-07-13 (the first train day) and still does, and when it is at most 250 m higher or lower than the stop (a hilltop station measures other wind and rain than the valley line below). The next nearest such station is kept as a fallback: when the nearest one has no value of that kind for an hour (an outage), the row takes that hour from the fallback, so a station's gap doesn't leave its stops without weather. The picks (nearest and fallback, `rank` 1 and 2) are written to `data/processed/stations/stop_stations.parquet` with their distance and height difference, and redone on every join. Each joined row says which station each kind of value came from in that hour (`weather_station_precipitation`, `weather_station_temperature`, ...); all values of one kind come from one station. With `--station`, every row takes all its values from that station. The stations' hourly files must be downloaded (`download weather`); a missing one stops the join with its name.
- **Empty weather:** `has_weather` is true when the row got at least one weather value; an hour the station sent with every value empty counts as no weather. It is false for rows without a scheduled time (clock-change hours, never joinable), hours not published yet at any of the row's candidate stations (the last hours before a run; a later run fills them) and hours missing at every candidate (never filled). These rows stay in the file with empty weather columns, so `joined` keeps every train row; filter with `has_weather`. The summary counts them per day (`without_time`, `weather_missing`), and each run logs the days concerned by cause, e.g. `2026-12-04: 513 rows wait for weather not published yet`.
- **Rebuilt every time:** all days are joined again on each run (about 27 s for 520 days with the fallback, measured on 2026-12-15), because the current-year weather file changes daily; nothing can be out of date after a run, so there is no "is this day stale?" check. Joined days whose train day was deleted are removed.
- **Options:** `--station`, `--raw-dir` (reads MeteoSwiss' station list in its `weather/`) and `--out-dir` (reads its `trains/`, `stops/` and `weather/`, writes `stations/` and `joined/`). The automatic join uses the nearest stations; if the stops or the station list aren't there yet, it is skipped with a warning.

## Output and logging

- **Result on stdout:** summary tables and counts. A table longer than 20 rows shows only the files worth a look (e.g. train days with implausible delays). So `> result.txt` keeps only the result.
- **Progress and warnings on stderr,** with the time, e.g. `21:06:23 WARNING not available: 2026-11-24: ...`. A run logs `started`, then each long phase before it begins (how many train days are done and to do, the download, checking the stops and the weather station list, picking stations, cleaning, the join), and each finished download, so a quiet terminal means the last phase named is still running.
- **Debug messages:** `-v` / `--verbose`, given before the command (`uv run swiss-train-delays -v download trains --from ...`), also logs why the run does what it does: whether a day comes from the archive or the dataset page, which months aren't archived yet, what is unchanged on the server, how long each cleaning takes, and each file a clean or join command writes (a download already says so as it cleans each file). Each line then names its module. The API key never appears.
- **Run time:** a command that ends without an error logs how long it took, e.g. `done in 6 min 43 s`.
- **One run at a time:** a second `download` or clean command on the same `--raw-dir` stops at once with "another run is already working on ...", because two runs would write the same files. The lock (`<raw-dir>/.run.lock`) is released when a run ends, also after a crash or Ctrl-C (macOS and Linux; on Windows runs aren't locked).

## API key (optional)

Without a key everything works: the daily files are found through the links on the dataset page. With a key their list comes from the CKAN API, which returns JSON instead of a web page.

1. Register at <https://api-manager.opentransportdata.swiss/> with your email, surname, first name and a password (at least 12 characters, with a number and a special character).
2. Create an application.
3. Choose the **CKAN** API ("read more", then "access with this plan") and add it to your application ("Select an App"). One key per API.
4. In the project folder, copy the template and put the key after `OTD_CKAN_KEY=`:

   ```bash
   cp .env.example .env
   ```

5. Run the download as usual. The key is read from `.env` automatically (with [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)) and never shows up in logs or error messages. `.env` is git-ignored and must never be committed; a variable already set in your shell wins over `.env`.

Limits per key (from the provider): 50 requests per minute and 20,000 per day; a run makes one CKAN request. If the CKAN API fails (e.g. a key that is wrong or expired) or lists no daily file, the run uses the dataset page instead and says so in a warning.
