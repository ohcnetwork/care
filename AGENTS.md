# AGENTS.md

This is the single source of guidance for AI coding agents (Claude Code, Codex, Cursor, GitHub Copilot and others) in this repository. Tool-specific files such as `CLAUDE.md` only point here.

Read the guide that fits the task:

- [`.agents/rewrites.md`](.agents/rewrites.md): before and after examples. Read it before you clean up or refactor.
- [`.agents/new-feature.md`](.agents/new-feature.md): how to lay out a new resource or an extensible feature. Read it before you add a model with its own API.
- [`.agents/data-integrity.md`](.agents/data-integrity.md): transactions, locks, caches, billing and data migrations. Read it before you change code that does any of these.
- [`.agents/testing.md`](.agents/testing.md): tests for locks, rollbacks, query counts and valuesets.
- [`.agents/review.md`](.agents/review.md): what maintainers ask for in review. Read it before you review a diff.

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
- `make install` installs the application, development and documentation dependencies.

### Lint/format

```bash
pipenv run ruff check --fix .
pipenv run ruff format .
pre-commit run --all-files     # local full-file check; CI uses --from-ref/--to-ref
```

## Code Style

- Ruff only, configured in `pyproject.toml`: py313 target, default 88-char formatting, E501 ignored. It excludes `*/migrations*/*` and `care/facility/**`.
- The enabled rules include DTZ (use `care.utils.time_util.care_now()`, never naive `datetime.now()`), T20 (no `print`), INP (every package needs `__init__.py`), S, DJ, PL, and RUF.
- Pre-commit also blocks direct commits to `develop`, `staging`, and `production`.
- Dependencies are managed with Pipenv (`Pipfile` + `Pipfile.lock`). Python 3.13 is required.

## Writing Code

**Make the smallest change that solves the problem, with what already exists, in code you can read top to bottom.** The file you are editing wins over the defaults below. Some newer modules (order and billing locks, tag caches, `care/emr/cdss/`, the admin login) use more types, private helpers and longer comments, so match them when you edit them.

### Before you write

1. Start with the closest working example in this checkout. Follow it from the caller to the saved row and back to the response. A new filter should look like the filter above it. For a field or a permission, find a neighbour with the same behaviour, even if another one has a closer name.
2. Look for the helper before you write one. These are the ones people miss:

   | Need | Use |
   | --- | --- |
   | Fetch or 404 | `get_object_or_404` from `care.utils.shortcuts`, not from Django |
   | Look up a cached user | `model_from_cache(UserSpec, id=obj.user_id)`. Check the response shape before replacing a serializer. |
   | `created_by` / `updated_by` in a spec | `cls.serialize_audit_users(mapping, obj)` |
   | Comma-separated filter | `MultiSelectFilter` |
   | Is-null filter | `NullFilter` |
   | Boolean filter that applies when the param is missing | `DefaultBooleanFilter(default=...)` |
   | Query param handled in `get_queryset` | `DummyBooleanFilter`, `DummyUUIDFilter`, `DummyCharFilter` (keeps it in the API schema) |
   | Locking | a named class in `care/emr/locks/`, not an inline `select_for_update`. Every code path that writes the same data takes the same lock, and reads the rows again once it has it |
   | Rounding money | `care_round`, not `round()` |

3. Ask whether it needs code at all. Configuration, a valueset or a plug comes before core code. Nothing specific to a product, a vendor or a region goes in core.
4. If every viewset would need the change, put it in the base class once.
5. Before a change to behaviour you don't know well, read the history of that file, including the later fixes: `git log -p -5 -- <file>`. A second read, a guard or a repeated permission check that looks redundant is often a fix for a real bug. Find the commit that added it before you remove it.

### Shape

- **Keep it flat and inline.** Most functions here are about 10 lines, but don't split one just to make it shorter. Logic used once stays where it is used, as plain `if` blocks in the viewset hook. Pull out a function when a second caller needs it, and give it a plain name (`cancel_dispense_order`), not a `_private` one.
- **Use guard clauses, then the work:**

  ```python
  class ManagingOrganizationFilter(filters.UUIDFilter):
      def filter(self, qs, value):
          queryset = qs
          if not value:
              return queryset
          organization = get_object_or_404(
              Organization.objects.only("id"), external_id=value
          )
          return queryset.filter(managing_organizations__overlap=[organization.id])
  ```

