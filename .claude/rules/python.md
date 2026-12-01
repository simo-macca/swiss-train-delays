---
paths:
  - 'src/**/*.py'
  - 'tests/**/*.py'
  - 'notebooks/**/*.ipynb'
---

# Python conventions

- Ruff settings in `pyproject.toml` (line length 100; rules E, F, I, UP, B).
- Read IstDaten with `pl.scan_csv(..., separator=";", infer_schema=False)` (all strings), then cast explicitly; type inference guesses BPUIC as an integer and breaks on foreign IDs.
- Output columns are English snake_case; the German-to-English mapping lives in `swiss_train_delays.trains.COLUMNS`, the MeteoSwiss code-to-English mapping (with unit suffix, e.g. `_c`, `_mm`, `_kmh`) in `swiss_train_delays.weather.PARAMETERS`.
- One module per dataset (`trains.py`, `weather.py`) with the same public interface: `FILE_PATTERN`, `ingest(path, out_dir, staged_dir=None)`, `ingest_all(raw_dir, out_dir, staged_dir=None)`, `summary(paths)` (weather ignores `staged_dir`); shared helpers in `common.py`, the command line in `cli.py`. A new dataset gets a module, a test file `tests/test_<dataset>.py`, a fixture `tests/fixtures/<dataset>_sample.csv` and an entry in `cli.DATASETS`.
- Network access only through `swiss_train_delays.download`: every request goes through `_open` (wrapped by `_with_retries` in `fetch`, `fetch_bytes`, `download_file`, `download_if_changed`); tests replace `_open` with a fake server and never use the network. Disk write errors are `LocalWriteError` (not retried, they stop a run). No HTTP library dependency: urllib from the standard library.
- All times in the Parquet output are UTC (`Datetime("us", "UTC")`).
- Tests run in their own temporary folder (autouse fixture in `tests/conftest.py`); pass folders explicitly anyway.
- Tests import the package by name (`from swiss_train_delays.trains import ...`) and read fixtures from `tests/fixtures/`.
