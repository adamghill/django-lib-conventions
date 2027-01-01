# Django conventions

These rules hold for every Django library and app that follows this repo. There are two documents
on top of it, and a repo follows the one for what it is:

- **A library** also follows [`libraries.md`](libraries.md): supported versions, Django's own test
  suite, packaging and release.
- **An app** (a site that is deployed, not installed) also follows [`apps.md`](apps.md): structure,
  settings, background work and deploying.

A repo's `AGENTS.md` names the layers it follows (dj-bebop's too, for its drop-in libraries) and
adds its own rules. A layer or a repo may be stricter than this document. It does not relax it.

## Testing

- **Pin every found bug as its own test, then mutation-check it.** Put the bug back and confirm
  the test fails. Many first drafts of such tests passed with the bug still present.
- **Use coverage to find untested behavior, not as a target.** `just coverage` (`pytest-cov`)
  lists the lines and branches the tests miss. For new code, and before a library's release,
  look at each miss: test it, delete it if nothing can reach it, or leave it on purpose. Don't
  write a test only to raise the number, and don't set `fail_under`: a covered line has run, which doesn't
  mean a test would notice it break. It isn't part of `just check` or CI. A repo where a missed
  branch is costly (escaping, security, writing data) can ask for full branch coverage of that
  module in its own `AGENTS.md`.

## Tooling

- `uv` for environments (`.venv/`), `just` for commands, `ruff` for lint and format, `ty` for
  types. The line length is 100.
- `just sync` is `uv sync` (plus the build step where there's an extension), and every repo
  commits its `uv.lock`.
- Every repo has a `.python-version` of `3.14+gil`. A bare `3.14` lets uv pick an installed
  free-threaded 3.14t, where some dev dependencies (orjson) have no wheel. Free-threaded runs
  name their interpreter themselves.
- Recipes call the venv's tools (`.venv/bin/ruff`, `.venv/bin/ty`), not `uvx` (whatever version
  uv has cached) or `uv run` (which can sync, and rebuild an extension, mid-hook).
