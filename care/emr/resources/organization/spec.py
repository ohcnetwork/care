from enum import Enum

from pydantic import UUID4, model_validator
from pydantic.experimental.missing_sentinel import MISSING

from care.emr.models.organization import Organization
from care.emr.resources.base import EMRResource
from care.security.authorization import AuthorizationController


class OrganizationTypeChoices(str, Enum):
    team = "team"
    govt = "govt"
    role = "role"
    product_supplier = "product_supplier"


class OrganizationBaseSpec(EMRResource):
    __model__ = Organization
    __exclude__ = ["parent"]
    id: str = None
    active: bool = True
    org_type: OrganizationTypeChoices
    name: str
    description: str = ""
    metadata: dict = {}


class OrganizationUpdateSpec(OrganizationBaseSpec):
    # A value equal to its default isn't written, so these need no default
    active: bool | MISSING = MISSING
    description: str | MISSING = MISSING
    metadata: dict | MISSING = MISSING


class OrganizationWriteSpec(OrganizationBaseSpec):
    parent: UUID4 | None = None

    @model_validator(mode="after")
    def validate_parent_organization(self):
        if (
            self.parent
            and not Organization.objects.filter(external_id=self.parent).exists()
        ):
            err = "Parent not found"
            raise ValueError(err)
        return self

    def perform_extra_deserialization(self, is_update, obj):
        if not is_update:
            if self.parent:
                obj.parent = Organization.objects.get(external_id=self.parent)
            else:
                obj.parent = None


class OrganizationReadSpec(OrganizationBaseSpec):
    level_cache: int = 0
    system_generated: bool
    has_children: bool
    parent: dict

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        mapping["parent"] = obj.get_parent_json()


class OrganizationRetrieveSpec(OrganizationReadSpec):
    permissions: list[str] = []
    managing_organizations: list[dict] = []

    @classmethod
    def perform_extra_user_serialization(cls, mapping, obj, user):
        mapping["permissions"] = AuthorizationController.call(
            "get_permission_on_organization", obj, user
        )
        mapping["managing_organizations"] = [
            OrganizationReadSpec.serialize(org).to_json()
            for org in Organization.objects.filter(id__in=obj.managing_organizations)
        ]
        cls.serialize_audit_users(mapping, obj)
