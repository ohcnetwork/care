# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What is CARE?

CARE is an open source EMR + Hospital Management platform. This repo is the Django backend: Django 6.0, Python 3.13, DRF, Pydantic 2, PostgreSQL 17, Redis, Celery, S3-compatible object storage (MinIO-compatible in dev).

## Local Development

### Docker (the default; CI uses this too)

```bash
make up               # db, redis, minio (docker-compose.yaml) + backend, celery (docker-compose.local.yaml)
make load-fixtures    # Seed dev/test data (also syncs permissions/roles and valuesets)
make logs             # Print every container's full log history once (no follow)
make down             # Stop and remove containers (keeps volumes)
make teardown         # Same, but also deletes the postgres/redis volumes
```

- No `.env` is needed for Docker: containers read `docker/.local.env` (backend/celery) and `docker/.prebuilt.env` (db).
- The backend runs `runserver_plus` with the source bind-mounted at `/app`, so code reloads live. Celery runs `worker -B` under watchmedo.
- Host ports: backend 9000, debugpy 9876, postgres 5433, redis 6380, S3 API 9100, S3 console 9001.
- Any unknown `make <cmd>` falls through to `python manage.py <cmd>` in the backend container (e.g. `make shell`, `make createsuperuser`).
- `backend` and `celery` are defined only in `docker-compose.local.yaml`, so lifecycle commands for them need both files: `docker compose -f docker-compose.yaml -f docker-compose.local.yaml <stop|logs --tail=200|restart> backend`. Plain `docker compose exec backend ...` works without the `-f` flags because it uses the running project.

### Running Django on the host (against the Docker db/redis)

```bash
cp .env.example .env                      # targets localhost:5433 (db) and localhost:6380 (redis)
docker compose up -d db redis minio       # backing services only
pipenv sync --categories "packages dev-packages"
pipenv run python manage.py migrate
pipenv run python manage.py runserver 0.0.0.0:9000
```

- Settings read only `DATABASE_URL` / `REDIS_URL` (not the individual `POSTGRES_*` vars). Without them, the defaults are `postgres:///care` and `redis://localhost:6379`.
- `pipenv run` loads `.env` automatically. If you call `.venv/bin/python` directly, also set `DJANGO_READ_DOT_ENV_FILE=true`, or `.env` is ignored.
- `make up` binds host port 9000, so stop the Docker backend first (`docker compose -f docker-compose.yaml -f docker-compose.local.yaml stop backend`) before running a host runserver on that port.
- For file uploads, point `BUCKET_ENDPOINT` / `BUCKET_EXTERNAL_ENDPOINT` at `http://localhost:9100` (minioadmin/minioadmin). The `.env.example` value (4566) does not match the compose stack.

## Build/Test Commands

### Tests

```bash
make test path="care.emr.tests.test_diagnosis_api"          # one module (Docker)
make test                                                   # everything (Docker)
docker compose exec backend python manage.py test care.emr.tests.test_x.TestClass.test_method --keepdb
pipenv run python manage.py test care.emr --keepdb --parallel --shuffle   # host
```

- `manage.py` picks the settings itself: `test` uses `config.settings.test`, every other command uses `config.settings.local`. An exported `DJANGO_SETTINGS_MODULE` wins.
- Tests need Postgres and Redis (the test cache is Redis). Celery runs eagerly.
- CI runs `make checkmigration`, `make load-fixtures`, and then `make test-coverage` (`--keepdb --parallel --shuffle`) inside Docker.

### Other Makefile targets

- `make build` / `make re-build` (no cache) / `make pull`
- `make migrate`, `make makemigrations`, `make checkmigration` (`makemigrations --check --dry-run`)
- `make test-no-keep`, `make test-coverage`
- `make reset-db`, `make reset-and-setup`, `make dump-db` / `make load-db`
- `make ruff-fix-all` runs `ruff check --fix .` **on the host**. It does not format. The `ruff-docker` / `ruff-all-docker` targets are broken: they exec into a container named `care`, which doesn't exist.
- `make install` has a typo (`dev-packeges`). Use `pipenv sync --categories "packages dev-packages docs"` instead.

### Lint/format

```bash
pipenv run ruff check --fix .
pipenv run ruff format .
pre-commit run --all-files
```

## Code Style