- **`just check` (lint, type, test) is the "am I done?" command.** Run it before you commit.
- **One ruff rule set in every repo.** The `[tool.ruff.lint]` block is the same in each
  `pyproject.toml` (`templates/pyproject.toml` holds it, and `just audit` compares), with each
  ignore's reason beside it; change it everywhere or nowhere. Beyond the basics it selects
  `BLE`, `S`, `T20`, `PT`, `PERF`, `ERA`, `A` and `PLW`. A hit that is intended gets
  `# noqa: CODE - <why>`. Without the reason, the next agent can't tell a deliberate choice from
  a slip. Most of all for `BLE001`: `except Exception` is only for a call into Django or user
  code whose failure the repo handles on purpose, never around its own logic,
  where it turns a bug into a silent fallback.
  Left out on purpose: rewrites that change behaviour or cost speed on hot paths (`PLR1714`
  `in {...}`, `PLW0108` inlining a lambda), `PLC0415` (imports inside functions are deliberate:
  app registry, startup time), `FBT`/`ARG`/`N` (signatures and names copy Django's), `DTZ`
  (naive datetimes match Django when `USE_TZ` is off).
- **A high complexity score is a reason to look, not a reason to split.** `just complexity [MAX]`
  lists the functions over a cyclomatic complexity of 10. It isn't part of `just check` or CI.
- **ty checks package code only** (`[tool.ty.src] include`). Tests lean on Django's dynamic
  attributes (`Model.objects`), which ty can't see; django-stubs doesn't help, because its mypy
  plugin doesn't run under ty and its stubs leave out the internals these libraries use.
  A module global set from another module gets an annotation (`_ON: bool = False`); a narrowing
  ty can't follow gets an `assert` stating the invariant, or `# ty: ignore[rule] - <why>` on a
  hot path.
- **pytest's settings are in `[tool.pytest]`**, not `[tool.pytest.ini_options]`, with `pytest>=9` in
  the dev group: older versions ignore the table without a warning. Its values are real TOML, so
  `addopts` is a list with one argument per item: `["-m", "not slow"]`.
- **typeguard checks types while the tests run, and only then.** `typeguard` is in the dev group,
  and pytest's `addopts` has `--typeguard-packages=<module>`. That checks every function with type
  hints that a test calls, without decorators, and finds what ty can't: a hint that is wrong about
  the values Django really passes. Fix the hint when the code was right.
  It is never a dependency of the package, where every user would pay for it at each start and
  call. Check settings and other input with `isinstance` and a message of your own.
  - Modules that were imported before the plugin starts aren't checked. If typeguard warns about
    that, a `pytest_configure` that sets up Django needs `@pytest.hookimpl(trylast=True)`. `-p
    no:warnings` can hide the warning, so return a wrong type once and see a test fail.
  - It only looks at the first item of a list or dict.
  - A repo with few type hints, or whose tests compare its speed or calls with stock Django, can
    leave it out, with the reason in its `AGENTS.md` (and, for a library, in the audit's `skip`).
- **prek runs on commit** (`.pre-commit-config.yaml`, `uvx prek install` once per clone, which
  `just sync` does): file checks, then `just lint` and `just type`, plus `uv lock --check` and,
  in a library, [troml](https://github.com/adamghill/troml), which checks the classifiers against
  `requires-python`, the dependencies and `py.typed` when `pyproject.toml` or `py.typed` changes.
  troml isn't in CI: it starts failing the day a new Python or Django is released, which would
  fail unrelated PRs.
- **Claude Code hooks.** `.claude/settings.json` in each repo runs this repo's
  `.claude/hooks/guard.py`, so django-lib-conventions is checked out beside the repo. Its
  commands skip when the file is missing, so a checkout without it still works, without hooks.
  - ruff formats and fixes each edited `.py` file and reports what's left.
  - Adding a skip/xfail, adding a `ci/django_suite_allow.txt` entry, or removing a protected
    call asks a person.
  - `uv.lock` and `.cache/` are not edited by hand; `pip install` is refused.
  - Before stopping, `just lint` and `just type` run in the project repo, and in the repos its
    settings list, wherever there are changes.
  - Per-repo settings live in `.claude/guard.json` (no file: the defaults). `protected_calls`
    lists the calls a test must not lose (a library's comparisons against its reference:
    `"assert_same_as_stock("`); `also_check` lists sibling repos, relative to the repo, that the
    stop hook checks too (for a home repo where cross-repo sessions start).
- Development tools go in the `dev` PEP 735 dependency group, not in an extra.
- Run benchmarks with `env -u PYTHONDONTWRITEBYTECODE` so imports use compiled bytecode.
- Don't commit `.cache/`, `.venv/`, `target/` or build output.

## Decision records

A repo that keeps ADRs keeps them in `docs/adr/`, indexed in `docs/adr/README.md` (dj-mint
and dj-spry are the references).

- **The Status line links what carries the decision on GitHub:** each commit
  (`https://github.com/adamghill/<repo>/commit/<sha>`), PR and branch. Link only what is pushed.
  When a branch is rebased, update the hash.
- **A mention of another ADR links to its file:** `[0019](0019-warm-server-set-up-ahead.md)`.

## CI

- **A private repo's CI runs only when started by hand.** Its minutes come from the monthly
  quota, so `test.yml`'s only trigger is `workflow_dispatch:`, and `just check` (and a
  library's `just matrix`) is the gate before a PR merges. When the repo goes public, switch to the template's triggers.
  An app's tests also run as part of its deploy ([`apps.md`](apps.md#deploying)).
- **GitHub actions use the versions in `audit.py`'s `ACTIONS`,** in every workflow. To move to a
  new major version, read its release notes, then change `ACTIONS`, the templates and every
  repo together. `setup-uv` needs `activate-environment: true` where a job runs
  `uv pip install` or `python` without making its own venv.
