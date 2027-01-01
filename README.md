# django-lib-conventions

How I build a family of Django libraries: the written conventions, the files every library starts from, a script that reports where one has drifted, and the Claude Code hooks they share.

It isn't a package and isn't on PyPI. It's public so that the libraries' docs can point to it, and so that you can borrow whatever is useful. The choices are opinionated and the templates have my name in them, so to use it for your own libraries, fork it and change both.

Note: this was made with the help of AI/LLMs, and much of it is written for coding agents to follow.

## Libraries that use it

- [dj-mint](https://github.com/adamghill/dj-mint): faster Django ORM reads
- [dj-spry](https://github.com/adamghill/dj-spry): faster `runserver` reloads
- [dj-encore](https://github.com/adamghill/dj-encore): faster Django JSON encoding
- [dj-lsp](https://github.com/adamghill/dj-lsp): a language server for Django
- [dj-angles](https://github.com/adamghill/dj-angles): HTML-like tags for Django templates
- [dj-fresco](https://github.com/adamghill/dj-fresco): faster rendering of Django's form widgets, dates and numbers
- [dj-cinch](https://github.com/adamghill/dj-cinch): combines and minifies a template's JavaScript and CSS into cached files
- [dj-raincheck](https://github.com/adamghill/dj-raincheck): runs functions in the background after the response, without a separate worker
- [dj-typed-models](https://github.com/adamghill/dj-typed-models): defines Django models with Python type annotations
- [django-new](https://github.com/adamghill/django-new): a command that creates Django projects and apps
- [coltrane](https://github.com/adamghill/coltrane): a minimal app framework for content sites
- [troml](https://github.com/adamghill/troml): suggests classifiers for Python packages

## What's here

| Path | What it is |
| --- | --- |
| [`docs/conventions.md`](docs/conventions.md) | The shared rules: testing, tooling, decision records, CI |
| [`docs/libraries.md`](docs/libraries.md) | The rules for libraries: supported versions, Django's own test suite, packaging and release |
| [`docs/apps.md`](docs/apps.md) | The rules for apps, a draft: structure, settings, background work, deploying |
| [`docs/new-library.md`](docs/new-library.md) | How a library goes from an idea to a release, with a gate at each stage |
| [`templates/`](templates) | The files a library starts from: `pyproject.toml`, `justfile`, `noxfile.py`, GitHub workflows and so on |
| [`audit.py`](audit.py) | Compares libraries with `templates/` and reports each difference. It changes nothing |
| [`.claude/hooks/guard.py`](.claude/hooks/guard.py) | Claude Code hooks, described below |
| [`django-suite.justfile`](django-suite.justfile) | `just` recipes that run Django's own test suite with a library installed and compare any failures with stock Django |

## Using it

You need [uv](https://docs.astral.sh/uv/) and [just](https://just.systems/). Check this repo out beside the libraries, because they refer to it as `../django-lib-conventions`:

```
Source/
├── django-lib-conventions/
├── dj-mint/
└── dj-spry/
```

A library still works without this repo beside it. The hooks and the Django-suite recipes are skipped.

```bash
just sync              # set up .venv and the git hooks
just audit ../dj-mint  # report where one library differs from templates/
just audit             # every library listed in audit.py
just check             # lint, type-check and test this repo
```

To start a library from the templates, follow [stage 5 of `docs/new-library.md`](docs/new-library.md#5-adopt-the-conventions).

## The Claude Code hooks

`templates/.claude/settings.json` runs `guard.py` from each library. It:

- formats and fixes each edited Python file with ruff, and reports what's left
- asks a person before an edit adds a skip or xfail marker, allows a Django-suite failure, or removes a comparison the library protects
- refuses `pip install`, and hand edits to `uv.lock` and `.cache/`
- runs `just lint` and `just type` before the agent stops, if there are changes

These hooks run commands on your machine, so read `guard.py` before you use it. A library's own settings go in its `.claude/guard.json`, described at the top of `guard.py`.

## License

[MIT](LICENSE)
