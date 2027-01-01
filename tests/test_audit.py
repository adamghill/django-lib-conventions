"""audit.py: the templates pass their own audit, and each kind of drift is reported."""

import importlib.util
import os
import shutil

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("audit", os.path.join(ROOT, "audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

PLACEHOLDERS = {
    "{{name}}": "dj-example",
    "{{module}}": "dj_example",
    "{{module_flat}}": "djexample",
    "{{description}}": "An example library.",
}


@pytest.fixture
def library(tmp_path):
    """A library started from templates/ the way docs/conventions.md says, beside this repo
    so its justfile's imports resolve."""
    (tmp_path / "django-lib-conventions").symlink_to(ROOT)
    repo = tmp_path / "dj-example"
    shutil.copytree(os.path.join(ROOT, "templates"), repo)
    for path in repo.rglob("*"):
        if path.is_file():
            text = path.read_text()
            for placeholder, value in PLACEHOLDERS.items():
                text = text.replace(placeholder, value)
            path.write_text(text)
    for kept, name in audit.RENAMED.items():
        (repo / kept).rename(repo / name)
    (repo / "uv.lock").write_text("")
    (repo / "src" / "dj_example").mkdir(parents=True)
    (repo / "src" / "dj_example" / "__init__.py").write_text("")
    return repo


def messages(repo):
    problems, _skipped = audit.audit(str(repo))
    return [message for _check, message in problems]


def test_a_library_started_from_the_templates_passes(library):
    assert messages(library) == []


def test_templates_leave_no_placeholder_unlisted():
    for root, _dirs, files in os.walk(os.path.join(ROOT, "templates")):
        for name in files:
            with open(os.path.join(root, name), encoding="utf-8") as f:
                text = f.read()
            for found in set(audit.re.findall(r"\{\{[a-z_]+\}\}", text)):
                assert found in PLACEHOLDERS, f"{name}: {found} isn't in docs/conventions.md's list"


def test_identical_files_must_match(library):
    (library / ".python-version").write_text("3.14\n")
    assert messages(library) == [".python-version differs from templates/.python-version"]


def test_a_ruff_rule_change_is_drift(library):
    path = library / "pyproject.toml"
    path.write_text(path.read_text().replace('    "S101",     # assert\n', ""))
    assert messages(library) == ["[tool.ruff.lint] differs from templates/pyproject.toml"]


def test_a_comment_line_in_the_ruff_block_is_not_drift(library):
    path = library / "pyproject.toml"
    path.write_text(path.read_text().replace("select = [", "# a note\nselect = ["))
    assert messages(library) == []


def test_a_missing_recipe_is_drift(library):
    path = library / "justfile"
    text = path.read_text()
    start = text.index("# Build the sdist")
    end = text.index("\n\n", start)
    path.write_text(text[:start] + text[end + 2 :])
    assert messages(library) == ["justfile has no `build` recipe"]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('    "pytest-cov",\n', "", "pyproject.toml's dev group has no pytest-cov"),
        ("branch = true\n", "", "[tool.coverage.run] has no `branch = true`"),
        (
            "show_missing = true\n",
            "show_missing = true\nfail_under = 100\n",
            "[tool.coverage.report] sets fail_under: coverage isn't a target",
        ),
    ],
)
def test_coverage_config_drift(library, old, new, message):
    path = library / "pyproject.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    assert messages(library) == [message]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            ', "--typeguard-packages=dj_example"',
            "",
            "pytest's addopts has no `--typeguard-packages=`",
        ),
        (
            'dependencies = ["django>=5.2"]',
            'dependencies = [\n    "django>=5.2",\n    "typeguard>=4",\n]',
            "typeguard is a dependency of the package, not only of its tests",
        ),
    ],
)
def test_typeguard_drift(library, old, new, message):
    path = library / "pyproject.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    assert messages(library) == [message]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            "[tool.pytest]",
            "[tool.pytest.ini_options]",
            "pytest's settings are in [tool.pytest.ini_options], not [tool.pytest]",
        ),
        (
            '"pytest>=9"',
            '"pytest>=8.4"',
            "the dev group has no `pytest>=9`: older ones ignore [tool.pytest]",
        ),
    ],
)
def test_pytest_settings_drift(library, old, new, message):
    path = library / "pyproject.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    assert messages(library) == [message]


