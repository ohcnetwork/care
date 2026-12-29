---
name: vignesh-style
description: Write CARE backend code the way Vignesh Hari writes and reviews it - small diffs, flat code, existing helpers, almost no comments. Use this whenever you write, change, refactor, clean up or review Python in the care backend (viewsets, specs, models, filters, authorization, permissions, registries, locks, billing, tests), and when you write commit messages or PR descriptions for it, even if nobody mentions style or Vignesh.
---

# Writing CARE backend code like Vignesh

Vignesh is the main author of this codebase and reviews most of what goes into it. This skill comes from his commits, his review comments, and the commits where he reworked other people's code, from the year or so up to December 2026. `CLAUDE.md` tells you how the architecture works. This tells you what a change should look like once it is in place.

The habit behind everything else: **he makes the smallest change that solves the problem, with what already exists, in code you can read top to bottom.** When he takes over someone's code, he mostly deletes. One rewrite of a report endpoint took 545 lines out and put 267 back. On a PR that grew too big he wrote: "Rewrite this whole MR only using existing models and existing code. No changes more than 150 lines allowed."

Read the reference that fits the task:

- `references/rewrites.md`: before and after, from code he reworked. Read it before you clean up or refactor.
- `references/new-feature.md`: how he lays out a new resource or an extensible feature. Read it before you add a model with its own API.
- `references/review-comments.md`: what he says in review, by theme. Read it before you review a diff.

## Before you write

1. Open the closest existing resource and copy its shape. A new filter should look like the filter above it.
2. Look for the helper before you write one. These are the ones people miss:

   | Need | Use |
   | --- | --- |
   | Fetch or 404 | `get_object_or_404` from `care.utils.shortcuts`, not from Django |
   | Render a user | `model_from_cache(UserSpec, id=obj.user_id)` |
   | `created_by` / `updated_by` in a spec | `cls.serialize_audit_users(mapping, obj)` |
   | Comma-separated filter | `MultiSelectFilter` |
   | Is-null filter | `NullFilter` |
   | Boolean filter that applies when the param is missing | `DefaultBooleanFilter(default=...)` |
   | Query param handled in `get_queryset` | `DummyBooleanFilter`, `DummyUUIDFilter`, `DummyCharFilter` (keeps it in the API schema) |
   | Locking | a named class in `care/emr/locks/`, not an inline `select_for_update` |
   | Current time | `care_now()` |

3. Ask whether it needs code at all. He closes PRs with "Change the valueset to include the codes you want, this is not how we solve this problem" and "Can you make this as a plug". Configuration, a valueset or a plug comes before core code.
4. If every viewset would need the change, put it in the base class once.

## Shape of the code

**Keep it flat and inline.** His functions average about 10 lines. Logic used once stays where it is used, as plain `if` blocks in the viewset hook. He folds single-use helpers back into their caller. Pull out a function when a second caller needs it, and give it a plain name (`authorize_thread_write`, `cancel_dispense_order`), not a `_private` one.

**Use guard clauses, then the work.** Custom filters are the clearest case:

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

Add `.only("id")` when you only need the row to filter or compare.

**Let errors propagate.** `EMRBaseViewSet` already turns pydantic errors, 404s and `ValidationError` into the right response. Don't wrap a view in `try/except` to build `Response({"error": ...}, status=400)`; he deletes those blocks. Catch only what you can name, usually `ObjectLocked` or an external service, and raise from it:

```python
except ObjectLocked as e:
    raise ValidationError("Dispense is being updated, try again") from e
```

**Prefer a loop and `append` over a clever expression.** A one-line comprehension is fine. If it needs two conditions or nesting, write the loop. Don't check `.exists()` before a loop that would do nothing anyway.

**Spell out status checks** with a list of enum values, inside a check that the status changed:

```python
if old_instance.status != instance.status:
    if old_instance.status in [
        SupplyRequestOrderStatusOptions.abandoned.value,
        SupplyRequestOrderStatusOptions.entered_in_error.value,
    ]:
        raise ValidationError("Request order is abandoned or entered in error")
```

**Type the specs, not the functions.** Pydantic fields always have types. Method arguments and return values almost never do (about 1 argument in 11). Annotate when it tells the reader something, such as `def generate_return_invoice(delivery_order: DeliveryOrder):`.

**Leave out what nobody asked for:** progress logging, dataclasses, new constants modules, extra endpoints or "clear cache" methods with no caller, `getattr(obj, "x", None)` on fields that always exist, renames and reformatting of nearby code. When your change makes something unused, delete it in the same diff.

## Names and small choices

Where the file you are editing has its own habit, follow the file. Otherwise these are his defaults, counted over the lines that git blame gives to him:

