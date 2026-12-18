# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

BIS (Brontosaurus Information System) is a full-stack web application for managing the Brontosaurus movement, a Czech youth organization. It handles event management, volunteering opportunities, user profiles, donations tracking, and a cookbook system.

**Tech Stack:**
- Backend: Django 4.x + Django REST Framework + PostgreSQL/PostGIS
- Frontend: React 18 + TypeScript + Redux Toolkit (RTK-Query)
- Extras (`extras/`, the cookbook at `/kucharka/`): Vue 3 + Vite, one SPA for the online content apps
- Nest box database (`nest_boxes/`, at `/budky/`): Vue 3 + Vite + naive-ui + MapLibre, a third SPA
- Infrastructure: Docker + Docker Compose + Nginx

## Common Commands

### Development
```bash
make build            # Build all Docker images (run first)
make dev              # Start all services with live-reload
make clean            # Stop all containers and remove orphans
make prodlike         # Backend + nginx as prod runs them: gunicorn, 1 CPU / 900M, postgres 0.5 CPU / 200M
```

`make prodlike` is for measuring performance (`docker-compose.prodlike.yaml`);
`BACKEND_CPUS` / `BACKEND_MEMORY` override the backend's limits, and `docker
update --cpus` changes postgres' on the fly. It runs `ENVIRONMENT=dev` so the
debug toolbar and SQL middleware don't skew timings.

Concurrent requests share the backend's CPU limit: three simultaneous
changelist loads each take about three times as long. gunicorn's 8 threads
overlap only the time spent waiting on postgres, and a second worker would not
help either while the limit is 1 CPU, since both would share that one CPU.

Postgres JIT is off for Django's connections (`OPTIONS` in
`project/settings.py`). It starts above a planner cost threshold that
correlated subqueries over a whole table cross even under a `LIMIT 100`: the
event changelist spent 1.4s compiling a query that then ran in 10ms. When a
page is slow but `EXPLAIN ANALYZE` shows a fast plan, look for a `JIT:` block.

Postgres flattens a join or `EXISTS` from a correlated subquery into a hash
join and can then scan a whole table per row; a scalar subquery
(`Subquery(...values("x"))`) keeps it an index lookup. See
`EventRecord.participant_counts`.

`exclude(reverse_relation=None)` is a `NOT EXISTS` over a left join that
Postgres estimates at one row, so it may plan a nested loop over every pair
of rows: the game book's contributor filter went from 0.4s to a timeout once
the table statistics changed. Write `filter(id__in=Other.objects.values("fk"))`.

### Testing
```bash
make test              # Run all tests (backend + frontend + extras + nest boxes)
make test_backend      # Run pytest tests only
make test_frontend     # check_frontend + e2e_frontend
make test_extras       # check_extras + e2e_extras
make check_frontend    # Frontend type-check + vitest, in-container
make check_extras      # Extras vitest, in-container
make e2e_frontend      # Frontend Playwright — FULLY MOCKED (page.route). Containerized.
make e2e_extras        # Extras Playwright — REAL e2e against backend + postgres. Containerized.
make ui_frontend       # Interactive frontend Playwright UI mode → http://localhost:8101
make ui_extras         # Interactive extras Playwright UI mode → http://localhost:8100
make test_nest_boxes   # check_nest_boxes + e2e_nest_boxes
make check_nest_boxes  # Nest box vitest, in-container
make e2e_nest_boxes    # Nest box Playwright — REAL e2e against backend + postgres, like the extras
make ui_nest_boxes     # Interactive nest box Playwright UI mode → http://localhost:8102
```

The `check_*` / `e2e_*` split exists so CI can run them as separate parallel
jobs; locally `make test_frontend` still runs both.

`e2e_frontend` / `e2e_extras` accept `spec=<path>`, `grep=<title>` and
`workers=<n>` (e.g. `make e2e_frontend spec=e2e/login.spec.ts workers=1`).

Test stack profiles (`docker-compose.test.yaml`):
- `frontend` profile → nginx + frontend (no backend/DB) — used by `check_frontend` / `e2e_frontend` / `ui_frontend`.
- `extras` profile → nginx + extras + backend + postgres — used by `check_extras` / `e2e_extras` / `ui_extras`.
- `backend` profile → backend + postgres (+ nginx) — used by `test_backend`.
- `playwright-extras` profile → extras Playwright runner (`mcr.microsoft.com/playwright`). Started on demand via `docker compose run --rm playwright-extras`, never by `up`.
- `playwright-frontend` profile → frontend Playwright runner. Same image, mounts `frontend/` instead.
- `nest_boxes` profile → nginx + nest_boxes + backend + postgres — used by `e2e_nest_boxes` / `ui_nest_boxes`.
- `playwright-nest-boxes` profile → nest box Playwright runner, mounts `nest_boxes/`, UI on 8102.

Both runners are fully containerized — no host Node toolchain is needed. The
image ships the browsers at `/ms-playwright`; `@playwright/test` itself comes
from the app's `node_modules` via the bind mount, so **the version pinned in
`frontend/package.json` and `extras/package.json` must match the image tag in
`docker-compose.test.yaml`**. The runners join the test docker network, so
`baseURL` is `http://nginx`. Playwright 1.63 requires Node ≥ 20, which is why
the frontend image is on Node 22.

Interactive runs use Playwright UI mode, served over HTTP on a published port —
no X server needed. `--headed` / `--debug` still work via the WSLg / X11 mounts.

The postgres healthcheck has to force TCP (`pg_isready -h 127.0.0.1`). Over the
unix socket it answers for the temporary server the image runs during initdb,
which listens on the socket only, so compose calls postgres healthy and starts
the backend against a port nothing is accepting on yet. The test stack sets
`restart: "no"`, so one lost race fails the whole job; dev's `restart: always`
retries and hides it.

The app services and Playwright runners set `init: true`. Their PID 1 would
otherwise be `sh docker-entrypoint.sh` or `npx`, and the kernel gives PID 1 no
default signal actions: SIGTERM is ignored, so Ctrl+C on `make dev` waits out
the 10s stop timeout and then SIGKILLs.

Every compose bind-mount source must exist in the checkout, owned by the host
user. Docker creates a missing one itself, as **root**, and the containers run
as `${UID}:${GID}` — so the mount silently becomes unwritable. That is why
`backend/media`, `backend/frontend_static`, `backend/extras_static` and
`backend/nest_boxes_static` each
carry a force-added `.gitkeep` despite being gitignored.

### CI (`.github/workflows/ci.yml`)
`pre-commit`, `test-backend`, `check-frontend`, `check-extras`,
`check-nest-boxes`, `e2e-frontend`, `e2e-extras`, `e2e-nest-boxes` and
`build` all run in parallel; the deploy jobs need all nine. Only `build` writes the buildx (`cache-to: type=gha`) and
node_modules caches — the rest restore only, so parallel jobs cannot race on a
cache scope.

Do not add ordering between the test jobs to make one set something up for
another; that coupling is what the `.gitkeep` files above replaced.

The e2e jobs start the ~2 GB Playwright image pull in the background right
after checkout, so it finishes while buildx builds the app image.

The frontend e2e suite takes 1.2m-2.0m for the same 48 specs on an unchanged
config, so comparing two CI runs cannot resolve anything smaller than roughly
a 40% change. Measure a tuning change by running both settings back to back in
one job instead. Done that way, `workers=4` beats the `50%` default by only
108s to 110.5s — the suite is bound by per-test browser and app startup, not
by CPU, so there is little to win by giving it more cores.

Frontend type-check + unit tests also run in-container — `make check_frontend` invokes `docker compose run --rm frontend sh docker-entrypoint.sh check` (see `frontend/docker-entrypoint.sh` for the `check` mode), so no host yarn install is needed at all. `test:types` covers `e2e/` too via `frontend/e2e/tsconfig.json`; Playwright itself does not type-check.

Extras unit tests use vitest + jsdom and run inside the extras container — `make check_extras` invokes `docker compose run --rm extras sh docker-entrypoint.sh check`. Specs live next to the source as `src/**/__tests__/*.test.js` and shouldn't depend on the dev backend (mock the data modules).

Frontend specs are fully mocked and start signed in: `frontend/e2e/support/test.ts`
seeds the `persist:auth` localStorage entry through Playwright's `storageState`
instead of driving the login form, so only `login.spec.ts` walks the real sign-in
flow. `support/api.ts` wraps `page.route` with a Cypress-like matcher plus a
`Recorder` that replaces `cy.wait('@alias')` — Playwright runs route handlers
newest-first, so a stub registered in a test overrides one from `beforeEach`,
the same precedence `cy.intercept` had.

Cookbook seeding is exposed as a TEST-only Django endpoint at `POST /api/cookbook/testing/seed/` (`api/cookbook/views/testing.py`) — gated by `settings.TESTING` so it 404s in production. `extras/e2e/global-setup.js` POSTs to it once per run, which keeps the runner container minimal (no docker CLI, no socket mount).

Cookbook tests run against real backend state. The `testing_db extras` seed provides the chef, the ingredients, one canonical recipe and the game book categories; beyond that, the `recipe` fixture in `extras/e2e/support/test.js` creates a throwaway recipe per test and deletes it afterwards, so specs can mutate freely and run in parallel. The chef logs in over the API once per worker. The test DB volume is wiped on teardown.