@pytest.mark.parametrize(
    ("requires", "drift"),
    [
        ('["uv_build>=0.8.12,<0.9.0"]', "uv_build>=0.8.12,<0.9.0"),
        ('[\n    "uv_build", # any\n]', "uv_build"),
        (f'["{audit.UV_BUILD}"]', None),
        ('["maturin>=1.5,<2"]', None),
    ],
)
def test_an_old_uv_build_pin_is_drift(library, requires, drift):
    path = library / "pyproject.toml"
    text = path.read_text()
    assert 'requires = ["hatchling>=1.24"]' in text
    path.write_text(text.replace('requires = ["hatchling>=1.24"]', f"requires = {requires}"))
    assert messages(library) == (
        [f"pyproject.toml builds with `{drift}`, not `{audit.UV_BUILD}`"] if drift else []
    )


def test_a_dunder_version_is_drift(library):
    (library / "src" / "dj_example" / "__init__.py").write_text('__version__ = "1.0"\n')
    assert messages(library) == [
        "src/dj_example/__init__.py sets __version__: the version lives in pyproject.toml only"
    ]


def test_a_skip_with_its_reason_silences_a_check(library):
    path = library / "pyproject.toml"
    path.write_text(path.read_text() + '\n[tool.django-lib-conventions.skip]\nbuild = "no sdist"\n')
    path = library / "justfile"
    text = path.read_text()
    start = text.index("# Build the sdist")
    end = text.index("\n\n", start)
    path.write_text(text[:start] + text[end + 2 :])
    problems, skipped = audit.audit(str(library))
    assert problems == []
    assert skipped == {"build": "no sdist"}


def test_a_license_may_add_another_projects_notice(library):
    path = library / "LICENSE"
    path.write_text(path.read_text() + "\n---\n\nsrc/x.py is derived from y, under MIT.\n")
    assert messages(library) == []


def test_matrix_pairs_from_include_and_exclude_forms_agree():
    include = """
        include:
          - { python: "3.11", django: "django>=5.2,<6.0" }
          - { python: "3.12", django: "django>=5.2,<6.0" }
    """
    exclude = """
        python: ["3.11", "3.12"]
        django: ["django>=5.2,<6.0", "django>=6.0,<6.1"]
        exclude:
          - { python: "3.11", django: "django>=6.0,<6.1" }
          - { python: "3.12", django: "django>=6.0,<6.1" }
    """
    assert (
        audit.workflow_pairs(include)
        == audit.workflow_pairs(exclude)
        == {
            ("3.11", "django>=5.2,<6.0"),
            ("3.12", "django>=5.2,<6.0"),
        }
    )


def test_a_matrix_pair_missing_from_the_noxfile_is_drift(library):
    path = library / "noxfile.py"
    path.write_text(path.read_text().replace('"3.11": ["django>=5.2,<6.0"],', '"3.11": [],'))
    assert messages(library) == ["noxfile.py's _MATRIX differs: missing 3.11/django>=5.2,<6.0"]


def edit_classifiers(library, *replacements):
    path = library / "pyproject.toml"
    text = path.read_text()
    for old, new in replacements:
        assert old in text
        text = text.replace(old, new)
    path.write_text(text)


def test_missing_version_classifiers_are_drift(library):
    edit_classifiers(
        library,
        ('    "Framework :: Django",\n', ""),
        ('    "Framework :: Django :: 6.1",\n', ""),
        ('    "Programming Language :: Python :: 3.14",', '    # "Python :: 3.14",'),
    )
    assert messages(library) == [
        "pyproject.toml's classifiers: add Framework :: Django, Framework :: Django :: 6.1, "
        "Programming Language :: Python :: 3.14"
    ]


def test_a_pyproject_without_classifiers_is_drift(library):
    edit_classifiers(library, ("classifiers = [", "keywords = ["))
    (message,) = messages(library)
    assert message.startswith("pyproject.toml's classifiers: add Framework :: Django, ")


