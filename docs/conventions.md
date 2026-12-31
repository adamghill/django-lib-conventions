# Django library conventions

These rules hold for every Django library listed in this repo's `AGENTS.md`. A library's
`AGENTS.md` names the layers it follows (this one, and dj-bebop's for its drop-in libraries)
and adds its own rules. A layer or a library may be stricter than this document. It does not
relax it.

A rule that starts with "if the library ..." applies only to libraries that do that.

## Testing

- **Pin every found bug as its own test, then mutation-check it.** Put the bug back and confirm
  the test fails. Many first drafts of such tests passed with the bug still present.
- **Use coverage to find untested behavior, not as a target.** `just coverage` (`pytest-cov`)
  lists the lines and branches the tests miss. Before a release, and for new code, look at each
  miss: test it, delete it if nothing can reach it, or leave it on purpose. Don't write a test
  only to raise the number, and don't set `fail_under`: a covered line has run, which doesn't
  mean a test would notice it break. It isn't part of `just check` or CI. A library where a missed
  branch is costly (escaping, security, writing data) can ask for full branch coverage of that
  module in its own `AGENTS.md`.
- **If the library patches Django, run Django's own test suite** with it installed:
  `just test-django-suite [modules]`. The recipe clones the matching Django release into
  `.cache/django-<version>` once and runs it with `ci/<suite_settings>.py`. If anything fails,
  it runs stock too, and `ci/compare_django_suite.py` fails on any failure stock doesn't share
  unless the test is listed in `ci/django_suite_allow.txt`. The two recipes live once, in this
  repo's `django-suite.justfile`; each library imports it and sets `suite_settings`,
  `suite_runtests_args` and `suite_packages`. Each repo keeps its own copy of the `ci/` scripts,
  identical across repos (`just audit` checks), so its CI workflows run on their own.
- **Run the suite on every supported series before a release**, and after changing code that
  differs between Django versions: `just test-django-suite-all` runs the latest release of each
  series in `django_series` (in the shared justfile). Day to day, the venv's Django is enough.
  Keep `django_series` in step with the supported versions.
- **Run it locally.** A public repo's Actions minutes are free; a private repo's come from the
  monthly quota. So a workflow that runs the whole suite runs only when started by hand
  (dj-mint's `django-suite.yml`). For the same reason a private repo runs all of its CI only when
  started by hand ("test.yml" below).

## Django versions

- Supported: Django 5.2+ and Python 3.11+. Development runs on Django 6.1 and Python 3.14.
- **If the library uses Django internals,** its `AGENTS.md` lists every one it depends on.
  Re-audit that list for each Django release before you mark the release as tested.

## Settings

- **If the library has settings,** they are one dict named after the package (`DJ_MINT`).

## Tooling

- `uv` for environments (`.venv/`), `just` for commands, `ruff` for lint and format, `ty` for
  types. The line length is 100 in every library.
- `just sync` is `uv sync` (plus the build step where there's an extension), and every repo
  commits its `uv.lock`. CI's matrix installs each Django itself, without the lock.
- Every repo has a `.python-version` of `3.14+gil`. A bare `3.14` lets uv pick an installed
  free-threaded 3.14t, where some dev dependencies (orjson) have no wheel. Free-threaded runs
  name their interpreter themselves.
- Recipes call the venv's tools (`.venv/bin/ruff`, `.venv/bin/ty`), not `uvx` (whatever version
  uv has cached) or `uv run` (which can sync, and rebuild an extension, mid-hook).
- **`just check` (lint, type, test) is the "am I done?" command.** Run it before you commit.
- **One ruff rule set in every library.** The `[tool.ruff.lint]` block is the same in each
  `pyproject.toml` (`templates/pyproject.toml` holds it, and `just audit` compares), with each
  ignore's reason beside it; change it everywhere or nowhere. Beyond the basics it selects
  `BLE`, `S`, `T20`, `PT`, `PERF`, `ERA`, `A` and `PLW`. A hit that is intended gets
  `# noqa: CODE - <why>`. Without the reason, the next agent can't tell a deliberate choice from
  a slip. Most of all for `BLE001`: `except Exception` is only for a call into Django or user
  code whose failure the library handles on purpose, never around the library's own logic,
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
- **prek runs on commit** (`.pre-commit-config.yaml`, `uvx prek install` once per clone, which
  `just sync` does): file checks, then `just lint` and `just type`, plus `uv lock --check` and
  [troml](https://github.com/adamghill/troml), which checks the classifiers against
  `requires-python`, the dependencies and `py.typed` when `pyproject.toml` or `py.typed` changes.
  troml isn't in CI: it starts failing the day a new Python or Django is released, which would
  fail unrelated PRs.
- **Claude Code hooks.** `.claude/settings.json` in each repo runs this repo's
  `.claude/hooks/guard.py`, so django-lib-conventions is checked out beside the library. Its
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

A library that keeps ADRs keeps them in `docs/adr/`, indexed in `docs/adr/README.md` (dj-mint
and dj-spry are the references).

- **The Status line links what carries the decision on GitHub:** each commit
  (`https://github.com/adamghill/<repo>/commit/<sha>`), PR and branch. Link only what is pushed.
  When a branch is rebased, update the hash.
- **A mention of another ADR links to its file:** `[0019](0019-warm-server-set-up-ahead.md)`.

## Packaging and release

Every library has the same files, so a decision made in one applies to all. `templates/` holds
them, and `just audit` reports where a library has drifted. dj-mint and dj-spry are the
references for anything the templates don't cover.

- **License: MIT.** A `LICENSE` file in the root (copyright Adam Hill), `license = { text = "MIT" }`
  in `pyproject.toml`, and a "License" section at the end of the README. Code taken from another
  project adds that project's notice after it.
- **The version lives only in `pyproject.toml`.** No `__version__` in the package; code that
  needs it calls `importlib.metadata.version()`.
- **`pyproject.toml` metadata:** `authors`, `classifiers` (Django and Python versions, OS),
  and `[project.urls]` (Homepage, Source, Issues on GitHub). The classifiers list
  `Framework :: Django` and exactly the Django and Python versions in the supported matrix
  (`just audit` compares them with the template's `test.yml`). Pure-Python libraries build with
  hatchling; a library with a Rust extension builds with maturin (dj-mint, dj-encore).
  A project that builds with `uv_build` instead uses the pin in `audit.py`'s `UV_BUILD`
  (`just audit` checks): with the 0.8 pin, sdists had GNU tar headers instead of the standard pax.
- **Supported matrix: Python 3.11–3.15 × Django 5.2/6.0/6.1, every pair Django supports and no
  other.** Django's [install FAQ](https://docs.djangoproject.com/en/dev/faq/install/) lists them,
  with the patch release that added a newer Python (3.14 in 5.2.8, 3.15 in 6.1.3).
  One list in `noxfile.py` (`just matrix` runs it locally) and the same pairs in
  `.github/workflows/test.yml`.
- **`test.yml`:** runs on pushes to `main` and on PRs that aren't drafts (an `if:` on every job); jobs `test` (the
  matrix), `lint` (`ruff check` and `ruff format --check`), and any repo-specific ones (dj-mint:
  Postgres, benchmarks; dj-spry: macOS and a build-and-install check). A change to docs only
  (`**.md`, `docs/**`, `LICENSE`) runs nothing (`paths-ignore`), and a new push to a PR cancels
  the PR's older run (`concurrency`).
- **A private repo's CI runs only when started by hand.** Its minutes come from the monthly
  quota, so `test.yml`'s only trigger is `workflow_dispatch:`, and `just check` and `just matrix`
  are the gate before a PR merges. When the repo goes public, switch to the template's triggers.
- **`CHANGELOG.md` is written by hand, for users,** at the repo root. It starts with
  `## Unreleased`; a change users can see adds its bullet there in the same commit or PR
  (internal changes, such as refactors, CI and docs for contributors, don't). Bullets start with
  a verb (Add, Fix, Remove); a breaking change comes first, marked **Breaking:**. A release
  section is a bare `## X.Y.Z`: GitHub dates the release. `[project.urls]` links it as
  `Changelog`.
- **Release with `just release X.Y.Z`** (`release.justfile`, imported like the Django-suite
  one). From a clean `main` that matches `origin`, with notes under `## Unreleased`, it runs
  `just check` (and `just test-django-suite-all` if the library has it), sets the version with
  `uv version`, moves the notes under `## X.Y.Z`, commits "Release X.Y.Z" and tags it. Pushing
  is a person's step, because a version on PyPI can't be taken back:
  `git push origin main X.Y.Z`. Before 1.0, a breaking change bumps the minor version. If
  `release.yml` fails before the PyPI upload, fix it, delete the tag locally and on GitHub, and
  tag again; after the upload, that version is spent: release the next patch.
- **Versions have no `v` prefix,** in tags, GitHub releases and commit messages: `0.4.0`, not
  `v0.4.0`. It's the same string as in `pyproject.toml`, `CHANGELOG.md` and PyPI. A tag pushed
  before this rule keeps its name (dj-spry's `v0.1.0`).
- **`release.yml`:** pushing an `X.Y.Z` tag that matches `project.version` builds and publishes
  to PyPI with trusted publishing (GitHub environment `pypi`), then creates a GitHub release
  whose notes are CHANGELOG.md's `## X.Y.Z` section (`--notes-file`, never `--generate-notes`:
  PR titles are written for contributors). It checks that section has notes before publishing.
  A library with a Rust extension builds its wheels per platform first.
- **GitHub actions use the versions in `audit.py`'s `ACTIONS`,** in every workflow. To move to a
  new major version, read its release notes, then change `ACTIONS`, the templates and every
  library together. `setup-uv` needs `activate-environment: true` where a job runs
  `uv pip install` or `python` without making its own venv.
- **`justfile` recipes with the same names and meanings:** `sync` (set up `.venv`, building any
  extension), `test`, `coverage` (the lines and branches the tests miss), `matrix` (the CI matrix
  via nox), `bench`, `lint` (check only), `fmt` (format and fix), `type` (ty on the package code),
  `complexity` (the package's most complex functions, report only),
  `check` (lint, type, test), `build` (the sdist and wheel into `dist/`), `release` (from
  `release.justfile`). A library adds its own recipes next to them. `sync` also installs prek's git hook. dj-mint's `build` differs: it builds the Rust extension into the
  venv (`maturin develop --release`); its wheels come from `release.yml`.

## Starting a library

See `new-library.md`: the stages from idea to release, and the steps that adopt these
conventions.
