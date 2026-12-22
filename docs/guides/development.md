# Development

How the project is checked, tested and laid out. Installation is in [usage.md](usage.md#installation).

## Contents

- [Tasks](#tasks)
- [Git hooks](#git-hooks)
- [Checks](#checks)
- [Tests and coverage](#tests-and-coverage)
- [Mutation testing](#mutation-testing)
- [Project layout](#project-layout)

## Tasks

The workflows that take more than one command are tasks of [poethepoet](https://poethepoet.natn.io/), defined in `pyproject.toml` (`[tool.poe.tasks]`) and run through uv:

| Command | What it runs |
| --- | --- |
| `uv run poe check` | every check CI runs, changing no file: ruff (lint and format check), pyright, markdownlint, the tests with coverage |
| `uv run poe mutation` | the tests, then mutation testing (long), then the list of mutants no test caught |
| `uv run poe fix` | the formatters: ruff format and markdownlint with fixes; only at the end of the work, before pushing |

`uv run poe` lists them. Each task prints every step before running it and stops at the first step that fails, so `mutation` never starts on failing tests. `fix` runs both steps either way; it also ends with an error when markdownlint changed a file (pre-commit counts a changed file as a failure), so review the changes and run it again. In `check`, markdownlint only reports: it runs a copy of the commit hook without `--fix`, which runs only when asked for (`--hook-stage manual`).

## Git hooks

Install them once per clone:

```bash
uv run pre-commit install
```

| When | What runs |
| --- | --- |
| every commit | ruff (lint and format), a Markdown style check (markdownlint, which also fixes what it can; its read-only copy runs only in `uv run poe check`), some file checks, and a guard that refuses files under `data/` and `personal/` |
| every push | the tests |
| GitHub, every push and pull request | `uv run poe check`, the same command as locally: ruff (lint and format check), the type check (pyright), markdownlint only reporting and the tests with coverage; not the file checks or the data guard (`.github/workflows/ci.yml`) |

When a hook changes a file, the commit stops: review the change, add the file again and commit. CI changes no file: a Markdown problem fails the run with the list of problems. Since CI runs the `check` task, a check added to or removed from that task in `pyproject.toml` changes CI too.

## Checks

The same checks as CI, in one command:

```bash
uv run poe check
```

Each one on its own: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pre-commit run markdownlint-check --hook-stage manual --all-files`, `uv run pytest --cov`. Or every hook at once: `uv run pre-commit run --all-files`. The settings of each tool are in `pyproject.toml` (`[tool.ruff]`, `[tool.pyright]`, `[tool.pytest.ini_options]`, `[tool.coverage]`); markdownlint's are in `.markdownlint-cli2.yaml`.

- **Ruff** lints with a selected set of rule families, listed with a comment each in `pyproject.toml`.
- **pyright** checks the types of `src/` and `tests/` in standard mode, and also wants the type arguments of every generic (`dict[str, Any]`, never a bare `dict`).
- **pytest** runs strict: a misspelt marker or option is an error, and every warning fails the test that raised it.

## Dependency updates

Dependabot (`.github/dependabot.yml`) opens at most two pull requests a month: one for the Python packages named in `pyproject.toml` except the build backend (it changes `uv.lock`, and `pyproject.toml` only when a version range must change) and one for the GitHub Actions. Security fixes come separately, as soon as they exist. Nothing is merged automatically.

Before merging:

- **Ruff:** if its version changed in `uv.lock`, set the same version for `ruff-pre-commit` in `.pre-commit-config.yaml`, in the same pull request.
- **Notebook packages** (Altair, Jupyter, vl-convert): CI doesn't install them, so run `notebooks/delays_explained.ipynb` once locally.

Not covered, update by hand now and then:

- **Indirect packages** (the ones your packages depend on): `uv lock --upgrade`; security fixes do cover them.
- **The build backend** `uv_build`: its version range in `[build-system]` of `pyproject.toml`.
- **Pre-commit hooks:** `uv run pre-commit autoupdate`, keeping the ruff hook on the version in `uv.lock`.
- **The uv version in CI:** `version` of the `setup-uv` step in `.github/workflows/ci.yml`, the same as locally.

## Tests and coverage

```bash
uv run pytest --cov
```

- The tests use tiny hand-made files in `tests/fixtures/` (what each covers: [`tests/fixtures/README.md`](../../tests/fixtures/README.md)), never real data, and never the network: every real request fails, and HTTP is tested against a fake server.
- `--cov` lists, per module, the lines and branches no test reaches, and fails below 90%. A plain `uv run pytest` skips the measurement.
- For a browsable report: `uv run pytest --cov --cov-report=html`, then open `htmlcov/index.html`.

## Mutation testing

Mutation testing checks how good the tests are, not only how much they run: it makes small deliberate bugs in `src/` (e.g. `<` instead of `<=`) and runs the tests against each one. A bug no test notices ("survived") points at a weak test or a missing corner case.

```bash
uv run poe mutation
```

This runs the tests first (a failure shows in seconds, with normal pytest output), then `uv run mutmut run`, then `uv run mutmut results`; mutmut runs the tests again itself (to collect which tests cover what, and a clean run) before it starts. Surviving mutants don't make the run fail, so the results show after every finished run. The two mutmut commands also work on their own, e.g. `uv run mutmut results` to see the last results again.

- **When:** it runs the tests thousands of times, so it is run by hand now and then (before merging a big change, after writing many tests), not in CI or the hooks.
- **Settings:** `[tool.mutmut]` in `pyproject.toml`; its working folder `mutants/` is git-ignored.
- **Timeouts:** a "timeout" counts as caught, because the bug made a test hang. mutmut's default way of starting its workers (fork) breaks Polars and makes every test that uses it time out, so the project uses `process_isolation = "forkserver"`; if many mutants of one module time out at once, check that first.
- **Harmless survivors:** `uv run mutmut browse` shows each surviving bug next to the code. Not every survivor needs a test: some change nothing that matters (e.g. an HTTP header name in another case, which HTTP ignores). On a Mac, mutants that only change the case of a file name survive, because the disk ignores case. The judgements of the last full run are in [`.claude/context/decisions.md`](../../.claude/context/decisions.md) (2026-12-08, test audit).

## Project layout

```text
src/swiss_train_delays/
  cli.py          the swiss-train-delays command
  pipeline.py     download, then clean
  download.py     the sources: archive, dataset page, MeteoSwiss
  http_client.py  shared HTTP client, retries, safe file writes
  trains.py       stage and clean train days
  weather.py      clean hourly weather files
  joined.py       train rows + weather of their hour
  common.py       shared helpers: folders, writing Parquet, run lock
  settings.py     API key from the shell or .env
tests/            pytest tests with tiny hand-made fixtures
docs/             analysis/ (findings), guides/ (this file, usage), reference/ (data sources, APIs, file formats)
data/             raw/, staged/, processed/ (git-ignored)
notebooks/        delays_explained.ipynb (published); other notebooks are local (git-ignored)
```

Each module's docstring explains what it does and why.
