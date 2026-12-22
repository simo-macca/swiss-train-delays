# swiss-train-delays

Personal portfolio project: predict train delays in the Zurich S-Bahn area from Swiss open data (opentransportdata.swiss actual data "IstDaten" plus MeteoSwiss weather). Python 3.14, Polars and DuckDB, managed with uv (versions: see `pyproject.toml`). Current stage: the data pipeline is done (download and clean of trains, stops and weather, full history since 2025-07-13) and every train row is joined with the weather of its hour from the stations nearest to its stop (`personal/ROADMAP.md` step 4, nearest stations added in step 5); the exploration and the simple baselines are done (step 5, findings in `docs/analysis/`); next is defining the prediction problem (step 6, a discussion before any code); no model, database or dashboard yet.

- Architecture and folder map: `.claude/context/overview.md`
- Decisions and why, open questions, answers to my questions: `personal/NOTES.md` (newest first, with an index)
- Technical details of each decision, linked to its NOTES entry: `.claude/context/decisions.md`; a new decision gets both
- Documentation index: `docs/README.md`. Findings for readers: `docs/analysis/`, with the numbers and charts of the one published notebook `notebooks/delays_explained.ipynb` (the other notebooks are git-ignored); run it again and its numbers, the page and the README's findings change together; keep it under 500 KB (the large-file hook) and passing ruff. Guides to this project (usage, development): `docs/guides/`. Reference on data sources, APIs and one description per type of file: `docs/reference/` (`data/`, `api/`, `file-formats/`) (no references to the project code there). A change to a command, an option or the data layers updates `docs/guides/usage.md`; a change to hooks, checks or tests `docs/guides/development.md`
- Project front page with the status table (short: what, status, quick start, data, licence; details go to the guides): `README.md`; next steps, order and reasons: `personal/ROADMAP.md`
- My personal files (notes, roadmap, the Python practice guide `personal/python-practices/`): `personal/`, git-ignored, never committed (`NOTES.md` and `ROADMAP.md` were removed from the whole git history on 2026-12-09)
- Data questions (delays by line, station, hour, against the weather): the project agent `explore-data` (`.claude/agents/explore-data.md`), read-only over `data/processed/joined/` and `data/processed/weather/`; it reports numbers with their queries and leaves every data choice to me
- Python rules: `.claude/rules/python.md` (what all Python code must look like: idioms, layout, typing, tool settings), `.claude/rules/python-tests.md` (tests only), `.claude/rules/python-practice.md` (how to work: dependencies and the uv workflow, changing a quality gate, keeping my guide `personal/python-practices/` current; loaded for `pyproject.toml`, `uv.lock`, hooks and CI)

## Commands

