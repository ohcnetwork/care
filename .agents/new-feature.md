# Adding a feature

Start with the smallest existing API that can serve the caller. A field on a schedule, a new filter on a report or another resource type on a referral each has a working path to extend.

## Adding a field

See the [schedule model](../care/emr/models/scheduling/schedule.py) and [specs](../care/emr/resources/scheduling/schedule/spec.py).

- `questionnaire_id` is a string the frontend uses for navigation. The model, migration and specs store and return it. The backend doesn't need to load a questionnaire to create an appointment.
- `care_team` includes each member's role. Reuse `EncounterCareTeamMemberSpec` and the [care team helpers](../care/emr/resources/referral/common.py). Keep the structure in JSON and render the full team on retrieve.
- `organizations` stores internal IDs. The write spec resolves the external IDs in one facility-scoped query and checks that all requested organizations were found. An omitted list keeps the current links. An empty list clears them.

Use the existing update API for a field edit. Give an operation its own action when it has distinct behaviour, such as cancelling an invoice.

## Adding an EMR resource

Follow one example through all its layers. [Workspaces](../care/emr/api/viewsets/workspace.py) support several ownership contexts. [Procedures](../care/emr/api/viewsets/procedure.py) use clinical access and patient-scoped routes.

| File | What belongs here |
| --- | --- |
| `care/emr/models/<x>.py` | Subclass `EMRBaseModel`. It supplies the public `external_id`, soft deletion, audit users, `history` and `meta`. Import the model in `care/emr/models/__init__.py` and generate the migration. |
| `care/emr/resources/<x>/spec.py` | Set `__model__` on an `EMRResource`. Share common fields in a base spec. Declare only the differences on create, update, list and retrieve. Use `__exclude__` for fields handled manually. |
| `care/security/permissions/<x>.py` | Define the permission enum with the context and roles. The member name is the global slug. Register it in `PermissionController.internal_permission_handlers` and run `manage.py sync_permissions_roles`. |
| `care/security/authorization/<x>.py` | Register an `AuthorizationHandler` via `AuthorizationController.register_internal_controller` and import the module in `authorization/__init__.py`. The controller caches methods globally by name. Keep `can_*` and `get_*` names unique. |
| `care/emr/api/viewsets/<x>.py` | Choose only the mixins you need. Set `database_model`, `pydantic_model` and `pydantic_read_model`. Supply `pydantic_update_model` or `pydantic_retrieve_model` when the fields differ. |
| `config/api_router.py` | Register a singular route once its access checks are in place. Include new nested routers in `urlpatterns`. |
| `care/emr/tests/test_<x>_api.py` | Exercise each route with allowed and denied users. Check the saved row and response fields. |

### Which code runs?

The [base viewset](../care/emr/api/viewsets/base.py) calls these hooks in order.

- Create and update clean the input, validate the spec, call `validate_data`, authorize, call `de_serialize`, save through `perform_create` or `perform_update` and return `serialize_retrieve`. Check what a writer can see in that response. These paths don't call `authorize_retrieve`.
- Retrieve calls `get_object` and `authorize_retrieve`. Destroy calls `get_object`, `validate_destroy` and `authorize_destroy` before soft deletion.
- List calls `get_queryset`, filters, paginates and serializes. Authorize the collection once or narrow the queryset to accessible rows. [Workspace authorization](../care/security/authorization/workspace.py) uses cached organization IDs to do this in SQL.
- Upsert calls `handle_create` or `handle_update` for each item. Custom actions run only the checks they call. Trace each path separately.

For facility organization access, follow the resource's use of `check_permission_in_facility_organization`. Check which organizations the cache includes and how the facility root is handled. Guard optional relations such as `service_request.encounter`.

### Replacing links

See [WorkspaceViewSet.set_facility_organizations](../care/emr/api/viewsets/workspace.py). Check the workspace context and write permission. Scope the organization lookup to its facility. Replace the links and rebuild the cache together in `transaction.atomic()`. Here queryset `.delete()` intentionally removes the old link rows. Test clearing the set and passing an invalid second ID.

## Reusing CARE features

### Codes and valuesets

Use a spec enum for a fixed set of states. For terminology codes, look for an existing valueset. To define a system valueset, follow [procedure](../care/emr/resources/procedure/valueset.py). Create a `CareValueset`, call `register_valueset` and `register_as_system()`, then bind `ValueSetBoundCoding[VS.slug]` in the spec. [sync_valueset](../care/emr/management/commands/sync_valueset.py) skips existing slugs by default. Check how deployed rows will pick up a changed definition. [Tests stub validation](testing.md#valuesets-validation-is-switched-off).

### Linked resources and plugs

Referrals and detected issues share [ResourceReferenceRegistry](../care/emr/utils/resource_reference.py). Add a handler for the new type with its lookup, read permission and rendering. Call `get_resource_handler` from the existing flow. Keep access checks specific to the linked resource.

Use an existing registry before adding one. A new registry makes sense when multiple implementations or plugs need to register behaviour. Follow [ActionInstructionRegistry](../care/emr/registries/actions/instruction.py) and make sure the registration modules load at startup. For optional viewset behaviour, [EMRActionBaseViewSet](../care/emr/api/viewsets/action_base.py) shows how a mixin can supply defaults.

Keep the existing plug hooks stable, including `AuthorizationController.register_override_controller`, `PermissionController.register_permission_handler` and `RoleController.register_role`. Don't commit a local `plugins/` checkout.

### Extensions

Register the resource in [ExtensionResource](../care/emr/extensions/base.py) and add `extensions = models.JSONField(default=dict)`. Set `___extension_resource_type__` on the base spec. Use `ExtensionValidator` only where clients may supply extensions.

Put `ExtensionListRenderer` and `ExtensionRetrieveRenderer` first in their respective base lists. Call `super().perform_extra_serialization(mapping, obj)` so raw JSON passes through the renderer. [EncounterRetrieveSpec](../care/emr/resources/encounter/spec.py) then restores the detailed patient representation. Test the actual list and detail JSON.

### Slugs

For `SlugBaseModel` definitions, use `SlugType` for the short `slug_value` and `ExtendedSlugType` for references. Calculate the stored slug with `calculate_slug_from_facility` or `calculate_slug_from_instance` on both create and update. Check uniqueness with `slug__iexact`, using the saved facility and excluding the current row on update. Scope referenced slugs to the right facility. Valuesets, questionnaires and roles use plain slugs.

### Tags

1. Follow [product knowledge](../care/emr/api/viewsets/inventory/product_knowledge.py). Add `tags`, `tags_data` and the migration. Register the resource in `TagResource` and `tag_resource_to_model` in [config_spec.py](../care/emr/resources/tag/config_spec.py) so expiry tasks can reload it.
2. Add `EMRTagMixin` and set `resource_type`. Check both resource write access and tag permissions. Test a user who can apply the tag but can't edit the resource.
3. Use the [tag manager](../care/emr/tagging/base.py) for changes, expiry and rendering. Declare `tags` on the read spec and add `SingleFacilityTagFilter` to the existing filter backends if needed. Check instance and facility scope separately. Patients have separate managers for each.
