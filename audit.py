#!/usr/bin/env python3
"""Check libraries against templates/: print each drift and exit 1 if there is any.

    python3 audit.py                 # LIBRARIES and libraries.local.txt, beside this repo
    python3 audit.py ../dj-mint      # the repos named
    python3 audit.py ../dj-lsp/python   # a repo whose Python project is in a subfolder

The path names the Python project (where pyproject.toml is); the repo is its git root. Each
file is looked for in the project first, then at the repo root, except the files that must be at
the root (.claude/settings.json, CLAUDE.md, CHANGELOG.md, .github/).

Changes nothing: a person or agent decides whether the repo or the template is wrong.
Standard library only.

A check a repo skips on purpose is listed in its pyproject.toml, with the reason:

    [tool.django-lib-conventions.skip]
    matrix = "installs the sibling checkouts; there is no matrix to run"
"""

import ast
import itertools
import os
import re
import subprocess
import sys

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "templates")
# Python projects beside this repo, as paths from the parent folder. Public ones only: the rest
# go in libraries.local.txt (gitignored), one path per line.
LIBRARIES = (
    "dj-bebop",
    "dj-mint",
    "dj-spry",
    "dj-encore",
    "dj-lsp/python",
    "dj-angles",
    "dj-fresco",
    "dj-cinch",
    "dj-raincheck",
    "dj-typed-models",
    "django-new",
    "coltrane",
    "troml",
)
LOCAL_LIBRARIES = os.path.join(HERE, "libraries.local.txt")

# Copied as is: these must match the template byte for byte
IDENTICAL = (".claude/settings.json", "CLAUDE.md", ".python-version")
# Read where tools and GitHub look for them: the repo root, never a subfolder
AT_ROOT = (".claude/settings.json", "CLAUDE.md")
# Kept under another name in templates/: prek would run a .pre-commit-config.yaml there as a
# nested project. A new library copies it to the name on the right.
RENAMED = {"pre-commit-config.yaml": ".pre-commit-config.yaml"}
RECIPES = (
    "sync",
    "test",
    "coverage",
    "matrix",
    "bench",
    "lint",
    "fmt",
    "type",
    "complexity",
    "check",
    "build",
    "release",
)
# The major version of each GitHub action, in every workflow. setup-uv stays at v7: later releases
# have no major tag to follow.
ACTIONS = {
    "actions/checkout": "v7",
    "actions/download-artifact": "v8",
    "actions/setup-node": "v7",
    "actions/setup-python": "v7",
    "actions/upload-artifact": "v7",
    "astral-sh/setup-uv": "v7",
}
# The pin for a project that builds with uv_build (hatchling and maturin are fine too)
UV_BUILD = "uv_build>=0.13.0,<0.14.0"
GITIGNORE = (".venv/", "__pycache__/", "dist/", ".coverage")
SUITE_IMPORT = "../django-lib-conventions/django-suite.justfile"


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def libraries():
    """LIBRARIES, then the ones in libraries.local.txt (blank lines and # comments skipped)."""
    local = [line.strip() for line in (read(LOCAL_LIBRARIES) or "").splitlines()]
    return [*LIBRARIES, *(line for line in local if line and not line.startswith("#"))]


def template(rel):
    text = read(os.path.join(TEMPLATES, rel))
    assert text is not None, f"templates/{rel} is missing"
    return text


def toml_section(text, header):
    """The lines of one [section] (without its header), full-line comments dropped."""
    lines, inside = [], False
    for line in text.splitlines():
        if line.startswith("["):
            inside = line.strip() == f"[{header}]"
            continue
        if inside and not line.lstrip().startswith("#"):
            lines.append(line.rstrip())
    while lines and not lines[-1]:
        lines.pop()
    return lines


def hook_ids(text):
    return set(re.findall(r"^\s*- id:\s*(\S+)", text or "", re.MULTILINE))


def workflow_pairs(text):
    """(python, django) pairs a test.yml matrix runs: `include:` pairs, or the product of the
    `python:` and `django:` lists minus `exclude:` pairs."""
    pair = re.compile(r'\{\s*python:\s*"([\d.]+)",\s*django:\s*"([^"]+)"\s*\}')
    include, exclude, pythons, djangos, block = set(), set(), [], [], None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("include:", "exclude:")):
            block = stripped[:7]
            continue
        if m := re.match(r"(python|django):\s*\[(.*)\]", stripped):
            values = re.findall(r'"([^"]+)"', m.group(2))
            (pythons if m.group(1) == "python" else djangos).extend(values)
            block = None
            continue
        if m := pair.search(stripped):
            (include if block == "include" else exclude).add(m.groups())
    if include:
        return include
    return set(itertools.product(pythons, djangos)) - exclude


