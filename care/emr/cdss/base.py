from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints


class ResourceType(StrEnum):
    MEDICATION_REQUEST = "medication_request"
    OBSERVATION = "observation"


class CodeIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    code: Annotated[str, StringConstraints(min_length=1, max_length=255)]


@dataclass(frozen=True)
class ResourceCode:
    resource_type: ResourceType
    system: str
    code: str


@dataclass(frozen=True)
class Evidence:
    resource_type: ResourceType
    resource_id: UUID


@dataclass(frozen=True)
class EvaluationResult:
    matched: bool
    evidence: tuple[Evidence, ...] = ()