Backend pytest specs live in `<app>/tests/test_*.py`. Building a usable BIS
object graph in a fixture has three non-obvious requirements — see
`backend/api/frontend/tests/conftest.py`:
- `Event.clean()` demands a qualified main organizer and a geolocated venue,
  so create events inside `paused_validation()`.
- `User.update_roles()` returns early unless the `BrontosaurusMovement`
  singleton and the matching `RoleCategory` rows exist. Without roles every
  organizer is rejected by the policies, so an API test 403s.
- `BrontosaurusMovement.get()` caches the singleton in redis, *outside* the
  test transaction. A fixture that creates one must `cache.delete(
  "brontosaurus_movement")` both before and after, or the rolled-back row
  leaks into unrelated tests and their FK derefs raise `User.DoesNotExist`.

### Backend-specific
```bash
docker exec -it bis-backend sh                          # Shell into backend container
docker exec -it bis-backend python manage.py <command>  # Run Django management command
docker exec -it bis-backend python manage.py migrate    # Apply migrations
docker exec -it bis-backend python manage.py reset      # Import old database
docker exec -it bis-backend python manage.py testing_db dev      # Full demo seed for dev.bis.brontosaurus.cz (flush + ~80 entities)
docker exec -it bis-backend python manage.py testing_db extras   # Minimal idempotent seed for the extras e2e tests (categories + chef)
```

A `RunPython` that deletes or updates rows goes in its own migration, never
next to schema operations on the same table: Postgres defers the FK triggers
of those writes to the end of the transaction, and an `ALTER TABLE` before then
fails with "pending trigger events". Test stacks skip migrations (`--run-syncdb`),
so only `make dev` against a database with rows catches it.

`bis/management/commands/migrate.py` overrides `migrate` to move the renamed
apps (`game_book` → `gamebook`, `game_book_categories` →
`gamebook_categories`) before Django plans: their tables, sequences,
`django_migrations` rows and content types. It does nothing once a database is
past the rename; delete it when production is.

Containers run as the host UID/GID (`user: ${UID}:${GID}` in `docker-compose.yaml`, exported by the Makefile), so files written from inside (migrations, fixtures, build output) are owned by your host user. No `-u` flag or `sudo chown` needed.