def jobs_run_on_drafts(text):
    """The jobs in a workflow with no `if:` that checks for a draft PR."""
    _, _, jobs = text.partition("\njobs:\n")
    found = re.split(r"^  ([\w-]+):.*\n", jobs, flags=re.MULTILINE)[1:]
    return [
        name
        for name, body in zip(found[::2], found[1::2], strict=True)
        if not re.search(r"^    if:.*pull_request\.draft", body, re.MULTILINE)
    ]


def version_classifiers(pairs):
    """The Django and Python classifiers for a matrix. A Django series is its lower bound:
    `django>=6.1,<7.0` is 6.1."""
    djangos = {v for _python, django in pairs for v in re.findall(r">=\s*([\d.]+)", django)}
    return {
        "Framework :: Django",
        *(f"Framework :: Django :: {version}" for version in djangos),
        *(f"Programming Language :: Python :: {python}" for python, _django in pairs),
    }


def classifiers(pyproject):
    """[project]'s classifiers, comments dropped. Read as text: tomllib may be missing."""
    lines = (line.split("#")[0] for line in toml_section(pyproject, "project"))
    found = re.search(r"^classifiers\s*=\s*\[(.*?)\]", "\n".join(lines), re.MULTILINE | re.DOTALL)
    return set(re.findall(r"""["']([^"']+)["']""", found.group(1))) if found else set()


def uv_build_requirement(pyproject):
    """The uv_build entry in [build-system]'s requires, or None if it uses another backend."""
    lines = (line.split("#")[0] for line in toml_section(pyproject, "build-system"))
    requires = re.search(r"^requires\s*=\s*\[(.*?)\]", "\n".join(lines), re.MULTILINE | re.DOTALL)
    found = re.search(r"""["'](uv[_-]build\b[^"']*)["']""", requires.group(1)) if requires else None
    return found.group(1) if found else None


def outdated_classifiers(got, want):
    """The Django and Python versions in `got` that `want` doesn't have. A bare major version
    (`Python :: 3`) is fine while one of its releases is supported."""
    version = re.compile(r"(Framework :: Django|Programming Language :: Python) :: \d+(\.\d+)?")
    return {
        name
        for name in got - want
        if version.fullmatch(name) and not any(w.startswith(f"{name}.") for w in want)
    }


def by_version(names):
    """Sorted with 3.9 before 3.10."""
    return sorted(
        names, key=lambda name: [int(n) if n.isdigit() else n for n in re.split(r"(\d+)", name)]
    )


def nox_pairs(text):
    """(python, django) pairs from noxfile.py's `_MATRIX = {python: [django, ...]}`."""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "_MATRIX" for t in node.targets
        ):
            matrix = ast.literal_eval(node.value)
            return {(py, dj) for py, djs in matrix.items() for dj in djs}
    return None


def package_dirs(repo):
    return [
        d for d in (os.path.join(repo, "src"), os.path.join(repo, "python")) if os.path.isdir(d)
    ]


def has_dunder_version(repo):
    pattern = re.compile(r"^__version__\s*=", re.MULTILINE)
    for top in package_dirs(repo):
        for root, _dirs, files in os.walk(top):
            for name in files:
                if name.endswith(".py") and pattern.search(read(os.path.join(root, name)) or ""):
                    return os.path.relpath(os.path.join(root, name), repo)
    return None


def recipes(repo):
    r = subprocess.run(["just", "--summary"], cwd=repo, capture_output=True, text=True, check=False)
    return set(r.stdout.split()) if r.returncode == 0 else None


def skips(pyproject):
    if not pyproject or tomllib is None:
        return {}
    try:
        data = tomllib.loads(pyproject)
    except tomllib.TOMLDecodeError:
        return {}
    return data.get("tool", {}).get("django-lib-conventions", {}).get("skip", {})


def git_root(path):
    r = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=path,
        capture_output=True,
        text=True,
        check=False,
    )
    return r.stdout.strip() if r.returncode == 0 else None


