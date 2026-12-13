from datetime import datetime

from pydantic import UUID4, BaseModel

from care.emr.models.medication_request import (
    MedicationRequest,
    MedicationRequestPrescription,
)
from care.emr.resources.base import EMRResource
from care.emr.resources.common.coding import Coding
from care.emr.resources.medication.request.spec import (
    DoseAndRate,
    DoseRange,
    MedicationRequestIntent,
    MedicationRequestStatus,
    Timing,
)
from care.emr.resources.medication.request_prescription.spec import (
    MedicationRequestPrescriptionStatus,
)


class OTPDosageInstructionSpec(BaseModel):
    sequence: int | None = None
    text: str | None = None
    additional_instruction: list[Coding] | None = None
    patient_instruction: str | None = None
    timing: Timing | None = None
    as_needed_boolean: bool = False
    as_needed_for: Coding | None = None
    site: Coding | None = None
    route: Coding | None = None
    method: Coding | None = None
    dose_and_rate: DoseAndRate | None = None
    max_dose_per_period: DoseRange | None = None


class OTPRequestedProductSpec(BaseModel):
    name: str


class OTPPrescribedMedicationSpec(EMRResource):
    __model__ = MedicationRequest

    id: UUID4
    status: MedicationRequestStatus | None
    intent: MedicationRequestIntent | None
    do_not_perform: bool
    medication: dict | None
    requested_product: OTPRequestedProductSpec | None
    dosage_instruction: list[dict]
    authored_on: datetime | None

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        mapping["requested_product"] = (
            OTPRequestedProductSpec.model_construct(name=obj.requested_product.name)
            if obj.requested_product_id
            else None
        )


class OTPMedicationPrescriptionReadSpec(EMRResource):
    __model__ = MedicationRequestPrescription

    id: UUID4
    encounter_id: UUID4
    status: MedicationRequestPrescriptionStatus | None
    name: str | None
    created_date: datetime
    modified_date: datetime

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        mapping["encounter_id"] = obj.encounter.external_id


class OTPMedicationPrescriptionRetrieveSpec(OTPMedicationPrescriptionReadSpec):
    medications: list[OTPPrescribedMedicationSpec]

    @classmethod
    def perform_extra_serialization(cls, mapping, obj, *, medications):
        super().perform_extra_serialization(mapping, obj)
        mapping["medications"] = [
            OTPPrescribedMedicationSpec.serialize(medication).to_json()
            for medication in medications.filter(
                prescription=obj,
                patient_id=obj.patient_id,
                encounter_id=obj.encounter_id,
            ).select_related("requested_product")
        ]
