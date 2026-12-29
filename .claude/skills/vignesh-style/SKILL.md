---
name: vignesh-style
description: Write CARE backend code the way Vignesh Hari writes and reviews it - small diffs, flat code, existing helpers, almost no comments. Use this whenever you write, change, refactor or review Python in the care backend (viewsets, specs, models, authorization, permissions, filters, locks, billing, tests), and when you write commit messages or PR descriptions for it, even if nobody mentions style or Vignesh.
---

# Writing CARE backend code like Vignesh

Vignesh wrote most of this codebase and reviews most of what goes into it. This skill comes from his commits and review comments from the year up to December 2026. `CLAUDE.md` tells you how the architecture works. This tells you what a change should look like once it is in place.

The habit behind everything else: **he makes the smallest change that solves the problem, with what already exists, in code you can read top to bottom.** His median commit adds 8 to 22 lines. On a PR that grew too big he wrote: "Rewrite this whole MR only using existing models and existing code. No changes more than 150 lines allowed."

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
   | Query param handled in `get_queryset` | `DummyBooleanFilter`, `DummyUUIDFilter`, `DummyCharFilter` (keeps it in the API schema) |
   | Locking | a named class in `care/emr/locks/`, not an inline `select_for_update` |
   | Current time | `care_now()` |

3. Ask whether it needs code at all. He closes PRs with "Change the valueset to include the codes you want, this is not how we solve this problem" and "Can you make this as a plug". Configuration, a valueset or a plug comes before core code.
4. If every viewset would need the change, put it in the base class once.

## Shape of the code

**Keep it flat and inline.** His functions average about 10 lines. Logic used once stays where it is used, as plain `if` blocks in the viewset hook. Pull out a function when a second caller needs it, and give it a plain name (`authorize_read`, `cancel_dispense_order`), not a `_private` one.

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

**Prefer a loop and `append` over a clever expression.** A one-line comprehension is fine. If it needs two conditions or nesting, write the loop.

**Spell out status checks** with a list of enum values, inside a check that the status changed:

```python
if old_instance.status != instance.status:
    if old_instance.status in [
        SupplyRequestOrderStatusOptions.abandoned.value,
        SupplyRequestOrderStatusOptions.entered_in_error.value,
    ]:
        raise ValidationError("Request order is abandoned or entered in error")
```

**Name things plainly:** `queryset`, `facility`, `request_data`, `old_instance`, `user_obj`. No abbreviations, no `ctx`, no `payload`.

**Type the specs, not the functions.** Pydantic fields always have types. Method arguments and return values almost never do (about 1 argument in 11). Annotate when it tells the reader something, such as `def generate_return_invoice(delivery_order: DeliveryOrder):`.

**Leave out what nobody asked for:** logging, broad `try/except`, dataclasses, new constants modules, `getattr(obj, "x", None)` on fields that always exist, renames and reformatting of nearby code.

## Comments and docstrings

About 1 in 17 of his functions has a docstring, and his tests have almost none. His comments are short and rare: `# Authorize with Patient`, `# Cache users to avoid Json Queries`, `# TODO : Cache RoleModel`.

Write a comment only for something the code can't show: a hidden constraint, or a known gap as a `TODO`. Extra comments are what he sends back most plainly: "Please remove unnecessary comments", "Remove all the comments and keep just the changes requested." Before you finish, reread each comment you added and delete it if the next line says the same thing.

## Error messages

Short, sentence case, usually no full stop, no internal ids. State what is wrong: `"Facility is required"`, `"Dispense order can only be cancelled"`, `"Encounter is not associated with the facility"`, `"Access Denied to Charge Item"`.

Put an f-string message in `err` first (Ruff requires it):

```python
err = f"Instruction {slug} not found"
raise ValueError(err)
```

- `PermissionDenied` for authorization, DRF `ValidationError` in viewsets, `ValueError` in pydantic validators.
- Utilities raise plain exceptions and the caller turns them into API errors: "does not make sense for a non API to raise API exceptions."

## Patterns by layer

**Viewsets**
- Always act on the result of `AuthorizationController.call`: `if not AuthorizationController.call(...): raise PermissionDenied(...)`. A bare call checks nothing.
- Authorize against the object (`model_instance.facility`), not an id from the URL. On update, never take the patient from the URL.
- `authorize_destroy` usually just calls `self.authorize_update(None, instance)`.
- End an overridden hook with `return super().<hook>(...)`.
- An extra action gets a small pydantic `BaseModel` above the viewset, `@extend_schema(request=...)`, and `request_data = ThatRequest(**request.data)`. Bound any list in it at both ends: `list[UUID4] = Field(min_length=1, max_length=100)`.
- Wrap multi-step writes in `transaction.atomic()`. Release a Redis lock with `transaction.on_commit`, not before the commit.

**Specs**
- Validate in pydantic (`field_validator`, `model_validator`), not in the view. If it needs the user, pass it through the context.
- Keep list specs small and put expensive fields in the retrieve spec. Expose only what the client needs, above all in OTP (patient-facing) APIs.
- In an update spec, an optional field that defaults to `None` can wipe saved data when the client leaves it out. Use `| MISSING = MISSING`.
- Hand data from spec to viewset on a private attribute: `obj._tags = self.tags  # noqa: SLF001`.

**Models**
- String FKs, with optional ones as `null=True, blank=True, default=None`. `CharField(max_length=255)` without Django `choices`, because the spec's enum does the validation.
- For a list you filter on, store ids in an `ArrayField(models.IntegerField(), default=list)` and query it with `__overlap`.
- When you save one field, use `save(update_fields=[...])`.
- Include the migration in the same change.

**Enums:** match the file you are in. FHIR-style status enums use lowercase members. For new internal enums he asks for uppercase.

**Settings:** a tunable goes in `config/settings/config.py` as `env.int("NAME", default=...)`. The default keeps existing deployments behaving as they do now.

**Queries:** don't run two when one will do. Use `.exists()` instead of fetching ids to test them, and never `.exists()` followed by `.count()`. Paginate lists. Leave out `field_name` on a filter when it equals the filter's name.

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

He blocks PRs with "Missing tests", and wants every new branch covered.

- Add to the resource's existing test file, on `CareAPITestBase`, with its `create_*` helpers or `baker.make`.
- The test name says what happens: `test_list_filters_by_multiple_statuses`. No docstrings, no comments that narrate the steps.
- Call the API and check the status code, then the few fields that matter.
- For anything with access control, test the denied case too, including another patient's or facility's data: "Try to get the data of a different patient after logging in."
- Mock external services such as SMS.

## Commits and PRs

- Commit subject: about five words, starting with a plain verb: `Add multiple status filter`, `Fix edge case with appointment booking`. No `feat:` or `fix:` prefix, and no body explaining the diff.
- PR title: `[ENG-1234] Add multiple status filter`. Branch: `ENG-1234`. No ticket, no merge.
- PR description: the ticket and one line on what changed. He doesn't write summary, rationale or test-plan sections. Add a line only for something the reviewer has to know or decide: tests you couldn't run, a behaviour change for existing deployments, an open question.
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
- From late October 2026 his larger PRs (billing locks, `care/emr/cdss/`, the admin login) read differently, with more types, private helpers and longer comments. When you edit those modules, match them. Everywhere else use the style above.
- Copy his habits, not his slips: commented-out code, typos in names, a dead `if not obj` after `get_object_or_404`, and "Fix linting" follow-up commits.

To review a PR the way he would, or to see the comments behind these rules, read `references/review-comments.md`.
