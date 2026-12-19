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

# Tests for the hook and the audit
test *ARGS:
    .venv/bin/python -m pytest {{ ARGS }}

# Lint Python
lint:
    .venv/bin/ruff check audit.py .claude/hooks tests
    .venv/bin/ruff format --check audit.py .claude/hooks tests

# Format Python
fmt:
    .venv/bin/ruff format audit.py .claude/hooks tests
    .venv/bin/ruff check --fix audit.py .claude/hooks tests

# Type-check the hook and the audit
type:
    .venv/bin/ty check

# Lint, type-check and test: run before you commit
check: lint type test
