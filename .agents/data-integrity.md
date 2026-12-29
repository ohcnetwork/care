# Transactions, locks, caches and billing

Read this before you change code that writes more than one row, takes a lock, keeps a cache, touches money, or migrates data. Some lines here look redundant and are not.

## Look at the history first

Before you remove a second query, a guard, a lock or a repeated permission check, find out why it is there:

```bash
git log --oneline -15 -- care/emr/resources/charge_item/sync_charge_item_costs.py
git log -G "taxable_price = " --oneline -- care/emr/resources/charge_item/
```

`-G` finds every commit that touched a matching line. `-S` only finds commits that changed how often the text appears.

Read the later fixes too, not only the commit that added the line. The tax base moved from the discounted price to the price before discount ([2e789b7](https://github.com/ohcnetwork/care/commit/2e789b78e)) and back again ([2bbdb74](https://github.com/ohcnetwork/care/commit/2bbdb74b5)). The second one is what the code does today.

## An error response does not undo your writes

`ATOMIC_REQUESTS` is on, so each request is one transaction. It still commits when the view returns an error response, unless something marks it for rollback:

| Raised in the view | Writes made before it |
| --- | --- |
| DRF or Django `ValidationError`, pydantic `ValidationError`, `Http404` | **kept**, because `emr_exception_handler` returns the response itself |
| `PermissionDenied`, `ObjectLocked` and other DRF exceptions | rolled back |
| Anything unhandled | rolled back |

So validate and look up everything before the first write, or put the writes and the checks between them in `with transaction.atomic():`. A loop that saves on each pass needs it too.

`transaction.atomic()` inside a request is a savepoint. Leaving it does not commit, and other connections can't see the rows yet.

### Several items in one request

- **`upsert`** gives each datapoint its own savepoint. A failed one is rolled back, its error goes in the results at the same position, and the rest still run. If any failed, everything is rolled back and the response is a 400. An unexpected exception is raised as usual.
- **Batch requests** work the same way for 4xx responses. A 5xx or an unhandled exception stops the batch, rolls it back, and returns 500 with only the status code for that request.

To catch an error inside a transaction and carry on, copy how `upsert` does it. The inner `atomic()` keeps later queries working after a database error, and `set_rollback(True)` drops that item's writes:

```python
with transaction.atomic():
    try:
        results.append(self.handle_create(datapoint))
    except Exception as e:
        errored = True
        ...
        transaction.set_rollback(True)
```

## Locks

There are two kinds in `care/emr/locks/`, and they are released at different times.

| Kind | Examples | Released |
| --- | --- | --- |
| Database row lock | `AccountLock`, `InvoiceCreateLock`, `DispenseOrderLock`, `DeliveryOrderLock`, `InventoryItemLock` | when the request's transaction ends, even though the `with` block ended earlier |
| Redis lock (`Lock`) | `PatientCreateLock`, `FacilityEncounterCreateLock`, `QuestionnaireLock` | when you call `release()`, or the `with` block ends, which is **before** the commit |

Prefer the database locks for billing, orders and stock. `ChargeItemLock`, `ChargeItemsLock` and `InventoryLock` have no callers left, so don't start using them again.

A Redis lock that protects a write needs both releases. `on_commit` callbacks don't run after a rollback, so without the `except` the lock stays until it times out:

```python
try:
    with transaction.atomic():
        instance.refresh_from_db()
        transaction.on_commit(lock.release)
        return super().handle_update(instance, request_data)
except Exception:
    lock.release()
    raise
```

### Read again after you have the lock

Anything you read before the lock may be out of date. In `change_account` ([01052df](https://github.com/ohcnetwork/care/commit/01052df5f)) the first read finds out which accounts to lock, and the second is the one to trust:

```python
charge_items = list(queryset)
original_accounts = {item.id: item.account_id for item in charge_items}
...
with AccountLock(accounts):
    charge_items = list(queryset.all())
    for charge_item in charge_items:
        if charge_item.account_id != original_accounts[charge_item.id]:
            raise ObjectLocked
```

The `.all()` matters. `list(queryset)` a second time returns the cached rows without a query. For a single object, call `refresh_from_db()` first thing inside the lock.

### More than one row

- Pass every account to one `AccountLock([...])` call (it has to be a list), and every stock row to one `lock_inventory_items(...)`. They lock in primary key order.
- When you need several kinds of lock, take them in the order the existing code does: dispense or delivery order, then stock, then account, then invoice.
- These locks don't wait. A second request gets `ObjectLocked` (HTTP 423), so don't add retries or sleeps.

## Derived fields and `update_fields`

`save(update_fields=[...])` writes only the fields you name. A field that `save()` works out from another one is changed in memory and never stored. `encounter.save(update_fields=["care_team"])` left `care_team_users` stale until [ba92e9c](https://github.com/ohcnetwork/care/commit/ba92e9cee):

```python
encounter.save(update_fields=["care_team", "care_team_users"])
```

For a new model, let `save()` add the field, so that no caller has to remember. This is `Referral.save()`:

```python
update_fields = kwargs.get("update_fields")
if update_fields is None or "assignees" in update_fields:
    self.assignee_users = list(
        dict.fromkeys(member["user_id"] for member in self.assignees)
    )
    if update_fields is not None:
        kwargs["update_fields"] = {*update_fields, "assignee_users"}
super().save(*args, **kwargs)
```

- `dict.fromkeys` removes duplicates and keeps the order. A `set` loses the order, which had to be fixed for the care team in [86a5090](https://github.com/ohcnetwork/care/commit/86a509065).
- `queryset.update()` skips `save()`, so it skips every cache too. Set the cached fields in the same call or rebuild them after it.
- `save(update_fields=[...])` doesn't touch `modified_date` or `updated_by` unless you name them.

## Queries that are few but slow

Joining a parent that holds a large JSON column repeats that JSON for every child row. `charge_items_for_serialization` ([53e82ad](https://github.com/ohcnetwork/care/commit/53e82aded)) loads the invoice once and leaves its snapshot out:

```python
Prefetch(
    "paid_invoice",
    queryset=Invoice.objects.select_related("account").defer(
        "charge_items", "charge_items_copy", "total_price_components", ...
    ),
)
```

- Use `select_related` for small parents, and `Prefetch` with `defer` when the parent has a snapshot or history column.
- Defer only what the spec never reads. A deferred field that is read costs one query per row.
- When two places serialize the same rows, share the queryset helper, as this one is shared by the viewset, the invoice spec and `sync_invoice_items`.
- Test an optional FK with `obj.performer_actor_id`. `obj.performer_actor` loads the row.

## Billing

- A draft invoice shows its charge items live. Once it leaves draft it shows `charge_items_copy`, so a later edit to a charge item must not change it.
- Totals are worked out in this order: base, surcharges, discounts on base plus surcharges, then tax on the price **after** discounts.
- Each component is rounded with `care_round` as it is calculated, and the totals add up rounded values. Only the invoice's gross total uses the `INVOICE_FINAL_AMOUNT_*` settings. Moving a rounding step changes real bills.
- Money is `Decimal` from input to storage. Convert values read from JSON with `convert_to_decimal`.
- Under the account lock, check that each charge item is still billable and doesn't belong to another invoice (`validate_charge_item_ownership`).
- Call `rebalance_account_task` after the lock block, for every account you changed.

## Constraints and data migrations

- Rows are soft deleted, so a unique constraint needs `condition=models.Q(deleted=False)`. Without it, a deleted row blocks a new one with the same values.
- Put the columns you look up by first. `DetectedIssueResource` was reordered to `resource_type, resource_id, detected_issue`, so that the constraint's index also serves the lookup by resource.
- A check in `validate_data` gives the user a clear message, but two requests can pass it at the same time. Add the constraint too when a duplicate would do harm.
- When existing rows may break a new constraint, fix them first in the same migration, as `0083_inventoryitem_unique_active_inventory_product_location` does. It merges the duplicates, moves the rows that pointed at them, calls `schema_editor.connection.check_constraints()`, and then adds the constraint.
- In `RunPython`, get models from `apps.get_model(...)`, give it a reverse function or `migrations.RunPython.noop`, and work through large tables in batches (`0056_monetary_components_float_to_decimal`).
