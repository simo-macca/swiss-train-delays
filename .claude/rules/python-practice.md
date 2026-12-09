---
paths:
  - 'src/**/*.py'
  - 'tests/**/*.py'
  - 'notebooks/**/*.ipynb'
  - 'pyproject.toml'
  - 'uv.lock'
  - '.pre-commit-config.yaml'
  - '.github/workflows/*.yml'
---

# Common Python practice

The project follows common Python practice; the user's guide to it, with sources and the reason for each choice, is `personal/python-practices/` (git-ignored, local only; index `README.md`, the applied changes `07-what-to-change.md`). This rule keeps new work in line with it. The project's own conventions are in `python.md` (all code, including the Ruff and pyright settings) and `python-tests.md` (tests, including the strict pytest settings); the commands in `CLAUDE.md`.

## Writing code

- Python, not Java: a module is the namespace, a plain function is the default unit. A class only for data and behaviour that belong together or state that lives across calls; in `src/`, data records are `@dataclass` (`frozen=True` unless they must change); fixed choices are `StrEnum`; an interface is a `typing.Protocol`, satisfied without inheritance. No static-method-only classes, no getters or setters (plain attributes, `@property` only when access needs logic). Inheritance (besides `StrEnum` and `Protocol`) only for exception types and where a library requires it (`io.RawIOBase`, pydantic `BaseSettings`); pytest `Test*` classes only group tests.
- Setup and teardown through a context manager (`with`, `@contextlib.contextmanager`); paths through `pathlib`; errors as specific exception types (a subclass of a fitting built-in where one exists, e.g. `MissingInput(FileNotFoundError)`, otherwise of `Exception` or of the project's own base, e.g. `NotArchived(DownloadError)`), caught where they can be handled; `except BaseException` only to clean up and re-raise.
- Every function in `src/` has full type hints, parameters and return value (`-> None` included); generics with their arguments; parameters as abstract types where it helps (`Sequence`, `Mapping`, `Iterable`, `Buffer`), return values concrete; `X | None`, not `Optional[X]`. Tests and notebooks annotate where it helps the reader or pyright; fixtures and test functions need not.
- Prefer the simplest construct that fits (PEP 20): a comprehension before a loop with `append`, the standard library before a new dependency, a few explicit lines before a clever one.

## Dependencies and environment

- `[project] dependencies` and `[dependency-groups]` hold lower bounds only; exact versions live in `uv.lock`, committed with the change that caused them (the build backend in `[build-system]` keeps its range).
- A dependency change must not upgrade unrelated packages: check the `uv.lock` diff; if uv upgraded something else, restore `uv.lock` from `HEAD` and run `uv lock` again (it keeps locked versions). Upgrades (`uv lock --upgrade`) are a change of their own, with the tests run.
- A new tool setting goes into `pyproject.toml` (`[tool.<name>]`), not a separate config file, unless the tool can't read it there (pre-commit, markdownlint).
- `uv run` syncs the default groups again: a group left out in CI goes in the job's `UV_NO_GROUP`, not only on `uv sync`.

## Quality gates

- Measure before tightening: a new Ruff family after `uv run ruff check --select <family> --statistics .`; a pyright check from strict mode after running it on `src` (full strict mode was measured as noise: library types). Record the numbers in the decision.
- The settings themselves and how to handle a finding are in `python.md` (rule families, `reportMissingTypeArgument`) and `python-tests.md` (strict pytest).

## Keeping the guide current

- When a change adopts or drops a practice the guide describes (a tool, a rule family, a setting, a convention), update the matching file in `personal/python-practices/` in the same change, and mark the item in `07-what-to-change.md` as applied or rejected with the date. The guide is never committed.
- Facts in the guide come from the sources in its `sources.md` or from a measurement on this project; never from memory alone.
