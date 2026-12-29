# Tests beyond the basic API test

`AGENTS.md` covers the everyday rules. Read this when you test locks, rollbacks, query counts, valuesets or list filters.

## Check what was saved, not only the response

A 400 can still leave rows behind (see [`data-integrity.md`](data-integrity.md)), so after a rejected write, reload and compare:

```python
self.assertEqual(response.status_code, 400)
self.item.refresh_from_db()
self.assertEqual(self.item.title, "Original consultation")
```

When one item of several fails, test it first and last. Check the saved state of every affected row. To prove rollback, make a later operation fail after a confirmed write. A batch that rejects all the input before writing only proves validation.

`ATOMIC_REQUESTS` is off in the test settings. To test what a real request keeps or drops, use `TransactionTestCase` and turn it on in `setUpClass`, as `test_upsert_transactions.py` does.

## Lists and filters: compare the exact ids

A count passes when the wrong row comes back. Create a row that must not match, then compare ids:

```python
result_ids = [result["id"] for result in response.data["results"]]
self.assertEqual(result_ids, [str(patient.external_id)])
```

When order is irrelevant, use `self.assertCountEqual(actual_ids, expected_ids)` so an unexpected duplicate still fails. Compare lists directly when order matters.

## Query counts: one row against several

Don't fix a number for a whole API call, because an unrelated change will break it. Check that the count doesn't grow, as in `test_detected_issue_api.py`:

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
- Give several rows the same related object. Capture the queries while rendering them. Count reads and writes separately and verify the nested value on every row. See `test_shared_category_refreshes_its_missing_parent_cache_once` in `test_charge_item_serialization_queries.py`.
- Check the returned values as well. A faster query that returns the wrong amount is worse.
- A fixed number is fine for a small helper such as `charge_items_for_serialization`. If the point was to stop loading a column, also check that its name is missing from `query["sql"]`.

## Locks: two real connections

`TestCase` wraps everything in one transaction, so a second connection can't see its rows and nothing contends. Use `TransactionTestCase` and run the second request in a thread:

```python
@skipUnlessDBFeature("has_select_for_update_nowait", "has_select_for_no_key_update")
class AccountBillingLockTests(TransactionTestCase):
    def in_another_connection(self, operation):
        close_old_connections()
        try:
            return operation()
        finally:
            connections["default"].close()

    def test_lock_survives_its_context_until_outer_commit(self):
        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                with AccountLock(self.account):
                    Account.objects.filter(pk=self.account.pk).update(name="Updated")
                future = executor.submit(
                    self.in_another_connection, self.read_locked_account
                )
                with self.assertRaises(ObjectLocked):
                    future.result(timeout=5)
```

- Close the connection in the thread, or the test database can't be dropped.
- Always pass a `timeout` to `future.result`, so that a deadlock fails the test instead of hanging the run.
- Cover three things: the second request is refused while the first is open, it works after the commit, and the lock is gone after a rollback.
- These tests are slow. Use them for locks and rollbacks, and `CareAPITestBase` for the rest.

## Valuesets: validation is switched off

`care/utils/tests/base.py` replaces `validate_valueset` for the whole run, so a test passes with any code. To test that a wrong code is rejected, put the real function back for that test and stub the lookup, as in `test_procedure_api.py`:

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

Test each route to the same data, not only list and retrieve:

- `upsert` with the `id` of a row the user can't edit
- `set_tags` and `remove_tags`
- every extra action that returns a collection
- the same object through another patient's or facility's URL
