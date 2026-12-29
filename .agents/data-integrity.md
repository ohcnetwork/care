# Transactions, locks, caches and billing

Start with the failure you need to prevent. For a partial write, find the first save and the last operation that can fail. For a race, name the two writers, the shared row and the value each one reads.

## What rolls back?

`ATOMIC_REQUESTS` wraps the view in a transaction. An error response by itself doesn't roll it back. Check the [EMR exception handler](../care/emr/api/viewsets/base.py) on the branch you're changing.

| Error handling | Effect on earlier writes in the view |
| --- | --- |
| The EMR handler builds a response for a Pydantic, Django or DRF validation error or `Http404` | Earlier writes can commit |
| DRF handles `PermissionDenied` or `ObjectLocked` | DRF marks the transaction for rollback |
| An exception escapes the view | Django rolls back the transaction |

Check that all IDs exist and belong to the right scope before saving when possible. The base `perform_create` and `perform_update` already wrap their own writes in `transaction.atomic()`. A check after `super().perform_update(instance)` runs outside that block. When dependent writes extend beyond it, put the whole operation inside one block and let errors escape it. A single save needs no extra savepoint.

Inside a request, exiting a successful inner `atomic()` releases a savepoint. Other connections still can't see the changes. Tasks and shell scripts may have no outer transaction.

### Upsert and batch

- [EMRUpsertMixin](../care/emr/api/viewsets/base.py) gives each datapoint a savepoint. A handled failure rolls back that item, keeps its position in the results and lets later items run. If any failed, the outer block rolls back all items and returns 400. Unexpected errors propagate.
- [Batch requests](../care/emr/api/viewsets/batch_request.py) run each [subrequest](../care/emr/utils/batch_requests.py) in a savepoint. A status of 300 or above rolls back that subrequest. The batch continues below 500 and ultimately returns 400 if any failed. A 5xx stops the batch and returns 500, omitting the failing response body. Both failure paths roll back the whole batch.

Test an error after a successful write. Check both the response and the saved rows. Database rollback won't undo a Redis write or an external call.

## Locks

Use the named lock the other writers already take. Check its implementation in [billing.py](../care/emr/locks/billing.py) or [care/utils/lock.py](../care/utils/lock.py).

| Lock | What it protects | When it releases |
| --- | --- | --- |
| `AccountLock`, `InvoiceCreateLock` | Account rows, facility row for invoice numbering | At transaction end, or on rollback to a savepoint before acquisition |
| `DispenseOrderLock`, `DeliveryOrderLock`, `InventoryItemLock` | Order or stock rows | Same database lifetime |
| `InvoiceLock`, `QuestionnaireLock`, `PatientCreateLock` | Redis keys | On `release()`, context exit or expiry |

[InvoiceViewSet](../care/emr/api/viewsets/invoice.py) uses both kinds. `handle_update` takes `AccountLock` and refreshes the invoice before deserialization. `perform_update` takes `InvoiceLock` and reads a separate `old_invoice`. Refreshing `instance` there would discard the user's edits.

- Use the current rows the lock provides. Order locks expose `lock.orders` and `InventoryItemLock` refreshes the item. Re-read other mutable state under the lock. An evaluated queryset caches its rows, so use `queryset.all()` for a fresh query.
- Pass all affected accounts to `AccountLock(accounts)` or stock rows to `lock_inventory_items(items)`. They deduplicate and lock in primary key order. Follow the existing order across resources, from orders to stock to accounts to invoices.
- When a child moves, check both parents. In [change_account](../care/emr/api/viewsets/charge_item.py) the first read identifies the accounts to lock. The second checks that each item still belongs to its original account. If that changed, the writer may hold the wrong locks.
- `ObjectLocked` normally returns 423. Supply delivery creation translates it to a validation error. Upsert returns 400 for handled failures. Keep the endpoint's existing response.
- A Redis context can exit before the database commits. When a lock must last through commit, check `transaction.on_commit(lock.release)` and the failure path. Only release locks you acquired. A later batch failure discards a successful item's callback. The key can remain until it expires.

