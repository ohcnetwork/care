from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from care.emr.cdss.base import EvaluationResult, ResourceCode
from care.emr.cdss.evaluators.medication import ActiveMedication
from care.emr.cdss.evaluators.observation import ObservationQuantity

if TYPE_CHECKING:
    from care.emr.models.encounter import Encounter


class ConditionGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conditions: list[Condition] = Field(min_length=1)

    def dependencies(self) -> set[ResourceCode]:
        return set().union(*(child.dependencies() for child in self.conditions))


class AllConditions(ConditionGroup):
    type: Literal["and"]

    def evaluate(self, encounter: Encounter) -> EvaluationResult:
        evidence = []
        for child in self.conditions:
            result = child.evaluate(encounter)
            if not result.matched:
                return EvaluationResult(matched=False)
            evidence.extend(result.evidence)
        return EvaluationResult(matched=True, evidence=tuple(dict.fromkeys(evidence)))


class AnyConditions(ConditionGroup):
    type: Literal["or"]

    def evaluate(self, encounter: Encounter) -> EvaluationResult:
        for child in self.conditions:
            result = child.evaluate(encounter)
            if result.matched:
                return result
        return EvaluationResult(matched=False)


type Condition = Annotated[
    AllConditions | AnyConditions | ObservationQuantity | ActiveMedication,
    Field(discriminator="type"),
]


class RuleExpression(RootModel[Condition]):
    def dependencies(self) -> set[ResourceCode]:
        return self.root.dependencies()

    def evaluate(self, encounter: Encounter) -> EvaluationResult:
        return self.root.evaluate(encounter)
