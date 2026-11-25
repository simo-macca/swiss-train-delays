---
paths:
  - 'src/**/*.py'
  - 'tests/**/*.py'
  - 'notebooks/**/*.ipynb'
---

# Python conventions

- Ruff settings in `pyproject.toml` (line length 100; rules E, F, I, UP, B).
- Read IstDaten with `pl.scan_csv(..., separator=";", infer_schema=False)` (all strings), then
  cast explicitly; type inference guesses BPUIC as an integer and breaks on foreign IDs.
- Output columns are English snake_case; the German-to-English mapping lives in
  `swiss_train_delays.ingest.COLUMNS`.
- Tests import the package by name (`from swiss_train_delays.ingest import ...`) and read
  fixtures from `tests/fixtures/`.
