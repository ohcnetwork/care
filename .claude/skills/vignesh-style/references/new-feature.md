# How he lays out something new

Taken from two features he wrote from scratch in 2026: workspaces (`care/emr/**/workspace*`) and the action engine (`care/action_evaluator/`). `CLAUDE.md` lists the files a resource needs. This is what goes in them.

He builds in small commits: the model, spec and viewset first, then permissions, then caching, then more routes. Later parts are added when something needs them.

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

The key is a module constant next to the model. Reads do `cache.get`, return early if it is there, and `cache.set` otherwise. Test with `is None` if an empty result is valid. The model invalidates its own key from `save()`.

## Extension points: a registry with classmethods

When plugs or other modules need to add behaviour, he uses the same small class each time. See `care/emr/registries/`.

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

- The base class declares class attributes and raises `NotImplementedError("Subclasses must implement this method")`. He usually does this instead of using `abc`.
- Each implementation is a small subclass, with `XRegistry.register(TheClass)` at the bottom of its module.
- Import those modules in `EMRConfig.ready()` so that they register.

Don't add a registry for one implementation. He adds one when plugs need the hook, or when several implementations already exist.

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
