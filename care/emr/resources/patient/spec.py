import datetime
import re
import uuid
from enum import Enum

from django.conf import settings
from django.utils import timezone
from pydantic import UUID4, BaseModel, Field, field_validator, model_validator
from pydantic.experimental.missing_sentinel import MISSING

from care.emr.extensions.base import ExtensionResource
from care.emr.extensions.validator import (
    ExtensionListRenderer,
    ExtensionRetrieveRenderer,
    ExtensionValidator,
)
from care.emr.models import Organization
from care.emr.models.patient import (
    Patient,
    PatientIdentifier,
    PatientIdentifierConfigCache,
    PatientUser,
)
from care.emr.resources.base import EMRResource, PhoneNumber
from care.emr.resources.patient_identifier.spec import PatientIdentifierListSpec
from care.emr.resources.permissions import PatientPermissionsMixin
from care.emr.resources.role.spec import RoleReadMinimalSpec
from care.emr.resources.tag.config_spec import TagSetRequest
from care.emr.tagging.base import PatientFacilityTagManager, PatientInstanceTagManager
from care.emr.utils.datetime_type import StrictTZAwareDateTime
from care.utils.time_util import care_now


class BloodGroupChoices(str, Enum):
    A_negative = "A_negative"
    A_positive = "A_positive"
    B_negative = "B_negative"
    B_positive = "B_positive"
    AB_negative = "AB_negative"
    AB_positive = "AB_positive"
    O_negative = "O_negative"
    O_positive = "O_positive"
    unknown = "unknown"


class GenderChoices(str, Enum):
    male = "male"
    female = "female"
    non_binary = "non_binary"
    transgender = "transgender"


class PatientBaseSpec(EMRResource):
    __model__ = Patient
    ___extension_resource_type__ = ExtensionResource.patient
    __exclude__ = [
        "geo_organization",
        "instance_identifiers",
        "facility_identifiers",
        "instance_tags",
        "facility_tags",
    ]
    __store_metadata__ = True

    id: UUID4 | None = None
    name: str
    gender: GenderChoices
    phone_number: PhoneNumber = Field(max_length=14)
    emergency_phone_number: PhoneNumber | None = Field(None, max_length=14)
    address: str | MISSING = MISSING
    permanent_address: str | MISSING = MISSING
    pincode: int | MISSING = MISSING
    deceased_datetime: StrictTZAwareDateTime | MISSING = MISSING
    blood_group: BloodGroupChoices | MISSING = MISSING

    @field_validator("deceased_datetime")
    @classmethod
    def validate_deceased_datetime(cls, deceased_datetime):
        if deceased_datetime is None or deceased_datetime is MISSING:
            return deceased_datetime
        if deceased_datetime > care_now():
            raise ValueError("Deceased datetime cannot be in the future")
        return deceased_datetime


def validate_identifier_config(config, value, obj=None):
    if value:
        queryset = PatientIdentifier.objects.filter(value=value)
        if "config_obj" in config:
            queryset = queryset.filter(config=config["config_obj"])
        else:
            queryset = queryset.filter(config__external_id=config["id"])
        if obj:
            queryset = queryset.exclude(patient=obj)
        if config["config"]["unique"] and queryset.exists():
            err = f"Identifier config {config['config']['system']} is not unique"
            raise ValueError(err)
        if config["config"]["regex"] and not re.match(config["config"]["regex"], value):
            err = f"Identifier config {config['config']['system']} is not valid"
            raise ValueError(err)


class PatientIdentifierConfigRequest(BaseModel):
    config: UUID4
    value: str


class PatientCreateSpec(ExtensionValidator, PatientBaseSpec):
    name: str = Field(max_length=settings.PATIENT_NAME_MAX_LENGTH)
    geo_organization: UUID4
    date_of_birth: datetime.date | None = None

    age: int | MISSING = MISSING

    identifiers: list[PatientIdentifierConfigRequest] = []

    tags: list[TagSetRequest] = []

    @field_validator("geo_organization")
    @classmethod
    def validate_geo_organization(cls, geo_organization):
        if not Organization.objects.filter(
            org_type="govt", external_id=geo_organization
        ).exists():
            raise ValueError("Geo Organization does not exist")
        return geo_organization

    @model_validator(mode="after")
    def validate_identifiers(self):
        instance_identifier_configs = PatientIdentifierConfigCache.get_instance_config()
        configs = {str(x.config): x for x in self.identifiers}
        for identifier_config in instance_identifier_configs:
            if str(identifier_config["id"]) in configs:
                value = configs[str(identifier_config["id"])].value
                if identifier_config["config"]["required"] and not value:
                    err = f"Identifier config {identifier_config['config']['system']} is required"
                    raise ValueError(err)
                validate_identifier_config(identifier_config, value)
        return self

    def perform_extra_deserialization(self, is_update, obj):
        obj.geo_organization = Organization.objects.get(
            external_id=self.geo_organization
        )
        if self.age is not MISSING:
            # override dob if user chooses to update age
            obj.date_of_birth = None
            obj.year_of_birth = timezone.now().date().year - self.age
        else:
            obj.year_of_birth = self.date_of_birth.year
        obj._identifiers = self.identifiers  # noqa: SLF001
        obj._tags = self.tags  # noqa: SLF001
        if self.pincode is MISSING or not self.pincode:
            obj.pincode = None


