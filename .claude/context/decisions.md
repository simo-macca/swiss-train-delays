# Decisions

Newest first.

## 2026-11-25: project setup

- uv + `pyproject.toml`, src layout, package `swiss_train_delays`.
- Runtime deps: polars, duckdb. Dev deps: jupyter, ruff, pytest (pytest added for the tests).
- Region filter for ingest is a proposal pending the user's decision (see `NOTES.md`).
