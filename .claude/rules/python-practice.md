---
paths:
  - 'pyproject.toml'
  - 'uv.lock'
  - '.pre-commit-config.yaml'
  - '.github/workflows/*.yml'
  - '.github/dependabot.yml'
---

# Python practice: how to work

How to work on this project the common Python way: dependencies, the environment, and how to change a quality gate. The user's guide to that practice, with sources and the reason for each choice, is `personal/python-practices/` (git-ignored, local only; index `README.md`, the items `07-what-to-change.md`). What the code itself must look like (idioms, layout, typing, the Ruff and pyright settings) is in `python.md`, the tests in `python-tests.md`, the commands in `CLAUDE.md`.

## Dependencies and environment

- `[project] dependencies` and `[dependency-groups]` hold lower bounds only; exact versions live in `uv.lock`, committed with the change that caused them (the build backend in `[build-system]` keeps its range).
- A dependency change must not upgrade unrelated packages: check the `uv.lock` diff; if uv upgraded something else, restore `uv.lock` from `HEAD` and run `uv lock` again (it keeps locked versions). Upgrades (`uv lock --upgrade` for everything, or the monthly Dependabot pull request, which covers only the packages named in `pyproject.toml`, without the build backend) are a change of their own, with the tests run; a new ruff version in `uv.lock` also goes into the `rev` of `ruff-pre-commit` in `.pre-commit-config.yaml`, in the same change.
- A new tool setting goes into `pyproject.toml` (`[tool.<name>]`), not a separate config file, unless the tool can't read it there (pre-commit, markdownlint).
- `uv run` syncs the default groups again: a group left out in CI goes in the job's `UV_NO_GROUP`, not only on `uv sync`.

## Quality gates

- Measure before tightening: a new Ruff family after `uv run ruff check --select <family> --statistics .`; a pyright check from strict mode after running it on `src` (full strict mode was measured as noise: library types). Record the numbers in the decision.
- The settings themselves and how to handle a finding are in `python.md` (rule families, `reportMissingTypeArgument`) and `python-tests.md` (strict pytest).

## Keeping the guide current

- When the guide exists in this clone and a change adopts or drops a practice it describes (a tool, a rule family, a setting, a convention), update the matching file in `personal/python-practices/` in the same change, and mark the item in `07-what-to-change.md` as applied, rejected (with the reason) or not chosen this round, with the date. The guide is never committed.
- Facts in the guide come from the sources in its `sources.md` or from a measurement on this project; never from memory alone.
