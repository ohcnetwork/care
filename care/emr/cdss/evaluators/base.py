from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar

from pydantic import BaseModel, ConfigDict

from care.emr.cdss.base import (
    CodeIdentity,
    EvaluationResult,
    ResourceCode,
    ResourceType,
)

if TYPE_CHECKING:
    from care.emr.models.encounter import Encounter


class EvaluatorBase(BaseModel, ABC):
    model_config = ConfigDict(extra="forbid")

    resource_type: ClassVar[ResourceType]
    coding: CodeIdentity

    def dependencies(self) -> set[ResourceCode]:
        return {ResourceCode(self.resource_type, self.coding.system, self.coding.code)}

    @abstractmethod
    def evaluate(self, encounter: "Encounter") -> EvaluationResult:
        pass
