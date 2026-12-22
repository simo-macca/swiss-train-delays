---
paths:
  - 'tests/**/*.py'
---

# Test conventions

The conventions for all Python code (layout, Ruff, pyright, modules) are in `python.md`; these add what is specific to the tests.

- Command-line tests use `typer.testing.CliRunner`.
- Tests never use the network: the autouse `no_network` fixture in `tests/conftest.py` fails any real request, and the `server` fixture there puts a fake server (`httpx.MockTransport`) behind `http_client._client`; a pipeline test that downloads uses the `train_source` fixture (`tests/fakes.FakeTrainSource`), which replaces `list_daily_files`, `archive_day` and `download_day` together.
- Tests check log messages with `caplog`.
- Tests run in their own temporary folder (autouse `run_in_tmp_dir` in `tests/conftest.py`); pass folders explicitly anyway.
- Tests import the package by name (`from swiss_train_delays.trains import ...`) and read fixtures from `tests/fixtures/` (what each test journey covers: `tests/fixtures/README.md`).
- Shared test code, never copied into a test file: `tests/samples.py` (sample paths, the fake sources' days `RECENT` / `ARCHIVED` / `NOT_ARCHIVED`, `write_train_day`, the stop and MeteoSwiss metadata samples `STOPS_SAMPLE` / `META_STATIONS_SAMPLE` / `META_INVENTORY_SAMPLE`, `write_station_weather`, `write_station_meta`, `names`, `warning_messages`, `info_messages`, `debug_messages`), `tests/fakes.py` (`Dirs`, `FakeTrainSource`), fixtures in `tests/conftest.py` (`dirs`, `train_source`, `server`, `debug_logs`; autouse: `run_in_tmp_dir`, `no_network`, `package_log_level`, `downloads_not_stopped`). `FakeTrainSource` records every call (`calls`) and the URL of each page download (`page_urls`, compare with `FakeTrainSource.url(day)`). Tests import them by name (`from samples import ...`); never import from `conftest`.
- Mutation testing (`uv run poe mutation`: pytest, then `uv run mutmut run` and `uv run mutmut results`; config `[tool.mutmut]`) is run by hand, never in CI or hooks; it needs `process_isolation = "forkserver"` (with fork, every test that touches Polars ends as a false timeout); when a test is written for a survivor, it must fail on that mutant. No module- or session-scoped fixtures that run code under test: mutmut links a function only to the tests that ran it, so the later tests of a shared fixture are never run against its mutants.
- Coverage (`uv run pytest --cov`) must stay at 90% or more, lines and branches together; a new code path gets a test in the same change.
- A test checks the outcome, not just that something ran: a bad-argument test names the expected message (compare Typer's own messages through `test_cli.plain_text`: on GitHub Actions Typer colours its output), a log test the exact message, a "falls back" test that the fallback's data really arrives.
- One condition per `assert` (`assert a` then `assert b`, never `assert a and b`; Ruff PT018), so a failure names the part that failed; `pytest.raises` always gets `match=` (or a specific exception type).
- Tests are deterministic: threads are coordinated with events or barriers, never with `sleep`; a case list is a `pytest.mark.parametrize` with an `id` per case.
- pytest runs strict (`[tool.pytest.ini_options]`): `strict = true` (strict config, markers, xfail and unique parametrize ids) and `filterwarnings = ["error"]`, so every warning fails the test that raised it. Fix the cause; only a warning from a library that can't be fixed here gets a targeted `"ignore:<message>:<Category>"` entry after `"error"` (`<message>` a regex matched against the start of the message, `<Category>` the full import path unless built in), with a comment saying why.
