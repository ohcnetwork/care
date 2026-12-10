from decimal import Decimal, InvalidOperation
from operator import eq, ge, gt, le, lt
from typing import TYPE_CHECKING, Literal

from django.db.models import F
from pydantic import Field

from care.emr.cdss.base import CodeIdentity, EvaluationResult, Evidence, ResourceType
from care.emr.cdss.evaluators.base import EvaluatorBase
from care.emr.models.observation import Observation
from care.emr.resources.observation.spec import ObservationStatus
from care.emr.resources.questionnaire.spec import QuestionType

if TYPE_CHECKING:
    from care.emr.models.encounter import Encounter


COMPARISONS = {"gt": gt, "gte": ge, "lt": lt, "lte": le, "eq": eq}


class ObservationQuantity(EvaluatorBase):
    resource_type = ResourceType.OBSERVATION

    type: Literal["observation_quantity"]
    unit: CodeIdentity
    operator: Literal["gt", "gte", "lt", "lte", "eq"]
    threshold: Decimal = Field(allow_inf_nan=False)

    def evaluate(self, encounter: "Encounter") -> EvaluationResult:
        latest = (
            Observation.objects.filter(
                encounter_id=encounter.pk,
                patient_id=encounter.patient_id,
                is_group=False,
                status__in=(ObservationStatus.final, ObservationStatus.amended),
                value_type__in=(
                    QuestionType.quantity,
                    QuestionType.integer,
                    QuestionType.decimal,
                ),
                main_code__contains=self.coding.model_dump(),
            )
            .order_by(F("effective_datetime").desc(nulls_last=True), "-pk")
            .values("external_id", "value")
            .first()
        )
        if latest is None or not isinstance(latest["value"], dict):
            return EvaluationResult(matched=False)

        measurement = latest["value"]
        unit = measurement.get("unit")
        if (
            not isinstance(unit, dict)
            or unit.get("system") != self.unit.system
            or unit.get("code") != self.unit.code
        ):
            return EvaluationResult(matched=False)

        try:
            value = Decimal(str(measurement.get("value")))
        except InvalidOperation:
            return EvaluationResult(matched=False)
        if value.is_finite() and COMPARISONS[self.operator](value, self.threshold):
            return EvaluationResult(
                matched=True,
                evidence=(Evidence(self.resource_type, latest["external_id"]),),
            )
        return EvaluationResult(matched=False)
