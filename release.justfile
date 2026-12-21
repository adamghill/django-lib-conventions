# The release recipe. A library imports this file; django-lib-conventions must be checked out
# beside it:
#
#     import? '../django-lib-conventions/release.justfile'
#
# `just release 0.4.0` checks, bumps the version, moves CHANGELOG.md's `## Unreleased` notes
# under `## 0.4.0`, commits and tags. It doesn't push: a version on PyPI can't be taken back, so
# that step stays yours (`git push origin main v0.4.0`), and release.yml does the rest.
#
# The Python project is the justfile's folder, or python/ if that has no pyproject.toml
# (dj-lsp). A library that keeps a version anywhere else defines `_release-version VERSION`
# (dj-lsp: vscode/package.json); it runs after `uv version`, and the commit takes its changes.

# Release VERSION (X.Y.Z): check, bump, move the CHANGELOG notes, commit and tag; you push
release VERSION:
    #!/usr/bin/env bash
    set -euo pipefail
    cd "{{ justfile_directory() }}"
    fail() { echo "release: $*" >&2; exit 1; }
    VERSION="{{ VERSION }}"
    VERSION="${VERSION#v}"
    [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "VERSION is X.Y.Z, not {{ VERSION }}"
    PROJECT=.
    [ -f pyproject.toml ] || PROJECT=python
    [ "$(git branch --show-current)" = main ] || fail "release from main"
    [ -z "$(git status --porcelain)" ] || fail "the working tree has changes"
    git fetch --quiet origin main
    [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || fail "main and origin/main differ"
    if git rev-parse -q --verify "refs/tags/v$VERSION" >/dev/null; then fail "v$VERSION is tagged already"; fi
    [ "$(grep -m1 '^## ' CHANGELOG.md)" = "## Unreleased" ] || fail "CHANGELOG.md's first section isn't ## Unreleased"
    awk '$0=="## Unreleased"{f=1;next} /^## /{f=0} f' CHANGELOG.md | grep -q '[^[:space:]]' \
      || fail "CHANGELOG.md has nothing under ## Unreleased"

    just check
    if just --summary | tr ' ' '\n' | grep -qx test-django-suite-all; then just test-django-suite-all; fi

    uv version --project "$PROJECT" --no-sync "$VERSION"
    if just --show _release-version >/dev/null 2>&1; then just _release-version "$VERSION"; fi
    awk -v v="$VERSION" '!done && $0=="## Unreleased"{print; print ""; print "## " v; done=1; next} {print}' \
      CHANGELOG.md > CHANGELOG.md.new
    mv CHANGELOG.md.new CHANGELOG.md
    git add -u
    git commit --quiet -m "Release v$VERSION"
    git tag -a "v$VERSION" -m "v$VERSION"
    echo
    echo "Tagged v$VERSION. Read the commit (git show), then publish:"
    echo "    git push origin main v$VERSION"
