# Django app conventions

**Draft: being tried on the first apps. `just audit` doesn't check apps yet, and there are no
templates for them.**

These rules hold for every Django app (a site that is deployed, not installed), on top of the shared
ones in [`conventions.md`](conventions.md). The rules in [`libraries.md`](libraries.md) don't apply:
an app has one Python, one Django, no version number and no release on PyPI.

There are two kinds of entry here. A **rule** holds for every app. A **default** is what a new app
starts with, and an app that does something else says why in an ADR. Neither says anything about
the frontend, tenancy or encryption: those depend on what the app is for.

## Structure

- **The project package is `config/`:** settings, urls, wsgi. Nothing about the product is in it.
- **One app for each concept,** named after what it is about, not after a layer (`core`, `utils`,
  `common`). A page or a process without models lives with the concept it is about.
- **Logic goes in the app's `services/`.** Views, components, tasks, signals and commands call it
  and stay small, so that a thing that can be done from a page can also be done from a command.
- **Code that talks to another service goes in one place** (`clients/` or `providers/`) and returns
  its own types. The rest of the app never sees the other side's payload.
- **Tests are in `tests/` at the root,** in a folder for each app.
- Default: views are functions, with [django-fbv](https://github.com/adamghill/django-fbv).

## Settings

- **One `settings.py` that reads the environment.** `.env.example` lists every variable, with a
  comment for the ones that need explaining.
- **Production can't start with a development value.** `SECRET_KEY` has no default outside
  development, and is never in the repo. A value that is only missing in production has to fail at
  startup, not on the first request that needs it.
- **`DEBUG` is off unless it is clearly development.** An environment variable someone forgot to
  set must not turn it on in production. The image sets it to off.
- **Development tools are in the `dev` group,** so the production image doesn't have them, and
  settings only add them in development (debug toolbar, browser reload, dj-spry).
- **Production sets** `SECURE_PROXY_SSL_HEADER` (behind a proxy that sets the header itself),
  `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` and `CSRF_TRUSTED_ORIGINS`.
  `manage.py check --deploy` with production's settings reports nothing that isn't explained.
- **No HSTS** (`SECURE_HSTS_SECONDS`). Browsers remember it, so a problem with HTTPS, or with a
  subdomain, can't be undone from the server until it expires. The redirect and the secure cookies
  stay. Silence the check for it (`security.W004`) with this reason.
- **The admin's path comes from `ADMIN_URL_PATH`,** never a fixed `/admin/`, which bots try on every
  site. It defaults to `admin` in development only. Production has no admin until the variable is
  set, to something that can't be guessed.
- **Errors are reported somewhere that a person sees them,** from the web process, the worker and
  the scheduler. Nothing personal goes along with them unless an ADR says so.
- Default: Postgres, through `DATABASE_URL`.
- Default: signing in is through django-allauth, with social accounts only. An app without
  passwords can't leak them, and doesn't need password resets or protection from guessing.

## Dependencies

- **`requires-python`, `.python-version` and the `Dockerfile` name the same Python.** Otherwise
  development and production run different ones, and nothing says so.
- **The image installs from `uv.lock`** (`uv sync --locked --no-dev`), never from the ranges in
  `pyproject.toml`, so that production runs what was tested.
- Default: our own libraries, when they do the job. Fix a bug in the library and not around it here.
  A library has to have a job: don't add one to try it.

## Commands

- **`just test`, `just lint`, `just type` and `just check` fail when something is wrong.** Define
  them in the app's own `justfile`. The shared recipes in `dotfiles` start with `-`, which makes
  `just` report success after a failure, so an agent or a hook that relies on them learns nothing.
- **`just serve` starts everything that is needed to use the site,** including the worker and the
  builds of the frontend.

## Testing

- **Tests use the real settings module,** not a smaller one made for them. Otherwise a mistake in
  settings, middleware or urls is first seen in production.
- **Tests run on the database that production uses.**
- **Tests can't reach the network.** Default: `pytest-socket`, which only allows this machine. A
  fake that someone forgot then fails, instead of quietly calling the real service. A test that
  needs a real one has a marker that `pytest` leaves out by default.
- **Test data is real rows; fakes stay at the edges.** Fake what is outside of the process (another
  service, the clock), and not the ORM or the code being tested.
- **Every page has a test that loads it,** signed in and signed out.

## Static files

- **Files that browsers keep have a hash in their name,** and are served as `immutable`. Without it
  they are either fetched again every minute or stale after a deploy.
- Default: WhiteNoise serves them, and [dj-cinch](https://github.com/adamghill/dj-cinch) combines
  CSS and JavaScript. An app with a JavaScript build uses that build's names.
- **They are made when the image is built,** and not when a container starts or during a request. A
  build that fails then stops the deploy, and every container has the same files.
- With dj-cinch that is `{"ENABLED": not DEBUG, "OFFLINE": not DEBUG}`, and `manage.py compress` after
  `collectstatic`. A block can't depend on the request, so a test compresses the templates and loads
  the pages.
- **`WHITENOISE_IMMUTABLE_FILE_TEST` is only needed for hashes that WhiteNoise doesn't know,** such as
  Vite's. Without it those files work, but are kept for 60 seconds. It knows Django's own, and
  dj-cinch 0.3 and later sets it for its files
  ([how](https://github.com/adamghill/dj-cinch/blob/main/docs/scenarios.md#whitenoise)). A setting
  of the app's own replaces both, so its pattern has to match every kind of name that the app has.

## Background work

- **Anything that takes longer than a request should is a task,** and a task that has to happen is
  stored. Default: Django's tasks with `django-tasks-db`.
- **The worker is its own container,** with a `stop_grace_period` long enough to finish the task in
  hand. Next to the web server it is stopped halfway by every deploy, and nothing restarts it.
- **A task can run twice.** It may be cut off and started again, so it doesn't send or count twice.
- **Scheduled work is a management command** in `crontab`, run by supercronic in its own container.
  It does the work itself, so that its output and its exit code are in the log.

## Deploying

- **Tests, `ruff` and `makemigrations --check` pass in the deploy workflow before it builds the
  image.** This is also true for a private repo: it is one run for each deploy, not for each push to
  a PR.
- **Migrations work with the version that is still running.** They run before the new web container
  starts, in a container of their own, and the old one keeps serving. So add first, and remove a
  column only after no running version reads it. A backfill and a change to the same column are
  separate migrations.
- **If a migration fails, nothing new starts.**
- **The image has a health check** that is served by the app.
- Default: GitHub Actions builds one image and pushes it to ghcr.io. Coolify deploys the background
  services (`docker-compose.yml`: migrate, worker, scheduler) and then the web app.
- What starts a deploy, a push to `main` or a GitHub release, is up to the app. Its `AGENTS.md` says
  which, because an agent has to know that before it merges.

## Documentation

- **`AGENTS.md` has** what starts a deploy, how to run the checks, the layers it follows, and the
  rules of this app that the code doesn't show. `CLAUDE.md` is `@AGENTS.md`.
- **Decisions are ADRs** ("Decision records" in `conventions.md`).

## Adopting this in an app that exists

1. First what can hurt: secrets in the repo, `DEBUG`, `check --deploy`, and tests before a deploy.
2. Then what makes changes safe: the real settings in tests, the network, and `just check`.
3. Then the rest, as the code is touched. An app keeps its line length and its project package's
   name: changing those touches every file and fixes nothing.
