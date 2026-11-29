# Overview

## Data flow

```text
data/raw/<day>_istdaten.csv  --ingest.py  -->  data/processed/<csv stem>_zurich_sbahn.parquet
data/raw/ogd-smn_<station>_h_<period>.csv  --weather.py  -->  data/processed/<csv stem>.parquet
```

## Folder map

- `src/swiss_train_delays/ingest.py`: reads one daily IstDaten CSV lazily (or with `--all` every `*_istdaten.csv` in `data/raw/`, one after another), keeps S-Bahn trains (categories `S` and `SN`, day and night) that call at a Zürich station (City of Zürich plus Zürich Flughafen) and only their Swiss stops, normalises the stop ID to the 7-digit BPUIC, parses times and converts them from Swiss local time to UTC, renames columns to English, adds the delay label (`arr_delay_min`, `is_delayed` at >= 3 min, only for confirmed arrivals), sorts by journey and time, writes Parquet.
- `src/swiss_train_delays/weather.py`: reads one hourly MeteoSwiss station CSV (or with `--all` every `ogd-smn_*_h_*.csv` in `data/raw/`), checks the header, casts every parameter to its documented type, parses the UTC time stamp into `interval_start` / `interval_end` (the stamp is the end of the hour), renames the parameters to English names with units (`PARAMETERS`), sorts, fails on duplicate hours, writes Parquet.
- `docs/`: what was found online and in the files, no references to the project code: data sources (`docs/data/`), their download APIs (`docs/api/`), one generic description per type of file (`docs/files/`). Index: `docs/README.md`.
- `notebooks/`: the user's local exploration notebooks, git-ignored (not part of the project).
- `.github/workflows/ci.yml`: GitHub Actions CI (lock check, ruff, format check, markdownlint, pytest) on every push and pull request.
- `.pre-commit-config.yaml`: git hooks (file checks, ruff, markdownlint, `data/` guard; pytest on push). `.markdownlint-cli2.yaml`: Markdown lint rules.
- `tests/`: pytest tests; `tests/fixtures/` holds tiny hand-made CSV samples.
- `data/raw/`, `data/processed/`: git-ignored data.
- `NOTES.md`: the user's decisions and why, open questions, answers to the user's questions.
- `README.md`: setup, usage and the project status table.
