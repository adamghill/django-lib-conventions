# Django's own test suite, for libraries that patch Django. A library imports this file and
# adds its own recipes; django-lib-conventions must be checked out beside it:
#
#     import? '../django-lib-conventions/django-suite.justfile'
#
# `import?` skips a missing file, so a checkout without django-lib-conventions still works,
# without these two recipes.
#
# The recipes are test-django-suite and test-django-suite-all. A library that imports them sets:
#
#     suite_settings := "djmint_sqlite"  # ci/<suite_settings>.py: test_sqlite + the library
#     suite_runtests_args := ""          # extra runtests.py args for both runs ("--parallel=auto")
#     suite_packages := ""               # extra installs for test-django-suite-all's venvs
#
# All three are required: this file sets no defaults, because overriding one would need
# `set allow-duplicate-variables`, and a setting may appear only once across a justfile and
# its imports; this file leaves that choice to the library.
#
# The run: the library's settings first; if anything fails, stock's test_sqlite on the same
# modules, then ci/compare_django_suite.py fails on any failure stock doesn't share unless it
# is listed in ci/django_suite_allow.txt.

# Django release series the libraries support; `test-django-suite-all` runs each one
django_series := "5.2 6.0 6.1"

# Tests the release installed in .venv (or in $SUITE_PY's venv). Its source is cloned into .cache/
# once, from a local Django checkout at $DJANGO_SRC if set, otherwise from GitHub. The suite's
# optional deps (black, docutils, ...) are installed too; a missing one shows up as errors on
# both sides of the comparison, so install failures are tolerated.
# Run Django's own test suite with the library installed (ARGS = modules, empty = full suite)
test-django-suite *ARGS:
    #!/usr/bin/env bash
    set -euo pipefail
    ROOT="{{ justfile_directory() }}"
    PY="${SUITE_PY:-$ROOT/.venv/bin/python}"
    VERSION=$("$PY" -c "import django; print(django.get_version())")
    SRC="$ROOT/.cache/django-$VERSION"
    if [ ! -d "$SRC/tests" ]; then
      if [ -n "${DJANGO_SRC:-}" ] && [ -d "$DJANGO_SRC/.git" ]; then
        git -C "$DJANGO_SRC" rev-parse -q --verify "refs/tags/$VERSION" >/dev/null \
          || git -C "$DJANGO_SRC" fetch --quiet origin tag "$VERSION"
        git clone --quiet --depth 1 --branch "$VERSION" "file://$DJANGO_SRC" "$SRC"
      else
        git clone --depth 1 --branch "$VERSION" https://github.com/django/django "$SRC"
      fi
    fi
    cp "$ROOT/ci/{{ suite_settings }}.py" "$SRC/tests/"
    uv pip install -q --python "$PY" -r "$SRC/tests/requirements/py3.txt" || true
    cd "$SRC/tests"
    set +e
    "$PY" runtests.py --settings={{ suite_settings }} --noinput {{ suite_runtests_args }} {{ ARGS }} 2>&1 | tee fast.log
    FAST=${PIPESTATUS[0]}
    set -e
    echo "{{ suite_settings }} runtests exit=$FAST"
    if [ "$FAST" -eq 0 ]; then exit 0; fi
    if ! grep -qE "^(FAIL|ERROR): " fast.log; then
      echo "runtests exited $FAST without FAIL/ERROR lines - crash or env issue" >&2
      exit 1
    fi
    echo "--- failures found; running stock baseline ---"
    set +e  # stock may fail too (environment-dependent tests): the comparison decides
    "$PY" runtests.py --settings=test_sqlite --noinput {{ suite_runtests_args }} {{ ARGS }} 2>&1 | tee baseline.log
    echo "baseline runtests exit=${PIPESTATUS[0]}"
    set -e
    "$PY" "$ROOT/ci/compare_django_suite.py" baseline.log fast.log "$ROOT/ci/django_suite_allow.txt"

# Each series gets its own venv under .cache/, with that series' latest release.
# Run Django's own test suite on every series in django_series (ARGS = modules)
test-django-suite-all *ARGS:
    #!/usr/bin/env bash
    set -uo pipefail
    ROOT="{{ justfile_directory() }}"
    FAILED=()
    for SERIES in {{ django_series }}; do
      VENV="$ROOT/.cache/venv-django-$SERIES"
      echo "=== Django $SERIES ==="
      [ -x "$VENV/bin/python" ] || uv venv -q --python "$ROOT/.venv/bin/python" "$VENV"
      if ! uv pip install -q --python "$VENV/bin/python" --upgrade \
          -e "$ROOT" {{ suite_packages }} "django~=$SERIES.0" tblib; then
        FAILED+=("$SERIES (install)"); continue
      fi
      SUITE_PY="$VENV/bin/python" just --justfile "{{ justfile() }}" test-django-suite {{ ARGS }} \
        || FAILED+=("$SERIES")
    done
    if [ ${#FAILED[@]} -gt 0 ]; then echo "FAILED: ${FAILED[*]}" >&2; exit 1; fi
    echo "all passed: {{ django_series }}"
