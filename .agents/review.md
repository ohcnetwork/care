# Review a Care change

Review the scope requested. For staged changes use `git diff --cached`. For unstaged changes use `git diff`. For an MR compare the current branch with its actual base, usually `git diff origin/develop...HEAD`. Include deletions and tests. On a re-review read the current diff from scratch and verify previous findings against it.

Identify the behaviour that should change and what must keep working. Trace the caller, spec, viewset, authorization handler, saved row and response. Compare with the base to distinguish a regression from a pre-existing issue. Respect intentional changes and issues the user has deferred.

Check these in order. Skip checks the diff cannot affect.

## 1. Who can read or change whose data?

- Try a valid ID belonging to a different patient, facility or location. Check the stored object's scope against the route and check the authorization result. On update, can the caller supply a new owner or change a server-set field?
- Trace list, retrieve, custom actions and writes separately. A collection action needs the list's access check. An upsert can bypass `get_queryset()`. Read early returns in order, including role exceptions and unconditional denials.
- Inspect the fields actually returned. An OTP response that only needs an ID can expose clinical details through a nested spec. Check error responses for raw exception text too.

## 2. Can a failed or concurrent request leave the wrong state?

- Find the first write and the last operation that can fail. Try an invalid second item. Can the EMR handler turn the exception into a response after the first write? Let the exception escape the `atomic()` block covering the dependent writes.
- For a race, describe both writers and the sequence that breaks the operation. Check that they lock the same resource and read mutable state under the lock. Use the resource's current lock class. For a Redis lock, check release after commit and cleanup on failure.
- Check what `save()` derives, what `update_fields` persists and which caches need refreshing. Verify whether a bulk update skips those hooks or a queryset delete hard-deletes rows meant to be retained. See [data integrity](data-integrity.md).

## 3. What happens to existing callers and rows?

- Update one unrelated field. Trace an omitted field, explicit `null` and a valid false or empty value through validation and persistence. Can the user still clear the value? Can a default silently clear it for them?
- Try the request the current frontend sends, including unchanged status values. Follow nullable relations and old JSON keys. Check changed response shapes, enum values, migrations and configuration against existing clients and deployments. For a removed guard or limit, find what it protected before calling it redundant.

## 4. How many queries does the caller need?

- Check whether the caller, queryset or serializer already has the object. Reuse it unless a fresh read is needed for scope, locking or current state. If a count is already needed, a separate existence query usually buys nothing.
- Compare one row with a full page. Look for per-row permission lookups, uncached serialization and unbounded results. Keep list authorization. Check how often a relation is read before adding a join for every request.

## 5. Can existing code do this?

- Look up the existing helper, base hook, filter, valueset or endpoint. If it already supplies the behaviour, name it and say which new code can go. Check what Pydantic already validates.
- Put shared behaviour in the narrowest common owner. Set server-owned values in the write hook, translate domain errors at the API boundary and keep deployment-specific behaviour in configuration or a plug.

## 6. What can be removed or named more precisely?

Match neighbouring routes, fields and enums. Distinguish patient data from encounter data. Flag a misleading name, duplicated branch, unrelated edit or comment that restates the code. Keep explanations of constraints that a future edit could break.

## 7. Which test would catch the failure?

Read the existing tests first. Name the smallest missing case and the expected result. For example, exercise both list and retrieve with another patient's ID, assert the first write rolled back, or compare query counts across page sizes. See [testing](testing.md).

## Write the review

For a review request, report findings and leave the code untouched unless asked to fix it. Lead with the highest impact finding. Anchor each comment to a changed line. In one or two sentences give the trigger, consequence and smallest correction you can support from the code.

> Updating only the address also clears the recorded date of death because the omitted field defaults to `None`. Only assign it when the request includes the field.

Keep findings within the requested severity and scope. Separate optional simplifications from behaviour changes. Combine repeated instances of the same issue. Drop speculative findings and generic requests for tests. If nothing needs changing, say so.

[Historical comments](references/review-comments.md) are optional background for maintainers.