def test_unsupported_version_classifiers_are_drift(library):
    edit_classifiers(
        library,
        (
            '    "Framework :: Django :: 5.2",\n',
            '    "Framework :: Django :: 4",\n'
            '    "Framework :: Django :: 4.2",\n'
            '    "Framework :: Django :: 5.2",\n'
            '    "Programming Language :: Python :: 3.10",\n'
            '    "Programming Language :: Python :: 3.9",\n',
        ),
    )
    assert messages(library) == [
        "pyproject.toml's classifiers: remove Framework :: Django :: 4, "
        "Framework :: Django :: 4.2, Programming Language :: Python :: 3.9, "
        "Programming Language :: Python :: 3.10"
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (':: Python :: 3"', ':: Python :: 3 :: Only"'),
        ('    "Programming Language :: Python :: 3",\n', ""),
        ('    "Framework :: Django :: 5.2",\n', '  "Framework :: Django :: 5.2", # LTS\n'),
        ("4 - Beta", "5 - Production/Stable"),
        ("OS Independent", "MacOS"),
        (
            '    "Framework :: Django :: 5.2",\n    "Framework :: Django :: 6.0",\n',
            '    "Framework :: Django :: 6.0",\n    "Framework :: Django :: 5.2",\n',
        ),
    ],
)
def test_other_classifier_differences_are_not_drift(library, old, new):
    edit_classifiers(library, (old, new))
    assert messages(library) == []


def test_a_missing_hook_is_drift(library):
    path = library / ".pre-commit-config.yaml"
    path.write_text(path.read_text().replace("- id: troml\n", "- id: other\n"))
    assert messages(library) == ["prek hooks missing: troml"]


def test_the_classifier_check_can_be_skipped(library):
    edit_classifiers(library, ('    "Framework :: Django :: 6.0",\n', ""))
    path = library / "pyproject.toml"
    path.write_text(
        path.read_text() + '\n[tool.django-lib-conventions.skip]\nclassifiers = "6.1 only"\n'
    )
    assert messages(library) == []


def test_the_templates_classifiers_match_its_matrix():
    """The audit takes the versions from test.yml, so a new series there needs its classifier."""
    want = audit.version_classifiers(
        audit.workflow_pairs(audit.template(".github/workflows/test.yml"))
    )
    got = audit.classifiers(audit.template("pyproject.toml"))
    assert want <= got
    assert audit.outdated_classifiers(got, want) == set()


@pytest.mark.parametrize(
    ("removed", "message"),
    [
        ("paths-ignore:", "test.yml has no `paths-ignore` for docs-only changes"),
        ("cancel-in-progress:", "test.yml has no `concurrency` that cancels a PR's older run"),
    ],
)
def test_ci_that_spends_minutes_on_docs_or_stale_runs_is_drift(library, removed, message):
    path = library / ".github" / "workflows" / "test.yml"
    path.write_text(path.read_text().replace(removed, "# " + removed.rstrip(":") + " removed"))
    assert messages(library) == [message]


@pytest.mark.parametrize("job", ["test", "lint", "build"])
def test_a_job_that_runs_on_draft_prs_is_drift(library, job):
    path = library / ".github" / "workflows" / "test.yml"
    text = path.read_text()
    condition = "    if: github.event_name == 'push' || !github.event.pull_request.draft\n"
    assert f"  {job}:\n{condition}" in text
    path.write_text(text.replace(f"  {job}:\n{condition}", f"  {job}:\n"))
    assert messages(library) == [f"test.yml runs on draft PRs: {job}"]


def test_a_private_repos_manual_only_ci_passes(library):
    path = library / ".github" / "workflows" / "test.yml"
    text = path.read_text()
    path.write_text(
        text[: text.index("on:")] + "on:\n  workflow_dispatch:\n\n" + text[text.index("jobs:") :]
    )
    assert messages(library) == []


def test_free_threaded_sessions_are_an_allowed_addition(library):
    path = library / "noxfile.py"
    path.write_text(
        path.read_text().replace('"3.14": [', '"3.14t": ["django>=6.1,<7.0"],\n    "3.14": [')
    )
    assert messages(library) == []


