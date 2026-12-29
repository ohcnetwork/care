# CARE backend

CARE is a Django EMR and hospital management system. Keep agent instructions here. `CLAUDE.md` and `.cursorrules` point here.

## Start with the requested change

- Follow the closest working example from the request through the spec, viewset, permissions, authorization handler and model to the response and tests. Match the behaviour, even if another resource has a closer name.
- Check what the caller sends and needs back. If the frontend only needs a value to prefill a form, store and return it. A schedule can suggest an encounter type and care team without creating the encounter.
- Reuse the existing action, filter, spec, valueset or setting first. Keep deployment-specific behaviour in a plug. Change a shared hook only when its other callers need the same change.
- Keep the diff to the request. A review calls for findings. A tests-only change leaves application code alone. Report unrelated bugs separately. Preserve the user's edits and re-read the current diff after they make changes.
- Before removing a guard, limit, lock or second read, check why it was added and what changed since. Start with `git log -p -5 -- <file>`.

**Use Django's default database implicitly.** Omit `.using(...)` and `using=...`. Don't pass database aliases through signals, helpers, migrations or transaction callbacks unless the user explicitly asks for a specific database or multi-database support.

| Task | Read |
| --- | --- |
| Clean up or refactor | [Before and after examples](.agents/rewrites.md) |
| Add a resource or extension point | [New features](.agents/new-feature.md) |
| Change transactions, locks, caches, billing or data migrations | [Data integrity](.agents/data-integrity.md) |
| Test rollbacks, locks, query counts or valuesets | [Testing](.agents/testing.md) |
| Review a diff or hand over a change | [Review checklist](.agents/review.md) |

## Writing code

Keep the normal path easy to read from top to bottom. Match the file you're editing.

- Use guard clauses, then keep the normal path flat. Prefer plain `if` blocks for permission and status checks. Keep one-off logic in the hook that needs it. Extract a helper when another caller needs the same logic.
- A short comprehension is fine. Use a loop for branching or several steps. Avoid an extra pass, including `.exists()` before looping over the same queryset.
- Type Pydantic fields. Add a function annotation when it explains the argument, as in `generate_return_invoice(delivery_order: DeliveryOrder)`.
- Use whole names like `queryset`, `old_instance` and `request_data`. Prefer `referral_type` over `type`. Use the singular when the operation handles one order. Match existing public names.
- Leave out speculative fallbacks, progress logs, unused options and wrappers that only forward arguments. Remove code the change makes unused. Leave unrelated formatting and renames alone.
- Comment only on a constraint the code can't show. A short permission description is common in `care/security/authorization/`.

### Reuse what CARE already provides

| Need | Use |
| --- | --- |
| Fetch or 404 | `get_object_or_404` from `care.utils.shortcuts` |
| Cached user | `model_from_cache(UserSpec, id=obj.user_id)` |
| Audit users | `cls.serialize_audit_users(mapping, obj)` |
| Comma-separated filter | `MultiSelectFilter` |
| Is-null filter | `NullFilter` |
| Boolean filter with a default when absent | `DefaultBooleanFilter(default=...)` |
| Parameter consumed in `get_queryset` | `DummyBooleanFilter`, `DummyUUIDFilter` or `DummyCharFilter` to expose it in the schema |
| Lock | The resource's class in [care/emr/locks](care/emr/locks/). Check which writers take it and [when it releases](.agents/data-integrity.md#locks). |
| Money | `Decimal` and `care_round` |
| Current time | `care.utils.time_util.care_now()` |

### Specs

- Let [EMRResource](care/emr/resources/base.py) copy matching non-FK fields declared on the spec. A normal field like `ScheduleWriteSpec.questionnaire_id` needs no manual assignment or `mapping` entry. Use the extra hooks for relations, derived values and different representations.
- `de_serialize` calls `model_dump(exclude_defaults=True)`. A default of `False` prevents writing `False` over `True`. Use `MISSING` from `pydantic.experimental.missing_sentinel` for optional updates.

  | Update field | Omitted | Explicit `null` | Supplied value |
  | --- | --- | --- | --- |
  | `note: str \| MISSING = MISSING` | Keep | Reject | Store, including `""` |
  | `questionnaire_id: str \| None \| MISSING = MISSING` | Keep | Clear | Store |
  | `active: bool \| MISSING = MISSING` | Keep | Reject | Store, including `false` |