| Choice | His default |
| --- | --- |
| Request body model for an action | `class CancelInvoiceRequest(BaseModel)`, at module level above the viewset (32 of 45; the rest are nested just above the action) |
| Parsed request body | `request_data = CancelInvoiceRequest(**request.data)` |
| Filter class | `InvoiceFilters` (43 of 56), with fields named after the thing: `patient`, not `patient_filter` |
| Current user in a viewset | `self.request.user` (264 of 290) |
| Enum | `class InvoiceStatusOptions(str, Enum)`. `Options` and `Choices` are equally common, so match the neighbours |
| Caught exception | `as e` |
| Message built with an f-string | assigned to `err` first |
| Transaction | `with transaction.atomic():`, not the decorator |
| `field_validator` | always with `@classmethod` |
| Action that returns nothing useful | `return Response({})` |

Use whole words: `queryset`, `facility`, `old_instance`, `user_obj`. No `ctx`, no `payload`.

## Comments and docstrings

His comments are short and rare, about 1 line in 100: `# Authorize with Patient`, `# TODO : Cache RoleModel`. Around 1 function in 15 has a docstring, and most of those are one sentence. The exception is `care/security/authorization/`, where nearly half his methods open with one line such as `Check if the user has permission to list users in the facility`. Match the handler you are in.

Write a comment only for something the code can't show: a hidden constraint, or a known gap as a `TODO`. Extra comments are what he sends back most plainly: "Please remove unnecessary comments", "Remove all the comments and keep just the changes requested." Before you finish, reread each comment you added and delete it if the next line says the same thing.

## Error messages

Short, sentence case, no full stop, no internal ids. State what is wrong: `"Facility is required"`, `"Dispense order can only be cancelled"`, `"Message does not belong to the thread"`, `"Access Denied to Charge Item"`.

- `PermissionDenied` for authorization, DRF `ValidationError` in viewsets, `ValueError` in pydantic validators.
- Utilities raise plain exceptions and the caller turns them into API errors: "does not make sense for a non API to raise API exceptions."

## Patterns by layer

**Authorization in viewsets**
- Always act on the result of `AuthorizationController.call`: `if not AuthorizationController.call(...): raise PermissionDenied(...)`. A bare call checks nothing.
- Authorize against the object (`model_instance.facility`), not an id from the URL. On update, never take the patient from the URL.
- On nested routes, check permission first, then check that the object belongs to the parent in the URL. The other order tells someone without access that the object exists.

  ```python
  def authorize_update(self, request_obj, model_instance):
      self.authorize_create(model_instance)
      location = self.get_location_obj()
      if location.id != model_instance.location_id:
          raise ValidationError(
              "Location encounter does not belong to the specified location"
          )
  ```

- Compare ids (`model_instance.thread_id != thread.id`), which saves loading the related row.
- `authorize_destroy` usually just calls `self.authorize_update(None, instance)`.

**Viewsets**
- In `get_queryset`, start from `super().get_queryset()` and narrow it. Don't build a second queryset for the list action, and don't `select_related` `created_by` or `updated_by`, because the spec reads users from the cache.
- Put query-param logic in a filter class, not in `if "x" in self.request.query_params`. Use the `Dummy*` filters when the logic needs more than one param.
- Include only the mixins the API needs. No create mixin on something users never create.
- End an overridden hook with `return super().<hook>(...)`.
- Give an extra action `@extend_schema(request=...)`. Bound a list that drives a batch write: `list[UUID4] = Field(min_length=1, max_length=100)`.
- Wrap multi-step writes in `transaction.atomic()`. Release a Redis lock with `transaction.on_commit`, not before the commit.

**Specs**
- Validate in pydantic (`field_validator`, `model_validator`), not in the view. If it needs the user, pass it through the context.
- If a field can't change after create, leave it out of the update spec instead of accepting it and raising.
- Keep list specs small and put expensive fields in the retrieve spec, which extends the read spec. Expose only what the client needs. OTP (patient-facing) APIs get their own specs.
- `de_serialize` drops any value equal to the field's default. On an update, `active: bool = True` can't be switched back to `True`, and `note: str | None = None` can't be cleared. Make the field required, or use `| MISSING = MISSING`.
- Don't write `if self.x is None: obj.x = None` in `perform_extra_deserialization`. `None` also means the client left the field out, so an unrelated edit wipes saved data.
- Hand data from spec to viewset on a private attribute: `obj._tags = self.tags  # noqa: SLF001`.

