# List commands
_default:
    just --list --unsorted --justfile {{ justfile() }}

# Set up .venv with the dev group and install the git hooks
sync:
    uv sync
    uvx prek install

# Check libraries against templates/ (no args: LIBRARIES and libraries.local.txt)
audit *REPOS:
    python3 audit.py {{ REPOS }}

# Tests for the hook, the audit and the triage skill
test *ARGS:
    .venv/bin/python -m pytest {{ ARGS }}

# Lint Python
lint:
    .venv/bin/ruff check audit.py .claude/hooks .claude/skills tests
    .venv/bin/ruff format --check audit.py .claude/hooks .claude/skills tests

# Format Python
fmt:
    .venv/bin/ruff format audit.py .claude/hooks .claude/skills tests
    .venv/bin/ruff check --fix audit.py .claude/hooks .claude/skills tests

# Functions with a cyclomatic complexity over MAX: a reason to look, not to split. Never fails
complexity MAX="10":
    .venv/bin/ruff check --select C901 --config "lint.mccabe.max-complexity={{ MAX }}" --output-format concise --exit-zero audit.py .claude/hooks .claude/skills

# Type-check the hook, the audit and the triage skill
type:
    .venv/bin/ty check

# Lint, type-check and test: run before you commit
check: lint type test
