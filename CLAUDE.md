# swiss-train-delays

Personal portfolio project: predict train delays in the Zurich S-Bahn area from Swiss open data
(opentransportdata.swiss actual data "IstDaten" plus MeteoSwiss weather). Python 3.12, Polars and
DuckDB, managed with uv (versions: see `pyproject.toml`). Current stage: setup and data
exploration; no modelling, database or dashboard yet.

- Architecture and folder map: `.claude/context/overview.md`
- Decision log: `.claude/context/decisions.md`
- Data findings and open questions: `NOTES.md`
- Python conventions: `.claude/rules/python.md`

## Commands

- `uv sync`: install dependencies
- `uv run pytest`: tests (always allowed)
- `uv run ruff check .` and `uv run ruff format --check .`: read-only checks (always allowed)
- `uv run ruff format .`: formatter, only at the end before pushing
- `uv run python -m swiss_train_delays.ingest <csv>`: writes Parquet to `data/processed/`

## Must not break

- Never commit anything under `data/`; never load a full IstDaten CSV (~670 MB) eagerly or into
  pandas. Use Polars lazy scans or DuckDB.
- Tests use tiny hand-made fixtures in `tests/fixtures/`, never the real files.
- Data questions (region filter, time zones, ID formats) are the user's decisions: record them in
  `NOTES.md` and ask, don't guess.

No pre-commit hooks and no CI yet.
