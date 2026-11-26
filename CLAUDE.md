# swiss-train-delays

Personal portfolio project: predict train delays in the Zurich S-Bahn area from Swiss open data
(opentransportdata.swiss actual data "IstDaten" plus MeteoSwiss weather). Python 3.12, Polars and
DuckDB, managed with uv (versions: see `pyproject.toml`). Current stage: setup and data
exploration; no modelling, database or dashboard yet.

- Architecture and folder map: `.claude/context/overview.md`
- Decision log: `.claude/context/decisions.md`
- Decisions and why, open questions, answers to my questions: `NOTES.md`
- Data sources, APIs and one description per type of file: `docs/README.md` (no references to
  the project code there)
- Project status table: `README.md`
- Python conventions: `.claude/rules/python.md`

## Commands

- `uv sync`: install dependencies
- `uv run pre-commit install`: once per clone, installs the git hooks
- `uv run pytest`: tests (always allowed)
- `uv run ruff check .` and `uv run ruff format --check .`: read-only checks (always allowed)
- `uv run ruff format .`: formatter, only at the end before pushing (the `ruff-format` hook
  also formats the staged files on each commit)
- `uv run python -m swiss_train_delays.ingest <csv>`: writes Parquet to `data/processed/`

## Must not break

- Never commit anything under `data/`; never load a full IstDaten CSV (~670 MB) eagerly or into
  pandas. Use Polars lazy scans or DuckDB.
- Tests use tiny hand-made fixtures in `tests/fixtures/`, never the real files.
- Data questions (region filter, time zones, ID formats) are the user's decisions: record them in
  `NOTES.md` and ask, don't guess.
- A new type of data file (not every new download) gets a generic description in `docs/files/`.

Pre-commit hooks (`.pre-commit-config.yaml`): on commit, file hygiene, `ruff check` (no auto-fix),
`ruff format` and a guard that rejects files under `data/`; on push, `pytest`. If `ruff format` or
a hygiene hook changes files, the commit stops: re-add the files and commit again.

CI (`.github/workflows/ci.yml`): on every push and pull request, `uv sync --locked`, `ruff check`,
`ruff format --check` and `pytest`. No deploy yet.
