# Laying out something new

Based on two features in this repository: workspaces (`care/emr/**/workspace*`) and the action engine (`care/action_evaluator/`). `AGENTS.md` lists the files a resource needs. This is what goes in them.

Build in small commits: the model, spec and viewset first, then permissions, then caching, then more routes. Add the later parts when something needs them.

## Specs: one base, then layers

Each class adds only what is new to it.

```python
class WorkspaceBaseSpec(EMRResource):
    __model__ = Workspace

    id: UUID4 = None
    name: str
    description: str
    template: dict


class WorkspaceCreateSpec(WorkspaceBaseSpec):
    auth_context: WorkspaceAuthContext
    facility: UUID4 | None = None
    ...


class WorkspaceUpdateSpec(WorkspaceBaseSpec):
    pass


class WorkspaceMinimalReadSpec(WorkspaceBaseSpec):
    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id


class WorkspaceReadSpec(WorkspaceMinimalReadSpec):
    created_by: dict | None = None
    updated_by: dict | None = None

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        cls.serialize_audit_users(mapping, obj)
```

Fields that decide who owns the row (`auth_context`, `facility`) are on the create spec only, so an update can't move it.

## Authorization: a handler, a list filter, and one line to register

- Permission enum: usually one read and one write permission, with roles listed out.
- Handler: `can_*` methods that pick the permission and return `self.check_permission_in_facility_organization(...)`, plus a `get_filtered_<things>(self, qs, user)` for lists. Superusers return early.
- The viewset's `get_queryset` is then short:

```python
def get_queryset(self):
    queryset = super().get_queryset()
    return AuthorizationController.call(
        "get_filtered_workspaces", queryset, self.request.user
    )
```

The list filter works from ids stored on the row (`internal_organization_cache__overlap=...`), so listing needs no per-row checks. A `sync_*_cache` method on the model rebuilds those ids, and every action that changes the links calls it inside the same transaction.

## Setting a list of links: replace the set

```python
with transaction.atomic():
    WorkspaceOrganization.objects.filter(workspace=workspace).delete()
    for org in request_params.organizations:
        organization = get_object_or_404(
            Organization.objects.only("id"), external_id=org
        )
        WorkspaceOrganization.objects.create(
            workspace=workspace, organization=organization
        )
    workspace.sync_organization_cache()
return Response({})
```

## Caching: a key constant, a get, an invalidate

```python
WORKSPACE_USER_DEFAULT_CACHE_KEY = "workspace_user_default:{user_id}"
```

The key is a module constant next to the model. Reads do `cache.get`, return early if it is there, and `cache.set` otherwise. Test with `is None` if an empty result is valid.

When the row changes, delete the key straight away and again with `transaction.on_commit`, as `invalidate_tag_config_cache` in `care/emr/resources/tag/cache_invalidation.py` does. Deleting it only in `save()` is not enough: until the commit, another request can read the old row and cache it again.

## Extension points: a registry with classmethods

When plugs or other modules need to add behaviour, use the same small class each time. See `care/emr/registries/`.

```python
class ActionInstructionRegistry:
    _instructions = {}

    @classmethod
    def register(cls, instruction) -> None:
        if instruction.slug in cls._instructions:
            err = f"Instruction with slug {instruction.slug} already registered"
            raise ValueError(err)
        cls._instructions[instruction.slug] = instruction

    @classmethod
    def get_instruction(cls, slug: str):
        return cls._instructions.get(slug)
```

- The base class declares class attributes and raises `NotImplementedError("Subclasses must implement this method")`. The action engine does this instead of using `abc`.
- Each implementation is a small subclass, with `XRegistry.register(TheClass)` at the bottom of its module.
- Import those modules in `EMRConfig.ready()` so that they register.

Don't add a registry for one implementation. Add one when plugs need the hook, or when several implementations already exist.

## Extensions: fields that a deployment or a plug adds

Use this when sites need extra fields on a resource. Add the resource to `ExtensionResource` (`care/emr/extensions/base.py`), give the model `extensions = models.JSONField(default=dict)`, and put the mixins on the specs:

```python
class EncounterSpecBase(EMRResource):
    __model__ = Encounter
    ___extension_resource_type__ = ExtensionResource.encounter


class EncounterCreateSpec(ExtensionValidator, EncounterSpecBase): ...


class EncounterListSpec(ExtensionListRenderer, EncounterSpecBase):
    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        ...


class SupplyDeliveryRetrieveSpec(ExtensionRetrieveRenderer, SupplyDeliveryReadSpec): ...
```

- The mixin comes first in the bases. After the base spec, its `perform_extra_serialization` may never run.
- Call `super()` when overriding `perform_extra_serialization`. The base serializer can copy raw JSON before the hook runs. Skipping the renderer can expose stored fields. Test the actual list and detail responses.
- On a retrieve spec that extends the list spec, `ExtensionRetrieveRenderer` goes in front, so that it runs first and the list version is skipped.
- Use `ExtensionValidator` only on specs that accept extensions. Decide separately for create, update and OTP. For example, payment reconciliation accepts extensions on create only.

## Slugs: what the client sends is not what is stored

Definitions inherit `SlugBaseModel`. The client sends `slug_value`, and the row stores `f-<facility id>-<slug_value>`, or `i-<slug_value>` when it belongs to no facility.

| Field | Type |
| --- | --- |
| The name a client gives to a new definition (`slug_value`) | `SlugType` |
| A reference to an existing definition (`category`, `charge_item_definitions`) | `ExtendedSlugType` |

- Build the stored slug with `calculate_slug_from_facility(facility.external_id, slug)` or `calculate_slug_from_instance(slug)`. Don't write the prefix by hand.
- Do it in both `perform_create` and `perform_update`, because the update spec brings the short value back.
- In `validate_data`, build the full slug first and then compare with `slug__iexact`, leaving out the row being edited. On an update, use `model_obj.facility`.
- Look up a referenced slug with its facility: `get_object_or_404(ResourceCategory, slug=instance.category, facility=facility)`.

Valuesets, questionnaires and roles have a plain `slug` without the prefix.

## Tags

Follow product knowledge for a single-facility resource.

1. Add `tags` and `tags_data` to the model and generate the migration. Register the enum member and model in `TagResource` and `tag_resource_to_model` in `care/emr/resources/tag/config_spec.py`. Expiry tasks use that mapping to reload the row.
2. Add `EMRTagMixin` and `resource_type = TagResource.<x>` to the viewset. Both tag actions delegate to `authorize_update({}, instance)` by default. Verify that the concrete hook checks write access to this resource. The base update hook does nothing. Test denied writes even for a user who can apply the tag.
3. Declare `tags: list[dict]` on the read spec and set `mapping["tags"] = SingleFacilityTagManager().render_tags(obj)`. If the list supports tag filtering, append `SingleFacilityTagFilter` to its existing filter backends. Test rendering and expiry.

Change tags through the manager, never by editing the array. It locks the row, checks `can_apply_tag_config`, and handles expiry. Patients are the exception to `SingleFacilityTagManager`: they use `PatientInstanceTagManager` and `PatientFacilityTagManager`.

## Optional behaviour on viewsets: class attributes and empty hooks

```python
class EMRActionBaseViewSet:
    ACTIONS_ENABLED = True
    ACTION_CONTEXT = None

    def get_facility_from_instance(self, instance):
        return None

    def get_additional_actions(self, instance):
        return []
```

A viewset opts in by adding the mixin and setting the attributes. The hooks return a safe default, so existing viewsets don't change.