- Removing the default makes the field required. Preserve what existing clients can omit. The extra deserialization hook still runs. For a nullable FK, guard with `if self.location is not MISSING:` before resolving the ID or clearing it. See [ImmunizationWriteSpec](care/emr/resources/immunisation/immunization.py).
- Keep ownership fields on the create spec. Set server-owned values in the write hook. For an existing API, check what the frontend sends back unchanged. A charge item can retain `billed` during an edit. Only an invoice can move it to `billed`.
- Validate input in Pydantic. Pair `@field_validator` with `@classmethod`. Use `@model_validator` for checks across fields. Pass the user through context when needed. Check the validators before reusing a type. `PeriodSpec` requires timezone-aware dates and rejects an end before the start. `Period` skips both checks.
- Keep the list spec small. Put expensive nested fields and per-object permission details on retrieve. Extend the read spec, call `super().perform_extra_serialization(mapping, obj)` through renderer mixins and preserve any more detailed serializer the endpoint uses.
- Declare every response field. `serialize` uses `model_construct` without validation. Check the actual JSON. A nested `PatientListSpec.serialize(obj.patient).to_json()` drops `meta`. Cached mappings may contain it or be `None`. Use a separate minimal spec for patient-facing OTP responses.
- Return codes and enum values. The frontend supplies display text. Pass write-only data from the spec to the viewset on a private attribute such as `obj._tags`.

### Viewsets and authorization

Read the [base mixins](care/emr/api/viewsets/base.py) for the actions you expose. The default `authorize_*` hooks do nothing. `get_object()` looks up a row through `get_queryset()`. It doesn't call `authorize_retrieve`.

- Start from `super().get_queryset()` and narrow it. Keep common scope there. Apply list-only checks and filters to `list` and any collection action that needs them, such as `get_unique_reports`. Check where detail and write access are enforced before moving or repeating a permission check.
- Use the result of `AuthorizationController.call`. Deny on a false `can_*` result. Use the queryset or collection returned by a `get_*` method, even when empty. Keep unconditional denials, role exceptions and state checks in their existing order.
- Authorize against the saved object. On update, take the patient from that object. On a nested route check permission before reporting a parent mismatch. Compare IDs such as `model_instance.thread_id != thread.id`. Scope related lookups directly, e.g. `get_object_or_404(ResourceCategory, slug=instance.category, facility=facility)`.
- `upsert` looks up the ID directly on the model, bypassing `get_queryset()`. Enforce permissions and route scope in the path it actually calls. See [ProcedureViewSet.handle_update](care/emr/api/viewsets/procedure.py).
- `authorize_destroy` can delegate to `authorize_update(None, instance)`. Tag actions pass `{}` by default. Check that the delegated hook handles these arguments and checks write access.
- In `perform_update`, `instance` already contains the edits. If you need the old values, load a separate row by ID under the appropriate lock. Refreshing `instance` here would discard the edits.
- Put query parameters in a filter class like `InvoiceFilters`. Use `patient` for the patient filter and omit a redundant `field_name`. Match identifiers with `iexact` and names with `icontains`. Reuse the filter set in extra actions when applicable.
- For a JSON action use `@extend_schema(request=...)` and `request_data = InvoiceCancelReasonRequest.model_validate(request.data)`. Limit the number of items in a batch write. Allow `[]` when it clears a set. A bodyless action needs no empty request model. Return `Response({})` when there's nothing to return.
- Let EMR handle validation errors and 404s. Raise `PermissionDenied` for access, DRF `ValidationError` in views and `ValueError` in Pydantic validators. Translate utility errors at the API boundary. Catch a specific exception `as e` and raise `from e`.
- Keep error messages short, sentence case, without a full stop or internal IDs. Use `"Facility is required"`. Assign formatted messages to `err` first. Never expose unexpected exception text.
- Use `with transaction.atomic():` around dependent writes that must roll back together. Check the [exception handler and transaction boundaries](.agents/data-integrity.md) before adding a savepoint.

### Models and queries