## Derived fields and caches

Recompute derived fields on the write path. Avoid a database write each time the serializer reads a row. For a small set of links, recomputing the set is often simpler than tracking a diff.

- `save(update_fields=["care_team"])` can leave `care_team_users` stale. [Referral.save](../care/emr/models/referral.py) derives `assignee_users` and adds it to `update_fields` when `assignees` changes.
- `queryset.update()` skips `save()` and save signals. Update derived fields in the same call or rebuild them. A partial save only persists audit fields such as `modified_date` when included.
- Check what a later operation in the same transaction sees. [invalidate_tag_config_cache](../care/emr/resources/tag/cache_invalidation.py) deletes both lookup keys immediately and again on commit because another request can refill them from old rows. This doesn't prevent a delayed reader from writing stale data after commit.

## Query cost

Joining a parent that holds a large JSON column repeats that JSON for every child row. `charge_items_for_serialization` ([53e82ad](https://github.com/ohcnetwork/care/commit/53e82aded)) loads the invoice once and leaves its snapshot out.

- Use `select_related` for small parents when each row can have its own copy. If reading a shared parent can refresh a cache, use `prefetch_related` to share the instance. In the same helper, `"charge_item_definition__category"` is prefetched separately so a missing parent cache refreshes once. [Measure both reads and writes](testing.md#query-counts-one-row-against-several).
- Defer only what the spec never reads. A deferred field that is read costs one query per row.
- When two places serialize the same rows, share the queryset helper, as this one is shared by the viewset, the invoice spec and `sync_invoice_items`.
- Check an optional FK with `obj.performer_actor_id`. `obj.performer_actor` loads the row.

## Billing

- A draft invoice shows its charge items live. Once it leaves draft it shows `charge_items_copy`, so a later edit to a charge item must not change it.
- Add surcharges to the base price, apply discounts to that sum and calculate tax on the discounted price.
- Each component is rounded with `care_round` as it is calculated, and the totals add up rounded values. Only the invoice's gross total uses the `INVOICE_FINAL_AMOUNT_*` settings. Moving a rounding step changes real bills.
- Money is `Decimal` from input to storage. Convert values read from JSON with `convert_to_decimal`.
- Under the account lock, use `InvoiceViewSet.validate_items_for_attachment` to check requested IDs and status. New items must be billable. Items already billed to this invoice can stay. `validate_charge_item_ownership` checks the invoice pointer alone.
- Before issuing or balancing, `validate_invoice_charge_items` checks completeness, account, owning invoice and billed status. Test keeping an existing item and rejecting one owned by another invoice.
- When moving charge items, rebalance every affected account after the lock block. Keep the synchronous `rebalance_account_task(account_id)` call. Account gross comes from non-cancelled invoices.

## Constraints and data migrations

- Check which migrations have run on shared deployments before folding branch migrations together. For deployed migrations add a new one. Check what old rows will contain and backfill only what the new code needs.
- Use `apps.get_model` in `RunPython`. Name the known relations explicitly. A small lookup table can use one update. Batch large tables as in `0056_monetary_components_float_to_decimal`. Supply a reverse function or `migrations.RunPython.noop` where appropriate.
- A validation check can race with another request. Use a database constraint when duplicates would corrupt data. Decide whether a soft-deleted key can be reused. Put the fields you look up by first, as in `DetectedIssueResource`.
- [Migration 0083](../care/emr/migrations/0083_inventoryitem_unique_active_inventory_product_location.py) merges duplicate stock rows, moves the two known references, checks deferred constraints and then adds the unique constraint.

## Check the history

Use `git log -G "taxable_price = " -- care/emr/resources/charge_item/` to find edits to the calculation. Read the later fixes too. The tax base moved to the price before discount in [2e789b7](https://github.com/ohcnetwork/care/commit/2e789b78e) and back to the discounted price in [2bbdb74](https://github.com/ohcnetwork/care/commit/2bbdb74b5).
