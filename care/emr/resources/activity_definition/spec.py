from enum import Enum

from pydantic import UUID4
from pydantic.experimental.missing_sentinel import MISSING

from care.emr.models import ActivityDefinition
from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.healthcare_service import HealthcareService
from care.emr.models.location import FacilityLocation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.resource_category import ResourceCategory
from care.emr.models.specimen_definition import SpecimenDefinition
from care.emr.resources.activity_definition.valueset import (
    ACTIVITY_DEFINITION_PROCEDURE_CODE_VALUESET,
)
from care.emr.resources.base import EMRResource
from care.emr.resources.charge_item_definition.spec import ChargeItemDefinitionReadSpec
from care.emr.resources.healthcare_service.spec import HealthcareServiceReadSpec
from care.emr.resources.location.spec import FacilityLocationListSpec
from care.emr.resources.observation.valueset import (
    CARE_BODY_SITE_VALUESET,
    CARE_OBSERVATION_VALUSET,
)
from care.emr.resources.observation_definition.spec import ObservationDefinitionReadSpec
from care.emr.resources.resource_category.spec import ResourceCategoryReadSpec
from care.emr.resources.specimen_definition.spec import SpecimenDefinitionReadSpec
from care.emr.tagging.base import SingleFacilityTagManager
from care.emr.utils.slug_type import ExtendedSlugType, SlugType
from care.emr.utils.valueset_coding_type import ValueSetBoundCoding
from care.utils.shortcuts import get_object_or_404


class ActivityDefinitionStatusOptions(str, Enum):
    """Status options for activity definition"""

    draft = "draft"
    active = "active"
    retired = "retired"
    unknown = "unknown"


class ActivityDefinitionKindOptions(str, Enum):
    service_request = "service_request"


class ActivityDefinitionCategoryOptions(str, Enum):
    laboratory = "laboratory"
    imaging = "imaging"
    counselling = "counselling"
    surgical_procedure = "surgical_procedure"
    education = "education"


class BaseActivityDefinitionSpec(EMRResource):
    """Base model for activity definition"""

    __model__ = ActivityDefinition
    __exclude__ = ["facility"]

    id: UUID4 | None = None
    title: str
    derived_from_uri: str | None = None
    status: ActivityDefinitionStatusOptions
    description: str = ""
    usage: str = ""
    classification: ActivityDefinitionCategoryOptions
    kind: ActivityDefinitionKindOptions
    code: ValueSetBoundCoding[ACTIVITY_DEFINITION_PROCEDURE_CODE_VALUESET.slug]
    body_site: ValueSetBoundCoding[CARE_BODY_SITE_VALUESET.slug] | None = None
    diagnostic_report_codes: list[
        ValueSetBoundCoding[CARE_OBSERVATION_VALUSET.slug]
    ] = []


class ActivityDefinitionWriteSpec(BaseActivityDefinitionSpec):
    derived_from_uri: str | None | MISSING = MISSING
    description: str | MISSING = MISSING
    usage: str | MISSING = MISSING
    body_site: ValueSetBoundCoding[CARE_BODY_SITE_VALUESET.slug] | None | MISSING = (
        MISSING
    )
    diagnostic_report_codes: (
        list[ValueSetBoundCoding[CARE_OBSERVATION_VALUSET.slug]] | MISSING
    ) = MISSING
    locations: list[UUID4]
    specimen_requirements: list[ExtendedSlugType]
    observation_result_requirements: list[ExtendedSlugType]
    healthcare_service: UUID4 | None
    charge_item_definitions: list[ExtendedSlugType]
    category: ExtendedSlugType | None
    slug_value: SlugType

    def perform_extra_deserialization(self, is_update, obj):
        if self.healthcare_service:
            obj.healthcare_service = get_object_or_404(
                HealthcareService, external_id=self.healthcare_service
            )
        else:
            obj.healthcare_service = None
        if self.category:
            obj.category = ResourceCategory.objects.get(slug=self.category)
        obj.slug = self.slug_value


class ActivityDefinitionReadSpec(BaseActivityDefinitionSpec):
    """Activity definition read specification"""

    version: int | None = None
    tags: list[dict] = []
    category: dict | None = None
    slug_config: dict
    slug: str

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        mapping["tags"] = SingleFacilityTagManager().render_tags(obj)

        if obj.category:
            mapping["category"] = ResourceCategoryReadSpec.serialize(
                obj.category
            ).to_json()
        mapping["slug_config"] = obj.parse_slug(obj.slug)


class ActivityDefinitionRetrieveSpec(ActivityDefinitionReadSpec):
    """Activity definition retrieve specification"""

    specimen_requirements: list[dict]
    observation_result_requirements: list[dict]
    locations: list[dict]
    healthcare_service: dict | None = None
    charge_item_definitions: list[dict]

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        specimen_requirements = []
        for specimen_requirement in obj.specimen_requirements:
            specimen_obj = SpecimenDefinition.objects.filter(
                id=specimen_requirement
            ).first()
            if not specimen_obj:
                continue
            specimen_requirements.append(
                SpecimenDefinitionReadSpec.serialize(specimen_obj).to_json()
            )
        mapping["specimen_requirements"] = specimen_requirements
        observation_result_requirements = []
        for observation_result_requirement in obj.observation_result_requirements:
            observation_obj = ObservationDefinition.objects.filter(
                id=observation_result_requirement
            ).first()
            if not observation_obj:
                continue
            observation_result_requirements.append(
                ObservationDefinitionReadSpec.serialize(observation_obj).to_json()
            )
        mapping["observation_result_requirements"] = observation_result_requirements
        locations = []
        for location in obj.locations:
            location_obj = FacilityLocation.objects.filter(id=location).first()
            if not location_obj:
                continue
            locations.append(FacilityLocationListSpec.serialize(location_obj).to_json())
        mapping["locations"] = locations
        if obj.healthcare_service:
            mapping["healthcare_service"] = HealthcareServiceReadSpec.serialize(
                obj.healthcare_service
            ).to_json()
        charge_item_definitions = []
        for charge_item_definition in obj.charge_item_definitions:
            charge_item_obj = ChargeItemDefinition.objects.filter(
                id=charge_item_definition
            ).first()
            if not charge_item_obj:
                continue
            charge_item_definitions.append(
                ChargeItemDefinitionReadSpec.serialize(charge_item_obj).to_json()
            )
        mapping["charge_item_definitions"] = charge_item_definitions
