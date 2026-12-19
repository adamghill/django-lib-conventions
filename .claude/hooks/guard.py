#!/usr/bin/env python3
"""Claude Code hooks shared by every library that follows django-lib-conventions.
Standard library only: it runs on any python3, including one that predates tomllib.

Each repo's .claude/settings.json runs this file with one of these subcommands:

    pre-edit   PreToolUse on Edit|Write|MultiEdit
    post-edit  PostToolUse on Edit|Write|MultiEdit
    pre-bash   PreToolUse on Bash
    stop       Stop

Rules (docs/conventions.md, "Claude Code hooks"):

- Weakening a check needs a person: adding a skip/xfail marker, an entry to
  ci/django_suite_allow.txt, or removing one of the repo's protected calls asks.
- uv.lock (run `uv lock`) and .cache/ (Django checkouts the suite recipes clone) are not
  edited by hand.
- `pip install` is refused: environments come from uv (`just sync`, `uv pip install`).
- A .py file is formatted and fixed with the repo's ruff after each edit.
- Before the agent stops, `just lint` and `just type` run in the project repo and the repos
  its settings list, wherever there are changes.

Per-repo settings, in <repo>/.claude/guard.json (no file: the defaults):

    {
      "protected_calls": ["assert_same_as_stock(", "with stock()"],
      "also_check": ["../dj-mint"]
    }

protected_calls: calls a test must not lose; removing one asks (default: none).
also_check: other repos, relative to this one, that the stop hook checks too (default: none).
"""

import json
import os
import re
import subprocess
import sys

SKIP_MARKERS = re.compile(
    r"pytest\.mark\.(?:skip|skipif|xfail)\b|pytest\.(?:skip|xfail)\(|unittest\.skip|"
    r"@skip(?:If|Unless)?\b|expectedFailure"
)
# `pip install` where a command starts (not inside `grep "pip install"`), after any env vars,
# sudo, a path or `python -m`. `uv pip install` doesn't match: there `uv` starts the command.
PIP_INSTALL = re.compile(
    r"(?:^|[;&|(\n]|\$\()\s*(?:\w+=\S*\s+)*(?:sudo\s+)?"
    r"(?:[\w./-]*python[\d.]*\s+-m\s+|[\w./-]*/)?pip3?\s+install\b"
)


def read_input():
    return json.load(sys.stdin)


def emit(obj):
    print(json.dumps(obj))


def pre_tool(decision, reason):
    emit(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            }
        }
    )


def project_dir(data):
    return os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()