- Ruff only, configured in `pyproject.toml`: py313 target, default 88-char formatting, E501 ignored. It excludes `*/migrations*/*` and `care/facility/**`.
- The enabled rules include DTZ (use `care.utils.time_util.care_now()`, never naive `datetime.now()`), T20 (no `print`), INP (every package needs `__init__.py`), S, DJ, PL, and RUF.
- Pre-commit also blocks direct commits to `develop`, `staging`, and `production`.
- Dependencies are managed with Pipenv (`Pipfile` + `Pipfile.lock`). Python 3.13 is required.

## Architecture

### Layout

```
care/
├── emr/               # Core domain: models, resources (pydantic specs), api/viewsets, tests, migrations
├── security/          # authorization/ (AuthZ handlers), permissions/ (permission enums), roles/
├── users/             # User model (AUTH_USER_MODEL = users.User), password reset/change, plug-config APIs
│                      #   (the /users/ UserViewSet lives in care/emr/api/viewsets/user.py)
├── facility/          # Owns the live Facility, FacilityFlag, MobileOTP models and their still-active
│                      #   migrations; excluded from ruff. The facility API lives in care/emr.
├── audit_log/         # Audit logging
├── action_evaluator/  # Rule/instruction engine
├── fixtures/          # API-driven seed data used by `load_fixtures`
├── utils/             # Shared utilities, test base (care/utils/tests/base.py)
├── templates/         # Email/SMS/error templates
└── contrib/           # Only migrations for django.contrib.sites
config/
├── settings/          # base, local, test, deployment (+ production, staging extend deployment), config.py
├── api_router.py      # Resource routes, mounted at /api/v1/
├── urls.py            # Root URLconf: auth (login/refresh/verify), password reset, health, docs, plugin URLs
├── authentication.py  # CustomJWTAuthentication etc.
└── celery_app.py
plug_config.py, plugs/ # Plugin system
```

### Settings

- `config.settings.local`: CORS open, console email/SMS, rate limits disabled, `django_extensions`. `DEBUG` comes from `DJANGO_DEBUG` and is **not** forced on.
- `config.settings.test`: used automatically by `manage.py test`.
- `config.settings.deployment`: the base for deployed environments. `production` (the wsgi/celery default, JWT-only auth) and `staging` extend it.

### API conventions

- DRF + `drf-nested-routers`. JWT via `djangorestframework-simplejwt`. OpenAPI via `drf-spectacular`.
- Defaults: `IsAuthenticated` + `CareAuthentication` permissions; `CareLimitOffsetPagination` (limit/offset, page size 14); search param `search_text`.
- URL names are bare (no namespace): `<basename>-list`, `<basename>-detail`, `<basename>-<action-name>`. The action name is the method name with `_` replaced by `-` (e.g. `files-mark-upload-completed`), while the basename is used exactly as registered. Nested kwargs are `<lookup>_external_id`.

### EMR resource pattern

A typical resource touches these pieces:

1. **Model**: `care/emr/models/<x>.py`, subclassing `EMRBaseModel`. You get `external_id` (UUID, the public id), soft delete via `deleted` (the default manager hides deleted rows), `meta`, `history`, `created_by`, and `updated_by`. Star-import it in `care/emr/models/__init__.py`.
2. **Specs**: `care/emr/resources/<x>/spec.py`. Pydantic classes subclass `EMRResource` with `__model__` / `__exclude__`, usually split into Base / Create / Update / Read specs.
   - `serialize()` copies the non-FK model fields declared on the spec, calls `perform_extra_serialization(mapping, obj)`, then returns `model_construct()` without validating. The base hook only sets `mapping["id"]`. Read specs override it to set `id`, FK external ids (guard nullable FKs), and audit users (`cls.serialize_audit_users(mapping, obj)`).
   - `de_serialize()` uses `model_dump(exclude_defaults=True)`, so a value equal to its default is not written. FKs are resolved in `perform_extra_deserialization(is_update, obj)`.
3. **Viewset**: `care/emr/api/viewsets/<x>.py`, composed from the `EMR*Mixin`s in `care/emr/api/viewsets/base.py`, with `database_model`, `pydantic_model`, `pydantic_read_model`, and optionally `pydantic_update_model` / `pydantic_retrieve_model`.
   - Create: `clean_create_data` → validate → `validate_data` → `authorize_create` → `de_serialize` → `perform_create`.
   - Update: `clean_update_data` → `validate_data` → `authorize_update`.
   - Retrieve uses `authorize_retrieve`. Destroy (a soft delete) uses `authorize_destroy`.
   - There is no list hook: do list authz in `get_queryset` and raise `PermissionDenied`.
