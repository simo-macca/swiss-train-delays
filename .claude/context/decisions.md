# Decisions

Newest first. The why of each decision is in [`personal/NOTES.md`](../../personal/NOTES.md) (section "Decisions"; git-ignored, local only), in the user's words; this file keeps only the technical details (names, values, versions) and links to the NOTES entry (the roadmap entry has none: NOTES has no roadmap decision). A new decision gets both: the why in NOTES, the details here. "(user)" marks a decision the user took.

## 2026-12-31: AGENTS.md removed, only Claude is used (user)

[Why](../../personal/NOTES.md#2026-12-31-agentsmd-removed-only-claude-is-used).

- `AGENTS.md` (one line pointing other AI tools to `CLAUDE.md` and `.claude/rules/`) deleted on GitHub on 2026-12-30 (commit `3d67673`); nothing linked to it. The Claude agents (`.claude/agents/`) are not affected.
- Replaces the part of the 2026-12-09 notes entry on personal files that kept `AGENTS.md` tracked.

## 2026-12-22: dependabot, monthly and grouped (user)

[Why](../../personal/NOTES.md#2026-12-22-dependabot-monthly-and-grouped).

- `.github/dependabot.yml`: ecosystems `uv` and `github-actions`, monthly, one group each (`patterns: ["*"]`), commit prefix `chore`; `versioning-strategy: increase-if-necessary` for `uv`, meant to keep the lower bounds in `pyproject.toml` (the log names the strategy `widen_ranges`; the first pull request changed only `uv.lock`). Pre-commit hooks not included.
- Repository settings: Dependabot alerts and security updates switched on.
- `uv-build` is ignored: the first run (2026-12-22) had updates for typer and ruff, but skipped the whole group with "Previous version was not provided for: 'uv-build'" (the build backend isn't in `uv.lock`).
- GitHub's reference lists uv up to v0.11 (read 2026-12-22), CI and local use 0.13.12: the `uv.lock` of the first pull request was accepted by `uv sync --locked` in CI.

## 2026-12-22: one clean notebook published, with a docs page (user)

[Why](../../personal/NOTES.md#2026-12-22-one-clean-notebook-published-with-a-docs-page).

- `notebooks/delays_explained.ipynb` (saved with its outputs; charts as PNG through `alt.renderers.enable("png")`, since GitHub doesn't draw Altair charts) and `docs/analysis/what-makes-trains-late.md`, whose pictures the notebook writes to `docs/analysis/figures/`.
- `.gitignore`: `/notebooks/*` with the exception `!/notebooks/delays_explained.ipynb` (git can't re-include a file of an ignored folder, so the folder itself is no longer ignored). The notebook is checked by ruff like any Python file, also in CI, and must stay under the 500 KB of `check-added-large-files`. CI doesn't run it (no data there).

## 2026-12-22: simple baselines, the scores a model has to beat

[Why](../../personal/NOTES.md#2026-12-22-simple-baselines-the-scores-a-model-has-to-beat).

- Notebook 08 (local, `notebooks/08_baselines.ipynb`): past late shares per group, learned on `operating_day` before 2026-09-01 (415 days), tested from then to 2026-12-21 (112 days, 5.47% late). Groups under 1,000 rows or 30 days fall back to line and hour, line, overall; lines "S" and "SN" use the overall share; reduced-service rows kept.
- PR-AUC / late share in the top 5% / Brier skill: overall 0.055 / 5.5% / 0; line and hour 0.117 / 16.7% / 2.6%; line, hour and day type 0.137 / 19.2% / 3.8%; line, stop and part of day 0.126 / 17.5% / 3.2%; line, hour and rain of the hour 0.140 / 19.9% / 3.7%; delay 10 stops before 0.159 / 21.6% / 5.1%; 5 stops before 0.335 / 39.6% / 19.0%; 1 stop before 0.699 / 75.0% / 55.3%. Without reduced service almost the same (at most 0.003 more PR-AUC).
- PR-AUC is computed from the counts per risk value (ties as one step), without scikit-learn. Chart `notebooks/figures/baselines.png`.

## 2026-12-22: bad days, the whole network, in autumn and in bad weather

[Why](../../personal/NOTES.md#2026-12-22-bad-days-the-whole-network-in-autumn-and-in-bad-weather).

- Notebook 07 (local, `notebooks/07_bad_days.ipynb`): bad day = the 10% of days without reduced service with the highest late share (51 of 512, from 8.4%). A line is hit from twice its usual late share for the day type (at least 100 arrivals that day); a day is network-wide when at least half of the lines are hit. Weather of the day at SMA from `joined.hourly_weather`, by Zurich calendar day.
- Charts `notebooks/figures/bad_days_by_hour.png` and `bad_days_calendar.png`.

## 2026-12-22: where delays start and how they spread

[Why](../../personal/NOTES.md#2026-12-22-where-delays-start-and-how-they-spread).

- Notebook 06 (local, `notebooks/06_delay_propagation.ipynb`), read on 2026-12-22, 512 days without reduced service. A section is two consecutive stops of a journey, without cancelled rows, pass-throughs, clock-change and implausible times. Delay before = `arr_delay_min` at the previous stop, or the departure delay (`dep_actual` - `dep_scheduled`, `dep_status` REAL) at a first stop. New delay: under 3 min before, 3 or more on arrival. Jump: 2 min or more lost, an early train before counted as on time.
- Train ahead: previous row by `arr_scheduled` on the same section, any line. Seen against expected new delays within `operating_day` and Zurich hour, the expectation scaled by the section's usual risk (hour and day type); 1,000 day resamples; placebo with the train behind.
- Turnaround: `circulation_id` is empty in every row, so an arrival at a line's last stop is paired with the line's next departure there, 2 to 60 min later (`join_asof`); placebo with the departure before.
- Charts in `notebooks/figures/`: `delay_origin_sections.png`, `delay_lasting.png`, `delay_from_train_ahead.png`, `delay_turnaround.png`.

## 2026-12-22: each phase of a run logged before it starts (user)

[Why](../../personal/NOTES.md#2026-12-22-each-phase-of-a-run-logged-before-it-starts).

- New INFO lines: `started` (`cli._one_run_at_a_time`, once the lock is held), `cleaning <dataset>: ...` (`cli._clean`), `downloading N train days, up to W at a time ...` (`pipeline._download_days`), `cleaning N train days from their staged copies`, `N train days already downloaded, only cleaning`, `cleaning N files` (`--ingest end`), `checking the list of stops for changes`, `checking the weather station list for changes`, `picking the nearest weather stations of every stop` (`stations.build`; twice in `download all`: for the weather download and for the join).
- From DEBUG to INFO: `trains <from> to <to>: N days, N already done, N to do` (without the ingest and force options) and `joining N train days with the weather of N stations` (a count instead of the station list).
- `weather of N stations: ...` is now `getting the weather of N stations: ...`, also logged with `--station`.
- Tests: `samples.info_messages`.

## 2026-12-15: an hour a station lacks comes from the next nearest (user)

[Why](../../personal/NOTES.md#2026-12-15-an-hour-a-station-lacks-comes-from-the-next-nearest).

- `stations.nearest(..., count=STATIONS_PER_GROUP)` keeps the 2 nearest valid stations per stop and group; `stop_stations.parquet` gains `rank` (UInt8, 1 nearest, 2 fallback); `stations.needed` downloads both. 37 stations on 2026-12-15 (28 nearest, 9 only as fallbacks); the fallback's distance over all stop and group rows: median 13.9 km, mean 16.0 km (nearest: 7.9 and 9.2). A third station would add 8 more, up to 31-34 km away for most groups, 48 km for snow, 79 km for foehn and 123 km for soil.
- `joined.StationRule` now gives candidates: `depth` and `assign` adding `candidate_column(group, rank)` (`_station_<group>_<rank>`); `SingleStation` has depth 1. `join_day` joins each group once per candidate (columns suffixed `__<rank>`) and takes the group's values from the first candidate with any value of the group in that hour (`_first_with_values`); `weather_station_<group>` names the station used, or the first candidate when none has a value (so `_log_days_without_weather` still tells waiting from gap, by the first candidate only). The candidate column pattern is `joined.CANDIDATE_COLUMN`.
- Join of 520 days: about 27 s (21 s before, without the fallback joins). Rows filled from the fallback: precipitation 141, temperature 63, pressure 1,205, wind 12,221, foehn 22,945, snow 36,598, radiation 7,972, soil 4,624 (of 11,728,692).

## 2026-12-15: quieter debug log and the run time at the end (user)

[Why](../../personal/NOTES.md#2026-12-15-quieter-debug-log-and-the-run-time-at-the-end).

- `cli._print_report` no longer calls `_log_written` (downloads: `pipeline._timed` already logs `cleaned <csv> -> <parquet>`); `_clean` and `join` still do.
- A downloaded train day logs `pipeline._downloaded_message`: `<day>: downloaded and cleaned (raw file deleted)`, `<day>: downloaded to <csv> and cleaned` (`--keep-raw`) or `<day>: downloaded to <csv>` (not cleaned yet). Weather, stops and metadata keep `downloaded <path>` (their raw files stay).
- `cli._one_run_at_a_time` logs `done in <cli._duration>` at INFO after a command that raised nothing (`18 s`, `6 min 43 s`, `1 h 05 min`), when the lock is released: after the summary of `download` and the clean commands, before the summary of `join`.

## 2026-12-15: Docker and hosting wait until there is a model (user)

[Why](../../personal/NOTES.md#2026-12-15-docker-and-hosting-wait-until-there-is-a-model).

- No Dockerfile, Compose file, server or remote storage for now. Code reads and writes data only through the layer folders (`data/raw/`, `data/staged/`, `data/processed/`, each settable with `--raw-dir` / `--staged-dir` / `--out-dir`), so moving them to a server's disk later changes a path, not the code; object storage would need the run lock (`common.exclusive_lock`, `fcntl.flock`) and the atomic replace of `common.write_parquet` adapted, since both assume a local file system.
- Candidates named for later (roadmap step 8, not decided): a GitHub Actions schedule or a server timer for `download all`, S3-compatible storage such as Cloudflare R2, Docker for a prediction API, Docker Compose only with a live frontend, GitHub Pages otherwise.

## 2026-12-15: sunshine and foehn dropped; humidity, ice risk and pressure rise kept

[Why](../../personal/NOTES.md#2026-12-15-sunshine-and-foehn-dropped-humidity-ice-risk-and-pressure-rise-kept).

- Kept for further analysis and as step 6 candidates: an ice-risk flag (`air_temp_2m_mean_c` from -3 to under +3 and `rel_humidity_2m_mean_pct` >= 90), the 3-hour change of `pressure_station_qfe_mean_hpa` at the stop's pressure station (looking backwards only, so usable by the model), `rel_humidity_2m_mean_pct` (weak). Dropped from the analysis: `sunshine_sum_min` (and `global_radiation_mean_wm2`, used only to tell daylight), `foehn_minutes`, and `dew_point_2m_mean_c` (not measured on its own: humidity and temperature in the ice-risk flag cover it); the columns stay in the joined layer.
- Measured in notebook 05 (local, `notebooks/05_weather_by_stop.ipynb`), dry hours, strata Zurich-hour band × day type × month (ice risk without month), 1,000 day resamples; chart `notebooks/figures/new_weather_variables.png`.

## 2026-12-15: weather by stop: Fluntern was enough for rain, Q5 closed

[Why](../../personal/NOTES.md#2026-12-15-weather-by-stop-fluntern-was-enough-for-rain-q5-closed).

- Notebook 05 compares the rain of the nearest station (`precipitation_sum_mm` with `weather_station_precipitation`) with Fluntern's (SMA from `data/processed/weather/`) on the same rows: overall, by distance from Fluntern (LV95, bands 5 / 15 / 30 km) and by agreement (wet at one, both or neither). The rain windows (previous 3 hours, next hour) and the pressure change come from `joined.hourly_weather` over the weather layer. Chart `notebooks/figures/q5_nearest_vs_fluntern.png`.
- Gust levels of MeteoSwiss for the lowlands, read on 2026-12-15 on its wind danger-level page: level 2 70-90 km/h, level 3 90-110, level 4 110-140, level 5 above 140 (higher above 1,000 m on the Jura and the northern side, 1,600 m in the Alps). Gust edges 50 and 70 km/h kept.
- Q5 closed; the nearest-station join stays the default.

## 2026-12-15: humidity, sunshine, pressure and foehn into the analysis (user)

[Why](../../personal/NOTES.md#2026-12-15-humidity-sunshine-pressure-and-foehn-into-the-analysis).

- Notebook 05 (local) adds `rel_humidity_2m_mean_pct` and `dew_point_2m_mean_c`, `sunshine_sum_min`, the 3-hour change of `pressure_station_qfe_mean_hpa` and `foehn_minutes` to the stratified comparison; each is kept or dropped from further analysis by its result, and the reason is recorded.

## 2026-12-15: analysis may read the weather layer directly (user)

[Why](../../personal/NOTES.md#2026-12-15-analysis-may-read-the-weather-layer-directly).

- Analysis code may read `data/processed/weather/` (`weather.OUT_DIR`) besides `data/processed/joined/`, e.g. to build rain windows over every hour; the model's features still come from the joined layer, and windows into the future (next hour) are analysis only unless a forecast source is added.

## 2026-12-15: reduced-service days stay in the baselines, scored with and without (user)

[Why](../../personal/NOTES.md#2026-12-15-reduced-service-days-stay-in-the-baselines-scored-with-and-without).

- The disruption flag of the analysis rules is renamed reduced service (`is_reduced_service_day` in the notebooks, same rule: `is_cancelled.mean() >= 0.10` per `operating_day`; extra journeys stay flagged on their own).
- Baselines: those rows stay in training and testing; neither the reduced-service flag nor the extra-journey flag is an input; metrics are reported on all rows and without the flagged rows (both flags, as in the analysis rules).

## 2026-12-15: weather method kept, 1,000 resamples for final numbers (user)

[Why](../../personal/NOTES.md#2026-12-15-weather-method-kept-1000-resamples-for-final-numbers).

- The method of [weather in depth](#2026-12-15-weather-in-depth-delays-about-twice-as-frequent-in-rain-hours) stays; final tables use 1,000 day resamples, checks keep fewer. Gust edges 50 and 70 km/h stay, compared once with MeteoSwiss's wind-warning levels (done: [weather by stop: Fluntern was enough for rain, Q5 closed](#2026-12-15-weather-by-stop-fluntern-was-enough-for-rain-q5-closed)).

## 2026-12-15: weather of the nearest station for each stop and value (user)

[Why](../../personal/NOTES.md#2026-12-15-weather-of-the-nearest-station-for-each-stop-and-value).

- Stop coordinates: dataset `service-point-v2` of opentransportdata.swiss, file `actual-date-swiss-service-point.csv` (`;`-separated, columns `number` = 7-digit stop code, `lv95East`, `lv95North`, `height`), joined on `stop_id`; 220 of 220 stops matched on 2026-12-15.
- Stations: MeteoSwiss `ogd-smn_meta_stations.csv` (LV95 coordinates, `station_height_masl`; Windows-1252) and `ogd-smn_meta_datainventory.csv` (per station and parameter `data_since`, `data_till`).
- Per stop and value group, the nearest station (LV95 distance) that measures the group's key parameter since the first train day with no `data_till`, and whose height is within 250 m of the stop's. Groups and key parameters: precipitation `rre150h0`, temperature and humidity `tre200h0` (humidity and dew point come from the same station; in the inventory of 2026-12-15 all 148 running stations with temperature also measure humidity), pressure `prestah0`, wind `fu3010h1`, sunshine and radiation `sre000h0`, snow `htoauths`, foehn `wcc006h0`, soil `tso010hs`. 28 stations on 2026-12-15 (SMA included); the join of 519 days takes about 21 s (one join per group, each limited to the day's hours and stations; 3 min without that limit).
- Height limit compared at 200, 250, 300, 350 m: 250 keeps SMA for central Zurich and drops LAE (+429 m), HAI (+307 m); the mean rain-station distance per row is about 6 km, the farthest 16.5 km.
- Code: `stops.py` (dataset `stops`: `download stops`, `stops --all`; output `data/processed/stops/service_points.parquet`; a height of 0, 16,116 points on 2026-12-15, becomes null = not recorded, so the height check is skipped for that stop); `stations.py` (`build` writes `data/processed/stations/stop_stations.parquet`: `stop_id`, `group`, `station`, `distance_km`, `height_diff_m`; `MAX_HEIGHT_DIFF_M = 250.0`); `weather.GROUPS` (group -> key parameter and its parameters, every parameter in one group); `joined.NearestStation` (pivot of the picks, joined on `stop_id`) and one join per group, columns `weather_station_<group>` (`joined.STATION_COLUMNS`) in place of `weather_station`; `has_weather` = any group has a value; the causes of missing weather are logged by the precipitation station.
- Command line: `join` and the automatic join use `NearestStation` (picks rebuilt on every join; when stops or the station list are missing, the automatic join is skipped with a warning and the `join` command stops with an error), `join --station X` uses `SingleStation`; `download weather` without `--station` downloads the two meta CSVs, builds the picks and fetches every station they name plus SMA (SMA only, with a warning, when trains or stops aren't cleaned yet); `download all` runs trains, stops, weather in that order.

## 2026-12-15: weather in depth: delays about twice as frequent in rain hours

[Why](../../personal/NOTES.md#2026-12-15-weather-in-depth-delays-about-twice-as-frequent-in-rain-hours).

- Method of `notebooks/04_weather_in_depth.ipynb` (local), chosen by Claude on the user's request to decide alone: labelled rows with weather, aggregated to (operating day, `weather_hour`, line, stop) counts; main sample without disruption rows (`is_extra_journey` or a day with `is_cancelled.mean() >= 0.10`).
- Strata: band of the Zurich hour (0-5, 5-7, 7-9, 9-16, 16-19, 19-24) × day type (Mon-Fri, Sat, Sun) × year-month of `operating_day` (`dt.truncate("1mo")`); a stratum counts with at least 2 weather hours on both sides (1 for the lag checks, the finest variant, and per line or station). Effect: delayed share of the level minus that of the reference in the same stratum, averaged with the level's rows as weights; ratio at the same weights.
- Intervals: 95% from resampling whole operating days (200 for the main tables and per line, 100 or 50 for the checks, 40 per station), seeds 0..n-1 over the days sorted by date (`unique()` alone has no fixed order, which made runs differ); outputs identical across two runs.
- Rain lags: a full hourly UTC grid over the joined layer's weather hours (hours without trains are missing there, so they stay null); the 3-hour rolling sum is rounded to 0.01 mm, because a rolling float sum can leave about 1e-17 after rain leaves the window.
- Light rain 2.12× (1.92-2.30), heavy 2.75× (2.32-3.17); per day line 1.83-2.61 (night lines 0.66-2.20 on 66-103 wet hours, no reading), per station 1.65-2.79. Q5 stays open: it needs stop coordinates and more stations' rain.

## 2026-12-15: disruption day from 10% cancelled rows (user)

[Why](../../personal/NOTES.md#2026-12-15-disruption-day-from-10-cancelled-rows).

- Disruption day: `is_cancelled.mean() >= 0.10` over all rows of an `operating_day`; `DISRUPTION_DAY_CANCEL_SHARE = 0.10` in notebook 03 (local). On data to 2026-12-13: 15 days, 13 of them Saturday or Sunday.
- Sets the cut-off left open in the disruption flag of the analysis rules below; the rule is otherwise unchanged (extra journeys or a disruption day).

## 2026-12-14: Altair for the notebook charts

[Why](../../personal/NOTES.md#2026-12-14-altair-for-the-notebook-charts).

- `uv add --group notebooks altair vl-convert-python`: altair 6.4.0 (pulls in narwhals 2.31.0) and vl-convert-python 1.9.0.post1 in `[dependency-groups] notebooks`; `uv.lock` gained only these three, nothing else changed. CI leaves the group out (`UV_NO_GROUP=notebooks`).
- vl-convert-python is what `Chart.save(... .png)` uses to render an image without a browser.
- Named in `CLAUDE.md` (`uv sync`) and `docs/guides/usage.md`.

## 2026-12-14: analysis rules for the exploration: Zurich hours, flags, group size, weather buckets (user)

[Why](../../personal/NOTES.md#2026-12-14-analysis-rules-for-the-exploration-zurich-hours-flags-group-size-weather-buckets).

- Rules for exploration tables and notebooks (step 5) over `data/processed/joined/`; the stored data and the label rules are unchanged.
- Hour of day: `arr_scheduled` (labelled rows; for all rows `coalesce(arr_scheduled, dep_scheduled)`, as the join does) converted with `.dt.convert_time_zone("Europe/Zurich")`, then `.dt.hour()`; stored times stay UTC.
- Weekday: `operating_day.dt.weekday()`.
- Per-line views group by `line` (not `line_id`, 8 to 308 ids per numbered line, 483 for "S") and leave out `line` in `{"S", "SN"}`; totals keep them.
- Disruption flag (analysis only; renamed reduced service on [2026-12-15](#2026-12-15-reduced-service-days-stay-in-the-baselines-scored-with-and-without-user)): rows with `is_extra_journey`, and days with a high cancelled share (2026-05-02/03, 05-31, 10-17/18 at 15-18.5% against a median of 1.4%; the exact cut-off is set when the flag is built: 10%, [set on 2026-12-15](#2026-12-15-disruption-day-from-10-cancelled-rows-user)); numbers shown with and without.
- Stations whose share of `arr_status == "REAL"` among stopped arrivals (`arr_scheduled.is_not_null() & ~is_cancelled & ~is_pass_through`) is under 50% are flagged in per-station views (on 2026-12-14: Rüti GL, Nidfurn-Haslen, Räterschen).
- Trusted group: at least 1,000 labelled rows and 30 distinct `operating_day`s; smaller groups shown, marked small; the later baseline falls back line × hour, then line, then overall.
- Rain (`precipitation_sum_mm` per hour): none `== 0`, light `(0, 2)`, heavy `>= 2`; check bins `== 0`, `(0, 0.5)`, `[0.5, 2)`, `[2, 5)`, `>= 5`; the model gets the raw value.
- Temperature (`air_temp_2m_mean_c`): bins `floor(t / 5) * 5`; a bin with under about 100 distinct `weather_hour`s is weak; extreme bins report their distinct days; the model gets the raw value.
- `.claude/agents/explore-data.md` applies these rules unless a question asks otherwise; notebook `notebooks/03_explore_delays.ipynb` (local, git-ignored) builds them, with the disruption-day cut-off as a parameter (`DISRUPTION_DAY_CANCEL_SHARE`).

## 2026-12-14: project agent explore-data for data questions (user)

[Why](../../personal/NOTES.md#2026-12-14-project-agent-explore-data-for-data-questions).

- `.claude/agents/explore-data.md`: a project agent (tools Read, Grep, Glob, Bash), read-only over `data/processed/joined/*.parquet` only (since 2026-12-15 also `data/processed/weather/`: [analysis may read the weather layer directly](#2026-12-15-analysis-may-read-the-weather-layer-directly-user)), with Polars lazy scans (`pl.scan_parquet`, aggregate before `.collect()`) or DuckDB, both already dependencies; never runs `download`, clean or `join`, never uses the network, scripts in a `mktemp -d` folder.
- Column meanings from the module docstrings and `docs/reference/`, label rules from this log and the notes; a data choice not settled here (threshold, filter, time zone of "hour of day", weather buckets) is shown under each option and listed as an open question.
- Report: answer, table with group sizes, the exact query, the data's date range, caveats, open questions; findings for `personal/NOTES.md` are proposed, never written by the agent.
- Listed in `CLAUDE.md` and the overview's folder map. A project agent, not a global one: it needs this project's data layers and rules.

## 2026-12-14: every personal skill run on the project (user)

[Why](../../personal/NOTES.md#2026-12-14-every-personal-skill-run-on-the-project).

- Branch `chore/skills-refresh`, one commit per skill; not merged (the user merges).
- init-project (refresh): `.gitignore`, `AGENTS.md`, `CLAUDE.md`, `.claude/context/overview.md` and the decision log checked against the code; every name in the overview's module table exists in its module; nothing else needed changing.
- language-practices: rules split by the skill's definition: "Writing code" (idioms, classes, context managers, type hints, PEP 20) moved from `python-practice.md` to `python.md` as "Writing Python", followed by "This project"; `python-practice.md` is now how to work (dependencies, uv, changing a quality gate, the guide) and loads only for `pyproject.toml`, `uv.lock`, `.pre-commit-config.yaml` and the CI workflow; its guide duty applies when the guide exists in this clone, with the item states applied, rejected (with the reason) or not chosen this round. No new web research: the guide's sources were read on 2026-12-09.

## 2026-12-09: one command per workflow, poe tasks (user)

[Why](../../personal/NOTES.md#2026-12-09-one-command-per-workflow-poe-tasks).

- Dev dependency `poethepoet` (0.49.0); tasks in `[tool.poe.tasks]` of `pyproject.toml`, run with `uv run poe <task>`: `check` (ruff check, ruff format --check, pyright, markdownlint, pytest --cov: the CI list, read-only), `mutation` (pytest -q, mutmut run, mutmut results), `fix` (ruff format, markdownlint hook). Every sequence sets `default_item_type = "cmd"`, so each string is a shell-free command, not a reference to another task.
- Read-only Markdown check for `check`: a second entry of the markdownlint-cli2 hook in `.pre-commit-config.yaml`, `alias: markdownlint-check`, no `--fix`, `stages: [manual]`, so commits never run it and `pre-commit run markdownlint-check --hook-stage manual --all-files` reports without changing files (tried: 3 errors reported, file unchanged, exit 1). Only the commit hook (and `poe fix`, which runs it) keeps `--fix`. Reason: the project rules allow read-only checks at any time but auto-fixers only before pushing.
- A sequence stops at the first failing step (tried: `Sequence aborted after failed subtask`, exit 1). `fix` uses `ignore_fail = "return_non_zero"`: both formatters run, the task still fails if one did, and pre-commit counts a file markdownlint changed as a failure. mutmut 3.10 exits 1 only when its own setup or clean test run fails, not for surviving mutants, so `mutmut results` always runs after a finished run.
- No PyCharm run configurations (`.run/`): the user wants the commands through uv only, the same in any terminal or editor. CI runs `uv run poe check` as one step after `uv sync --locked` and the pre-commit cache (user's choice, so the list of checks is kept in one place); in the log, poe's `Poe => <command>` line heads each check's output. Before, CI had one step per check and markdownlint ran with `--fix --show-diff-on-failure`; now it uses the read-only `markdownlint-check` hook like the local task, so a problem lists the errors instead of a diff.

## 2026-12-09: short README, guides in docs/guides (user)

[Why](../../personal/NOTES.md#2026-12-09-short-readme-guides-in-docsguides).

- `README.md` is the front page only: title, CI badge, one-line description, status table, a simple Mermaid flow, three steps, quick start with a command table, data sources with licence and attribution, development in brief, licence. Its details moved, unchanged in substance, to `docs/guides/usage.md` (installation, data layers with the full Mermaid diagram, download and clean options, clean, join, output and logging, API key) and `docs/guides/development.md` (hooks, checks, tests and coverage, mutation testing, layout).
- `docs/` now has two parts (user's choice): guides about this project (`docs/guides/`) and reference without project-code references (`docs/reference/`: `data/`, `api/`, `file-formats/`). Index `docs/README.md` as tables. The CI workflow comment points to the development guide. The layout in the development guide leaves out `personal/` (not part of the public project; only the commit guard mentions it). The README command table uses `uv run`, as every example does.
- Reference pages refreshed for reading: each reference page starts with an "At a glance" table built from its own content, and the official source links moved to a "Sources" section at the end. Outdated parts fixed: the Python example in `docs/reference/api/opentransportdata-downloads.md` read the file name from `name` (a per-language object) and now uses `identifier`; `docs/reference/api/gtfs-realtime.md` notes that the 2026 timetable year ends on 12.12.2026.
- The reference folders are grouped under `docs/reference/` so the two parts show in the folder tree, and `files/` is renamed `file-formats/` (user's choice). The markdownlint config stays at the root as `.markdownlint-cli2.yaml`, where the CLI, the hook and editor extensions find it (user asked whether to hide it; moving it into `pyproject.toml` with `--configPointer` works but breaks editor support).

## 2026-12-09: common Python practice applied (user)

[Why](../../personal/NOTES.md#2026-12-09-common-python-practice-applied).

- Ruff `select` adds `SIM`, `C4`, `PIE`, `FURB`, `RUF`, `PTH`, `PT`, `DTZ`, `ISC`, `A`, `LOG`, `G`; not selected after measuring: `TC`, `ARG`, `FBT`, `TRY`, `EM`, `PL`, `S`, `N`. Findings fixed by hand: 51 `assert a and b` split (PT018), `common.exclusive_lock` uses `Path.open`, `download --to` default uses `datetime.now().astimezone().date()` (same local date as `date.today()`, now explicit), a `pytest.raises` with `match=`, small test simplifications.
- Constant column lists and categories are tuples: `trains.KEY_COLUMNS`, `LABEL_COLUMNS`, `FLAG_COLUMNS`, `OUTPUT_COLUMNS`, `OPTIONAL_COLUMNS`, `BOOL_COLUMNS`, `TIME_COLUMNS`, `SBAHN_CATEGORIES`, `joined.KEY_COLUMNS`, `PARAMETER_COLUMNS`, `weather.EXPECTED_HEADER` (compared as `tuple(raw.columns)`). Not annotated `Final`: it would have to go on every constant to be consistent, and tuples already cannot be changed.
- pyright `reportMissingTypeArgument = "error"` on top of standard mode; fixed: `download._plain_text`, `download.daily_files_from_ckan` (`dict[str, Any]`), `pipeline._download_days` (`Future[Path | None]`), `test_cli.FakePipeline.calls`.
- `common.logger` right after the imports, as in every other module (it sat between two constants).
- `pyproject.toml`: `readme = "README.md"`, `license = "MIT"`, `license-files = ["LICENSE"]` (user's choice: MIT), `[project.urls] Repository`. `LICENSE` with the MIT text, copyright 2026 Simone Maccario.
- jupyter moved from `dev` to a `notebooks` dependency group, `[tool.uv] default-groups = ["dev", "notebooks"]`; CI sets `UV_NO_GROUP: notebooks` for the whole job (a `--no-group` flag on `uv sync` alone is undone by the next `uv run`, which syncs the default groups again). Relocked from the previous `uv.lock`, so no version changed.
- pytest strict in `[tool.pytest.ini_options]`: `addopts = ["-ra"]`, `strict = true` (pytest 9: strict config, markers, xfail, parametrize ids), `filterwarnings = ["error"]` (the suite already passed with `-W error`).
- `.claude/rules/python-practice.md`: the practices as a rule for Claude (idioms, uv workflow, measured quality gates), and the duty to keep `personal/python-practices/` current.
- Full type hints in `src/` (the rule says so): `RangeReader.__init__` and `_Ingester.__init__` got `-> None`, `RangeReader.readinto(buffer: Buffer)` writes through `memoryview(buffer).cast("B")`.
- `.claude/rules/python.md` split: the test conventions moved to `.claude/rules/python-tests.md` (`paths: tests/**/*.py`), so editing `src/` no longer loads them; `python.md` keeps the conventions for all Python code and still loads for tests; it repeats the two test duties that start in `src/` (a test for every new code path, warnings fail the tests).
- No code points to `personal/` (rule in `python.md`): the six pointers in `trains.py` (module docstring twice, `add_delay_label`), `joined.py` (module docstring, `DEFAULT_STATION`) and `test_trains.py` now state the reason itself, taken from the matching NOTES entries.

## 2026-12-09: personal folder, out of git (user)

[Why](../../personal/NOTES.md#2026-12-09-personal-files-out-of-git-history-rewritten).

- `/personal/` in `.gitignore`: `personal/NOTES.md`, `personal/ROADMAP.md`, `personal/python-practices/`. Their relative links to the project start with `../`.
- History: `git filter-repo --invert-paths --path NOTES.md --path ROADMAP.md` on a mirror clone, every branch force-pushed, local reflog expired and garbage collected; the local tag `backup/linear-history` was rewritten too. Backup of the old history (all 20 branches as they were): `personal/backup/history-before-2026-12-09.bundle`, rebuilt from the old commits GitHub still served by id (the first bundle, written outside the project, was lost). The old target of the local tag is not in it.
- The `no-data-files` hook also refuses files under `personal/` (`files: ^(data|personal)/`), so a `git add -f` cannot slip one in.
- The markdownlint hook only sees tracked files, so files in `personal/` are no longer linted by the hook or CI.

## 2026-12-08: shorter result for long runs (user)

[Why](../../personal/NOTES.md#2026-12-08-shorter-result-for-long-runs-still-on-stdout).

- `common.print_table(df, checks=())`: no shape line (`tbl_hide_dataframe_shape`); above `common.FULL_TABLE_ROWS` (20) rows and with `checks`, only rows where a check column is > 0, after `<n> rows, only the <k> with <a> or <b> above 0:`, or the single line `<n> rows, none with ... above 0`. Without `checks` always in full.
- Check columns per module, `SUMMARY_CHECKS` (also in the `common.DatasetModule` Protocol): `trains` `clock_change_rows`, `implausible_delays`; `weather` `missing_hours`; `joined` `without_time`, `weather_missing`. Tests check they are columns of each `summary`.
- `cli._log_written`: `wrote <path>` at DEBUG instead of stdout, in `_clean`, `_print_report` and `join`. `join` now also echoes `joined: <n> days in <dir>`.

## 2026-12-08: mutation testing setup (user)

[Why](../../personal/NOTES.md#2026-12-08-mutation-testing-in-the-project-run-by-hand).

- mutmut 3.10 as a dev dependency; `[tool.mutmut]`: `source_paths = ["src/swiss_train_delays/"]`, `pytest_add_cli_args_test_selection = ["tests/"]` (the 3.10 names; `paths_to_mutate` / `tests_dir` are deprecated), `pytest_add_cli_args = ["-p", "no:cacheprovider", "-q"]`, `process_isolation = "forkserver"` (with the default `fork`, workers forked after Polars ran inherit a broken thread pool and spin until mutmut's CPU limit: exit code -24, SIGXCPU, shown as timeout; 1,296 of 2,034 in the user's first run. Changing `process_isolation` doesn't reset cached verdicts: delete `mutants/` before the next full run). `mutants/` git-ignored. Not in CI, pre-commit or pre-push. The user runs it; the first run (in a copy of the project, before the setup) and the user's three runs in the project (fork, forkserver, forkserver with the new tests) are described in the next entry.

## 2026-12-08: test audit

[Why](../../personal/NOTES.md#2026-12-08-test-audit-two-gaps-fixed-tests-checked-against-deliberate-bugs).

- `pipeline.fetch_weather` catches `NETWORK_ERRORS` from `download.station_files` (missing: `ogd-smn_<station>_h_*.csv`) and per file from `download_if_changed` (missing: the file name), with a WARNING each; `LocalWriteError` still stops the run. `download.station_files` turns an answer that isn't JSON or lacks `assets`/`href` into `DownloadError`, and a 404 into `download.UnknownStation` (a `ValueError`, not caught by the pipeline), which `cli._check_station` turns into exit code 2 before the lock is taken and before any download (one extra request; a station list that can't be fetched there is ignored, the weather download reports it).
- `download.list_daily_files`: with a key, a CKAN failure (`httpx.HTTPError`, `DownloadError`, `ValueError`, `KeyError`, `TypeError`) logs a WARNING (no key in it) and falls back to the dataset page; so does an answer that lists no daily file (e.g. a changed format that no name matches any more).
- Mutation testing (mutmut 3.10.0, 1,992 mutants, ~50 min, 8 processes): 61 survived. Harmless and left: header-name case (`Range`, `Content-Range`, `Authorization`), equivalent `split`/`rsplit` variants on `bytes a-b/total`, the `.part` suffix, `BufferedReader` size, `member.read` chunk size, the bs4 parser argument, the unreachable `isinstance(href, str)` branch, `http_client.client()` (tests always replace `_client`; now tested, see below). The 36 "no tests" mutants are all in `cli._add_clean_command`, which runs at import, before mutmut tracks.
- The user's first run (2,034 mutants, fork, so the Polars code timed out falsely): 39 survived, 2 suspicious (both caught with forkserver). New tests: `RangeReader.readinto` with no `Content-Range` header at all (not just empty), a CKAN `name` empty in every language falls back to `identifier`, the CKAN fallback warning carries the reason, `http_client.client()` builds one shared client.
- The user's clean run with forkserver (2,034 mutants, 1 min 25 s): 1,747 caught, 249 survived, 2 timeouts, 36 no tests. New tests for 141 of them: the row order of the cleaned trains (day, journey, scheduled arrival else departure, then departure, stop code, raw BPUIC, rows without time last) and of the cleaned weather (station, hour); a bus with an S-Bahn category is dropped; empty flags are false; old files without SLOID get the same column types; the weather summary's columns and order; full error messages (`find_files`, missing weather station with folder and hint, `--station` rule, duplicate weather hours); join validation (`m:1`) on duplicate weather rows; errors on stderr; one train CSV staged first by the CLI; `print_table` shows every row and long names; the temporary folder of `write_parquet` sits next to the output; `_remove_dir` asks rmtree to ignore errors; `new_client` settings; `hourly_files` keeps the URL and skips other stations' files; the pipeline passes the station and URL on, keeps weather CSVs (also with ingest `end`), keeps raw train CSVs with `--keep-raw`, treats a CSV or staged copy as done without ingest, reports a not-archived day when the dataset page is down, and logs the exact warning and debug messages.
- Left: 2 real timeouts (`archive_day` with another `iter` sentinel reads forever; a timeout counts as caught) and 108 harmless survivors (249 - 141): case-only changes of file names (`TRAINS`, `.ETAG`, `.PARQUET`), which survive only on macOS's case-insensitive disk (CI on Linux would catch them); HTTP header case; Polars options with the same effect here (`strptime` without format infers day-first, `"utc"`, `extract` group 1 default, `infer_schema=None`, utf8 and windows-1252 on ASCII files, `total_seconds(fractional=False)` on whole-second times, `semi` vs inner join on unique keys, `maintain_order` of the join and `unique` on small data, `_priority` 1 vs 2); messages of unreachable errors (the staged branch of `trains.ingest_all` after its own check); debug-message details (the list of chosen weather files); sizes and timings (thread pool, queue window, `pool.shutdown` options, `_remove_dir` attempts, table width, `BufferedReader` and `member.read` sizes, the 1e6 divisor); the `>` vs `>=` in the waiting/gap log (a row in the station's last published hour always finds weather); defaults no caller uses (`fetch_weather(force=...)`); `report.skipped =` vs `+=` on a fresh report; weather summary station order inside one file (`group_by` happens to give it sorted on small data).
- The user's third run, with these tests (2,034 mutants): 1,884 caught, 112 survived, 2 timeouts, 36 no tests. 4 survivors were the row order of `trains.clean` (operating day, journey), which the new order test catches: the `cleaned` fixture in `tests/test_trains.py` was module-scoped, so `clean` ran only in the first test that used it, and mutmut, which runs only the tests that ran a function, never ran the other tests against `clean`'s mutants. The fixture is now per test (the sample cleans in milliseconds); the 4 are caught, so 108 harmless survivors remain.
- Test changes: `test_cli.plain_text` strips colour codes and the error box (Typer colours its output when `GITHUB_ACTIONS` is set, so a message check passed locally and failed in CI; reproduce with `GITHUB_ACTIONS=true uv run pytest`), `tests/conftest.downloads_not_stopped` (autouse), `FakeTrainSource.page_urls` and `.url(day)`, bad-argument tests with messages and ids, the CLI lock tests pass `--to` (no dependency on today's date), new corner cases in every test file.

## 2026-12-08: automatic join, has_weather, full rebuild (user)

[Why](../../personal/NOTES.md#2026-12-08-join-automatically-rebuild-everything-keep-all-layers).

- `cli._join_after(out_dir)` runs `joined.join_all` with the default rule after `download` (only if a report wrote files), `all`, `trains` and `weather`; `--no-join` (`cli.NoJoin`) skips it. A missing input (`joined.MissingInput`, a `FileNotFoundError` raised by `join_all` before anything is written: no cleaned trains, no weather, or no weather of a station the rule lists) logs `join skipped: ...` as a WARNING there and the command still succeeds; any other error, also a file error during the join, stops the command. The `join` command fails with exit code 2 on `MissingInput` and on the `ValueError` `join_day` raises when a rule gives rows a station without weather. The automatic join always uses `joined.DEFAULT_STATION`.
- `has_weather`: `any_horizontal(parameters.is_not_null())` in `hourly_weather` (an hour with every value empty is no weather), `fill_null(False)` after the left join; placed after `weather_hour`. `summary` counts from it.
- `joined._log_days_without_weather`: per written day, INFO by cause, using each station's last hour with weather (`_last_hours`): `<day>: N rows wait for weather not published yet` (after that hour), `<day>: N rows have no weather for their hour (a gap)` (at or before it, e.g. a gap or before the history starts), `<day>: N rows have no weather station` (a rule left the station null).
- No incremental join: every run rebuilds all days (~8 s for 510).

## 2026-12-08: weather join (user, ROADMAP step 4)

[Why](../../personal/NOTES.md#2026-12-08-weather-join-with-one-station-in-polars).

- `joined.py`: `weather_hour = coalesce(arr_scheduled, dep_scheduled).dt.truncate("1h")` (UTC); the weather hours are whole hours, so `interval_start <= t < interval_end` is the equality `weather_hour = interval_start`. Left join on (`weather_station`, `weather_hour`) with `validate="m:1"` and `maintain_order="left"`: every train row once, in order.
- `StationRule` (Protocol: `stations`, `assign` adds `weather_station`); `SingleStation("SMA")` is option A. Option B would be a rule plus a weather step that builds a pseudo-station from several stations; option C a rule with a stop->station table (needs stop coordinates, a new source). `tests/test_joined.py` has a per-stop rule to prove the join takes any rule.
- `hourly_weather` reads every `<station>_h_<period>.parquet`; where two files cover the same hour, the `recent` file wins (`_priority`, then `unique(keep="first")`). It keeps every station that has weather, not only the rule's `stations`: a rule may assign a default station it forgets to list. A station without any weather is a `FileNotFoundError` (CLI: exit code 2), checked for the rule's `stations` before anything is written and, per day, for every station `assign` actually gave a row (otherwise those rows would silently get empty weather). A row the rule leaves without a station (null, e.g. option C for a stop missing from its table) gets empty weather and counts under `weather_missing`.
- `swiss-train-delays join [--station] [--out-dir]`: reads `<out-dir>/trains` and `<out-dir>/weather`, writes `<out-dir>/joined`, under the default run lock (`data/raw/.run.lock`, as download and clean with the default `--raw-dir`; runs with another `--raw-dir` don't block it, which is harmless because each file is replaced in one step); rebuilds every day (~8 s for 510 days) and removes joined days whose train day is gone. Not part of `download` or `all` (yet).
- `joined.summary`: per day `rows`, `with_weather`, `without_time`, `weather_missing`, `stations`.

## 2026-12-08: open questions 1 and 2 closed, join time, no automatic update (user)

[Why](../../personal/NOTES.md#2026-12-08-stop-key-and-forecast-times-open-questions-1-and-2-closed).

- Checked with DuckDB over `data/staged/trains/*.parquet` (all train rows) and `data/processed/trains/*.parquet`: `BPUIC` always matches `^[0-9]{7}$`; `AN_PROGNOSE` / `AB_PROGNOSE` never lack the seconds. No code change: `trains.normalise_stop_id` and the strict `ACTUAL_FORMAT` stay.
- Weather join (step 4, not built yet): the key is `coalesce(arr_scheduled, dep_scheduled)`, joined with `interval_start <= t < interval_end` ([why](../../personal/NOTES.md#2026-12-08-train-time-for-the-weather-join)).
- No `--if-older-than` option or scheduler ([why](../../personal/NOTES.md#2026-12-08-no-automatic-update-yet)).
- Found while checking (not a decision): in DuckDB 2.x a relation from `con.sql(...)` has no `fetchone()` any more; use `con.execute(...).fetchall()` / `.fetchone()`. `duckdb` is still a dependency without use in `src/` (kept for step 4).

## 2026-12-03: --from defaults to the first v2 day (user)

[Why](../../personal/NOTES.md#2026-12-03---from-defaults-to-the-first-v2-day).

- `download.FIRST_V2_DAY = date(2025, 7, 13)` (the first day of IstDaten v2, a fact of the source, so next to the archive URLs); `cli.DEFAULT_FROM` is it as a datetime (module level: ruff B008, and the command function `download` hides the module name inside `cli.py`, so the constant is imported by name). The date is in the help text with `show_default=False`, because Typer would print a custom default in parentheses or with `00:00:00`.
- Weather without `--from` starts at 2025, so the history decade 2020-2029 is fetched.

## 2026-12-02: debug messages with --verbose (user)

[Why](../../personal/NOTES.md#2026-12-02-debug-messages-with---verbose).

- `cli._setup_logging` takes `-v/--verbose` (a callback option, so it goes before the command): the `swiss_train_delays` logger (`cli.PACKAGE_LOGGER`) at DEBUG instead of INFO, and each line names its module. Other libraries stay at WARNING (httpx would log every range request).
- DEBUG messages: `pipeline` (days already done and to do, cleaning again from staged, raw CSV already there, the dataset page's day range, a month not archived yet (once per month, more often when days of that month download in parallel), the source of each day, a day not in its archive, cleaning time per file, raw file deleted, the station's files, unchanged weather files), `download` (listing via CKAN or the page, never the key; size of a day in the ZIP; unchanged by ETag), `common` (run lock held).
- Tests: the `debug_logs` fixture and `samples.debug_messages`; the autouse `package_log_level` fixture resets the package logger after each test (`-v` and `debug_logs` change it).

## 2026-12-02: Python 3.14 (user)

[Why](../../personal/NOTES.md#2026-12-02-python-314).

- `.python-version` 3.14, `requires-python = ">=3.14"`, ruff `target-version = "py314"`, pyright `pythonVersion = "3.14"`; `uv.lock` re-resolved (wheels for older Pythons dropped). Ruff UP037: the quoted return annotation of `http_client.RangeReader.open` unquoted (PEP 649/749 evaluates annotations lazily). Tests, pyright and coverage unchanged; the suite was also run on 3.15.2 (103 passed).
- Python 3.14 brings nothing for this project's logging (its only logging change is a context manager for `QueueListener`, unused here).
- Fixed on the way: `common.write_parquet` could leave its hidden temporary folder behind after a failed write, because Polars' writer threads were still writing into it while `rmtree` ran (the flaky `test_write_parquet_leaves_no_truncated_file_on_failure`, more frequent on 3.14). `common._remove_dir` tries again until the folder is gone (at most 1 s), then gives up with a WARNING (`common.logger`). Before: 1 failure in 40 runs; after: none in 140. Both paths are tested.

## 2026-12-02: test readability and coverage (user)

[Why](../../personal/NOTES.md#2026-12-02-test-readability-and-coverage).

- Shared test code: `tests/samples.py` (paths, days, `write_train_day`, `names`, `warning_messages`), `tests/fakes.py` (`Dirs`, `FakeTrainSource`), fixtures `dirs` and `train_source` in `conftest.py`; `tests/fixtures/README.md` lists what each test journey covers. Concurrency tests use events and a barrier, no `sleep`.
- New tests for the paths the coverage report showed untested (archive errors, `station_files`, no ETag, range checks, CLI `download weather` / `all`, lock error, weather `--force`, March clock change, forecast time without seconds).
- pytest-cov 7.1 (coverage 7.18) as a dev dependency; `[tool.coverage]` in `pyproject.toml`: source `swiss_train_delays`, branch coverage, `fail_under = 90`. Not in pytest's `addopts`, so running a subset of the tests never fails on coverage; CI runs `pytest --cov`. Coverage on 2026-12-02: 98%. Left uncovered on purpose: `__main__.py`, `cli.main`, the Windows no-lock path in `common.exclusive_lock`, `http_client.client()` creating the client (tests replace it), the `isinstance(href, str)` skip in `download.daily_files_from_page`.

## 2026-12-02: type check with pyright (user)

[Why](../../personal/NOTES.md#2026-12-02-type-check-with-pyright).

- pyright 1.1.414 as a dev dependency; `[tool.pyright]` in `pyproject.toml`: `src` and `tests`, Python 3.12 (3.14 since the move below), `typeCheckingMode = "standard"`. CI step "Type check" (`uv run pyright`) after the format check; not in pre-commit.
- Fixed to reach 0 errors: `download.daily_files_from_page` skips a non-string `href`; `trains.is_staged_day` (a bool) instead of passing `STAGED_FILE.match` to `find_files`; a `None` check in `tests/test_settings.py`.

## 2026-12-02: code readability (user)

[Why](../../personal/NOTES.md#2026-12-02-code-readability).

- `http_client.py` split out of `download.py`: the shared client, `retrying` (with `before_sleep_log` at WARNING), `fetch_*`, `save_chunks`, `download_file`, `RangeReader`, `DownloadError`, `LocalWriteError`, `stop_downloads`. Named `http_client` so it can't be mistaken for the standard library's `http`. Its tests are in `tests/test_http_client.py`; the fake server and the `server` fixture moved to `tests/conftest.py`.
- `pipeline.fetch_trains` split into `_train_day_done`, `_clean_from_staged`, `_ingest_raw_already_there`, `_day_fetcher`, `_download_days`; `fetch_trains` / `fetch_weather` options keyword-only; `cli._print_report` prints a report.
- `Report.missing` holds only names: days (`2026-11-24`) or weather files (`ogd-smn_<station>_h_*.csv` when a station has none, with a warning).
- `trains.py` and `weather.py`: helpers before the code that uses them; `trains.OUTPUT_COLUMNS` (from `KEY_COLUMNS`, `COLUMNS`, `LABEL_COLUMNS`, `FLAG_COLUMNS`) is the one output column list (checked: 2025-10-26 and 2026-11-24 rebuild identically); decision dates removed from code comments; British spelling.
- `common.DatasetModule` (`typing.Protocol`, parameters positional-only because `trains` and `weather` name the first one differently) types `cli.DATASETS`; pyright accepts it. `cli.Dataset` and `cli.IngestMode` are written out as `StrEnum` classes (built from a dict before, which pyright couldn't use as a type); `tests/test_cli.py` checks they match `DATASETS` and `pipeline.INGEST_MODES`.
- Types: `_Ingester(report: Report)`, `http_client.fetch_json -> dict[str, Any]`, a typed callable in `save_chunks`.
- Fixed: with `--ingest end` the files cleaned at the end were added after `report.written` was sorted.

## 2026-12-02: archive first for train days (user)

[Why](../../personal/NOTES.md#2026-12-02-train-days-from-the-archive-first).

- `pipeline.fetch_trains` tries `download.archive_day` first and `download.download_day` (dataset page) only when the month isn't archived, the day isn't in the ZIP, or the archive can't be read; not after a stop (`http_client.stop_downloads`). Measured: archive day ~2.2 s / ~50 MB, page day ~15 s / ~660 MB.
- `download.NotArchived` (subclass of `DownloadError`, HTTP 404) marks a month without ZIP; the month is kept in a set and asked only once per run.
- `tests/conftest.py` `no_network`: every test's shared client gets a transport that raises `RuntimeError`. One pipeline test had reached the real archive server.

## 2026-12-02: logging for progress and warnings (user)

[Why](../../personal/NOTES.md#2026-12-02-logging-for-progress-and-warnings).

- `pipeline.py`: `logger = logging.getLogger(__name__)`; each download at INFO, a day not available or the dataset page down at WARNING. Library modules never configure logging.
- `cli._setup_logging` (Typer callback): `basicConfig` to stderr at WARNING, format `%(asctime)s %(levelname)s %(message)s`, `datefmt="%H:%M:%S"`; the `swiss_train_delays` logger at INFO. httpx logs every request at INFO (one line per 8 MB range request), so other libraries stay at WARNING.
- Stays printed on stdout: `common.print_table`, the final count line ("wrote ..." too until 2026-12-08, now at DEBUG via `cli._log_written`). `cli._fail` keeps `typer.echo(err=True)` and exit code 2.

## 2026-12-02: pydantic-settings for .env (user)

[Why](../../personal/NOTES.md#2026-12-02-env-read-with-pydantic-settings).

- `settings.Settings` (pydantic-settings 2.16, brings python-dotenv) replaces `common.load_env_file` and the CLI callback that ran it. `env_file=".env"`, `extra="ignore"`; `otd_ckan_key: SecretStr | None`.
- An empty value means no key through a `field_validator`, not `env_ignore_empty`: that option would let `.env` win over an empty shell variable.
- Alternatives considered (PyPI downloads last month): python-dotenv alone (~781 M, no typing, no hidden secret), `uv run --env-file` (must be passed on every run); pydantic-settings ~525 M.

## 2026-12-01: deterministic row order

[Why](../../personal/NOTES.md#2026-12-01-staged-layer-built-for-the-whole-history-checked).

- `trains.clean` sorts by operating day, journey, scheduled time, then `dep_scheduled`, `stop_id`, `bpuic_raw`, all `nulls_last=True` (rows without a scheduled time, in clock-change hours, end their journey).

## 2026-12-01: one download run at a time

[Why](../../personal/NOTES.md#2026-12-01-only-one-download-at-a-time).

- `download` and the clean commands hold `common.exclusive_lock` on `<raw-dir>/.run.lock` (`fcntl.flock`, `LOCK_EX | LOCK_NB`, released by the OS when the process ends). fcntl is Unix-only and imported inside the function: on Windows runs aren't locked.

## 2026-12-01: Typer for the command line (user)

[Why](../../personal/NOTES.md#2026-12-01-typer-instead-of-argparse).

- Typer 0.29 (bundles its Click core, brings rich and pydantic) instead of argparse; options as `Annotated[..., typer.Option(...)]`; tests use `typer.testing.CliRunner`.
- `pretty_exceptions_show_locals=False`, so an error never prints local variables such as the API key.

## 2026-12-01: console script (user)

[Why](../../personal/NOTES.md#2026-12-01-swiss-train-delays-command).

- `[project.scripts] swiss-train-delays = "swiss_train_delays.cli:main"`; `__main__.py` stays for `python -m swiss_train_delays`.

## 2026-12-01: .env for the API key (user)

[Why](../../personal/NOTES.md#2026-12-01-api-key-from-a-local-env).

- A local `.env` (git-ignored) holds `OTD_CKAN_KEY`, documented in `.env.example`; shell variables win. First read by `common.load_env_file`, replaced on 2026-12-02 by pydantic-settings (above).

## 2026-12-01: HTTP libraries and parallel downloads (user)

[Why](../../personal/NOTES.md#2026-12-01-faster-simpler-downloads-with-httpx).

- `httpx` (one shared client), `tenacity` (retries: network errors, 429, 5xx; `wait_exponential_jitter`) and `beautifulsoup4` (links on the dataset page) replace urllib, the own retry loop and a regex. PyPI downloads last month: httpx ~835 M, tenacity ~423 M, beautifulsoup4 ~322 M.
- `--workers` threads (default 4) download, the main thread cleans one day at a time; a sliding window keeps at most `workers` downloads in flight.
- `common.write_parquet` writes into a hidden temporary folder and moves the file into place: Polars' writer threads can create the file after a failure is raised.

## 2026-12-01: staged train layer (user)

[Why](../../personal/NOTES.md#2026-12-01-compact-staged-layer-for-trains).

- `data/staged/trains/<day>.parquet`: every train row (`PRODUKT_ID = Zug`), every column as text, zstd (~2 MB per day). `trains.ingest` reads it; `trains --all` rebuilds every staged day.

## 2026-12-01: raw train CSVs deleted by default (user)

[Why](../../personal/NOTES.md#2026-12-01-raw-train-csvs-deleted-by-default).

- `pipeline.fetch_trains(keep_raw=False)`; `--keep-raw` opts out (replaces the opt-in `--delete-raw`). Also deletes CSVs already in `data/raw/trains/` once their Parquet exists.

## 2026-11-30: optional SLOID column

[Why](../../personal/NOTES.md#2026-11-30-older-files-without-sloid-column).

- `trains.read_istdaten` adds the columns in `OPTIONAL_COLUMNS` (`SLOID`, missing before 2025-10-13) as empty strings.

## 2026-11-30: download pipeline (ROADMAP step 3)

[Why](../../personal/NOTES.md#2026-11-30-download-pipeline).

- `download.py` (network) and `pipeline.py` (download, then ingest) are separate from the dataset modules.
- Archive days by HTTP range requests (`http_client.RangeReader`), one day per call; daily files listed from the dataset page or, with `OTD_CKAN_KEY`, the CKAN API. Order changed on 2026-12-02 (archive first, above).
- `--ingest each` (default), `end`, `none`.
- Weather: STAC asset list, `recent` plus the history decades covering `--from`; ETag kept in `<file>.etag` for conditional downloads.
- User-Agent `open-data-downloader/1.0`: no personal or project details sent.

## 2026-11-29: label rules (user, option A for all three)

[Why](../../personal/NOTES.md#2026-11-29-label-rules).

- Clock-change hours: `local_to_utc` with `ambiguous="null"`, `non_existent="null"`; flag `has_clock_change_time`, no label.
- Implausible delays: no label outside `DELAY_RANGE_MIN = (-15, 360)` minutes (lower limit -10 at first); flag `is_implausible_delay`.
- Pass-through stops: no label; flag `is_pass_through`.

## 2026-11-29: roadmap (user)

- `personal/ROADMAP.md` (git-ignored since 2026-12-09) holds the planned steps, their order, reasons and status.

## 2026-11-29: raw files per dataset (user)

[Why](../../personal/NOTES.md#2026-11-29-raw-files-per-dataset).

- `data/raw/trains/`, `data/raw/weather/`, mirroring `data/processed/<dataset>/`. `--raw-dir` is the root; `--all` / `all` look in `<raw-dir>/<dataset>/`.

## 2026-11-29: one module per dataset, one command (user)

[Why](../../personal/NOTES.md#2026-11-29-same-structure-for-both-datasets).

- `ingest.py` renamed to `trains.py` (tests `test_trains.py`, fixture `trains_sample.csv`); shared code in `common.py`; dataset constants stay in their module.
- One command with subcommands in `cli.py`; datasets registered in `cli.DATASETS`.
- Output per dataset: `data/processed/trains/<day>.parquet`, `data/processed/weather/<station>_h_<period>.parquet`, readable with one glob.

## 2026-11-29: weather to Parquet (user)

[Why](../../personal/NOTES.md#2026-11-29-weather-to-parquet).

- All columns read as strings and cast explicitly; English names with the unit as suffix (`weather.PARAMETERS`); all 34 parameters kept, also those empty at SMA.
- The UTC stamp is the end of the hour: `interval_start` = stamp - 1 h, `interval_end` = stamp; a train time t joins the row with `interval_start <= t < interval_end`.
- Read eagerly (`pl.read_csv`, Windows-1252): ~1 MB per station and year, and Polars' lazy CSV reader only supports UTF-8.

## 2026-11-26: Markdown style (user)

[Why](../../personal/NOTES.md#2026-11-25-setup).

- One paragraph or list item per line; no wrapping at a fixed width.
- `markdownlint-cli2` v0.24.2 in pre-commit with `--fix` and in CI (fails on any change). `.markdownlint-cli2.yaml`: default rules, MD013 (line length) off, styles pinned (ATX headings, `-` bullets, 2-space nesting, fenced code with backticks, `*` emphasis, `**` strong), duplicate headings allowed in different sections.

## 2026-11-26: night S-Bahn (user)

[Why](../../personal/NOTES.md#2026-11-26-night-s-bahn-included).

- The region filter keeps categories `S` and `SN` (`trains.SBAHN_CATEGORIES`).

## 2026-11-26: CI (user)

[Why](../../personal/NOTES.md#add-a-github-workflow-for-checks-and-a-github-pages-deploy-2026-11-26).

- `.github/workflows/ci.yml`: `uv sync --locked`, `ruff check`, `ruff format --check`, markdownlint, `pytest` on every push and pull request. Actions pinned to exact versions (checkout v7.0.1, setup-uv v10.4.0, uv 0.13.12 since 2026-12-02). GitHub Pages deploy later.

## 2026-11-26: documentation layout (user)

[Why](../../personal/NOTES.md#2026-11-26-where-documentation-lives).

- `docs/`: only facts found online and in the files, no references to the project code; `docs/reference/file-formats/` (originally `docs/files/`) describes each type of file generically.
- `.gitignore` anchors `/data/` and `/notebooks/` to the repo root, so `docs/reference/data/` is tracked.

## 2026-11-25: pre-commit (user)

[Why](../../personal/NOTES.md#2026-11-25-setup).

- `pre-commit` (dev dependency): pre-commit-hooks, ruff (`ruff-check` without auto-fix, `ruff-format`; same version as `pyproject.toml`), a local guard against `data/` files, `pytest` on pre-push.

## 2026-11-25: region, time zone and delay label (user)

[Why](../../personal/NOTES.md#2026-11-25-region-time-zone-delay-label).

- Region: S-Bahn journeys that call at one of the 23 "Zürich ..." train stations, with all their Swiss stops.
- Times read as `Europe/Zurich`, stored as `Datetime("us", "UTC")`.
- `arr_delay_min = arr_actual - arr_scheduled`; `is_delayed` at `>= 3`; label only for `REAL` arrivals at stops not cancelled.

## 2026-11-25: setup (user)

[Why](../../personal/NOTES.md#2026-11-25-setup).

- uv + `pyproject.toml`, src layout, package `swiss_train_delays`. Runtime deps at the start: polars, duckdb; dev deps: jupyter, ruff, pytest, pre-commit.
- The git email stays under `authors` in `pyproject.toml`; `notebooks/` is git-ignored.
