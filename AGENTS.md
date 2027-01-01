# AGENTS.md

How a family of Django libraries (and, as a draft, apps) is built, in one place: the conventions, the Claude Code
hooks, the shared `just` recipes, and the files every library starts from. It isn't a package
and isn't published to PyPI.

## Who follows it

Each library is checked out beside this repo, and its `AGENTS.md` names the layers it follows.

- dj-bebop, dj-mint, dj-spry, dj-encore, dj-fresco: this repo, plus dj-bebop's layer
  (`../dj-bebop/docs/conventions.md`: the identity contract, testing against stock, the
  `ENABLED` kill switch).
- dj-lsp: this repo only. Its Python project is in `python/`, so it's audited as
  `dj-lsp/python`.
- dj-angles: this repo only.
- dj-cinch: this repo only.
- dj-raincheck: this repo only.
- dj-typed-models: this repo only.
- django-new: this repo only. It's a command that creates Django projects, not an app.
- coltrane: this repo only.
- troml: this repo only. It suggests classifiers for Python packages and doesn't use Django, so the
  Django rules don't apply.

Add a library here and to `LIBRARIES` in `audit.py` when it starts following these
conventions (`docs/new-library.md`, stage 5). This repo is public: until a library is too, don't
name it in a committed file or a commit message. List it in `libraries.local.txt` instead
(gitignored, one path per line from the parent folder), which `just audit` also reads.

## What's here

- `docs/conventions.md`: the shared rules. A rule goes here when it holds for every library and
  app. A rule for some libraries goes in their layer (dj-bebop's) or their own `AGENTS.md`.
- `docs/libraries.md`: the rules for every library. "This repo" in the list above means both.
- `docs/apps.md`: the rules for apps, a draft. The audit only knows libraries, so don't add an app
  to either list yet.
- `docs/new-library.md`: how a library goes from an idea to a release, with a gate at each
  stage.
- `.claude/hooks/guard.py`: the Claude Code hooks each library's `.claude/settings.json` runs.
  Per-repo settings are in that repo's `.claude/guard.json`.
- `.claude/skills/triage/`: the `/triage` skill, which ranks the open issues and PRs of every
  library, and of the repos in `triage.local.txt` (gitignored, one `owner/name` per line). To use
  it from any project, symlink the folder into `~/.claude/skills/`.
- `django-suite.justfile`: the Django-suite recipes, imported with
  `import? '../django-lib-conventions/django-suite.justfile'`.
- `release.justfile`: the `release` recipe, imported the same way. A library that keeps a
  version outside `pyproject.toml` defines `_release-version VERSION` (dj-lsp).
- `templates/`: the files a library starts from and keeps matching. `{{name}}`, `{{module}}`,
  `{{module_flat}}` and `{{description}}` are placeholders.
- `audit.py` (`just audit [project...]`): reports where a library has drifted from
  `templates/`. It changes nothing. A project in a subfolder (`../dj-lsp/python`) is checked
  with its repo's root files. A check a library skips on purpose is listed in its `pyproject.toml`
  under `[tool.django-lib-conventions.skip]`, with the reason.

## Changing a rule

Change the document in `docs/` that holds it, the template that carries it, and every library in the same
session, then run `just audit`: it should report nothing new. A template change that the audit
doesn't check needs a test in `tests/test_audit.py`, or the next drift goes unseen.

```bash
just sync    # uv sync and prek's git hook
just audit   # every library in both lists; `just audit ../dj-mint` for one
just check   # lint, ty, and the tests for the hook, the audit and the triage skill
```
