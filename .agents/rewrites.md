# Before and after

These examples illustrate patterns from CARE changes. Check what the current caller relies on before copying one. Some of the original changes also changed the API.

## A field the base spec already handles

[ScheduleWriteSpec](../care/emr/resources/scheduling/schedule/spec.py) lets a client omit or clear `encounter_type`. The field name matches the model, so the base class can write it.

```python
# unnecessary for this field
encounter_type: ClassChoices | None = None

def perform_extra_deserialization(self, is_update, obj):
    if "encounter_type" in self.model_fields_set:
        obj.encounter_type = self.encounter_type

# current ScheduleWriteSpec
encounter_type: ClassChoices | None | MISSING = MISSING
```

[Adding a questionnaire reference](https://github.com/ohcnetwork/care/commit/cdc603dd0) used the same pattern. Only the separate metadata response needed an explicit entry.

## Error responses built by hand become a raise

[56b5b9e](https://github.com/ohcnetwork/care/commit/56b5b9e44). The base viewset already formats these errors.

```python
# before
try:
    generate_request = GenerateReportRequest.model_validate(request.data)
except ValidationError as e:
    logger.exception("Validation error for report generation: %s", e)
    return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
try:
    template = Template.objects.get(external_id=template_id)
except Template.DoesNotExist:
    return Response(
        {"error": f"Template with id '{template_id}' not found"},
        status=status.HTTP_404_NOT_FOUND,
    )
if template.status != "active":
    return Response(
        {"error": f"Template is not active (current status: {template.status})"},
        status=status.HTTP_400_BAD_REQUEST,
    )

# after
request_data = GenerateReportRequest.model_validate(request.data)
template = get_object_or_404(Template, external_id=template_id)
if template.status != "active":
    raise ValidationError("Template is not active")
```

This changes the response body from `error` to the `errors` list that the handler builds, so check what the frontend reads before you do the same.

When a caught error does need a message for the user, raise from it ([71225ef](https://github.com/ohcnetwork/care/commit/71225ef6c)):

```python
except Exception as e:
    raise ValidationError(
        "Failed to send password reset email. Please try again."
    ) from e
```

## Query-param checks become a filter

[a0ea158](https://github.com/ohcnetwork/care/commit/a0ea158b8). The same `if` had been pasted into three viewsets.

```python
# before, in get_queryset
if self.action == "list" and "is_service_account" not in self.request.query_params:
    queryset = queryset.filter(user__is_service_account=False)

# after, in the filterset
is_service_account = DefaultBooleanFilter(
    field_name="user__is_service_account", default=False
)
```

The same change was made in [87e8697](https://github.com/ohcnetwork/care/commit/87e8697dd): a method that read `kwargs["clinical_status"]` by hand became a `FilterSet` with two `CharFilter`s.

An extra action can use the same filter class as the list, instead of parsing `status` and `date` again ([126db16](https://github.com/ohcnetwork/care/commit/126db168e)):

```python
queryset = TokenBookingFilters(self.request.GET, queryset=queryset).qs
```

Near-identical filter classes become the shared one. `CategoryFilter` and `ClinicalStatusFilter` both split on commas, so both went ([51db7a1](https://github.com/ohcnetwork/care/commit/51db7a1c3)):

```python
clinical_status = MultiSelectFilter(field_name="clinical_status")
category = MultiSelectFilter(field_name="category")
```

## Fetch then compare becomes a scoped lookup

[e8a3d70](https://github.com/ohcnetwork/care/commit/e8a3d70b9), in three viewsets.

```python
# before
category = get_object_or_404(ResourceCategory, slug=instance.category)
if category.facility != facility:
    raise ValidationError("Category does not belong to facility")

# after
get_object_or_404(ResourceCategory, slug=instance.category, facility=facility)
```

A category from another facility now gives a 404 instead of a 400.

## A second queryset becomes the first one, narrowed

[5a8e23b](https://github.com/ohcnetwork/care/commit/5a8e23b33). `created_by` and `updated_by` also leave `select_related`, since the spec reads users from the cache.

```python
# before
queryset = (
    super()
    .get_queryset()
    .select_related("created_by", "updated_by", "location")
    .order_by("-modified_date")
)
if self.action == "list":
    ...
    return (
        DeviceLocationHistory.objects.filter(device=device)
        .select_related("location")
        .order_by("-end")
    )
return queryset

# after
queryset = super().get_queryset().select_related("location").order_by("-modified_date")
if self.action == "list":
    ...
    return queryset.filter(device=device).order_by("-end")
return queryset
```

## Permission first, then "does not belong to"

[cab118c](https://github.com/ohcnetwork/care/commit/cab118cc5), and the same fix to the device and location viewsets in [ed8c9f9](https://github.com/ohcnetwork/care/commit/ed8c9f926). Add a test that a user without permission gets a 403, not the 400 that reveals the mismatch.

```python
# before
def authorize_update(self, request_obj, model_instance):
    if self.request.user != model_instance.created_by:
        raise PermissionDenied("Cannot Update Message Created by Other User")
    thread = self.get_thread_obj()
    if model_instance.thread != thread:
        raise ValidationError("Message does not belong to the thread")
    self.authorize_create({})

# after
def authorize_update(self, request_obj, model_instance):
    if self.request.user.id != model_instance.created_by_id:
        raise PermissionDenied("Cannot Update Message Created by Other User")
    thread = self.get_thread_obj()
    self.authorize_thread_write(thread)
    if model_instance.thread_id != thread.id:
        raise ValidationError("Message does not belong to the thread")
```

`authorize_thread_write` was pulled out because create and update both need it.

## A single-use helper goes back inline

[05b674c](https://github.com/ohcnetwork/care/commit/05b674ceb). `cancel_related_supply_deliveries` had one caller, so its loop moved into that caller. The early `return` for "no invoice" became an `if` block, so the steps after it still run. The `if not supply_deliveries.exists(): return` in front of the loop went in [9801e3d](https://github.com/ohcnetwork/care/commit/9801e3d09).

## A field that can't change leaves the update spec

[3557527](https://github.com/ohcnetwork/care/commit/35575271b) moved `encounter_class` from the base spec to the create and list specs. Updates can no longer change it. The view also stopped raising `"Encounter class cannot be changed"` when a client submitted a different value. Check whether clients depend on rejection before removing a guard.

## Clearing a relation without changing unrelated edits

[4092aa8](https://github.com/ohcnetwork/care/commit/4092aa8ce) made `managing_organization: UUID4 | None` required. This lets the client clear the relation with `null`, but an older client that omits the field now fails validation.

When omission must still work, follow [ImmunizationWriteSpec](../care/emr/resources/immunisation/immunization.py). Unlike a plain field, an FK needs an explicit lookup.

```python
location: UUID4 | None | MISSING = MISSING

def perform_extra_deserialization(self, is_update, obj):
    if self.location is not MISSING:
        obj.location = (
            get_object_or_404(
                FacilityLocation, external_id=self.location, facility=obj.facility
            )
            if self.location is not None
            else None
        )
    return super().perform_extra_deserialization(is_update, obj)
```

## A query per row becomes a cached read, in the same order

It took two commits. [2a9089a](https://github.com/ohcnetwork/care/commit/2a9089adc) replaced the query per member with one `User.objects.filter(id__in=...)` and looped over the result, which returned the care team in whatever order the database chose. [cdfae36](https://github.com/ohcnetwork/care/commit/cdfae36c0) fixed that by looping over the ids.

```python
# before
for member in obj.care_team:
    care_team.append(
        {
            "member": UserSpec.serialize(User.objects.get(id=member["user_id"])).to_json(),
            "role": member["role"],
        }
    )

# after both
user_mapping = {x["user_id"]: x for x in obj.care_team}
for user_id in user_mapping:
    care_team.append(
        {
            "member": model_from_cache(UserSpec, id=user_id),
            "role": user_mapping[user_id]["role"],
        }
    )
```

The mapping keeps one entry per user. If duplicates are meaningful, iterate the original list. For a model without a cached spec, fetch the rows with one `filter(id__in=ids)`, put them in a dict by id, and loop over `ids`.

## Smaller edits that come up often

- Remove `logger.info` and `logger.debug` lines that report progress, and keep the ones on failure ([27d22e7](https://github.com/ohcnetwork/care/commit/27d22e705)).
- Remove methods and endpoints with no caller: a `clear_questions_cache` ([b35a599](https://github.com/ohcnetwork/care/commit/b35a599bc)), a `download` action when the retrieve spec already returns the URL ([a477960](https://github.com/ohcnetwork/care/commit/a47796023)).
- Delete the old version once the new one works, about 1,500 lines of report builders in one commit ([e95e6b8](https://github.com/ohcnetwork/care/commit/e95e6b87e)).
- Drop create and update mixins, with their specs, from a resource the server creates ([352ba1c](https://github.com/ohcnetwork/care/commit/352ba1c50)).
- Replace hand-written `created_by` / `updated_by` serialization with `cls.serialize_audit_users(mapping, obj)` ([352ba1c](https://github.com/ohcnetwork/care/commit/352ba1c50)).
- Delete arguments a class doesn't use: `medications_only = MedicationFilter()` ([14eb471](https://github.com/ohcnetwork/care/commit/14eb471c4)).
- Rename `patient_filter` to `patient` ([f8c53a7](https://github.com/ohcnetwork/care/commit/f8c53a706)), and change an identifier filter from `icontains` to `iexact` ([43ac574](https://github.com/ohcnetwork/care/commit/43ac574fc)).
- Replace `data[key]` on a JSON column with `data.get(key, [])` ([a6e64bc](https://github.com/ohcnetwork/care/commit/a6e64bcc6)).
- Put an experimental endpoint behind a setting that defaults to off ([044a4d6](https://github.com/ohcnetwork/care/commit/044a4d6bf)).
- Turn `allowed = False` followed by `allowed = allowed or check()` into `allowed = check()` ([33b4101](https://github.com/ohcnetwork/care/commit/33b41014d)).