- **Let errors propagate.** `EMRBaseViewSet` already turns pydantic errors, 404s and `ValidationError` into the right response, so don't wrap a view in `try/except` to build an error `Response`. Catch only what you can name, usually `ObjectLocked` or an external service, and raise from it: `raise ValidationError("Dispense is being updated, try again") from e`.
- **Prefer a loop and `append` over a clever expression.** A one-line comprehension is fine. If it needs two conditions or nesting, write the loop. Don't check `.exists()` before a loop that would do nothing anyway.
- **Spell out status checks** with a list of enum values, inside a check that the status changed. Compare with `.value`. If the list is used more than once, name it next to the enum in the spec (`INVOICE_CANCELLED_STATUS`), and don't borrow another resource's list.
- **Type the specs, not the functions.** Pydantic fields always have types. Leave method arguments and return values untyped unless the type tells the reader something, such as `def generate_return_invoice(delivery_order: DeliveryOrder):`.
- **Leave out what nobody asked for:** progress logging, dataclasses, new constants modules, endpoints or methods with no caller, `getattr(obj, "x", None)` on fields that always exist, renames and reformatting of nearby code. When your change makes something unused, delete it in the same diff. Otherwise leave existing comments, limits and safety checks where they are.

### Names and small choices

| Choice | Default |
| --- | --- |
| Request body model for an action | `class CancelInvoiceRequest(BaseModel)`, at module level above the viewset, or nested right above the action |
| Parsed request body | `request_data = CancelInvoiceRequest(**request.data)` |
| Filter class | `InvoiceFilters`, with fields named after the thing: `patient`, not `patient_filter` |
| Current user in a viewset | `self.request.user` |
| Enum | `class InvoiceStatusOptions(str, Enum)`. FHIR-style status enums use lowercase members, new internal enums use uppercase. Members have the same name as their value |
| Route | singular: `charge_item`, not `charge_items` |
| Caught exception | `as e` |
| Message built with an f-string | assigned to `err` first |
| Transaction | `with transaction.atomic():`, not the decorator |
| `field_validator` | always with `@classmethod` |
| Action that returns nothing useful | `return Response({})` |

Use whole words: `queryset`, `facility`, `old_instance`, `user_obj`. No `ctx`, no `payload`.

### Comments and docstrings

Write a comment only for something the code can't show: a hidden constraint, or a known gap as a `TODO`. Keep it to one short line. Most functions have no docstring. The exception is `care/security/authorization/`, where many methods open with one line such as `Check if the user has permission to list users in the facility`. Before you finish, reread each comment you added and delete it if the next line says the same thing.

### Error messages

Short, sentence case, no full stop, no internal ids. State what is wrong: `"Facility is required"`, `"Message does not belong to the thread"`.

- `PermissionDenied` for authorization, DRF `ValidationError` in viewsets, `ValueError` in pydantic validators.
- Utilities raise plain exceptions, and the caller turns them into API errors.
- Don't send the text of an unexpected exception to the client. It can hold sensitive data.

### Viewsets and authorization

