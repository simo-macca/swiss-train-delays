---
paths:
  - 'src/**/*.py'
  - 'tests/**/*.py'
  - 'notebooks/**/*.ipynb'
---

# Python conventions

- Module layout: docstring, imports, constants, small helpers, then the functions in the order they run (read, transform, write), so a file reads top to bottom. Comments say what and why; decision dates and history stay in `NOTES.md`. British spelling (`normalise`, `cancelled`, `behaviour`).
- Ruff settings in `pyproject.toml` (line length 100; rules E, F, I, UP, B). pyright in standard mode checks `src` and `tests` (`uv run pyright`, in CI); keep it at 0 errors, and narrow types with `isinstance` or `is not None` checks rather than `# type: ignore`.
- Read IstDaten with `pl.scan_csv(..., separator=";", infer_schema=False)` (all strings), then cast explicitly; type inference guesses BPUIC as an integer and breaks on foreign IDs.
- Output columns are English snake_case; the German-to-English mapping lives in `swiss_train_delays.trains.COLUMNS`, the MeteoSwiss code-to-English mapping (with unit suffix, e.g. `_c`, `_mm`, `_kmh`) in `swiss_train_delays.weather.PARAMETERS`.
- One module per dataset (`trains.py`, `weather.py`) with the same public interface: `FILE_PATTERN`, `ingest(path, out_dir, staged_dir=None)`, `ingest_all(raw_dir, out_dir, staged_dir=None)`, `summary(paths)` (weather ignores `staged_dir`), written down as the Protocol `common.DatasetModule` that types `cli.DATASETS`; shared helpers in `common.py`, settings from the environment or `.env` in `settings.py` (pydantic-settings; secrets as `SecretStr`, never read `os.environ` directly), the command line in `cli.py` (Typer: options declared with `Annotated[..., typer.Option(...)]`, errors through `cli._fail` with exit code 2; tests use `typer.testing.CliRunner`). A new dataset gets a module, a test file `tests/test_<dataset>.py`, a fixture `tests/fixtures/<dataset>_sample.csv`, an entry in `cli.DATASETS`, and a member in `cli.Dataset` (a test checks the two match).
- Network access only through `swiss_train_delays.http_client` (generic: the shared `httpx.Client` `http_client.client()`, the tenacity decorator `http_client.retrying` for network errors, 429 and 5xx with each retry logged as a warning, `save_chunks`, `RangeReader`) and `swiss_train_delays.download` (the sources: archive, dataset page, CKAN, STAC). Tests never use the network: the autouse `no_network` fixture in `tests/conftest.py` fails any real request, and the `server` fixture there puts a fake server (`httpx.MockTransport`) behind `http_client._client`; a pipeline test that downloads uses the `train_source` fixture (`tests/fakes.FakeTrainSource`), which replaces `list_daily_files`, `archive_day` and `download_day` together. Disk write errors are `http_client.LocalWriteError` (not retried, they stop a run). Parquet files are written with `common.write_parquet` (temporary folder, then moved into place).
- Pipeline options are keyword-only (`fetch_trains(start, end, raw_dir, out_dir, *, ingest=..., ...)`); pass them by name.
- Output: library modules log with `logger = logging.getLogger(__name__)` (progress at INFO, problems a run survives at WARNING, the decisions behind them at DEBUG: what is skipped and why, which source, timings; never a secret such as the API key) and never configure logging; only `cli.py` does. The command's result (files written, summary tables, counts) is printed to stdout, errors go through `cli._fail`. Tests check log messages with `caplog`.
- All times in the Parquet output are UTC (`Datetime("us", "UTC")`).
- Tests run in their own temporary folder (autouse `run_in_tmp_dir` in `tests/conftest.py`); pass folders explicitly anyway.
- Tests import the package by name (`from swiss_train_delays.trains import ...`) and read fixtures from `tests/fixtures/` (what each test journey covers: `tests/fixtures/README.md`).
- Shared test code, never copied into a test file: `tests/samples.py` (sample paths, the fake sources' days `RECENT` / `ARCHIVED` / `NOT_ARCHIVED`, `write_train_day`, `names`, `warning_messages`), `tests/fakes.py` (`Dirs`, `FakeTrainSource`), fixtures in `tests/conftest.py` (`dirs`, `train_source`, `server`). Tests import them by name (`from samples import ...`); never import from `conftest`.
- Coverage (`uv run pytest --cov`) must stay at 90% or more, lines and branches together; a new code path gets a test in the same change.
- Tests are deterministic: threads are coordinated with events or barriers, never with `sleep`; a case list is a `pytest.mark.parametrize` with an `id` per case.