4. **Permissions**: `care/security/permissions/<x>.py`. An `Enum` of `Permission(name, description, PermissionContext.X, [roles])`. The member `.name` is the global slug. Register the enum in `PermissionController.internal_permission_handlers` (`care/security/permissions/base.py`). `manage.py sync_permissions_roles` writes them to the DB.
5. **Authorization**: `care/security/authorization/<x>.py`. An `AuthorizationHandler` subclass with `can_*` / `get_*` methods. Register it with `AuthorizationController.register_internal_controller(...)` and import it in `care/security/authorization/__init__.py`. Call it as `AuthorizationController.call("can_x", user, obj)`.
   - Handler method names are cached **globally by name**; keep newly defined `can_*` / `get_*` names unique among internal handlers, while override handlers reuse names and later overrides win when the cache is built. Name helpers that must not be dispatched with another prefix (e.g. `check_permission_in_encounter`).
   - Org checks use `check_permission_in_facility_organization(perms, user, orgs=..., facility=..., root=...)` with an object's `facility_organization_cache`. Every encounter/location cache includes the facility's root org (`facility.default_internal_organization`).
   - Some FKs are nullable, e.g. `ServiceRequest.encounter`, `Specimen.service_request`, `Referral.encounter`. Authz and serializers must handle `None`.
6. **Routes**: `config/api_router.py`. Add nested routers to the `urlpatterns` list at the bottom too.
7. **Valuesets**: in `care/emr/resources/<x>/valueset.py`, `VS = CareValueset(name, slug, status)`, then `VS.register_valueset(ValueSetCompose(...))` and `VS.register_as_system()`. Without `register_as_system()`, `sync_valueset` skips it. Bind it in specs via `ValueSetBoundCoding[VS.slug]` and sync with `manage.py sync_valueset` (also run by `load_fixtures`). Tests stub valueset validation, so they won't catch a missing registration.
8. **Linked resources**: `ResourceReferenceRegistry` / `get_resource_handler` in `care/emr/utils/resource_reference.py`, used by referrals and detected issues.

### Tests

- API tests subclass `CareAPITestBase` (`care/utils/tests/base.py`). It provides `create_user`, `create_patient`, `create_facility(user=)`, `create_facility_organization`, `create_encounter`, `create_service_request`, `create_role_with_permissions([perm.name])`, `attach_role_facility_organization_user`, and `attach_role_organization_user`. Authenticate with `self.client.force_authenticate(user=...)`.
- For facility-wide permissions, attach the role to `facility.default_internal_organization`. For patient-scoped permissions, create a `PatientUser(patient=, user=, role=)`.
- API tests stub valueset lookup by default; tests that restore `validate_valueset` can reject codes.
- `model_to_dict(obj)` includes JSON fields at their model defaults (e.g. `body_site={}`), which pydantic specs may reject. Exclude them, or build payloads explicitly.

### Migrations

- EMR migrations live in `care/emr/migrations/`, numbered sequentially. Run `makemigrations` after model changes and check with `make checkmigration`.

### Plugins

Plugins come from `plug_config.py` and/or the `ADDITIONAL_PLUGS` env var (JSON). They are pip-installed via `install_plugins.py` and managed by `plugs/manager.py`. Plugins extend core through these extension points:
- `AuthorizationController.register_override_controller`
- `PermissionController.register_permission_handler`
- `RoleController.register_role`
- `ResourceReferenceRegistry.register`
- `CareValueset.register_valueset`
- the registries in `care/emr/registries/` and `care/utils/registries/`

Keep these stable when changing core models or APIs. Don't commit a local `plugins/` checkout.

## Git Workflow

- Default branch: `develop`. PRs are squash-merged.
- Branches are named after the Jira ticket: `ENG-<number>` or `ENG-<number>-<slug>`.
- PR titles **must** start with `[ENG-<number>]`; CI enforces this for non-bot PR authors. Squashed commits read `[ENG-1314] Title (#3884)`.
- CI runs lint (pre-commit on the diff) and tests (Docker: checkmigration, load-fixtures, test-coverage).

## Autonomous AI Workflow

1. **Before coding:** read the model, spec, authorization handler, permissions, viewset, and tests for the resource (paths above).
2. **After changes:** `ruff check --fix .` and `ruff format .`.
3. **Verify:** run the related tests, e.g. `make test path="care.emr.tests.test_<x>"`. Then run the full suite before finishing anything that touches shared code (specs, authz, base classes).
4. **Migrations:** `makemigrations` after model changes, then `migrate`.