- Read the existing early returns in order. Keep unconditional denials, role exceptions and state checks in that order unless the policy changes. In `QuestionnaireResponseViewSet.authorize_update`, an errored response blocks everyone, then superusers return before the time and submission checks. Moving a check over either return changes who can edit. Never infer a new bypass from another endpoint.
- Always use the result of `AuthorizationController.call`. A `can_*` method returns a boolean: `if not AuthorizationController.call(...): raise PermissionDenied(...)`. For a `get_*` method, use the returned queryset or collection directly. An empty result can be valid. A bare call checks nothing.
- Authorize against the object (`model_instance.facility`), not an id from the URL. On update, never take the patient from the URL.
- On nested routes, check permission first, then check that the object belongs to the parent in the URL. The other order tells someone without access that the object exists.
- Scope the lookup instead of checking afterwards: `get_object_or_404(ResourceCategory, slug=instance.category, facility=facility)`.
- Compare ids (`model_instance.thread_id != thread.id`), which saves loading the related row. Don't fetch a row you already have.
- In `perform_update`, `instance` already holds the new values. Read the saved row with `Invoice.objects.get(id=instance.id)`, not `self.get_object()`, which fails in an upsert.
- `upsert` finds the row by id without calling `get_queryset`, so a check that is only in `get_queryset` is skipped. `authorize_update` has to be complete on its own, and the row must match the route scope. For example, `ProcedureViewSet.handle_update` retrieves the row again through its scoped queryset.
- `authorize_destroy` usually just calls `self.authorize_update(None, instance)`, and the tag actions call `self.authorize_update({}, instance)`. If `authorize_update` reads a field of `request_obj`, allow for both. End other overridden hooks with `return super().<hook>(...)`.
- Trace each action. Create, upsert and custom actions can skip `get_queryset()`. Put checks specific to list under `if self.action == "list":`. An extra action that returns a collection needs the check too: add it to the condition (`{"list", "get_unique_reports"}`) or authorize inside the action.
- In `get_queryset`, start from `super().get_queryset()` and narrow it. Don't build a second queryset for the list action, and don't `select_related` `created_by` or `updated_by`, because the spec reads users from the cache.
- Put query-param logic in a filter class, not in `if "x" in self.request.query_params`. Use the `Dummy*` filters when the logic needs more than one param. An extra action can reuse a filter class: `TokenBookingFilters(self.request.GET, queryset=queryset).qs`.
- Include only the mixins the API needs. No create mixin on something users never create.
- Give an extra action `@extend_schema(request=...)`. Bound a list that drives a batch write: `list[UUID4] = Field(min_length=1, max_length=100)`.
- Wrap multi-step writes in `transaction.atomic()`. The EMR exception handler can turn validation errors and 404s into responses without rolling back earlier writes. Let the exception escape the atomic block.
- Hold a Redis write lock through commit. Check who releases it on failure, including a later rollback of the outer transaction. See [lock lifetimes](.agents/data-integrity.md#locks).

### Specs

- Match the model, migration and create, read and update specs together. Check what omission, `null` and `""` each do. For example, a detected issue's note can start as `None`. On update, `note: str | MISSING = MISSING` keeps an omitted note, accepts an empty string and rejects `null`. Test the saved value after reloading it.
- Read the validators on a type before reusing it. `PeriodSpec` in `care/emr/resources/base.py` requires aware dates and rejects an end before the start. `Period` in `care/emr/resources/common/period.py` accepts those dates. Match the validation the caller expects and test an invalid value too.
- Validate in pydantic (`field_validator`, `model_validator`), not in the view. If it needs the user, pass it through the context.
- If a field can't change after create, leave it out of the update spec instead of accepting it and raising. Do the same when an edit would need a lot of extra validation, because the user can delete and recreate.
- `de_serialize` drops any value equal to the field's default. On an update, `active: bool = True` can't be switched back to `True`, and `note: str | None = None` can't be cleared. Two ways to fix it:
  - Remove the default, so the client has to send the field: `managing_organization: UUID4 | None`. For an FK, add `else: obj.managing_organization = None` in `perform_extra_deserialization`.
  - Use `| MISSING = MISSING` when leaving the field out should mean no change.
- Never clear a value that way while the field still has `= None`. `None` then also means the client left it out, so an unrelated edit wipes saved data.
- Keep list specs small, with no per-row permissions. Put expensive fields in the retrieve spec, which extends the read spec and calls `super().perform_extra_serialization(mapping, obj)`. Expose only what the client needs. OTP (patient-facing) APIs get their own specs.
- Declare the fields you put in `mapping` on the read spec and check the final JSON for list and detail. A nested spec uses `PatientListSpec.serialize(obj.patient).to_json()`. That drops `meta` and converts values to JSON. `model_from_cache` returns a mapping or `None` and can retain `meta`. When overriding a hook, follow `super()` through any renderer mixins so stored fields go through the renderer.
- Return codes and enum values, not display labels or messages. The frontend holds the text.
- Hand data from spec to viewset on a private attribute: `obj._tags = self.tags  # noqa: SLF001`.

### Models, queries and settings

- String FKs, with optional ones as `null=True, blank=True, default=None`. `CharField(max_length=255)` without Django `choices`, because the spec's enum does the validation.
- For a list you filter on, store ids in an `ArrayField(models.IntegerField(), default=list)` and query it with `__overlap`. Avoid filtering inside a `JSONField`. Keep a cache like this in step from `save()` or a `sync_*_cache` method.
- `.delete()` on an object is a soft delete, but on a queryset it removes the rows. To soft delete in bulk, use `.update(deleted=True)`.
- When you save one field, use `save(update_fields=[...])`, and name every field that `save()` derives from it: `["care_team", "care_team_users"]`. Read a JSON dict with `.get(key, default)`, because old rows won't have the key.
- Include the migration in the same change. Check what existing rows will contain before choosing a nullable column, a default or a backfill.
- When rows share a related object, [test with its cache empty](.agents/testing.md#query-counts-one-row-against-several). A join can create a separate Python object per row and repeat a cache refresh on every one.
- Don't run two queries when one will do. Use `.exists()` instead of fetching ids to test them, and never `.exists()` followed by `.count()`. Paginate lists. When a spec loops over ids, fetch the rows in one query, map them by id, and loop over the ids so that the order stays the same.
- Leave out `field_name` on a filter when it equals the filter's name. Match identifiers with `iexact`, names with `icontains`.
- A tunable goes in `config/settings/config.py` as `env.int("NAME", default=...)`. The default keeps existing deployments behaving as they do now, so a risky feature is off by default.

### Bugs to check for

- **Nullable FKs.** `instance.request`, `service_request.encounter` and similar can be `None`. Check before you follow them.
- **Order of assignment.** Use a related object before you set the FK to `None`.
- **Uniqueness on update.** `.exclude(id=model_instance.id)`, or saving the same data fails.
- **`Decimal` against `float` or `str`.** Convert before you compare.
- **`.first()` returning `None`** and then being serialized.
- **Empty query params.** `"".split(",")` gives `[""]`, not an empty list.
- **Stale caches.** If a model keeps a cache (`*_cache`, `cached_*`, patient users), check that your write path rebuilds it and that `update_fields` includes it.
- **Lost order.** `list(set(...))` shuffles the values. Use `list(dict.fromkeys(...))` when someone will see the order.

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

### EMR resource pattern

A typical resource touches these pieces:

1. **Model**: `care/emr/models/<x>.py`, subclassing `EMRBaseModel`. You get `external_id` (UUID, the public id), soft delete via `deleted` (the default manager hides deleted rows), `meta`, `history`, `created_by`, and `updated_by`. Star-import it in `care/emr/models/__init__.py`.
2. **Specs**: `care/emr/resources/<x>/spec.py`. Pydantic classes subclass `EMRResource` with `__model__` / `__exclude__`, usually split into Base / Create / Update / Read specs.
   - `serialize()` copies the non-FK model fields declared on the spec, calls `perform_extra_serialization(mapping, obj)`, then returns `model_construct()` without validating. The base hook only sets `mapping["id"]`. Read specs override it to set `id`, FK external ids (guard nullable FKs), and audit users (`cls.serialize_audit_users(mapping, obj)`).
   - `de_serialize()` uses `model_dump(exclude_defaults=True)`, so a value equal to its default is not written. FKs are resolved in `perform_extra_deserialization(is_update, obj)`.
3. **Viewset**: `care/emr/api/viewsets/<x>.py`, composed from the `EMR*Mixin`s in `care/emr/api/viewsets/base.py`, with `database_model`, `pydantic_model`, `pydantic_read_model`, and optionally `pydantic_update_model` / `pydantic_retrieve_model`.
   - Create: `clean_create_data` → validate → `validate_data` → `authorize_create` → `de_serialize` → `perform_create`.
   - Update: `clean_update_data` → validate → `validate_data` → `authorize_update` → `de_serialize` → `perform_update`.
   - Retrieve uses `authorize_retrieve`. Destroy (a soft delete) uses `authorize_destroy`.
   - There is no list hook: do list authz in `get_queryset` and raise `PermissionDenied`.
4. **Permissions**: `care/security/permissions/<x>.py`. An `Enum` of `Permission(name, description, PermissionContext.X, [roles])`. The member `.name` is the global slug. Register the enum in `PermissionController.internal_permission_handlers` (`care/security/permissions/base.py`). `manage.py sync_permissions_roles` writes them to the DB.
5. **Authorization**: `care/security/authorization/<x>.py`. An `AuthorizationHandler` subclass with `can_*` / `get_*` methods. Register it with `AuthorizationController.register_internal_controller(...)` and import it in `care/security/authorization/__init__.py`. Call it as `AuthorizationController.call("can_x", user, obj)`.
   - Handler method names are cached **globally by name**, so `can_*` / `get_*` names must be unique across handlers. Name helpers that must not be dispatched with another prefix (e.g. `check_permission_in_encounter`).
   - Org checks use `check_permission_in_facility_organization(perms, user, orgs=..., facility=..., root=...)` with an object's `facility_organization_cache`. Every encounter/location cache includes the facility's root org (`facility.default_internal_organization`).
   - Some FKs are nullable, e.g. `ServiceRequest.encounter`, `Specimen.service_request`, `Referral.encounter`. Authz and serializers must handle `None`.
6. **Routes**: `config/api_router.py`. Add nested routers to the `urlpatterns` list at the bottom too.
7. **Valuesets**: in `care/emr/resources/<x>/valueset.py`, `VS = CareValueset(name, slug, status)`, then `VS.register_valueset(ValueSetCompose(...))` and `VS.register_as_system()`. Without `register_as_system()`, `sync_valueset` skips it. Bind it in specs via `ValueSetBoundCoding[VS.slug]` and sync with `manage.py sync_valueset` (also run by `load_fixtures`). Tests stub valueset validation, so they won't catch a missing registration.
8. **Linked resources**: `ResourceReferenceRegistry` / `get_resource_handler` in `care/emr/utils/resource_reference.py`, used by referrals and detected issues.

### Tests

- API tests subclass `CareAPITestBase` (`care/utils/tests/base.py`). It provides `create_user`, `create_patient`, `create_facility(user=)`, `create_facility_organization`, `create_encounter`, `create_service_request`, `create_role_with_permissions([perm.name])`, `attach_role_facility_organization_user`, and `attach_role_organization_user`. Authenticate with `self.client.force_authenticate(user=...)`.
- For facility-wide permissions, attach the role to `facility.default_internal_organization`. For patient-scoped permissions, create a `PatientUser(patient=, user=, role=)`.
- `model_to_dict(obj)` includes JSON fields at their model defaults (e.g. `body_site={}`), which pydantic specs may reject. Exclude them, or build payloads explicitly.
- Cover every new branch. Add to the resource's existing test file, and reuse the URL and data helpers already in the class.
- One test per behaviour, named for the case: `test_update_note_with_invalid_thread_without_write_permission`. No docstrings, no comments that narrate the steps.
- Check the status code as a number, then the message or the few fields that matter: `self.assertContains(response, "Thread does not belong to the patient", status_code=400)`.
- Test allowed and denied access, including another patient's or facility's data. If a role exception meets a state restriction, exercise the combination with the real handler.
- After a rejected write, reload the object and check that nothing changed.
- Mock external services such as SMS. When you remove behaviour, remove its tests.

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
- PR titles **must** start with `[ENG-<number>]`; CI enforces this. Squashed commits read `[ENG-1314] Title (#3884)`.
- Commit subject: about five words, starting with a plain verb, such as `Add multiple status filter`. No `feat:` or `fix:` prefix, and no body explaining the diff.
- PR description: fill in the template briefly. One line on what changed and the ticket. Add a line or two only for something the reviewer has to know or decide: tests you couldn't run, a behaviour change for existing deployments, an open question. No rationale or test-plan sections.
- One concern per PR. Leave unrelated cleanups out. At about 150 lines without tests and migrations, stop and look for a simpler version or a split. This is a prompt, not a limit: if the change needs the lines, say why in the PR.
- Answer review bots with a fix or a reason.
- Keep the attribution lines your tooling adds to commits and PRs, and say so if someone asks whether AI wrote a change. Don't commit or comment under a maintainer's name.

## Autonomous AI Workflow

1. **Before coding:** read the model, spec, authorization handler, permissions, viewset, and tests for the resource (paths above).
2. **After changes:** `ruff check --fix .` and `ruff format .`.
3. **Verify:** run the related tests, e.g. `make test path="care.emr.tests.test_<x>"`. Then run the full suite before finishing anything that touches shared code (specs, authz, base classes).
4. **Migrations:** `makemigrations` after model changes, then `migrate`.
5. **Before you hand it over:** read `git diff` once as the reviewer. Remove any line, helper, comment or annotation that could go without losing behaviour or isn't needed for the ticket. Check that each new endpoint and queryset has an authorization check, and a test that it denies.