class PatientUpdateSpec(ExtensionValidator, PatientBaseSpec):
    name: str | MISSING = Field(
        default=MISSING, max_length=settings.PATIENT_NAME_MAX_LENGTH
    )
    gender: GenderChoices | MISSING = MISSING
    phone_number: PhoneNumber | MISSING = Field(default=MISSING, max_length=14)
    emergency_phone_number: PhoneNumber | MISSING = Field(
        default=MISSING, max_length=14
    )
    address: str | MISSING = MISSING
    permanent_address: str | MISSING = MISSING
    pincode: int | MISSING = MISSING
    blood_group: BloodGroupChoices | MISSING = MISSING
    date_of_birth: datetime.date | None | MISSING = MISSING
    age: int | MISSING = MISSING
    geo_organization: UUID4 | MISSING = MISSING

    identifiers: list[PatientIdentifierConfigRequest] = []

    @field_validator("geo_organization")
    @classmethod
    def validate_geo_organization(cls, geo_organization):
        if geo_organization is None:
            return None
        if not Organization.objects.filter(
            org_type="govt", external_id=geo_organization
        ).exists():
            raise ValueError("Geo Organization does not exist")
        return geo_organization

    def perform_extra_deserialization(self, is_update, obj):
        if is_update:
            obj._identifiers = self.identifiers  # noqa: SLF001
            if self.geo_organization is not MISSING and self.geo_organization:
                obj.geo_organization = Organization.objects.get(
                    external_id=self.geo_organization
                )
            if self.age is not MISSING:
                obj.date_of_birth = None
                obj.year_of_birth = timezone.now().year - self.age
            elif self.date_of_birth is not MISSING and self.date_of_birth:
                obj.year_of_birth = self.date_of_birth.year
        if self.pincode is MISSING or not self.pincode:
            obj.pincode = None

    @field_validator("identifiers")
    @classmethod
    def validate_identifiers(cls, identifiers, info):
        instance_identifier_configs = PatientIdentifierConfigCache.get_instance_config()
        configs = {str(x.config): x for x in identifiers}
        for identifier_config in instance_identifier_configs:
            if str(identifier_config["id"]) in configs:
                value = configs[str(identifier_config["id"])].value
                if identifier_config["config"]["required"] and not value:
                    err = f"Identifier config {identifier_config['config']['system']} is required"
                    raise ValueError(err)
                validate_identifier_config(
                    identifier_config, value, info.context.get("object")
                )
        return identifiers


class PatientListSpec(ExtensionListRenderer, PatientBaseSpec):
    date_of_birth: datetime.date | None = None
    year_of_birth: datetime.date | None = None

    created_date: datetime.datetime
    modified_date: datetime.datetime

    instance_tags: list[dict] = []
    facility_tags: list[dict] = []

    @classmethod
    def perform_extra_serialization(cls, mapping, obj, *args, **kwargs):
        mapping["id"] = obj.external_id
        mapping["instance_tags"] = PatientInstanceTagManager().render_tags(obj)
        if kwargs.get("facility"):
            mapping["facility_tags"] = PatientFacilityTagManager(
                kwargs["facility"]
            ).render_tags(obj)
        super().perform_extra_serialization(mapping, obj, *args, **kwargs)


class PatientPartialSpec(EMRResource):
    __model__ = Patient

    id: UUID4 | None = None
    name: str
    gender: GenderChoices
    phone_number: str
    partial_id: str

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["partial_id"] = str(obj.external_id)[:5]
        mapping["id"] = str(uuid.uuid4())


class PatientIdentifierResponse(BaseModel):
    config: PatientIdentifierListSpec
    value: str


class PatientRetrieveSpec(
    ExtensionRetrieveRenderer, PatientListSpec, PatientPermissionsMixin
):
    geo_organization: dict = {}

    created_by: dict | None = None
    updated_by: dict | None = None

    instance_identifiers: list[PatientIdentifierResponse] = []
    facility_identifiers: list[PatientIdentifierResponse] = []

    extensions: dict

    @classmethod
    def perform_extra_serialization(cls, mapping, obj, *args, **kwargs):
        from care.emr.resources.organization.spec import OrganizationReadSpec

        super().perform_extra_serialization(mapping, obj, *args, **kwargs)
        if obj.geo_organization:
            mapping["geo_organization"] = OrganizationReadSpec.serialize(
                obj.geo_organization
            ).to_json()
        cls.serialize_audit_users(mapping, obj)
        if obj.instance_identifiers:
            mapping["instance_identifiers"] = [
                {
                    "config": PatientIdentifierConfigCache.get_config(x["config"]),
                    "value": x["value"],
                }
                for x in obj.instance_identifiers
            ]
        if kwargs.get("facility"):
            facility = kwargs.get("facility")
            if facility and obj.facility_identifiers:
                mapping["facility_identifiers"] = [
                    {
                        "config": PatientIdentifierConfigCache.get_config(x["config"]),
                        "value": x["value"],
                    }
                    for x in obj.facility_identifiers.get(str(facility.id), [])
                ]


class PatientUserReadSpec(EMRResource):
    __model__ = PatientUser
    __exclude__ = ["user", "role"]

    id: UUID4

    user: dict
    role: dict

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        from care.emr.resources.user.spec import UserSpec

        mapping["id"] = obj.external_id
        mapping["user"] = UserSpec.serialize(obj.user).to_json()
        mapping["role"] = RoleReadMinimalSpec.serialize(obj.role).to_json()
        return mapping
