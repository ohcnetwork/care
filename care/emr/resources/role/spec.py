from pydantic import UUID4, model_validator
from pydantic.experimental.missing_sentinel import MISSING
from pydantic_core.core_schema import ValidationInfo

from care.emr.resources.base import EMRResource
from care.emr.utils.slug_type import SlugType
from care.security.models import PermissionModel, RoleModel
from care.security.permissions.base import PermissionController
from care.security.roles.role import RoleContext


class PermissionSpec(EMRResource):
    __model__ = PermissionModel
    name: str
    description: str
    slug: SlugType
    context: str


class RoleBaseSpec(EMRResource):
    __model__ = RoleModel
    __exclude__ = ["permissions"]

    id: UUID4 | None = None
    name: str | None = None
    description: str | None = None
    is_system: bool | None = False
    is_archived: bool | None = False
    contexts: list[RoleContext]


class RoleCreateSpec(RoleBaseSpec):
    # A value equal to its default isn't written, so this needs no default
    is_archived: bool | MISSING = MISSING
    permissions: list[PermissionController.get_enum()] = []

    @model_validator(mode="after")
    def validate_role(self, info: ValidationInfo):
        context = info.context or {}
        is_update = context.get("is_update", False)
        model_obj = context.get("object")

        if not is_update and (not self.name or not self.name.strip()):
            raise ValueError("Role name cannot be empty")

        qs = RoleModel.objects.filter(name__iexact=self.name)
        if is_update and model_obj:
            qs = qs.exclude(id=model_obj.id)

        if qs.exists():
            raise ValueError("Role with this name already exists")

        if model_obj and model_obj.is_system:
            raise ValueError("Cannot update system roles")
        if self.is_system:
            raise ValueError("Cannot create system roles")

        if not self.permissions:
            raise ValueError("At least one permission must be assigned to the role")

        self.permissions = list(set(self.permissions))

        return self

    def perform_extra_deserialization(self, is_update, obj):
        if self.permissions:
            obj.permissions = self.permissions
        else:
            obj.permissions = []


class RoleReadSpec(RoleBaseSpec):
    permissions: list[PermissionSpec]

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        mapping["permissions"] = obj.get_permissions_for_role()
        return mapping


class RoleReadMinimalSpec(RoleBaseSpec):
    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        return mapping
