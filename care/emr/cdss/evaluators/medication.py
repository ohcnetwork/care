from typing import TYPE_CHECKING, Literal

from django.db.models import F

from care.emr.cdss.base import EvaluationResult, Evidence, ResourceType
from care.emr.cdss.evaluators.base import EvaluatorBase
from care.emr.models.medication_request import MedicationRequest
from care.emr.resources.medication.request.spec import MedicationRequestStatus

if TYPE_CHECKING:
    from care.emr.models.encounter import Encounter


class ActiveMedication(EvaluatorBase):
    resource_type = ResourceType.MEDICATION_REQUEST

    type: Literal["active_medication"]

    def evaluate(self, encounter: "Encounter") -> EvaluationResult:
        resource_id = (
            MedicationRequest.objects.filter(
                encounter_id=encounter.pk,
                patient_id=encounter.patient_id,
                status=MedicationRequestStatus.active,
                do_not_perform=False,
                medication__contains=self.coding.model_dump(),
            )
            .order_by(F("authored_on").desc(nulls_last=True), "-pk")
            .values_list("external_id", flat=True)
            .first()
        )
        if resource_id is None:
            return EvaluationResult(matched=False)
        return EvaluationResult(
            matched=True, evidence=(Evidence(self.resource_type, resource_id),)
        )
