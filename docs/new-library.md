# Starting a new library

How a library goes from an idea to a release. [`conventions.md`](conventions.md) and
[`libraries.md`](libraries.md) hold the rules a library follows once it exists. This page is the order of work before that. Each stage ends with a
gate. A library that can't pass a gate stops there, and the reason is written down.

The examples come from [dj-mint](https://github.com/adamghill/dj-mint) and
[dj-spry](https://github.com/adamghill/dj-spry).

## 1. Idea: where the time goes

Before you write the library, measure stock Django.

- **Profile the cost and break it into parts.** dj-mint's profiles of ordinary reads found two
  costs that weren't the database: compiling the same `Query` again on every request, and
  building model instances row by row in Python
  ([ADR 0001](https://github.com/adamghill/dj-mint/blob/main/docs/adr/0001-keep-djangos-query-and-connection.md)).
  dj-spry measured stock `runserver` at ~1.2 s per reload, most of it re-importing code that
  never changes between saves
  ([ADR 0001](https://github.com/adamghill/dj-spry/blob/main/docs/adr/0001-fork-from-a-preloaded-zygote.md)).
- **Estimate the ceiling from those numbers.** The estimate is what the prototype is later
  checked against.
- **Survey what already exists, and measure it.** If an existing library does the job fast
  enough, use it or contribute to it. If none does, record why. dj-mint weighed a separate fast
  ORM (djox) and a custom database backend, and dj-spry weighed django-watchfiles. Each recorded
  why it didn't use them under "Alternatives considered" in its ADR 0001.
- **Decide whether it's a drop-in.** A library that replaces stock behaviour promises that code
  using it can't tell it's installed: the same output, types, errors and queries as stock
  (dj-mint
  [ADR 0007](https://github.com/adamghill/dj-mint/blob/main/docs/adr/0007-code-must-not-be-able-to-tell.md);
  dj-spry: "behave like stock runserver, only faster"). A library with its own API is judged
  against the libraries it competes with instead.
- **Decide whether it needs its own library.** Ask in this order:
  1. *What knowledge does it need?* Put it where that knowledge already lives: dj-mint knows
     queries and rows, dj-encore knows JSON bytes.
  2. *Would someone want it without the rest?* If so, that's a case for its own library.
     dj-encore is useful with no ORM at all, so it isn't part of dj-mint.
  3. *Does it make a different promise?* A drop-in, a new API that people write code against,
     and an opt-in that can change behaviour (a cache that can serve stale data) belong in
     separate libraries.
  4. *Does it only join two libraries?* Then it's an optional integration in the one that calls
     the other, not a third package.

**Gate:** a written record (a first ADR, or a `docs/plan.md`) with the measured cost, the
estimated win, why nothing that exists already does this, and why it isn't part of an existing
library.

## 2. Prototype: the narrowest slice

- **Build the smallest piece that tests the estimate.** dj-mint replaced only the per-row work
  and the per-query compile, and left Django's `Query`, compiler and connection alone.
- **Throwaway code can go in `docs/research/`.** The rules in `conventions.md` don't apply yet.
- **For a drop-in library, compare against stock from the first test.** Check the output, its
  exact types and its exceptions (dj-mint
  [ADR 0015](https://github.com/adamghill/dj-mint/blob/main/docs/adr/0015-test-against-stock.md)).
  A prototype that's fast but differs from stock has not answered the question.

**Gate:** output identical to stock (or, for a library with its own API, correct by its tests),
and faster than stock on the case from stage 1.

## 3. Benchmark: against stock and the alternatives

- **Measure what an app runs,** not a hand-wired piece of it (dj-mint
  [ADR 0019](https://github.com/adamghill/dj-mint/blob/main/docs/adr/0019-benchmarks-measure-what-apps-run.md)).
- **Check that the outputs match before timing, warm up first, and show the noise.** A cold
  first run can show a speedup that isn't there. Run benchmarks with
  `env -u PYTHONDONTWRITEBYTECODE`.
- **Benchmark against the other libraries too** (dj-mint's `just bench-djox`). "3x faster than
  stock" doesn't say how far from the state of the art the library is.
- **Record the numbers** with the machine and the Python and Django versions.

**Gate:** the library wins where stage 1 said it would. A drop-in library is never slower than
stock on any case it measures. Any exception needs a person's sign-off and an ADR. If the library
loses, stop and record why in a rejected ADR (dj-mint
[0020](https://github.com/adamghill/dj-mint/blob/main/docs/adr/0020-rejected-observable-speedups.md),
dj-spry [0020](https://github.com/adamghill/dj-spry/blob/main/docs/adr/0020-no-rust-rewrite.md)).

## 4. Iterate

This stage is a matter of taste. Keep going until the library works well and feels like
something other people would want to use. The practices below keep the work honest along the
way:

- **Write an ADR when you make a decision** (`docs/adr/`; see "Decision records" in
  [`conventions.md`](conventions.md#decision-records)). That includes rejected speedups, so the
  next session doesn't try them again.
- **Add a speed gate before each fix, set at today's ratio,** so every fix has a ceiling to
  hold. Count calls rather than time where you can (dj-mint
  [ADR 0016](https://github.com/adamghill/dj-mint/blob/main/docs/adr/0016-gate-call-counts-not-time.md)).
- **Fuzz against stock, run Django's own suite, and pin every bug you find as its own test**
  ("Testing" in [`conventions.md`](conventions.md#testing) and [`libraries.md`](libraries.md#testing)).

**Gate:** a person's judgment. It works well, and it's worth putting in front of others.

## 5. Adopt the conventions

Do this once the library has earned its place, usually after the first working version.

1. Copy `templates/` into the repo. Rename `pre-commit-config.yaml` to `.pre-commit-config.yaml`
   (prek would run it as a nested project here).
2. Replace the placeholders: `{{name}}` (the distribution name), `{{module}}` (the import name),
   `{{module_flat}}` (the Django-suite settings name without the underscore, such as `djmint`),
   and `{{description}}`.
3. Write the library's `AGENTS.md`, naming the layers it follows. If it depends on Django
   internals, list each one.
4. Add the library to this repo's `AGENTS.md` and to `LIBRARIES` in `audit.py`, and to the list
   in any layer it follows. While it's private, list it in `libraries.local.txt` instead.
5. Run `just audit ../<name>` until it reports nothing.

**Gate:** `just audit` is clean and `just check` passes.

## 6. Name and publish

- **Rename the library freely before its first release** (dj-spry started as dj-dev). After the
  first release, a rename leaves the old name on PyPI.
- **Check the name before release.** Look at PyPI (`dj-<name>`, `django-<name>`, and the bare
  name if you want it as the import name), GitHub, and any trademark on the word. The import
  name is `dj_<name>`, and the settings dict is `DJ_<NAME>`.
- **Create the GitHub repo with an SSH remote,** and set up trusted publishing on PyPI with the
  GitHub environment `pypi` (`release.yml`).
- **Publish dependencies first.** CI installs the released versions of a library's dependencies,
  so a library that depends on another one of these libraries can't pass CI until that one is on
  PyPI.
- **Release** with `just release X.Y.Z`, once `CHANGELOG.md`'s `## Unreleased` says what the
  first version does, then `git push origin main X.Y.Z`
  ([`libraries.md`](libraries.md#packaging-and-release)). Add a PyPI badge to the README.

**Gate:** the release workflow publishes, and a fresh `pip install` plus adding the app to
`INSTALLED_APPS` works.