def subfolder_layout(library):
    """The Python project in python/, the repo-level files at the git root, like dj-lsp."""
    import subprocess

    project = library / "python"
    project.mkdir()
    for name in ("pyproject.toml", "uv.lock", "noxfile.py", "src", "ci", "LICENSE"):
        (library / name).rename(project / name)
    subprocess.run(["git", "init", "-q", str(library)], check=True)
    return project


def test_a_project_in_a_subfolder_passes(library):
    project = subfolder_layout(library)
    assert messages(project) == []


def test_root_only_files_are_not_read_from_the_project(library):
    project = subfolder_layout(library)
    (project / ".claude").mkdir()
    (library / ".claude" / "settings.json").rename(project / ".claude" / "settings.json")
    assert messages(project) == [
        ".claude/settings.json is missing (copy templates/.claude/settings.json)"
    ]


def test_the_projects_own_copy_wins_over_the_roots(library):
    project = subfolder_layout(library)
    (project / ".python-version").write_text("3.13\n")
    assert messages(project) == [".python-version differs from templates/.python-version"]


def test_private_libraries_come_from_the_local_list(tmp_path, monkeypatch):
    local = tmp_path / "libraries.local.txt"
    monkeypatch.setattr(audit, "LOCAL_LIBRARIES", str(local))
    assert audit.libraries() == list(audit.LIBRARIES)
    local.write_text("# not public yet\n\ndj-secret\n")
    assert audit.libraries() == [*audit.LIBRARIES, "dj-secret"]


def test_a_release_recipe_comes_from_the_shared_import(library):
    path = library / "justfile"
    path.write_text(
        path.read_text().replace("import? '../django-lib-conventions/release.justfile'\n", "")
    )
    assert messages(library) == ["justfile has no `release` recipe"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (None, "CHANGELOG.md is missing (copy templates/CHANGELOG.md)"),
        (
            "# Changelog\n\n## 0.1.0\n\n- First release.\n",
            "CHANGELOG.md's first section isn't `## Unreleased`",
        ),
    ],
)
def test_a_changelog_starts_with_unreleased(library, text, message):
    path = library / "CHANGELOG.md"
    if text is None:
        path.unlink()
    else:
        path.write_text(text)
    assert messages(library) == [message]


def test_release_notes_generated_by_github_are_drift(library):
    path = library / ".github" / "workflows" / "release.yml"
    text = path.read_text()
    start = text.index("      - name: Take the release notes")
    end = text.index("      - run: uv build")
    text = text[:start] + text[end:]
    path.write_text(text.replace('--notes-file "$RUNNER_TEMP/notes.md"', "--generate-notes"))
    assert messages(library) == [
        "release.yml has no `--notes-file`",
        "release.yml generates its notes: take them from CHANGELOG.md",
    ]


def test_a_v_prefix_on_release_tags_is_drift(library):
    path = library / ".github" / "workflows" / "release.yml"
    path.write_text(path.read_text().replace('tags: ["[0-9]+.[0-9]+.[0-9]+"]', 'tags: ["v*"]'))
    assert messages(library) == ['release.yml has no `tags: ["[0-9]+.[0-9]+.[0-9]+"]`']


def test_an_old_action_version_is_drift_in_any_workflow(library):
    path = library / ".github" / "workflows" / "docs.yml"
    path.write_text(
        "steps:\n"
        "  - uses: actions/checkout@v4\n"
        "  - name: Set up Python\n"
        "    uses: actions/setup-python@v5\n"
        "  - uses: astral-sh/setup-uv@v7\n"
        "  - uses: pypa/gh-action-pypi-publish@release/v1\n"
    )
    assert messages(library) == [
        "docs.yml uses actions/checkout@v4, not v7",
        "docs.yml uses actions/setup-python@v5, not v7",
    ]


def test_this_repos_own_workflow_uses_the_same_actions():
    with open(os.path.join(ROOT, ".github", "workflows", "test.yml"), encoding="utf-8") as f:
        used = dict(audit.re.findall(r"uses: ([^\s@]+)@(\S+)", f.read()))
    assert used == {action: audit.ACTIONS[action] for action in used}