def audit(project):
    """The drifts in one Python project and its repo, as (check, message) pairs, and the
    checks it skips."""
    project = os.path.realpath(project)
    repo = os.path.realpath(git_root(project) or project)
    problems = []
    pyproject = read(os.path.join(project, "pyproject.toml"))
    skipped = skips(pyproject)

    def report(check, message):
        if check not in skipped:
            problems.append((check, message))

    def file(rel):
        """The project's copy, else the repo root's."""
        text = read(os.path.join(project, rel))
        return text if text is not None or project == repo else read(os.path.join(repo, rel))

    def root_file(rel):
        return read(os.path.join(repo, rel))

    for rel in IDENTICAL:
        text = root_file(rel) if rel in AT_ROOT else file(rel)
        if text is None:
            report(rel, f"{rel} is missing (copy templates/{rel})")
        elif text != template(rel):
            report(rel, f"{rel} differs from templates/{rel}")

    license_text = file("LICENSE")
    if license_text is None:
        report("LICENSE", "LICENSE is missing (copy templates/LICENSE)")
    elif not license_text.startswith(template("LICENSE")):
        report("LICENSE", "LICENSE doesn't start with templates/LICENSE")

    justfile = file("justfile") or ""
    runs_suite = SUITE_IMPORT in justfile or file("ci/django_suite_allow.txt") is not None
    if runs_suite:
        rel = "ci/compare_django_suite.py"
        if file(rel) != template(rel):
            report(rel, f"{rel} is missing or differs from templates/{rel}")

    have = recipes(project)
    if have is None:
        report("justfile", "`just --summary` failed")
    else:
        for name in RECIPES:
            if name not in have:
                report(name, f"justfile has no `{name}` recipe")

    if file("uv.lock") is None:
        report("uv.lock", "uv.lock is missing (`just sync` runs `uv sync`, which writes it)")

    gitignore = file(".gitignore") or ""
    for entry in (*GITIGNORE, ".cache/") if runs_suite else GITIGNORE:
        if entry not in gitignore.splitlines():
            report(".gitignore", f".gitignore doesn't list {entry}")

    missing = hook_ids(template("pre-commit-config.yaml")) - hook_ids(
        file(".pre-commit-config.yaml")
    )
    if missing:
        report(".pre-commit-config.yaml", f"prek hooks missing: {', '.join(sorted(missing))}")

    want_pairs = workflow_pairs(template(".github/workflows/test.yml"))
    if pyproject is None:
        report("pyproject.toml", "pyproject.toml is missing")
    else:
        want = toml_section(template("pyproject.toml"), "tool.ruff.lint")
        if toml_section(pyproject, "tool.ruff.lint") != want:
            report("ruff", "[tool.ruff.lint] differs from templates/pyproject.toml")
        for line, check in (
            ("line-length = 100", "ruff"),
            ('license = { text = "MIT" }', "license"),
            ('requires-python = ">=3.11"', "python"),
            ("[dependency-groups]", "dev-group"),
            ("[tool.ty.src]", "ty"),
        ):
            if line not in pyproject.splitlines():
                report(check, f"pyproject.toml has no `{line}`")
        if (uv_build := uv_build_requirement(pyproject)) not in (None, UV_BUILD):
            report("build-system", f"pyproject.toml builds with `{uv_build}`, not `{UV_BUILD}`")
        if not re.search(r"""["']pytest-cov\b""", pyproject):
            report("coverage", "pyproject.toml's dev group has no pytest-cov")
        ini_options = toml_section(pyproject, "tool.pytest.ini_options")
        if ini_options:
            report(
                "pytest", "pytest's settings are in [tool.pytest.ini_options], not [tool.pytest]"
            )
        elif not re.search(r"""["']pytest\s*>=\s*(9|[1-9]\d)\b""", pyproject):
            report("pytest", "the dev group has no `pytest>=9`: older ones ignore [tool.pytest]")
        if not any(
            "--typeguard-packages=" in line
            for line in toml_section(pyproject, "tool.pytest") + ini_options
        ):
            report("typeguard", "pytest's addopts has no `--typeguard-packages=`")
        if any(
            re.match(r"""[^#]*["']typeguard\b""", x) for x in toml_section(pyproject, "project")
        ):
            report("typeguard", "typeguard is a dependency of the package, not only of its tests")
        if "branch = true" not in toml_section(pyproject, "tool.coverage.run"):
            report("coverage", "[tool.coverage.run] has no `branch = true`")
        if any(
            line.startswith("fail_under")
            for line in toml_section(pyproject, "tool.coverage.report")
        ):
            report("coverage", "[tool.coverage.report] sets fail_under: coverage isn't a target")
        for key in ("Homepage", "Source", "Issues", "Changelog"):
            if not re.search(rf"^{key} = ", pyproject, re.MULTILINE):
                report("urls", f"pyproject.toml's [project.urls] has no {key}")
        got, want = classifiers(pyproject), version_classifiers(want_pairs)
        if missing := by_version(want - got):
            report("classifiers", f"pyproject.toml's classifiers: add {', '.join(missing)}")
        if outdated := by_version(outdated_classifiers(got, want)):
            report("classifiers", f"pyproject.toml's classifiers: remove {', '.join(outdated)}")
    if found := has_dunder_version(project):
        report("version", f"{found} sets __version__: the version lives in pyproject.toml only")

    test_yml = root_file(".github/workflows/test.yml")
    if test_yml is None:
        report("test.yml", ".github/workflows/test.yml is missing")
    else:
        # A private repo runs CI only by hand: no push or PR triggers to check.
        manual = "workflow_dispatch:" in test_yml and "push:" not in test_yml
        triggers = (
            ()
            if manual
            else (
                ("push:", "push trigger"),
                ("pull_request:", "pull_request trigger"),
                ("paths-ignore:", "`paths-ignore` for docs-only changes"),
                ("cancel-in-progress:", "`concurrency` that cancels a PR's older run"),
            )
        )
        for needle, what in (
            *triggers,
            ("\n  test:", "`test` job"),
            ("\n  lint:", "`lint` job"),
        ):
            if needle not in test_yml:
                report("test.yml", f"test.yml has no {what}")
        if not manual and (jobs := jobs_run_on_drafts(test_yml)):
            report("test.yml", f"test.yml runs on draft PRs: {', '.join(jobs)}")
        if (pairs := standard(workflow_pairs(test_yml))) != want_pairs:
            report("test.yml", f"test.yml's matrix differs: {describe(pairs, want_pairs)}")
    changelog = root_file("CHANGELOG.md")
    if changelog is None:
        report("CHANGELOG.md", "CHANGELOG.md is missing (copy templates/CHANGELOG.md)")
    elif next((line for line in changelog.splitlines() if line.startswith("## ")), None) != (
        "## Unreleased"
    ):
        report("CHANGELOG.md", "CHANGELOG.md's first section isn't `## Unreleased`")

    release = root_file(".github/workflows/release.yml")
    if release is None:
        report("release.yml", ".github/workflows/release.yml is missing")
    else:
        for needle in ('tags: ["[0-9]+.[0-9]+.[0-9]+"]', "environment: pypi", "--notes-file"):
            if needle not in release:
                report("release.yml", f"release.yml has no `{needle}`")
        if "--generate-notes" in release:
            report("release.yml", "release.yml generates its notes: take them from CHANGELOG.md")

    workflows = os.path.join(repo, ".github", "workflows")
    for name in sorted(os.listdir(workflows)) if os.path.isdir(workflows) else ():
        used = re.findall(
            r"^[\s-]*uses:\s*([^\s@]+)@(\S+)",
            read(os.path.join(workflows, name)) or "",
            re.MULTILINE,
        )
        for action, version in sorted(set(used)):
            if version != ACTIONS.get(action, version):
                report("actions", f"{name} uses {action}@{version}, not {ACTIONS[action]}")

    noxfile = file("noxfile.py")
    if noxfile is None:
        report("matrix", "noxfile.py is missing")
    else:
        pairs = nox_pairs(noxfile)
        if pairs is None:
            report("matrix", "noxfile.py has no _MATRIX")
        elif (pairs := standard(pairs)) != want_pairs:
            report("matrix", f"noxfile.py's _MATRIX differs: {describe(pairs, want_pairs)}")

    return problems, skipped


def standard(pairs):
    """Free-threaded sessions (3.14t) are a library's own addition, on top of the standard pairs."""
    return {(py, dj) for py, dj in pairs if not py.endswith("t")}


def describe(got, want):
    parts = []
    if extra := sorted(got - want):
        parts.append("extra " + ", ".join(f"{p}/{d}" for p, d in extra))
    if missing := sorted(want - got):
        parts.append("missing " + ", ".join(f"{p}/{d}" for p, d in missing))
    return "; ".join(parts)


def main(argv):
    repos = argv or [os.path.join(os.path.dirname(HERE), name) for name in libraries()]
    failed = False
    for repo in repos:
        path = os.path.abspath(repo)
        name = (
            os.path.relpath(path, os.path.dirname(git_root(path) or path))
            if os.path.isdir(path)
            else repo
        )
        if not os.path.isdir(path):
            print(f"{name}: not checked out at {repo}")
            failed = True
            continue
        problems, skipped = audit(path)
        for check, reason in sorted(skipped.items()):
            print(f"{name}: skips {check} ({reason})")
        for _check, message in problems:
            print(f"{name}: {message}")
        if problems:
            failed = True
        else:
            print(f"{name}: ok")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