- Use string FKs. Optional ones usually have `null=True, blank=True, default=None`. Store enum values in a `CharField` and define a separate `class InvoiceStatusOptions(str, Enum)` in the spec. Avoid Django `choices` and `TextChoices`. Match local casing and keep member names equal to their values.
- Compare statuses with `.value` and check transitions when the status changes. Keep reused groups like `INVOICE_CANCELLED_STATUS` beside the resource's enum.
- Keep structured data such as a schedule's care team in JSON. When you need to filter by any member, keep an array of integer IDs in sync and use `__overlap`. Avoid searching inside JSON. Read old keys with `.get(key, default)`.
- Use `save(update_fields=[...])` for a partial save. Include derived fields such as `care_team_users` when changing `care_team`. Queryset updates skip model hooks. Deleting an EMR instance soft-deletes it. Queryset `.delete()` removes rows. Use `.update(deleted=True)` for bulk soft deletion.
- Reuse objects and FK IDs you have. Guard nullable relations and `.first()`. Exclude the current row from uniqueness checks. Use `.exists()` for existence and a single `.count()` if you need the count.
- Paginate lists. Load related rows in one query. When order matters, map by ID and iterate the original IDs. Use `list(dict.fromkeys(ids))` to deduplicate in order. Skip audit user joins when the spec uses the cache. [Test shared relations with an empty cache](.agents/testing.md#query-counts-one-row-against-several).
- Include the migration with the model change. Check existing rows before choosing a default, backfill or constraint. Put deployment settings in `config/settings/config.py` with defaults that preserve existing behaviour.

## Tests

- API tests subclass `CareAPITestBase` (`care/utils/tests/base.py`). It provides `create_user`, `create_patient`, `create_facility(user=)`, `create_facility_organization`, `create_encounter`, `create_service_request`, `create_role_with_permissions([perm.name])`, `attach_role_facility_organization_user`, and `attach_role_organization_user`. Authenticate with `self.client.force_authenticate(user=...)`.
- For facility-wide permissions, attach the role to `facility.default_internal_organization`. For patient-scoped permissions, create a `PatientUser(patient=, user=, role=)`.
- `model_to_dict(obj)` includes JSON fields at their model defaults (e.g. `body_site={}`), which pydantic specs may reject. Exclude them, or build payloads explicitly.
- Cover every new branch. Add to the resource's existing test file, and reuse the URL and data helpers already in the class.
- One test per behaviour, named for the case: `test_update_note_with_invalid_thread_without_write_permission`. No docstrings, no comments that narrate the steps.
- Check the status code as a number, then the message or the few fields that matter: `self.assertContains(response, "Thread does not belong to the patient", status_code=400)`.
- Test allowed and denied access, including another patient's or facility's data. If a role exception meets a state restriction, exercise the combination with the real handler.
- After a rejected write, reload the object and check that nothing changed.
- Mock external services such as SMS and use fictitious URLs in tests. When you remove behaviour, remove its tests.

## Before handing over a change

1. For model changes, run `makemigrations`, inspect the migration, run `migrate` and check with `make checkmigration`.
2. For Python changes, run `ruff check --fix .` and `ruff format .`. Fix the code without relaxing `pyproject.toml`. Keep unrelated edits out of the diff.
3. Run the resource's tests. Run the full suite for shared code such as specs, authorization and base classes. Say which checks ran and what remains unverified.
4. [Review the final diff](.agents/review.md), including deletions. Remove anything the change doesn't need. Check each new route has an access check and a denial test.

## Git Workflow

- Default branch: `develop`. PRs are squash-merged.
- Branches are named after the Jira ticket: `ENG-<number>` or `ENG-<number>-<slug>`.
- PR titles **must** start with `[ENG-<number>]`; CI enforces this. Squashed commits read `[ENG-1314] Title (#3884)`.
- Commit subject: about five words, starting with a plain verb, such as `Add multiple status filter`. No `feat:` or `fix:` prefix, and no body explaining the diff.
- PR description: fill in the template briefly. One line on what changed and the ticket. Add a line or two only for something the reviewer has to know or decide: tests you couldn't run, a behaviour change for existing deployments, an open question. No rationale or test-plan sections.
- Keep one concern per PR. Split independent changes when they obscure the fix.
- Verify bot comments against the current code. Fix the issue or explain why the suggested change doesn't apply.
- Keep the attribution lines your tooling adds to commits and PRs, and say so if someone asks whether AI wrote a change. Don't commit or comment under a maintainer's name.

## Local development

The backend uses Django 6.0, Python 3.13, DRF, Pydantic 2, PostgreSQL 17, Redis, Celery, S3-compatible object storage (MinIO-compatible in dev).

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

### Test commands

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
- `make install` installs the application, development and documentation dependencies.

### Lint/format

```bash
pipenv run ruff check --fix .
pipenv run ruff format .
pre-commit run --all-files     # local full-file check; CI uses --from-ref/--to-ref
```

Ruff targets Python 3.13 and excludes migrations and `care/facility/**`. Pre-commit also blocks direct commits to `develop`, `staging` and `production`.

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
- `config.settings.deployment`: the base for deployed environments. `production` (the wsgi/celery default, JWT-only auth) and `staging` extend it.

### API conventions

- DRF + `drf-nested-routers`. JWT via `djangorestframework-simplejwt`. OpenAPI via `drf-spectacular`.
- Defaults: `IsAuthenticated` + `CareAuthentication` permissions; `CareLimitOffsetPagination` (limit/offset, page size 14); search param `search_text`.
- URL names are bare (no namespace): `<basename>-list`, `<basename>-detail`, `<basename>-<action-name>`. The action name is the method name with `_` replaced by `-` (e.g. `files-mark-upload-completed`), while the basename is used exactly as registered. Nested kwargs are `<lookup>_external_id`.

See [New features](.agents/new-feature.md) for the EMR resource layout, registration and plug hooks.