- `uv sync`: install dependencies (runtime, the `dev` group and the `notebooks` group with jupyter and Altair for charts: `[tool.uv] default-groups`) and the `swiss-train-delays` command (`[project.scripts]` in `pyproject.toml`; `python -m swiss_train_delays` works the same)
- `uv add <pkg>` / `uv add --dev <pkg>` / `uv add --group notebooks <pkg>`: a new dependency (runtime, dev tool, notebook-only); never `pip install` or `uv pip install`; then check the `uv.lock` diff for unrelated upgrades (details: `.claude/rules/python-practice.md`). `uv lock --upgrade` only as a change of its own
- `uv run pre-commit install`: once per clone, installs the git hooks
- `uv run poe check` (every CI check, read-only: ruff check, ruff format --check, pyright, markdownlint without fixes via the manual-stage hook `markdownlint-check`, pytest --cov; always allowed), `uv run poe mutation` (pytest, then mutmut run and mutmut results; only when I ask for mutation testing), `uv run poe fix` (ruff format and markdownlint fixes; only at the end before pushing): tasks of poethepoet in `[tool.poe.tasks]` of `pyproject.toml`; each sequence stops at the first failing step (`fix` runs both and also fails when markdownlint changed a file). `uv run poe` lists them
- `uv run pytest`: tests (always allowed); `uv run pytest --cov`: the same with test coverage, which fails below 90% (`[tool.coverage]` in `pyproject.toml`; CI runs this form)
- `uv run mutmut run`: mutation testing (long, many processes): only when I ask for it; results with `uv run mutmut results`
- `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyright` (type check, settings in `pyproject.toml`): read-only checks (always allowed)
- `uv run pre-commit run markdownlint-cli2 --all-files`: Markdown style check; the hook runs with `--fix`, so it also corrects what it can (like `ruff format`, only at the end before pushing)
- `uv run ruff format .`: formatter, only at the end before pushing (the `ruff-format` hook also formats the staged files on each commit)
- `uv run swiss-train-delays download {trains|stops|weather|all} [--from YYYY-MM-DD] [--to ...] [--keep-raw] [--station X]` (`--from` defaults to 2025-07-13, the first v2 day): downloads the raw files, cleans each one right after it arrives and joins trains with weather at the end (`--no-join` skips it); train CSVs are deleted once cleaned unless `--keep-raw`; weather without `--station` takes every station the stops need plus SMA (network; uses `OTD_CKAN_KEY` if set)
- `uv run swiss-train-delays -v ...`: the same commands with debug messages (`-v` goes before the command)
- `uv run swiss-train-delays join [--station SMA]`: every cleaned train day plus the weather of each row's hour, to `data/processed/joined/<day>.parquet`; by default each stop takes each kind of value from its nearest station, an hour that station lacks from the next nearest (picks in `data/processed/stations/`), with `--station` one station for every row (rebuilds all days); also run automatically by `download` and the clean commands
- `uv run swiss-train-delays {trains|stops|weather} <csv>`, `... {trains|stops|weather} --all` or `... all`: raw files in `data/raw/<dataset>/` to Parquet in `data/processed/<dataset>/`

## Must not break

- Never commit `.env` (holds `OTD_CKAN_KEY`; template `.env.example`); the command loads it automatically.
- Never commit anything under `personal/` (my own files, git-ignored; the `no-data-files` hook refuses it too).
- Never commit anything under `data/`; never load a full IstDaten CSV (~660 MB) eagerly or into pandas. Use Polars lazy scans or DuckDB.
- Tests use tiny hand-made fixtures in `tests/fixtures/`, never the real files, and never the network: `tests/conftest.py` makes every real request fail, and HTTP tests use its `server` fixture, an `httpx.MockTransport` fake server behind `http_client._client`.
- Data questions (region filter, time zones, ID formats) are the user's decisions: record them in `personal/NOTES.md` and ask, don't guess.
- Raw files go to `data/raw/<dataset>/`, the compact train copies to `data/staged/trains/`, output to `data/processed/<dataset>/` (`trains`, `stops`, `weather`), the nearest-station picks to `data/processed/stations/`, the join to `data/processed/joined/`. Rebuild the output from `data/staged/` rather than downloading again. Analysis and the model read `data/processed/joined/`; analysis may also read `data/processed/weather/` (every hour, also without trains); the other layers stay (inputs of the join).
- Tests run inside their own temporary folder (`tests/conftest.py`), so relative default paths never touch the real `data/`.
- A new type of data file (not every new download) gets a generic description in `docs/reference/file-formats/`.
- Markdown: one paragraph or list item per line; break a line only where the structure needs it, never because of a length limit.

Pre-commit hooks (`.pre-commit-config.yaml`): on commit, file hygiene, `ruff check` (no auto-fix), `ruff format`, `markdownlint-cli2` (Markdown style, rules in `.markdownlint-cli2.yaml`, fixes what it can with `--fix`; a copy without fixes, alias `markdownlint-check`, runs only in the manual stage, for `poe check`) and a guard that rejects files under `data/` and `personal/`; on push, `pytest`. If `ruff format`, markdownlint or a hygiene hook changes files, the commit stops: re-add the files and commit again.

CI (`.github/workflows/ci.yml`): on every push and pull request, `uv sync --locked` (without the `notebooks` group: `UV_NO_GROUP=notebooks` for the whole job), then `uv run poe check` (ruff check, ruff format --check, pyright, read-only markdownlint, `pytest --cov` with at least 90% coverage), so the list of checks lives only in `[tool.poe.tasks.check]`. No deploy yet.
