"""guard.py, run the way Claude Code runs it: JSON on stdin, a subcommand, JSON out."""

import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, ".claude", "hooks", "guard.py")


def run(subcommand, data, project):
    r = subprocess.run(
        [sys.executable, GUARD, subcommand],
        input=json.dumps(data),
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)},
    )
    return json.loads(r.stdout) if r.stdout.strip() else None


def decision(out):
    return out and out["hookSpecificOutput"]["permissionDecision"]


def make_repo(path, guard=None, justfile=None):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    if guard is not None:
        (path / ".claude").mkdir()
        (path / ".claude" / "guard.json").write_text(json.dumps(guard))
    if justfile is not None:
        (path / "justfile").write_text(justfile)
    # Committed, so only what a test adds afterwards counts as a change
    git = [
        "git",
        "-C",
        str(path),
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "-c",
        "commit.gpgsign=false",
    ]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "--no-verify", "-m", "start"], check=True)
    return path


def edit(path, old, new):
    return {
        "tool_name": "Edit",
        "tool_input": {"file_path": str(path), "old_string": old, "new_string": new},
    }


@pytest.fixture
def repo(tmp_path):
    return make_repo(
        tmp_path / "lib", guard={"protected_calls": ["assert_same_as_stock(", "with stock()"]}
    )


def test_pip_install_is_refused(repo):
    out = run("pre-bash", {"tool_input": {"command": "pip install django"}}, repo)
    assert decision(out) == "deny"


@pytest.mark.parametrize(
    "command", ["uv pip install --python .venv x", 'grep "pip install" README.md', "just sync"]
)
def test_other_commands_pass(repo, command):
    assert run("pre-bash", {"tool_input": {"command": command}}, repo) is None


def test_uv_lock_is_not_edited_by_hand(repo):
    assert decision(run("pre-edit", edit(repo / "uv.lock", "a", "b"), repo)) == "deny"


def test_cache_is_not_edited(repo):
    out = run("pre-edit", edit(repo / ".cache" / "django-6.1" / "x.py", "a", "b"), repo)
    assert decision(out) == "deny"


def test_removing_a_protected_call_asks(repo):
    out = run(
        "pre-edit", edit(repo / "tests" / "t.py", "assert_same_as_stock(x)", "assert x"), repo
    )
    assert decision(out) == "ask"
    assert "assert_same_as_stock(" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_a_repo_without_settings_protects_nothing(tmp_path):
    bare = make_repo(tmp_path / "bare")
    assert run("pre-edit", edit(bare / "t.py", "assert_same_as_stock(x)", "x"), bare) is None


def test_protected_calls_come_from_the_edited_files_repo(tmp_path, repo):
    # A session started in another repo edits this one: this repo's settings apply.
    other = make_repo(tmp_path / "home")
    out = run("pre-edit", edit(repo / "t.py", "with stock():", "if True:"), other)
    assert decision(out) == "ask"


def test_a_call_inside_a_longer_name_isnt_protected(repo):
    assert run("pre-edit", edit(repo / "t.py", "my_assert_same_as_stock(x)", "x"), repo) is None


def test_a_broken_settings_file_counts_as_missing(tmp_path):
    broken = make_repo(tmp_path / "broken")
    (broken / ".claude").mkdir()
    (broken / ".claude" / "guard.json").write_text("{not json")
    assert run("pre-edit", edit(broken / "t.py", "assert_same_as_stock(x)", "x"), broken) is None


def test_adding_a_skip_marker_asks(repo):
    out = run(
        "pre-edit", edit(repo / "t.py", "def test():", "@pytest.mark.skip\ndef test():"), repo
    )
    assert decision(out) == "ask"


def test_adding_a_suite_allowlist_entry_asks(repo):
    path = repo / "ci" / "django_suite_allow.txt"
    out = run("pre-edit", edit(path, "# header", "# header\nforms_tests.Test.test_x"), repo)
    assert decision(out) == "ask"


FAILING = "lint:\n    echo lint-broke; exit 1\ntype:\n    true\n"


def test_stop_checks_the_project_and_the_repos_it_lists(tmp_path):
    sibling = make_repo(tmp_path / "sibling", justfile=FAILING)
    home = make_repo(tmp_path / "home", guard={"also_check": ["../sibling"]}, justfile=FAILING)
    (sibling / "x.py").write_text("")  # an uncommitted change in the sibling only
    out = run("stop", {}, home)
    assert out["decision"] == "block"
    assert "sibling: `just lint` failed" in out["reason"]
    assert "home:" not in out["reason"]  # no changes there


def test_stop_ignores_repos_it_wasnt_told_about(tmp_path):
    sibling = make_repo(tmp_path / "sibling", justfile=FAILING)
    home = make_repo(tmp_path / "home", justfile=FAILING)
    (sibling / "x.py").write_text("")
    assert run("stop", {}, home) is None


def test_stop_skips_a_missing_recipe(tmp_path):
    home = make_repo(tmp_path / "home", justfile="type:\n    true\n")
    (home / "x.py").write_text("")
    assert run("stop", {}, home) is None


def test_stop_reports_without_blocking_the_second_time(tmp_path):
    home = make_repo(tmp_path / "home", justfile=FAILING)
    (home / "x.py").write_text("")
    out = run("stop", {"stop_hook_active": True}, home)
    assert "systemMessage" in out and "decision" not in out
