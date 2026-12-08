from datetime import datetime
from typing import Annotated, Literal

from pydantic import UUID4, BaseModel, ConfigDict, Field, StringConstraints
from pydantic.experimental.missing_sentinel import MISSING

from care.emr.models.detected_issue import (
    DetectedIssue,
    DetectedIssueMitigation,
    DetectedIssueResource,
)
from care.emr.models.encounter import Encounter
from care.emr.resources.base import EMRResource, model_from_cache
from care.emr.resources.detected_issue.constants import (
    DetectedIssueCategoryOptions,
    DetectedIssueMitigationStatusOptions,
    DetectedIssueResourceType,
    DetectedIssueSeverityOptions,
    DetectedIssueStatusOptions,
)
from care.emr.resources.user.spec import UserSpec
from care.utils.shortcuts import get_object_or_404

DETECTED_ISSUE_DETAIL_MAX_LENGTH = 4000

DetectedIssueDetail = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=DETECTED_ISSUE_DETAIL_MAX_LENGTH
    ),
]


class DetectedIssueMitigationCreateSpec(EMRResource):
    __model__ = DetectedIssueMitigation
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class DetectedIssueMitigationUpdateSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["entered_in_error"]


class DetectedIssueMitigationReadSpec(EMRResource):
    __model__ = DetectedIssueMitigation

    id: UUID4
    detected_issue: UUID4
    note: str
    status: DetectedIssueMitigationStatusOptions
    entered_in_error_by: dict | None = None
    entered_in_error_at: datetime | None = None
    created_date: datetime
    modified_date: datetime
    created_by: dict | None = None
    updated_by: dict | None = None

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        mapping["detected_issue"] = obj.detected_issue.external_id
        mapping["entered_in_error_by"] = (
            model_from_cache(UserSpec, id=obj.entered_in_error_by_id)
            if obj.entered_in_error_by_id
            else None
        )
        cls.serialize_audit_users(mapping, obj)


class DetectedIssueResourceCreateSpec(EMRResource):
    __model__ = DetectedIssueResource

    resource_type: DetectedIssueResourceType
    resource_id: UUID4
    metadata: dict = Field(default_factory=dict)


class DetectedIssueResourceReadSpec(DetectedIssueResourceCreateSpec):
    id: UUID4
    detected_issue: UUID4
    created_date: datetime
    modified_date: datetime
    created_by: dict | None = None
    updated_by: dict | None = None

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        mapping["detected_issue"] = obj.detected_issue.external_id
        cls.serialize_audit_users(mapping, obj)


class DetectedIssueBaseSpec(EMRResource):
    __model__ = DetectedIssue
    __exclude__ = ["patient", "encounter", "resources"]

    id: UUID4 | None = None
    status: DetectedIssueStatusOptions
    category: DetectedIssueCategoryOptions
    severity: DetectedIssueSeverityOptions
    detail: DetectedIssueDetail | None = None


class DetectedIssueCreateSpec(DetectedIssueBaseSpec):
    encounter: UUID4
    resources: list[DetectedIssueResourceCreateSpec] = Field(default_factory=list)

    def perform_extra_deserialization(self, is_update, obj):
        if not is_update:
            obj.encounter = get_object_or_404(Encounter, external_id=self.encounter)
            obj._initial_resources = self.resources  # noqa: SLF001


class DetectedIssueUpdateSpec(EMRResource):
    __model__ = DetectedIssue

    status: DetectedIssueStatusOptions | MISSING = MISSING
    category: DetectedIssueCategoryOptions | MISSING = MISSING
    severity: DetectedIssueSeverityOptions | MISSING = MISSING
    detail: DetectedIssueDetail | None | MISSING = MISSING


class DetectedIssueListSpec(DetectedIssueBaseSpec):
    id: UUID4
    patient: UUID4
    encounter: UUID4
    created_date: datetime
    modified_date: datetime
    created_by: dict | None = None
    updated_by: dict | None = None

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        mapping["id"] = obj.external_id
        mapping["patient"] = obj.patient.external_id
        mapping["encounter"] = obj.encounter.external_id
        cls.serialize_audit_users(mapping, obj)


class DetectedIssueRetrieveSpec(DetectedIssueListSpec):
    resources: list[DetectedIssueResourceReadSpec] = Field(default_factory=list)
    mitigation: list[DetectedIssueMitigationReadSpec] = Field(default_factory=list)

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        mapping["resources"] = [
            DetectedIssueResourceReadSpec.serialize(resource)
            for resource in obj.resources.all()
        ]
        mapping["mitigation"] = [
            DetectedIssueMitigationReadSpec.serialize(mitigation)
            for mitigation in obj.mitigation.all()
        ]


class DetectedIssueResolvedResourceSpec(BaseModel):
    resource_type: DetectedIssueResourceType
    resource: dict


class DetectedIssueResourceLookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    encounter: UUID4
    resource_type: DetectedIssueResourceType
    resource_ids: list[UUID4] = Field(min_length=1, max_length=100)


class DetectedIssueResourceLookupResponse(BaseModel):
    results: list[DetectedIssueRetrieveSpec]