def settings(repo):
    """The repo's .claude/guard.json, or the defaults. A file that doesn't parse counts as
    missing: a hook that crashes on every edit is worse than one without the repo's rules."""
    out = {"protected_calls": [], "also_check": []}
    if not repo:
        return out
    try:
        with open(os.path.join(repo, ".claude", "guard.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return out
    for key in out:
        value = data.get(key, [])
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            out[key] = value
    return out


def protected_pattern(calls):
    """One regex for the protected calls; a call starting with a word character must start a
    word (`differential(` doesn't match `my_differential(`)."""
    if not calls:
        return None
    parts = [(r"\b" if c[:1].isalnum() or c[:1] == "_" else "") + re.escape(c) for c in calls]
    return re.compile("|".join(parts))


def edit_texts(tool_name, tool_input):
    """(text before, text after) for the part of the file this edit touches."""
    path = tool_input.get("file_path", "")
    if tool_name == "Write":
        try:
            with open(path, encoding="utf-8") as f:
                before = f.read()
        except (OSError, UnicodeDecodeError):
            before = ""
        return before, tool_input.get("content", "")
    if tool_name == "MultiEdit":
        edits = tool_input.get("edits", [])
        return (
            "\n".join(e.get("old_string", "") for e in edits),
            "\n".join(e.get("new_string", "") for e in edits),
        )
    return tool_input.get("old_string", ""), tool_input.get("new_string", "")


def allow_entries(text):
    return {ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")}


def repo_root(path):
    d = os.path.dirname(os.path.abspath(path))
    while d != os.path.dirname(d):
        if os.path.exists(os.path.join(d, "pyproject.toml")) and os.path.isdir(
            os.path.join(d, ".git")
        ):
            return d
        d = os.path.dirname(d)
    return None


def pre_edit():
    data = read_input()
    tool_input = data.get("tool_input", {})
    path = os.path.abspath(tool_input.get("file_path", ""))
    parts = path.split(os.sep)
    if os.path.basename(path) == "uv.lock":
        return pre_tool("deny", "uv.lock is generated: change pyproject.toml and run `uv lock`.")
    if ".cache" in parts:
        return pre_tool(
            "deny",
            ".cache/ holds Django checkouts the suite recipes clone: don't edit them. "
            "Fix the library, or list a known failure in ci/django_suite_allow.txt (asks a person).",
        )
    before, after = edit_texts(data.get("tool_name", ""), tool_input)
    reasons = []
    if path.endswith(os.path.join("ci", "django_suite_allow.txt")):
        added = allow_entries(after) - allow_entries(before)
        if added:
            reasons.append(
                f"adds {len(added)} entry(ies) to the Django-suite allowlist. That hides a failure "
                "stock doesn't have: it needs a person to agree it isn't the library's bug."
            )
    if path.endswith(".py"):
        if len(SKIP_MARKERS.findall(after)) > len(SKIP_MARKERS.findall(before)):
            reasons.append("adds a skip/xfail marker. A failing test is a bug to fix, not to skip.")
        calls = settings(repo_root(path) or project_dir(data))["protected_calls"]
        protected = protected_pattern(calls)
        if protected and len(protected.findall(after)) < len(protected.findall(before)):
            reasons.append(
                f"removes a protected call ({', '.join(calls)}, from .claude/guard.json). "
                "Those compare the library against its reference."
            )
    if reasons:
        return pre_tool("ask", "This edit " + " It also ".join(reasons))
    return None


def post_edit():
    data = read_input()
    path = data.get("tool_input", {}).get("file_path", "")
    if not path.endswith(".py") or not os.path.exists(path):
        return
    root = repo_root(path)
    ruff = root and os.path.join(root, ".venv", "bin", "ruff")
    if not ruff or not os.path.exists(ruff):
        return

    def ruff_run(*args):
        return subprocess.run(
            [ruff, *args, path], cwd=root, capture_output=True, text=True, check=False
        )

    ruff_run("format", "--quiet")
    # F401 stays: an import added in one edit is used by the next one.
    ruff_run("check", "--fix", "--quiet", "--unfixable", "F401")
    left = ruff_run("check", "--output-format", "concise", "--quiet")
    if left.returncode != 0 and left.stdout.strip():
        emit(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": "ruff still reports (fix these, or `# noqa: CODE - <why>`):\n"
                    + left.stdout.strip(),
                }
            }
        )


def pre_bash():
    data = read_input()
    command = data.get("tool_input", {}).get("command", "")
    if PIP_INSTALL.search(command):
        return pre_tool(
            "deny",
            "Don't use pip: environments come from uv. Run `just sync`, or "
            "`uv pip install --python .venv <pkg>` for a one-off; add lasting deps to "
            "pyproject.toml's dev group.",
        )
    return None


def changed(repo):
    out = subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=False
    ).stdout
    return any(line[3:].endswith((".py", ".toml")) for line in out.splitlines())


def recipes(repo):
    out = subprocess.run(
        ["just", "--summary"], cwd=repo, capture_output=True, text=True, check=False
    ).stdout
    return set(out.split())


def repos_to_check(project):
    seen, out = set(), []
    for path in [project, *(os.path.join(project, p) for p in settings(project)["also_check"])]:
        repo = os.path.realpath(path)
        if repo not in seen and os.path.isdir(os.path.join(repo, ".git")):
            seen.add(repo)
            out.append(repo)
    return out


def stop():
    data = read_input()
    failures = []
    for repo in repos_to_check(project_dir(data)):
        if not changed(repo):
            continue
        have = recipes(repo)
        for recipe in ("lint", "type"):
            if recipe not in have:
                continue
            r = subprocess.run(
                ["just", recipe], cwd=repo, capture_output=True, text=True, check=False
            )
            if r.returncode != 0:
                tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-15:])
                failures.append(f"{os.path.basename(repo)}: `just {recipe}` failed\n{tail}")
    if not failures:
        return
    report = "\n\n".join(failures)
    if data.get("stop_hook_active"):
        # Already sent back once: report without blocking again, so this can't loop.
        emit({"systemMessage": "lint/type checks still failing:\n" + report})
        return
    emit(
        {
            "decision": "block",
            "reason": "Before stopping, fix these (`just fmt` fixes formatting):\n\n" + report,
        }
    )


if __name__ == "__main__":
    {"pre-edit": pre_edit, "post-edit": post_edit, "pre-bash": pre_bash, "stop": stop}[
        sys.argv[1]
    ]()