If you need a running container (backend shell, management command, Python with the project's deps like `googleapiclient`/`google-auth`, DB access, etc.) and none is up, start `make dev` (or the relevant `make` target) yourself in the background rather than installing deps on the host. The backend has real credentials (e.g. `GOOGLE_CREDENTIALS`) wired in via env, so run Google Drive / external-service code inside `bis-backend`, not in a host venv.

### Frontend-specific
```bash
yarn --cwd frontend generate-api       # Regenerate RTK-Query types from the deployed dev backend (https://dev.bis.brontosaurus.cz/api/schema/) — needs internet
yarn --cwd frontend generate-api-local # Regenerate RTK-Query types from the local backend (http://localhost/api/schema/) — needs `make backend` running, no internet required
yarn --cwd frontend lint               # Run ESLint
yarn --cwd frontend format             # Run Prettier
```

### Pre-commit hooks
Validate any changes with `pre-commit run --files <changed files>` before committing. See `.pre-commit-config.yaml` for the hook list.

## Architecture

### Directory Structure
```
backend/              # Django application
├── bis/              # Core models (User, Location, etc.) and admin
├── api/              # REST API organized by domain:
│   ├── web/          # Public API endpoints
│   ├── auth/         # Authentication
│   ├── manage/       # Internal management
│   ├── categories/   # Category endpoints
│   ├── cookbook/     # Cookbook API
│   └── frontend/     # Frontend-specific endpoints
├── event/            # Event management
├── opportunities/    # Volunteering opportunities
├── feedback/         # Event feedback system
├── donations/        # Donation tracking
├── cookbook/         # Cookbook backend models
└── project/          # Django settings & URL config

frontend/             # React SPA
extras/               # Vue 3 SPA of the cookbook and the game book (src/apps/<app>, src/common)
shared/               # Vue code shared by extras and nest_boxes (@shared)
```

### API Connection Pattern
- RTK-Query services live in `frontend/src/app/services/bis.ts` (manually curated)
- Auto-generated types in `frontend/src/app/services/testApi.ts`
- Types must be re-exported through `bisTypes.ts` - never import directly from `testApi`
- Run `yarn generate-api` when API changes

### URL layout
User-facing paths are Czech: the cookbook lives at `/kucharka/`, the game
book at `/sbornik/`. Code, url names, the `/api/cookbook/` API and the static
directories keep their English names.

A path served by Django rather than the React app has to be listed in three
places: `nginx/dev.conf` (and `test.conf` if tests need it), the ingress in
`deployments/{devel,production}/ingress.yml` (a separate GitLab repo, gitignored
here), and a `ServerRedirect` route in `frontend/src/App.tsx`, outside the
authenticated routes: `/logout?next=<path>` navigates client-side too, signed
out, and under `AuthenticatedOutlet` would end on `/login`. The last one is
what makes `/login?next=<path>` work: after sign-in the router navigates
client-side, and `ServerRedirect` turns that into a full page load. `/o/*` is
listed so the MCP OAuth flow survives the login; `next` carries the query
string for that reason.

Django's `LOGIN_URL` is `/api/auth/sign_in/`, which redirects to
`/logout?next=/login?next=<path>`. Both hops are needed: `/logout` alone
navigates straight back to the server path, which redirects to `LOGIN_URL`
again, forever; `/login` alone bounces back as signed in while a stale token
sits in `persist:auth`.

### Extras SPA
`extras/` is the one Vue SPA of the online content apps: the cookbook, the game
book, and later the mozek. The nest boxes stay a SPA of their own for their
service worker, offline start and install manifest. Each app lives in
`src/apps/<app>/` with its routes (`routes.js`, a parent route that carries the
app's layout) and its own views, components and data; `src/common/` holds what
the apps share: the API client factory (`createApi(baseURL)`), sign-in
(`common/data/auth.js`, the cookbook API's token login, which registration
needs), translations, the theme and page parts. `common/components/GenericForm.vue`
renders a list of input descriptions; an input type only one app has (the
recipe's ingredient, step and tip lists, `RecipeSection`) is a named slot of
the same name. Model field translations are a label or `[label, hint]`, the
hint read as `_.<Model>.<field>_hint`.

The build is served under `/extras/` (vite `base`) while the router serves the
app paths (`/kucharka/…`) from the root, so nginx sends every app path to the
one `index.html`: `nginx/{dev,test}.conf` rewrite it to `/extras/index.html`,
production (`deployments/base/configs/nginx.conf`) serves it from
`/app/extras_static`. A new app path needs those three places and the router.

Like the nest boxes it runs on npm and `node:26-alpine` (the image no longer
ships yarn, and yarn 1 only gets maintenance fixes), and the two keep the same
versions of Vue, Vite, vitest, naive-ui and Tiptap, which `shared/` relies on.

### Shared Vue code
`shared/` at the repo root holds what both SPAs use, imported as `@shared/…`:
so far the rich-text editor (`shared/components/HtmlEditor.vue`). The
containers mount it at `/shared`, and `shared/vite.js` gives each Vite config
the alias, `server.fs.allow` and a `resolve.dedupe` of every package a shared
file imports. That dedupe is what makes it work: a bare import in a file
outside the app would look for `node_modules` next to the file and find none,
so each app has to install every package in that list. A shared file holds its
Czech text inline, since the nest boxes have no translations, and takes its
colours from variables each app maps from its theme (`--editor-*` in each
app's `main.css`). Pre-commit lints it with the nest box ESLint config.
`sharedConfig` also carries the Vue plugin options (`vueOptions`) that make
`emoji-picker` a web component. Its data is bound as `:data-source`, not
`:data-source.prop`: `.prop` sets the literal property `data-source`, and the
picker then fetches its data from a CDN, which fails only where the browser
has no internet, as in the e2e runner.

### Transactional emails (Ecomail)
All emails are sent through Ecomail templates referenced by hardcoded
`template_id` in `backend/bis/emails.py`. The template's **name in Ecomail is
the email subject** (`get_name_from_template`, cached 5 minutes) and may contain
`*|variable|*` placeholders — Ecomail substitutes variables in the body only, so
`send_email` fills the subject itself; an unfilled placeholder is logged as an
error and sent as is, never raised, so one bad subject cannot block a batch.

The Ecomail API (`https://api2.ecomailapp.cz/`, header `key:`) can list
(`GET /templates`, paginated) and read (`GET /template/{id}`, includes `html` but
never `mjml`). `PUT /templates/{id}` exists and preserves the html byte for byte,
but it **switches the template to HTML mode and loses the drag-and-drop editor**,
so edits and renames are manual work in the Ecomail UI — verified on template 162.
Never create a new template instead of editing one; the id is in the code.

Triggers are either Django signals / DRF serializers, or the `daily` command run
by `backend/bis/scheduler.py` at 7:00 Prague (`nightly` at 5:00).

The newsletter choice is `User.subscription_status`, pushed to Ecomail by the
`push_to_ecomail` signal and pulled back by `nightly`'s `sync_ecomail`. Ecomail
ignores `status: 1` for a contact that unsubscribed unless `subscribe-bulk`
also gets `resubscribe: true` (verified), so the signal sends it when a status
changes to subscribed in BIS — and only then, since a bulk push of a stale 1
would undo an unsubscribe the nightly pull has not seen yet.
`Donor.subscribed_to_newsletter` is an unused leftover of the old BIS.

The newsletter, `User.do_not_call`, `User.do_not_solicit` and
`User.do_not_send_after_event_email` are the person's communication
preferences: the frontend `UserSerializer` returns and accepts them only for
the signed-in user themself (the profile's "Komunikace" section), so an
organizer editing a participant cannot change them. Staff change them in the
admin; telesales sets the call and solicitation refusals from a call.
`do_not_solicit` reaches Ecomail as the `Nežádat o dar` tag, with the nightly
push, and only a campaign that excludes that tag honours it.

A per-email overview (trigger, recipients, variables, code reference) lives in
the "přehled emailů" tab of the Automatické emaily spreadsheet.

### Backend image
`backend/Dockerfile` is multi-stage: the builder installs `git` (one dependency
is a `git+https` URL) and runs `uv sync`; the runtime stage copies `/venv` and
installs only the shared libraries that are loaded at runtime rather than
imported —

- `libgdal36`, `libgeos-c1t64` — GeoDjango globs for these by path, see the
  `GDAL_LIBRARY_PATH` / `GEOS_LIBRARY_PATH` block in `project/settings.py`
- `libpango-1.0-0`, `libpangoft2-1.0-0`, `fonts-dejavu-*` — weasyprint. Without
  a font installed it still emits a PDF, just with the glyphs dropped.

pyheif needs nothing: its wheel bundles libheif/libde265/libaom/libx265 under
`site-packages/pyheif.libs`. It is no longer compiled from source, so
`build-essential`, `pkg-config` and `libheif-dev` are not needed anywhere.

Because none of these are `import`ed, a missing one fails only at runtime.
`project/tests/test_runtime_libraries.py` exercises each; keep it in step when
changing the apt list.

`requests` is floored at 2.34 because premailer pulls cssutils → encutils →
chardet 7, and older requests assert `chardet < 6` — every management command
then opens with a `RequestsDependencyWarning`.

### Backend startup
`django.setup()` imports ~2600 modules. Three things made that slow, all fixed;
the numbers are what a fresh container measured, so keep them in mind before
adding a module-scope import of anything heavy:

- The venv ships precompiled (`uv sync --compile-bytecode`). Without it Python
  recompiles ~5900 files on every start — 5.8s instead of 2.25s — and throws
  the result away with the container. Costs 74MB of image.
- `runserver`'s autoreloader repeats the whole import in a second process, so
  the `testing` entrypoint passes `--noreload`. `dev` keeps the reloader, and
  therefore still pays for two.
- weasyprint (~0.9s) is imported at its use site in `xlsx_export/export.py`,
  because admin autodiscovery loads that module on every start.

`make dev` still runs `migrate` and then `runserver`, so it pays the import
twice over. Migrations themselves are not the cost: of a ~4.5s no-op `migrate`,
reading all 299 migration files is 116ms and planning 29ms, against 2.3s of app
import and 0.6s of system checks. `migrate` therefore passes `--skip-checks`,
since `runserver` runs the checks itself moments later.

`bis/scheduler.py` must start the scheduler in exactly one process. Under
`runserver` that is the reloader child (`RUN_MAIN`), except with `--noreload`
where there is no child and no `RUN_MAIN`; under gunicorn it is the worker.
`bis/tests/test_scheduler.py` pins all of those, because getting it wrong
either runs every scheduled command twice or stops them firing at all.

### Policies
Who may see and change what is one `Policy` per model, registered in the
model's app's `policies.py` and found by `policy(user, model, source)`
(`common/policies.py`), or `policy_of(request, model)` in a view. `source` is
`"frontend"` (the REST APIs, the old BIS), `"backend"` (the admin) or `"mcp"`:
the MCP's queries and the REST calls its tools make, which mark their request
(`via_mcp`, read by `source_of`). Every model goes through it: the admin's
`PermissionMixin`, the frontend's `BISPermissions`, the cookbook's
`CookbookAccessPermission`, the game book and nest box views, and the MCP's
rows (`Access.filter_visible`).

Names say what kind a name is:

- `can_view`, `can_add`, `can_change`, `can_delete`: per action a tuple of
  grants; `can_view_all_rows` the grants that see every row.
- Grants are `IS_*` / `CAN_*` (`IS_SUPERUSER`, `IS_BOARD_MEMBER`,
  `IS_SIGNED_IN`, `CAN_SEE_ALL`, an app's `IS_GAMEBOOK_EDITOR`, …);
  `.if_editable` needs no object yet or one the user may edit (delete, for
  `can_delete`), `.if_object` needs one.
- `visible_rows(qs)`, `editable_rows(qs)`, `deletable_rows(qs)` (by default
  the editable ones): the row rules a policy overrides, each narrowing the
  queryset it is given.
- `may_*()`: every other yes/no question, by name.
- Callers use `filter_visible(qs=None)` (all of the model's rows by default),
  `can_edit_row(obj)` / `can_delete_row(obj)`, which are the row rules filtered to one
  row, cached on the object per user, so a check and a list cannot disagree,
  and the `has_*_permission` methods the admin and DRF call. Another model's
  rows inside a rule: `self.of(Event).editable_rows(Event.objects.all())`.

An admin inline asks with the object of the page it sits on, so
`.if_editable` asks that object's own policy. Write an `editable_rows` branch
that joins further as a correlated `Exists` inside the OR: `pk__in` made a
single-user check build the whole set each time (55ms against 16ms). The
user list's `visible_rows` is the opposite case: it runs each lookup as a
query of its own and filters by the ids
(`filter_queryset_with_multiple_or_queries`); a single `OR` over those joins
did not finish in five minutes for a board member who sees 2,700 people.

BIS models show the MCP the admin's rows. The cookbook, game book and nest
boxes have readers of their own, anonymous ones included, so their models
extend `AppPolicy`: the REST API and the MCP follow the same rules, and
`may_add` / `may_change` take what the request sends where a rule depends on
it (whose recipe a create makes, which recipe a photo goes to); the admin is
the superusers' tool, outside those rules (`can_admin_edit = False` keeps it
read-only).

A bot (`is_bot`) acts only through the MCP, where its roles decide what it
may do, as anyone's do: the Brontobot is a superuser (`bis_administrators`), the
chatbot an office worker (migration `bis/0068`). No rule names bots, except
`IS_ADMIN_USER`, which keeps them out of the admin, and the export recipient.
Anywhere else a bot sees only its own user and may do nothing. They still sign in to the
frontend, since connecting the MCP is a login at `/login` as the bot, whose
page loads `whoami` and the user's own row before following `next` to
`/o/authorize/`.

Every other question of who may do what is a named `may_*` method of the
model's policy too (`UserPolicy.may_change_email`, `EventPolicy.may_manage_archive`,
`RecipePolicy.may_write`, …; a role's reach too, as
`NestBoxPolicy.managed_units()`), never a role
check at its call site: a serializer, admin page, template or MCP tool asks
the policy, which also keeps the bot out wherever it is shut out. A DRF view
gates on one with `allowed_by(Model, "method")` (`api/permissions.py`), a
ModelAdmin through `PermissionMixin.policy(request)`, which is always the
backend. The grants themselves are the only place that reads the `User` role
properties; a composite (`CAN_SEE_ALL`, `IS_ADMIN_USER`, `IS_COOKBOOK_EDITOR`)
is a grant, not a property. `User.is_staff` is `IS_ADMIN_USER`, and the admin
menu (`has_module_perms`) lists the apps with a model the user may view in
the backend (`admin_app_labels`).

`test_policies.py` fails for a model without a policy.

### Image / file fields
Every model `ImageField`/`FileField`/`ThumbnailImageField` is serialized by the
Base64 mixin in `backend/api/helpers.py`. Reads render thumbnail URL dicts
(`{small, medium, large, original}`) or `null` when empty. Writes accept:
- a data-URI string (`data:image/png;filename=x.png;base64,...`) — uploads it
- a dict — ignored (`SkipField`), so a read payload can be PATCHed back as-is
- `null` — clears the file, but only where the model field is `blank=True`;
  required image fields still reject it. The columns are NOT NULL, so null is
  stored as `""`.

Model convention: a file field is either required (no kwargs) or optional
(`blank=True`) — never `null=True`. Empty is always `""`, never NULL.

Frontend consequence: an empty photo must be sent as `null`, never `undefined`
(`JSON.stringify` drops undefined keys, so the field would go untouched).

`django_cleanup` deletes a file on commit once its row is deleted or the field
is replaced, and `ThumbnailImageField` removes its thumbnails alongside. Neither
checks whether another row still references the file name, so moving a file
between rows means copying it (`field.save(name, other.field.file)`), never
assigning `other.field` — see `User.merge_with`.

### MCP server
`/mcp` exposes one GraphQL `query` tool (`bis/mcp.py`, schema in
`bis/mcp_schema.py`) to every signed-in account, plus the apps' write tools.
What reaches the LLM is `Access(user, LLM)` (`common/access.py`): the rows of
the `"mcp"` policies, narrowed by what the LLM's provider may be shown. The
core BIS data (events, people, donors, …: `CORE_DATASETS` and every model
outside `OPEN_APP_LABELS` / `OPEN_MODELS`) is only for the accounts
`Access.sees_core_data` admits, in every environment:
bots and the accounts in `MCP_CORE_EMAILS`, and only without
`sees_personal_data_over_mcp` — the office approved the Brontobot for public
and internal data — until the data processing agreements are in place.
Everyone else gets the game book, cookbook and
nest boxes by those apps' own rules: `AccessRules` rejects any field returning
a core type, and `_require_open` any filter or aggregate path walking into a
core model, so a nest box check's author is out of reach; a game's
contributor and a comment's author are public, named by `contributorName` /
`authorName` as the site names them (`gamebook.models.public_name`). Units and regions are public and stay open where an app's row names
them. What an account may
see depends on the data processing agreement behind its LLM, so it is set per user by two flags in
the user admin's "Interní data" (superusers only): `is_bot` (acts by its roles
only over the MCP, only itself elsewhere, no inbox) and `sees_personal_data_over_mcp`. The Brontobot (ollama,
no DPA) has only `is_bot`, the chatbot (business ChatGPT with a DPA) both.

- **Health data** is never exposed: `health_issues` / `behaviour_issues` are not
  in the schema, and answers to health questions are null for everyone.
- **Personal data** (names, emails, phones, birthdays, addresses, contacts,
  free-text notes) is only for accounts with `sees_personal_data_over_mcp`. Everyone
  else, staff included, sees people as anonymous `UserType` rows (id, birth
  year, region).
- What reaches an account is decided by the field's level in
  `bis/data_sensitivity.py` (`Access.sees_field`), the levels the docs page
  shows: secret never, personal only with `sees_personal_data_over_mcp`. Every
  field is in the schema for everyone; the `AccessRules` extension adds a
  validation rule that rejects the ones the account may not see, so the query
  fails instead of returning nulls, and the `schema` tool marks personal
  fields in their description. A reverse relation takes the level of its
  forward field, a primary key is internal.
- Filters, ordering and aggregate paths may only walk fields the account can
  see (`_check_lookup`, `_aggregate_expression`): a filter on a hidden value is
  an oracle for it. `birth_year` is an alias for `birthday__year`.
- Person models (`User`, `EventApplication`, `Donor`, the address types) list
  their fields explicitly, so a new model field stays hidden until reviewed.
  Other models use `exclude=`.
- Questionnaire `Question`s and feedback `Inquiry`s carry a `sensitivity`
  (none / personal / health) that Groq assigns (`common/sensitivity.py`) right
  after a question is saved with new text, unless an identical question is
  already classified; `nightly` retries the rest via `classify_questions`.
  Distinct questions go in batches of 50, keyed by id: gpt-oss-120b allows
  8K tokens per minute and 200K per day, which one call per question would
  exhaust with the system prompt alone. The existing questions were classified
  once into data migrations (`questionnaire/0014`, `feedback/0022`). An
  unclassified question hides its answers from everyone. Answers and replies
  are masked per row by `_answer_visible`, aggregated through the same
  condition, and never filterable.
- `export=true` emails a full-PII XLSX to the signed-in user. A bot must
  instead name `export_to`, which has to belong to a `can_see_all` person
  other than a bot, so whoever drives the bot cannot route PII to an
  arbitrary inbox. Nobody else may pass `export_to`.
- Exports only work for models that are in
  `EXPORT_SERIALIZERS` in `xlsx_export/export.py`. Emailed exports go through
  `SavedFile.store`, which puts each file in a random directory: `/media` is
  served without authentication, so the directory name is the only thing
  keeping the file private. `nightly` deletes them after 14 days.
- `bis/tests/test_mcp_schema.py` requires every PII-named field to be
  classified personal. Add to `ALLOWED` only after deciding the field is not PII.
- The server instructions are written per account (`bis/mcp_instructions.py`):
  its roles, a yes/no line per capability saying who may do it, and the index
  of the query roots it gets rows from; the `schema` tool prints a root's SDL
  on demand (`bis/mcp_roots.py`). Every yes/no comes from the function that
  enforces it, never a copy of its rule. `bis.mcp.MCPView` writes them while
  the `initialize` request is still synchronous, since the library builds its
  answer in an event loop where the ORM may not run; `get_server_instructions`
  returns the same text, so an agent can refresh them after a rights change. A root is a `Query` list field (it takes
  `limit`) with the fields returning its type, or any other field on its own
  (`aggregate`, the nest box statistics). A root's SDL stops at another list
  root's type, printing it without its relations. A new root needs a
  `description`, or the index shows `None`. Root names carry the app only
  where they would be ambiguous (`gamebookCategories`, `cookbookCategories`).
- The game book, cookbook and nest boxes each add their part of the schema in
  `<app>/mcp_schema.py` (`DATASETS`, `ANNOTATIONS` a root's rows need, a `Query` that
  `bis/mcp_schema.py` merges; import those modules only through it) and their
  write tools in `<app>/mcp.py` (autodiscovered `MCPToolset`s, every tool
  prefixed with the app). Their rows follow the app's own rules, which its
  policy applies to the `"mcp"` source. The nest
  box statistics roots are the public figures, for everyone. Nest box tools
  manage, they never stand in for a volunteer: checks are entered in the app,
  the tools only correct and confirm them. A relation that can reach a row the account may not see (a
  game's private comments, a chef's private recipes, a batch's boxes moved to
  another area) is a resolver over the visible rows, never a plain field: a
  plain field shows hidden rows nested and enters `EXPOSED_FIELDS`, which makes
  a filter through it an oracle. Batch tokens are never in the schema.
- The one write on core data is `merge_locations` (`bis/mcp.py`): superusers
  with core access, through `Location.merge` like the admin action, which has
  no REST endpoint. A `may_*` an MCP tool enforces on a core model goes in
  `MCP_CORE_TOOLS` of `bis/access_overview.py`, which otherwise shows every
  core write over the MCP as closed.
- Writes are validated by the REST API, never a parallel copy: the tools call
  their app's REST viewsets as the MCP user (`APIRequestFactory` +
  `force_authenticate`). Every tool has `validate_only`. Games and recipes are created
  private; the docstrings tell the model to publish only when asked.
- Files are not passed through tools: `api_token` (`api/api_token.py`) issues
  a 60-minute OAuth access token of scope `api`, which the LLM sends as
  `Bearer` to the apps' REST APIs from its own code sandbox. `api` is not in
  `OAUTH2_PROVIDER["SCOPES"]`, so no OAuth client can ask for it, and `/mcp`
  refuses it (`MCPAuthentication`); the MCP's own tokens never expire, so
  they must not work on REST. `APITokenAuthentication` marks the request
  `via_mcp`, so the `"mcp"` policies apply, and refuses any view outside
  `api.gamebook`, `api.cookbook`, `api.nest_boxes`: those are made for
  anonymous readers, so nothing in them needs masking. Opening a core
  endpoint would first need its response fields checked against
  `data_sensitivity`, since REST has no `AccessRules`. Free claude.ai has no
  network in its sandbox, so those users upload in the apps.

### Public docs
`/docs/` is a public landing page linking the docs pages: Django templates in
`backend/templates/docs/` (one `base.html`), views in `bis/views.py`, images
in `bis/static/docs/<page>/`. A new page needs a card on `index.html`.
`/docs/ai/` walks through connecting the MCP server to claude.ai, with
screenshots of the claude.ai UI that age as it changes.

`/docs/access/` (`/docs/sensitivity/` redirects there) is who may see and do
what, per role, generated from the policies (`bis/access_overview.py`). Each
persona is a user with a role set; `Policy.reach(action)` says whether an
action covers all rows, some (an `.if_editable` grant or a row rule) or none,
and every no-argument `may_*` is called. Running them needs the database, so
`bis/tests/test_access_overview.py` computes the cells in the test database
and keeps them in `bis/access_overview.json`: a policy change rewrites that
file and fails the test once, so commit it and every change of access shows
in the diff. Every row rule and `may_*` needs a Czech `@label`, the line the
page shows; a `may_*` that takes a row also spells out its rule
(`@label(text, rule)`), and a model without a row rule of its own is shown as
limited by the row its first foreign key names. Tests enforce all three. A rule that depends on the request (whose
recipe a create makes) must still be a grant, `.if_editable`, with the
request check on top in `may_add`, or the page cannot see it. Field rows
carry the sensitivity levels below; framework, login and token tables,
technical models and `_`-prefixed helper columns are left out
(`UNDOCUMENTED_*`).
The levels live in `bis/data_sensitivity.py`, field by field, and a field takes
the strictest level of any of its uses. `bis/tests/test_data_sensitivity.py`
fails when a model field is unclassified, when the MCP schema exposes a
secret field, or when the public `/api/web/` serializers show an internal or
secret field — so
adding a model field means classifying it there.

The requirements and the private analysis of the old nest box app are in the
gitignored `old_budky/docs/`, next to a full copy of the old site that includes
credentials and logs.

### Logs
`bis/logs.py` writes one JSON line per record to `LOG_DIR`
(`/app/logs/backend/<utc hour>.jsonl`, on the `django-logs` volume) and the MCP
`logs` tool — superusers only — is the one way they are read. So a
record is written to be filtered, not to be read in a terminal:

- The message is a fixed phrase, optionally ending in a value from a small
  closed set (`Finished GET request on event-detail with 200`). Never an id, a
  count or an exception text: those go to `extra={"data": {...}}`.
- `data` names people by id only. The files are PII-free by construction rather
  than filtered on read, because a filter can recognise an email but not a
  name. Exception texts come from libraries, so emails and phone numbers are
  masked as the record is written; a name inside one would still get through.
- `logging.exception("Failed …")` with a fixed message: the formatter appends
  the exception class to the message and puts its text in `data.error`.
- Something that takes time is wrapped in `operation("running nightly
  command")`, which logs `Started` / `Finished` / `Failed` around that core.
- `request_id` ties together everything logged in one request or scheduler run
  and `user_id` is there once the request is authenticated — DRF does that
  inside the view, so only the closing `request` line is sure to have it. A
  record about a user who is not signed in (a rejected login) passes
  `extra={"user_id": …}` itself.

`RequestLogMiddleware` logs one line per request; query values and bodies are
never logged. `free_space` deletes the oldest hour files once the volume is
over 90%, each time a new file is opened. nginx writes its error log to the
same volume; its access log is off, since it was never rotated.

`disable_existing_loggers` has to stay `False`: `runserver` configures logging
twice, and the default silently disables every logger created in between.
Tests drop the file handler (`backend/conftest.py`).

### Sectioned exports
"Exportuj data" of a model whose export serializer extends
`SectionedExportSerializer` (`xlsx_export/serializers.py`; so far users) first
shows a page of `ExportSection`s to pick, remembered per browser in
localStorage; the fields outside every section are always exported. A section
brings its own `select_related` / `prefetch_related`, so an unpicked one costs
nothing, which matters as every export runs on one worker thread. A section
whose rows depend on the viewer (`needs_viewer`, the user's donor) is built in
`export_context` while the request is at hand and is never in the defaults,
which the MCP export and nested serializers use; the sections chosen are keyed
by serializer class, so a nested one keeps its defaults.

### Event organizers
An event's team is `other_organizers`, the main organizer included. `cooks`
(Kuchařstvo) is a subset of it, so cooks get every organizer's rights through
the team. The event form shows each person in one picker only and puts the
main organizer and the cooks back into the team on submit (`EventForm.tsx`);
`event/signals.py` keeps the same as a backstop for any other write: a new
main organizer or cook joins the team, and whoever leaves the team leaves the
cooks. The admin shows all three read-only.

### Donors and fundraising campaigns
A `Donor` is a one-to-one profile of a `User`, edited as a section of the user
admin form (`DonorAdminInline` with its companies, variable symbols, pledges and
donations). There is no donor list: the user list has a "Dárce" column preset,
donor and campaign filters, the confirmations action and the "Dárce a dary"
section of the user export. `DonorAdmin` stays registered, hidden from the
menu, only because `DonationAdmin`'s donor autocomplete needs it; its pages
redirect to the user.

Board members see only the donors supporting their units, read-only, and those
users join their backend user list (`UserPolicy.visible`). A filter on donor data must
therefore never match a donor the viewer cannot see, or it is an oracle for
their gifts: wrap donor filters in `on_visible_donors` and campaign filters in
`on_visible_campaign_history` (`bis/admin_filters.py`). A related filter with
fewer than two choices hides itself, and the changelist then applies its
parameter as a plain lookup — which is why the campaign wrapper forces
`has_output`.

Campaign membership is a `DonorEvent` on the user (`campaign_events`, shown as
"Historie kampaní"), and the telesales views are keyed by user. A donor profile
does not mean the person ever gave: the Ecomail `Dárce` tag (`ecomail/tags.py`)
needs a donation or a pledge, except for profiles from before
`GIFTLESS_DONOR_CUTOFF` — those are legacy donors whose gifts predate the
donation records. The tag definitions are mirrored for the office in the
"Tagy pro ecomail.xlsm" file on Drive; keep it in step.

### Cookbook models

`cookbook` is the only app whose models live in a package. Django imports just
`cookbook/models/__init__.py`, so every model module has to be imported there —
a missing one is invisible to the app registry, and `migrate` announces the
models "have changes that are not yet reflected in a migration" because the
autodetector wants to delete the table. The model still works at runtime, since
admin autodiscovery or a viewset import registers it late — `migrate` is the
only place the omission shows up.

`Ingredient.category` is required and defaults to the `other`
`IngredientCategory`, looked up by slug when an ingredient is created. Tests run
with `--no-migrations`, so the row is not there unless a test asks for the
`ingredient_categories` fixture. Groq replaces the default on create, which is
why the new-ingredient form has no category field.

### Cookbook photo galleries

A recipe, each recipe ingredient, step and tip has a `photos` gallery
(`RecipePhoto` / `RecipeIngredientPhoto` / `RecipeStepPhoto` /
`RecipeTipPhoto`, ordered by `order`; the first recipe photo is the cover).
The recipe save (`useRecipeSave.js`) sends only `{id, order}` of the photos
already saved, so drf-writable-nested reorders them and deletes the missing
ones, and then each new photo is POSTed on its own to its `recipe_*_photos`
endpoint with its `parent_id`. The uploads find their parent rows by position
in the saved recipe, so every child list needs an `order` field. The file is
read into base64 at upload time, not in a form rule: a collapsed step or
ingredient row unmounts its form.

Comments and private notes (`RecipeComment`, `RecipeNote`) are written by any
signed-in user, chef or not, and have galleries the same way
(`data/recipeComments.js`). They are not part of the recipe payload: a private
comment is visible only to its writer, the recipe's author and editors, a note
only to its writer.

### Cookbook servings

`RecipeIngredient.amount` is stored per one serving; every view multiplies it
by the servings shown. The recipe editor shows amounts for its own servings
input (initially `default_servings`) and divides by it on save, so the stored
values never depend on `default_servings`. With "recalculate" off, changing
the servings or an ingredient's unit leaves the typed numbers alone.

### Cookbook rich text

Every free-text cookbook field is an `HTMLField`, edited in the SPA by
`shared/components/HtmlEditor.vue` (GenericForm `type: "html"`) and shown by
`common/components/HtmlText.vue` through `v-html`. That is safe only because the
API sanitizes on write: `SanitizesHTML` in `api/helpers.py` maps
`HTMLField` to an nh3-cleaned field that keeps just what the editor's toolbar
can produce and drops empty paragraphs and repeated `<br>`s. A new HTML field
on a serializer without the mixin would be stored unsanitized. The editor's
Tiptap extensions and the nh3 allowlist have to change together.

The SPAs use Tiptap rather than the TinyMCE the admin uses:
it is headless, so the toolbar is naive-ui buttons that follow the cookbook
theme, dark mode included. TinyMCE needs one skin per theme and cannot switch
skins on a live editor, and `@tinymce/tinymce-vue`'s `v-model` resets the
cursor while a format caret is open.

The editor's emoji button inserts plain unicode from `emoji-picker-element`,
with the English emojibase data bundled (there is no Czech data, so search
matches English names). Emoji are drawn in Noto Color Emoji everywhere: it
follows the body and display fonts in `theme.js`. `common/assets/noto-color-emoji.css`
declares it from fontsource's `.woff` files, not its stylesheet: the `.woff2`
files keep only the SVG colour table, which Chrome draws as blanks, while the
`.woff` files also keep COLRv1.

Single-line inputs take a `max_length` equal to the model's `max_length`.

### Cookbook articles

The cookbook menu entries under "Proč vegan?", "Tipy a triky" and "Přidej se"
are `Article`s, one per `Article.Slug`; the slug is also the route name and the
menu key, and the title comes from the `menu` translations. `ArticleViewSet`
creates a row on first lookup instead of seeding it, so articles survive
`testing_db dev`'s flush. Editors edit them in place on the page. Their
`content` is the only HTML field that allows headings (`h2`, `h3` — the `<h1>`
is the page title), quotes, horizontal rules and images: `ArticleHTMLField`
on the backend, `HtmlEditor`'s `rich` and `uploadImage` props on the frontend.
A new article needs a slug, a migration, a path in `apps/cookbook/routes.js`
and a menu entry.

An inserted image is POSTed to `article_images` right away and the editor
puts its `src` (the `large` thumbnail, a relative `/media/` path) into the
content. The content is the source of truth: the article save drops any
`<img>` that is not one of the article's `ArticleImage`s and deletes every
`ArticleImage` the content no longer references, so an image removed from the
text, or uploaded and then cancelled, is gone on the next save. Its size is a
`size-*` class picked in the editor's bubble menu (small left — the default —
small right, medium, full); the sanitizer allows only those classes, and below
600px every size is full width.

### Cookbook theme

`extras/src/common/composables/theme.js` is the single source of the palette (light
and dark). It feeds two consumers: the naive-ui `themeOverrides`, and CSS
variables (`--background`, `--surface`, `--line`, `--primary-text`, `--accent`,
… plus `--font-display` / `--font-body`) that a `watchEffect` writes onto
`<html>`. Shared classes in `common/assets/main.css` (`.panel`, `.columns`,
`.section-heading`, `.card-grid`, `.save-bar`, `.title-row`) and scoped styles
use those variables; never hard-code a colour in a component.

- The overrides are built as `entry.self(common)` with the *customised* common,
  then every `px` is multiplied by `SCALE`. Passing naive's default-derived
  values instead freezes every component to the stock colours, because a
  per-component override beats anything naive derives from `common`.
- A component rendered as a peer (the `InternalSelection` inside `Select`) only
  takes overrides from `Select.peers.InternalSelection`, not from a top-level
  `InternalSelection` key.
- Colours in `common` must be hex or `rgba()`: naive parses them, so
  `color-mix()` or `var()` throws at render.
- `position: sticky` needs the page content to sit directly in the outer
  `n-layout` scroll container. `n-layout-content` adds its own `overflow-x:
  hidden` box, which silently pins a sticky bar to nothing.
- New user-facing text has to exist in `backend/translation/*.yaml`; the
  cookbook eslint rule rejects unknown `_.group.key` lookups.
- Fonts are self-hosted variable woff2 (Bitter, Source Sans 3; latin +
  latin-ext) declared in `common/assets/base.css`.
- The edit form's e2e selectors depend on the `n-collapse-item` / `h6` section
  markup of `RecipeSection`, and the detail page's on `CollapseList` for tips.

### Cookbook checkable lists

One rule for every list whose rows carry a checkbox (recipe ingredients, recipe
steps): the checkbox and the expand arrow are too small to aim at, so

- the arrow sits on the left and the checkbox on the right,
- clicking anywhere on a row expands or collapses its detail,
- clicking anywhere in the checkbox's cell ticks or unticks the row,
- a row with nothing to expand ticks instead, so no click is dead,
- a group row (an ingredient part heading) ticks all of its rows and shows as
  ticked exactly when all of them are,
- the header row does the same for the whole list: the row expands everything,
  its checkbox cell ticks everything.

Clicks that land on the checkbox or arrow itself are left to naive-ui, so they
are not handled twice. `RecipeIngredients.vue` does this through `row-props`
and a click handler on the table (naive-ui has no header-row hook);
`common/components/CollapseList.vue` does it for any list given a
`checked-key`, by keeping the checkbox area out of `trigger-areas`. A new
checkable list should follow the same rule rather than invent its own.

### Nest box app

`nest_boxes/` is the SPA of the nest box database, served at `/budky/` (vite
`base`, from `APP_PATH` in `src/config.js`). The spec lives in the gitignored
`old_budky/docs/` (`implementation.md`, `design.md`, `visual-design.md`, the
mockups in `mockups/`). It shares no code with the extras.

- **npm, not yarn.** It runs on `node:26-alpine`, which no longer ships yarn,
  so the lockfile is `package-lock.json` and the entrypoint runs `npm install`.
- **Dev port 3003** (`bis-nest-boxes`); 3002 is often taken on the host.
- **budky.brontosaurus.cz** is only a 302 to `bis.brontosaurus.cz/budky/`,
  set up on the main website's host (Gransy DNS wildcard), not in the cluster:
  the app stays on the BIS origin for its session cookie and service worker.
  Production links that people copy or get by email use the short domain
  (`NEST_BOXES_URL` in settings, `PUBLIC_URL` in `BatchLink.vue`).
- **Login** is the Django session that every BIS login creates
  (`django_login` in `api/auth/views.py`), the same thing the MCP OAuth flow
  relies on, so the SPA keeps no token of its own. The axios client sends
  the `csrftoken` cookie back as `X-CSRFToken`, so the `/api/nest_boxes/`
  views need DRF `SessionAuthentication` (and `whoami` should
  `ensure_csrf_cookie`). Signing in goes to
  `/logout?next=/login?next=/budky/…`: the BIS frontend keeps its token in
  localStorage `persist:auth` for longer than the session lives, and with a
  stale one `/login` would bounce straight back without a session. A route
  with `meta.requiresLogin` redirects only once `whoami` said anonymous; a
  failed `whoami` leaves `me` null, which is unknown, not anonymous.
- **Theme:** `src/composables/theme.js` is the single palette (Light forest
  1 / Forest 3 from `visual-design.md`), feeding naive-ui and CSS variables
  named like the design doc's tokens (`surface2` → `--surface-2`, nested
  `map.forestLine` → `--map-forest-line`, `mk.nfInk` → `--mk-nf-ink`). The
  cookbook theme pitfalls apply, except there is no `SCALE`.
- **maplibre-gl 6** is ESM with named exports only, and finds its worker next
  to its own module, which Vite's pre-bundling and the build both lose;
  `components/map/maplibre.js` hands it the bundled worker (`?worker&url`).
- **The map style** is `MAP_STYLE_URL` (OpenFreeMap bright) recoloured by
  `styleFor` in `components/map/mapStyle.js`, with Czech names and
  hillshade/contours (heights labelled on every fifth line) from AWS terrain
  tiles via maplibre-contour. Bright was picked over positron for its road
  hierarchy and stronger forest; its 10%-opaque forest fill is forced opaque,
  so the token is the colour shown. Anything a
  component draws as a layer goes through `BaseMap`'s `setOverlay`, because
  the style is rebuilt on a theme switch and `setStyle` drops layers added
  with `addLayer`. DOM markers survive it.
- **E2e:** `e2e/global-setup.js` seeds once per run. The seeded area is shared
  with specs that reseed it mid-run, so the manager specs get an area of their
  own per test (`area` fixture in `e2e/support/manager.js`), and they look the
  seeded unit up through `public/areas/`: reseeding recomputes the budkař's
  roles, so a manager-only request can 403 for a moment.
- **Query lists:** the axios client sends arrays as the key repeated
  (`paramsSerializer: { indexes: null }`), which is what django-filter reads;
  the default `type[]=` is silently ignored.
- **Labels and inputs:** naive-ui's `n-input`, `n-input-number` and
  `n-date-picker` put a plain `id` on their wrapper; a `<label for>` needs
  `:input-props="{ id }"` to reach the input.
- **Wording:** a `Batch` is an "obchůzka" in every user-facing text, URLs
  included (`/obchuzka/<id>/`, `/obchuzky/`); code and the API keep `batch`.
- **Bottom sheet:** `MapPanelLayout`'s drag zone (handle + `#summary` slot)
  takes pointer capture, and a captured pointer's click lands on the zone, not
  on a button inside it; so a drag never starts on a button, link or input.
- **Picking:** on the map of all boxes, Shift + click on a marker or row
  picks boxes, which the panel's header lists with a "Přesunout" for all of
  them (`boxes/move/`). That is why `BaseMap` turns maplibre's `boxZoom`
  (Shift + drag) off: it swallowed the click.
- **Camera:** a `BaseMap` with `remember-as` reopens where it was left in the
  tab (`map/camera.js`, sessionStorage), so going back to the map of areas,
  an area or a batch link from a box keeps the zoom.
- **VueUse first:** a browser API or reactive helper that `@vueuse/core`
  covers (storage, media queries, geolocation, debouncing) goes through it,
  not through a wrapper of our own.
- **The phone's position** is one app-wide watch (`composables/usePosition.js`,
  VueUse's `useGeolocation` inside `createGlobalState`, so no unmount stops it):
  every interactive `BaseMap` has a locate button and draws the dot, and the
  watch stays on from page to page until that button turns it off. A batch
  link turns it on itself, without moving the map. Browsers allow geolocation
  only in a secure context, which the e2e origin `http://nginx` is not, so a
  spec fakes `navigator.geolocation`.
- **Map of areas** (`AreasMapView`, `/mapa/`) has two modes, `?mode=boxes` for
  managers only: area bubbles from the public endpoints, or every manageable box
  from `boxes/map/` (an unpaginated light serializer; the box page loads the
  rest). It reuses the area page's `BoxList`; `BoxList` shows
  50 rows a page, and selecting a box on the map turns to its page. A click on a single marker or
  bubble selects its row in the panel, a second click opens it (the area page
  only for managers), and so does a click on the selected row, and a merged bubble or cluster zooms to fit its members; opening and acting start from the list. An ended box within 5 m of a current one is left off every map as replaced (`withoutReplaced`), though it stays in the list. Only markers in or near the view exist (`inView`, refreshed on `moveend`): maplibre moves every DOM marker on every frame, off screen too. Boxes cluster below zoom 14 the way areas merge
  (`BoxClusters`, same `MERGE_GAP`, a merged bubble's thick outline). The landing map
  groups by region instead (`public/regions/`: a point inside, box
  count), so the public never gets a box's coordinates.
- **Filters** of the map, the area page and `/statistiky/` are one set in
  the URL (`composables/filters.js`: `unit`, `type`, `states`, `problem` (why a box is K opravě), `verified`,
  `checked`, `q`), drawn over the map by `MapFilters`: a floating bar with
  the search and a "Filtry" modal (with the legend's states too; on a phone the search moves into it), the active ones as chips, and the legend,
  whose entries (season states plus `ended`, hidden by default) toggle what is
  shown. A view opened without filters in its URL takes the previous view's,
  search excepted. On `areas/season_states/` the legend is applied client side,
  so its counts stay whole; exports send it as `state`. The check filters there
  are `Exists` subqueries, since that endpoint groups by area and can't use
  `last_checked_on`, an aggregate.
- **Statistics across seasons** (`StatisticsView`, `/statistiky/`, public) come
  from `public/statistics/seasons/` (`statistics_by_season`): raw counts per area,
  one entry per season aligned with `seasons`; `seasonTable` groups them by unit
  and sums the totals, ratios are computed from the sums. Both statistics
  endpoints take `type`.
- **Built static** goes to `nest_boxes/dist`, which CI copies to
  `backend/nest_boxes_static/`; production nginx serves it like the
  extras' (`deployments/base`).
- **Box rows** in the manager lists and on batch links are `BoxItem`: name,
  a tag only for what is off (`boxTags`, never "neověřená"), the note's first line; a click opens
  the full note, the type and the list's facts (`boxFacts`) on the left, and
  on the right its buttons (Mapy.com, "Přesunout" in `BoxList`). A
  manager of the area edits a batch's boxes on its link (remove in an opened
  row, add from "Mimo obchůzku"), not on the area page, which lists its open
  batches and opens a new one on its link. A link is never shown as text, only
  copied by the "Odkaz pro dobrovolníky" button (`BatchLink`).
  Signed in, a link skips the volunteer's nickname and its checks record
  `entered_by` instead.
- **Volunteer pages** (`/d/<area slug>/<token>/…`, `views/link/`; the slug is
  optional and only makes the link readable, `linkRoute`) work offline. The
  `link` store (`data/link.js`) keeps the link payload in IndexedDB
  (`data/offline.js`) and falls back to it when `GET links/<token>/` gets no
  answer. Checks, photos and new boxes go into the outbox
  (`data/outbox.js`) first and are sent in the order they were saved, on
  `online`, every 30 s and after each save. The ids are client UUIDs, so
  resends are idempotent; a resent photo replaces the one with the same
  `order` (`LinkCheckPhotosView`). A 410 drops everything of that link, a
  4xx is kept as rejected and skipped, a 5xx or no answer stops the run.
- **Service worker** (vite-plugin-pwa `generateSW`, registered in `main.js`,
  icons generated from `public/logo.svg` by `pwaAssets`): the app shell is
  precached, map files on the map origins (anything with an extension:
  tiles, glyphs, sprites, DEM) are cache-first, and the style and TileJSON
  network-first, since they name the current tile version. Opening a link
  prefetches the area (`components/map/prefetch.js`): the tiles of every
  source in the style's TileJSON plus the DEM, over the boxes' bounds plus
  1 km, ≤4 requests at once and ≤3,000 tiles (OpenFreeMap's terms), whole
  zoom levels from the lowest. It just `fetch`es them, and the service
  worker stores them, so it waits until the worker controls the page. Dev
  has no service worker, so offline map tiles can only be tried on a build.

### Game book

The game book is the `gamebook` app of the extras SPA (`extras/src/apps/gamebook/`,
at `/sbornik/`) over the REST API in `backend/api/gamebook/`
(`/api/gamebook/`); `backend/gamebook/` keeps the models, the permissions and
the MCP tools. It signs in with the cookbook's login, so a game book page that
needs a user sends to `/sbornik/prihlaseni/?next=…`.

- Access follows the cookbook: the policies in `gamebook/policies.py`, which
  the viewsets only apply. Everyone reads public games; a signed-in user
  creates, and edits, publishes and deletes their own; editors
  (`BrontosaurusMovement.gamebook_editors`, role `gamebook_editor`, and
  superusers, `is_gamebook_editor` in whoami) edit and delete any, and
  alone hand a game to another contributor (`contributor_email`; recipes the
  same through `chef_id`). A game starts `is_public=False`. Favourites and
  comments need a sign-in; a private comment shows
  only to its author, the contributor and editors, and those three may delete
  it. `gamebook/tests/test_api.py` covers these rules.
- Favourites are the user's own list, so they are `PUT` / `DELETE` on
  `games/<id>/favourites/` rather than a field. Their count is a scalar
  subquery (`annotate_games`), so it never multiplies rows. Thumbs up,
  watching and verification were dropped (migration `0019`).
- Category filters take comma-separated slugs and filter through an
  `id__in` subquery, so a many-to-many filter needs no `distinct`.
- People are shown by name only (`PersonSerializer`, "Anonym" without one),
  never by email: the game book is public.
- The HTML fields are what the shared editor's `rich` mode writes, without
  images (`GamebookHTMLField`). The games written in TinyMCE were cleaned to
  that by migration `0018_sanitize_html`.
- Files are uploaded one request each (`game_files/`, multipart) after the game
  is saved; a comment takes its files in the same multipart request
  (`new_files`).
- Played-at records (`PlayedAt`) and game lists (`GameList`) have models but no
  API or page yet.

### Old BIS (1 April)

`backend/old_bis/` re-creates the pre-2023 PHP BIS at `/stary/`: its original
CSS and images, Django templates copied from saved pages, filled with live data
through `policy(..., "frontend")`. Links either move between its own
pages or do nothing (`href="#" onclick="return false"`); the only way out is
the "Zpět do nového BISu" button, so nothing sends an organizer to the admin.
The login form posts to the real `/api/auth/login/`. On 1 April (Prague)
`frontend/src/utils/redirectToOldBis.ts` sends the bare `/` there, unless the
"Zpět do nového BISu" button stored the year in localStorage
`old-bis-escaped`. Deep links (applications, `/login?next=`) are never
redirected. HTML fields (`DashboardItem`) render through the `plain_text`
filter, never `|safe`, because some items embed event names.

### Nest boxes

`backend/nest_boxes/` is the box database behind `/budky/`. Views stay thin:
permissions, spacing, check upserts, confirming and statistics live in
`nest_boxes/{policies,boxes,checks,statistics}.py`.

- A box has one `status`, its shape included: `in_use` (in order),
  `needs_repair` and `needs_replacing` all hang (`HANGING_STATUSES`,
  `NestBox.objects.in_use()`), besides planned, taken down, missing and ended.
  A found box takes its status from the check's `box_left` (`BOX_LEFT_STATUS`).
  A box a
  volunteer hangs through a batch link is a planned box with no `created_by`
  (`NestBox.is_new`) plus a pending check in that batch that hangs it
  (`box_changes.hung`), created together by `checks.submit_box`; confirming the
  check hangs the box, deleting it deletes the box (`checks.delete_check`).
- A planned box that never hangs is deleted (`boxes.delete_box`), never
  cancelled; a box that did hang is ended.
- "Verified" is not stored: a box is verified once it has a confirmed check that
  is not historical (`NestBox.objects.with_is_verified()`, which
  `with_season_state()` includes). The API keeps `is_verified` as a field and
  a filter on that annotation; the check form of an unverified box, or one
  missing a required field, asks for its data and sends all of it.
- `checks.validate_check` is the check form's flow on the server (not found →
  only a note saying why; a check hanging a box → no cleaning questions; not
  cleaned → a reason, and contents only if `NestBoxNotCleanedReason.contents_known`).
  `checkForm.js` `validate` / `buildPayload` mirror it: change them together.
  "Nešla otevřít" is a not-cleaned reason, not a cleaning value. `contents` says
  what the box held this season (a nest or remains), not what is in it now.
- A box has one note, `note`, shown to managers and on batch links as
  "Poznámka pro dobrovolníky". `Area.note` and `Check.note` are internal.
- `NestBox.save()` sets `region` from the location and recomputes the stored
  `closest_distance` / `closest_same_type_distance` for the whole area in one
  SQL `UPDATE`. `bulk_create`, `bulk_update` and `QuerySet.update` skip that, so
  call `NestBox.recompute_distances(area_id)` after them.
- A box's state this season (planned / to check / attention / done) is
  defined once, `NestBox.objects.with_season_state()`; the SPA shows the
  API's `season_state` and only lays checks still in a phone's outbox over it
  (`reportedState` in `composables/boxes.js`). A pending check counts as
  confirmed, judged by what confirming it would leave on the box, so that
  annotation mirrors `checks._box_values`: change them together. Past seasons
  have no states (a box's past status is not kept); their map pie comes from
  the checks, see `statistics._states_per_area`. Tests pin the season by
  monkeypatching `Check.current_season`, there is no freezegun.
- Change a box through `boxes.update_box`, which writes `NestBoxHistory`;
  `box.save()` alone records nothing.
- `NestBox` and `Check` have client-generated UUID pks for offline use.
  Django forces an INSERT for an unsaved instance whose pk has a default, so
  saving a resend of an existing row needs `save(force_update=True)`.
- A FK to `Check` can't be called `check`: it shadows `Model.check()` and
  breaks the system checks. Hence `box_check`.
- The budkař role is `BrontosaurusMovement.nest_box_managers` (role slug
  `nest_box_manager`, `User.is_nest_box_manager`). It is deliberately not
  part of `is_staff`, and the admin shows the app to superusers only.
- Who manages what is `nest_boxes/policies.py`: a budkař or superuser
  (`IS_NEST_BOX_CLEANER`) every area and the help; a unit's board and the unit's own
  budkaři (`AdministrationUnit.nest_box_managers`, set in the unit's admin)
  that unit's areas, like a "lokalita" of the old app. Each of them is a
  manager before the unit has any area, so that they can create the first.

The API is `backend/api/nest_boxes/`, at `/api/nest_boxes/`:

- **Sign-in is the Django session**, not the token. The BIS login
  (`/api/auth/login/`) calls `django.contrib.auth.login`, so the session cookie
  is set for the whole origin; the token in `persist:auth` is the React app's
  own and its format belongs to redux-persist. Every nest box view therefore
  sets `authentication_classes = [SessionAuthentication]` (`NestBoxAPIMixin`),
  `whoami/` sets the `csrftoken` cookie (`ensure_csrf_cookie`), and the SPA
  sends it back as `X-CSRFToken` on writes — without it a signed-in write is a
  403. Anonymous requests (public pages, batch links) need no CSRF. The SPA
  signs in through `/logout?next=/login?next=/budky/…`: a stale BIS token with
  no session would make `/login` bounce straight back, logged out.
- `NestBoxAPIMixin.handle_exception` turns the domain's Django
  `ValidationError` into a 400, `BatchClosed` into a 410 and `ProtectedError`
  into a 400, so views call the domain functions without try blocks.
- `IsManager` makes every manager endpoint a 403 for non-managers, and the
  querysets hold the `Area` policy's rows, so another unit's rows are
  404s. A write naming an area (a box moved, a check, a batch) is checked with
  `require_manage` (the area policy's `has_change_permission`), an area's unit
  against the policy's `managed_units()`.
- A batch link (`links/<token>/…`) lets the volunteer act on that batch's boxes
  only and never shows volunteers' emails. It also sends `other_boxes`: id,
  name and location of the unit's other hanging boxes within 1 km of the
  batch's (`OTHER_BOXES_WITHIN`), drawn greyed out and
  inert so the volunteer sees where the batch ends.
- `areas/outlines/` (`nest_boxes/outlines.py`) is the ground each area covers,
  drawn faintly only on the map of all boxes, from the zoom boxes stop
  clustering. One
  SQL pass over every box: each area's boxes buffered and closed, clipped to
  the Voronoi cells of all boxes so mingled areas never overlap. Cached under
  its own generation, which only a `NestBox` or `Area` save replaces.
- Moving a box to another area (`update_box`, `boxes/move/` for several)
  drops it from the open batches of its old area.
- `POST /api/nest_boxes/testing/seed/` (TESTING only, 404 elsewhere) resets the
  e2e fixture set from `nest_boxes/e2e_seed.py` and returns its ids: budkař
  `nest_box_cleaner@budky.nope` and the rightless `clen@budky.nope`, both with password
  `nest-boxes-e2e`, area "E2E Cibulka" with boxes 1, 2 (verified by a check
  last season), 3 (unverified) and planned P1, an open batch with token `…0001` (boxes 1, 2, P1) and a closed one
  with `…0002`. Box ids are fixed, area and batch ids are not. Specs sign in by
  POSTing to `/api/auth/login/`, which sets the session cookie. The same seed
  is `testing_db nest_boxes`.
- The help articles (`HelpArticle`, one per `Slug`, edited in place by a
  budkař) ship a first version in `nest_boxes/help_content/`: `<slug>.html`
  plus `images/`, drawings from the Hnutí Brontosaurus brochures.
  `load_help` fills only articles whose content is empty, uploading the images
  as `HelpImage`s and rewriting `src="images/…"`; migration `0008_load_help`
  runs it, and so do `load_nest_box_help` and `testing_db dev` after the
  flush. The files must be exactly what `HelpHTMLField` stores (cookbook
  article markup plus tables, no colspan), which `test_help_content.py`
  checks; change the shared editor's Tiptap extensions (`tables`) with it. Links between
  articles are `/budky/napoveda/<slug>/`, and `HtmlText` opens them in place:
  in the volunteer's offline help, or in the check form's help panel.
- The public figures (`public/regions/`, `public/statistics/`,
  `public/statistics/seasons/`) are cached by `nest_boxes/public_cache.py`
  under a generation key that any `NestBox`, `Check` or `Area` save or delete
  replaces on commit. Bulk writes skip the signals, so call
  `public_cache.invalidate()` after them, as the old import does.
- `update_box` clears `elevation` when the location changes;
  `fill_nest_box_elevations` (in `nightly`) fills empty ones from OpenTopoData
  `eudem25m`, 100 points a request, one request a second.
- `daily` sends `emails.open_batches_reminder` on Mondays: batches open over a
  week, to whoever opened the batch.

`import_old_nest_boxes <dump.sql>` replaces **all** nest box data (areas,
batches and photos included) with the old database. It reads the Adminer dump
in Python (`old_import/dump.py`) and never runs it; `old_import/plan.py`
applies the cleanup rules without the database, `old_import/load.py` writes.
The cleanup rules come from the private `old_budky/docs/` (implementation.md
lists them), so no note text or name from the dump may go into the code; rules
are regexes over note vocabulary and dates. Non-obvious parts:

- One old record can become several boxes: each replacement note ends a box
  (`worn_out`) and starts a new one with the same name and place. `old_id` is
  unique, so only the box hanging now carries it. A note calling the spot
  unsuitable (`notes.asks_to_move`) leaves the box as it is, to be moved; one
  saying the box won't be replaced ends it, for a missing or fallen tree or
  destruction if the note names one, else with no end reason
  (`notes.end_reason`).
- `note` is read by volunteers, so a box note that only says what the fields
  now hold (material, opening, a previous name, a replacement year that split
  the box) or that it was once found or measured stays out of it
  (`notes.is_recorded`). To-dos for the old app's managers stay in: a
  volunteer at the box is who can act on them.
- The 16 November 2025 Mikulčický batch is found by its date and a per-area
  occupied share under 25 %, not by area names; its blanks there are dropped.
- Area units are guessed from BIS activity (events organized since 2022, board
  membership) of the old users who entered the area's data, matched by email.
  Headquarters events are left out of that measure, since they are national
  and would win every area; headquarters is only the fallback.
- It writes with `bulk_create`, so no `NestBoxHistory` rows: a box's history
  before the import is its checks. Regions and distances are set afterwards.
- Output names old users by id only.

### Sentry
Org `hnuti-brontosaurus`, one project per app: `backend` (Django), `frontend`,
`cookbook` (the extras SPA, so the game book too) and `nest-boxes`. The
`game-book` project belonged to the server-rendered game book and gets nothing
now. The SPAs report only when built with
`VITE_ENVIRONMENT` `dev` or `prod`, which CI sets per deploy target, so local
dev sends nothing.

### Deploys and open tabs
Both SPAs are Vite builds whose `assets/` file names are content-hashed, and a
deploy replaces the whole static directory. The production nginx
(`deployments/base/configs/nginx.conf`) therefore serves every `index.html`
with `Cache-Control: no-cache` and `assets/` as `immutable`, and lets a missing
asset 404 instead of falling back to `index.html`. A tab opened before a deploy
still asks for the old chunks: the resulting `vite:preloadError` reloads the
page (`frontend/src/index.tsx`) or, in the extras, fully loads the route it
was navigating to (`router.onError` in `extras/src/router.js`).

The ingress sends `/api/`, `/admin/` and the other Django paths straight to
gunicorn, past the pod's nginx, so Django's `GZipMiddleware` compresses those
and nginx (`gzip on`) only the static files.

### Data Flow
1. React/Vue frontends → RTK-Query/Axios → Django REST Framework API
2. API validates via Django models → PostgreSQL + PostGIS (geospatial)
3. Nginx reverse proxy routes all requests

## Code Style

### Language
English for code, comments, variable names. Czech for user-facing strings.

### Naming Conventions
- React components: `PascalCase.tsx` in `PascalCase/` folders
- Non-component TypeScript: `camelCase.ts`
- CSS modules: `ComponentName.module.scss` next to component
- Python: snake_case (enforced by black/isort)
- API response properties use snake_case to match backend
- No abbreviations — use the full word (`ingredient`, not `ing`). Single-letter loop variables in tight scopes are fine.

### React/TypeScript
Before writing frontend code, read `frontend/docs/style-guide.md` and, for
anything with a form, `frontend/docs/forms.md`. They hold the conventions
reviewers check for (naming, constants, user-facing text, promises, error
handling, form internals). In short:
- One component per file, no default exports
- Use absolute imports
- Style with CSS modules + SCSS
- Forms use react-hook-form + yup validation
- Czech UI strings inline, not added to the generated `translations.ts`
- Cancel resolves `null` rather than rejecting; errors are told apart by class, never by message

When review feedback names a convention the docs don't have yet, add it to
`style-guide.md` or `forms.md`.

Reading `frontend/docs/style-guide.md` and `frontend/docs/forms.md` first is not
enough: before reporting frontend work as done, check the whole diff against
them rule by rule. Prettier and ESLint do not enforce naming, absolute imports
or dead imports, so passing hooks proves nothing here. A line you moved or
rewrote counts as new code, so don't keep an old habit from the surrounding file
(`au =>`, a relative import) when it breaks a rule. Remove imports your change
leaves unused, and look at an existing test before writing a new one.

### Comments
- Default: no comments. Code with well-named identifiers should explain itself, rather rewrite the code to be more readable.
- Only write a comment for a non-obvious **why** — a constraint, an invariant, a workaround for a specific bug, or behavior that would surprise a reader.
- Do not write: section banners (`# ---- Foo ----`, `# Static files`), restatements of the next line, references to tasks/PRs/tickets, commented-out code blocks (use git history), or framework template boilerplate.
- If deleting the comment wouldn't confuse a competent reader, don't write it.

### Commit Messages
- Capital first letter, imperative style, no trailing period
- Follow with empty line, then details
- PRs with many small commits get squashed on merge

## Claude instructions
- When implementing new code / fixing a command, you are encouraged to update and CLAUDE.md with new findings about the repository to improve it
- No defensive fixes. Fix the root cause, keep it DRY, fail fast — no consumer-side guards or sanitizers for upstream bugs.