**Models**
- String FKs, with optional ones as `null=True, blank=True, default=None`. `CharField(max_length=255)` without Django `choices`, because the spec's enum does the validation.
- For a list you filter on, store ids in an `ArrayField(models.IntegerField(), default=list)` and query it with `__overlap`. Avoid filtering inside a `JSONField`. Keep a cache like this in step from `save()` or a `sync_*_cache` method.
- When you save one field, use `save(update_fields=[...])`.
- Read a JSON dict with `.get(key, default)`. Old rows won't have the key.
- Include the migration in the same change, and give a new column a default that keeps existing rows behaving as they do now.

**Enums:** match the file you are in. FHIR-style status enums use lowercase members. For new internal enums he asks for uppercase.

**Settings:** a tunable goes in `config/settings/config.py` as `env.int("NAME", default=...)`. The default keeps existing deployments behaving as they do now, so a risky feature is off by default.

**Queries:** don't run two when one will do. Use `.exists()` instead of fetching ids to test them, and never `.exists()` followed by `.count()`. Paginate lists. Leave out `field_name` on a filter when it equals the filter's name. Match identifiers with `iexact`, names with `icontains`.

## Bugs to check for

These are the fixes he makes again and again, in his own code too:

- **Nullable FKs.** `instance.request`, `service_request.encounter` and similar can be `None`. Check before you follow them.
- **Order of assignment.** Use a related object before you set the FK to `None`.
- **Spec and mapping disagree.** Every key you set in `mapping` must be a field on that spec, serialized from the right object.
- **Uniqueness on update.** `.exclude(id=model_instance.id)`, or saving the same data fails.
- **`Decimal` against `float` or `str`.** Convert before you compare.
- **`.first()` returning `None`** and then being serialized.
- **Stale caches.** If a model keeps a cache (`*_cache`, `cached_*`, patient users), check that your write path rebuilds it.

## Tests

His own commits before mid-October 2026 add few tests, so this section comes from what he asks of others and the few he wrote himself. He blocks PRs with "Missing tests", and wants every new branch covered.

- Add to the resource's existing test file, on `CareAPITestBase`, with its `create_*` helpers or `baker.make`. Reuse the URL and data helpers already in the class.
- One test per behaviour, named for the case: `test_update_note_with_invalid_thread_without_write_permission`. No docstrings, no comments that narrate the steps.
- Call the API, check the status code as a number, then the message or the few fields that matter: `self.assertContains(response, "Thread does not belong to the patient", status_code=400)`.
- For anything with access control, test the denied case too, including another patient's or facility's data: "Try to get the data of a different patient after logging in."
- Mock external services such as SMS.
- When you remove behaviour, remove its tests.

## Commits and PRs

- Commit subject: about five words, starting with a plain verb: `Add multiple status filter`, `Fix edge case with appointment booking`. No `feat:` or `fix:` prefix, and no body explaining the diff.
- PR title: `[ENG-1234] Add multiple status filter`. Branch: `ENG-1234`. No ticket, no merge.
- PR description: the ticket and one line on what changed. He doesn't write summary, rationale or test-plan sections. Add a line only for something the reviewer has to know or decide: tests you couldn't run, a behaviour change for existing deployments, an open question. That is usually one or two lines. Leave out how the existing code already behaves.
- One concern per PR. Leave unrelated cleanups out.
- Run lint and tests before you push, and answer the review bots' comments with a fix or a reason.

## Authorship

This skill covers how the code reads, not who wrote it. Keep the attribution lines your tooling adds to commits and PRs. Don't commit under Vignesh's name or post comments as him, and if someone asks whether AI wrote a change, say yes. In January 2026 he wrote that the backend "does **NOT** accept AI generated MR's" ([3456](https://github.com/ohcnetwork/care/pull/3456)), and in May he described "a large number of low-quality AI-generated PRs" from that time ([3434](https://github.com/ohcnetwork/care/pull/3434)). Be open about what the change is, and make it small, tested and quick to check.

## Before you hand it over

Read `git diff` once as the reviewer:

1. Could any added line, helper, comment or annotation go without losing behaviour? Remove it.
2. Is every changed line needed for this ticket?
3. Is it over about 150 lines without tests and migrations? Look for the simpler version, or split it. If neither works, say so in the PR.
4. Does each new endpoint and queryset have an authorization check, and a test that it denies?

## Scope of this skill

- `CLAUDE.md`, Ruff and the file you are editing win over anything here.
- From mid-October 2026 his larger changes (order and billing locks, tag caches, `care/emr/cdss/`, the admin login) read differently, with more types, private helpers and longer comments. When you edit those modules, match them. Everywhere else use the style above. It is still what he asks of others: "Please remove unnecessary comments" is from December.
- Copy his habits, not his slips: commented-out code, typos in names, a dead `if not obj` after `get_object_or_404`, and "Fix linting" follow-up commits.
