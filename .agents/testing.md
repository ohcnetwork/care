# Tests beyond the basic API test

Start with the existing resource tests and their helpers. Exercise the requested behaviour through the API. If a tests-only change exposes a bug, report the failing case without changing application code or weakening the assertion.

## Check what was saved

A 400 can still leave rows behind (see [`data-integrity.md`](data-integrity.md)), so after a rejected write, reload and compare:

```python
self.assertEqual(response.status_code, 400)
self.item.refresh_from_db()
self.assertEqual(self.item.title, "Original consultation")
```

For an update, set a non-default value first. Edit another field and check the original survives. Then submit the value the user needs to set, such as `false`, `""`, `[]` or `null`. Test rejected values too.

When one item of several fails, test it first and last. Check the saved state of every affected row. To prove rollback, make a later operation fail after a confirmed write. A batch that rejects all the input before writing only proves validation.

`ATOMIC_REQUESTS` is off in the test settings. To test what a real request keeps or drops, use `TransactionTestCase` and turn it on in `setUpClass`, as [test_upsert_transactions.py](../care/emr/tests/test_upsert_transactions.py) does. Use `django.db.connection.settings_dict` and restore the original setting with `addClassCleanup`.

## Lists and filters: compare the exact ids

A count passes when the wrong row comes back. Create a row that must not match, then compare ids:

```python
result_ids = [result["id"] for result in response.data["results"]]
self.assertEqual(result_ids, [str(patient.external_id)])
```

When order is irrelevant, use `self.assertCountEqual(actual_ids, expected_ids)` so an unexpected duplicate still fails. Compare lists directly when order matters.

## Query counts: one row against several

Don't fix a number for a whole API call, because an unrelated change will break it. Check that the count doesn't grow, as in [test_detected_issue_api.py](../care/emr/tests/test_detected_issue_api.py):

```python
add_issue()
self.lookup([condition])  # warm the user cache
with CaptureQueriesContext(connection) as single:
    self.assertEqual(len(self.lookup([condition]).data["results"]), 1)
for _ in range(3):
    add_issue()
with CaptureQueriesContext(connection) as several:
    self.assertEqual(len(self.lookup([condition]).data["results"]), 4)
self.assertEqual(len(several), len(single))
```

- Warm unrelated caches equally for both runs. For a cache the change affects, run both sizes again with that cache empty. Clear it before **each** size and fetch fresh objects.
- Give several rows the same related object. Capture the queries while rendering them. Count reads and writes separately and verify the nested value on every row. See `test_shared_category_refreshes_its_missing_parent_cache_once` in [test_charge_item_serialization_queries.py](../care/emr/tests/test_charge_item_serialization_queries.py).
- Check the returned values as well. A faster query that returns the wrong amount is worse.
- A fixed number is fine for a small helper such as `charge_items_for_serialization`. If the point was to stop loading a column, also check that its name is missing from `query["sql"]`.

## Database row locks with two connections

Use `TransactionTestCase` for a real commit or rollback. In a `TestCase` the surrounding transaction hides setup rows from the other connection. See [assert_request_conflicts_until_commit](../care/emr/tests/test_account_billing_lock.py).

1. Open `transaction.atomic()`. Enter and exit the lock context. Leave the outer transaction open. Avoid an `UPDATE` in this step because it can lock the row on its own.
2. Try the competing operation in a worker thread. Check the expected conflict with a timeout on `future.result(timeout=5)`. Run `close_old_connections()` before the operation and `connection.close()` in the worker's `finally` block.
3. Repeat after commit and check that the operation succeeds. Cover release on rollback too.

For a Redis lock, exercise the actual writer. Check when the key disappears after success, a local failure and a later item rolling back the outer transaction.

## Valuesets: validation is switched off

`care/utils/tests/base.py` replaces `validate_valueset` for the whole run, so a test passes with any code. To test that a wrong code is rejected, put the real function back for that test and stub the lookup, as in [test_procedure_api.py](../care/emr/tests/test_procedure_api.py):

```python
patcher = patch(
    "care.emr.utils.valueset_coding_type.validate_valueset",
    side_effect=validate_valueset,
)
patcher.start()
self.addCleanup(patcher.stop)
```

`validate_valueset` is imported from `care.emr.registries.care_valueset.care_valueset`, and `ValueSet.lookup` is patched so that the test doesn't call the terminology server.

## Access control: every way in

Cover list and retrieve. Check other routes to the same data when present.

- Try `upsert` with the ID of a row the user can't edit.
- Try `set_tags` and `remove_tags` with tag permission alone.
- Repeat the list denial on collection actions.
- Request the same object through another patient's or facility's URL.
- Check which detail fields a writer gets back from create, update and upsert.
