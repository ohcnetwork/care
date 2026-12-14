from datetime import datetime
from decimal import Decimal

from pydantic import UUID4, BaseModel

from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.observation import Observation
from care.emr.resources.base import EMRResource
from care.emr.resources.common.coding import Coding
from care.emr.resources.diagnostic_report.spec import DiagnosticReportStatusChoices
from care.emr.resources.observation.spec import ObservationStatus
from care.emr.resources.questionnaire.spec import QuestionType
from care.emr.resources.questionnaire_response.spec import (
    QuestionnaireSubmitResultValue,
)


class OTPObservationInterpretationSpec(BaseModel):
    display: str | None = None
    code: Coding | str | None = None


class OTPObservationReferenceRangeSpec(BaseModel):
    min: Decimal | None = None
    max: Decimal | None = None
    unit: str | None = None
    value: str | None = None
    interpretation: OTPObservationInterpretationSpec | str | None = None


class OTPObservationComponentSpec(BaseModel):
    code: Coding | None = None
    value: QuestionnaireSubmitResultValue
    interpretation: OTPObservationInterpretationSpec | str | None = None
    reference_range: list[OTPObservationReferenceRangeSpec] = []


class OTPObservationReadSpec(EMRResource):
    __model__ = Observation

    id: UUID4
    status: ObservationStatus
    main_code: dict | None
    effective_datetime: datetime | None
    value_type: QuestionType
    value: dict
    interpretation: dict | str | None
    reference_range: list[dict]
    component: list[dict]


class OTPDiagnosticReportReadSpec(EMRResource):
    __model__ = DiagnosticReport

    id: UUID4
    encounter_id: UUID4
    status: DiagnosticReportStatusChoices
    category: dict | None
    code: dict | None
    created_date: datetime
    modified_date: datetime

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        mapping["encounter_id"] = obj.encounter.external_id


class OTPDiagnosticReportRetrieveSpec(OTPDiagnosticReportReadSpec):
    conclusion: str | None
    observations: list[OTPObservationReadSpec]

    @classmethod
    def perform_extra_serialization(cls, mapping, obj, *, observations):
        super().perform_extra_serialization(mapping, obj)
        mapping["observations"] = [
            OTPObservationReadSpec.serialize(observation).to_json()
            for observation in observations.filter(
                diagnostic_report=obj,
                patient_id=obj.patient_id,
                encounter_id=obj.encounter_id,
            )
        ]
