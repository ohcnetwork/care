from pydantic import UUID4

from care.emr.models.encounter import Encounter
from care.emr.resources.base import EMRResource


class OTPEncounterBaseSpec(EMRResource):
    __model__ = Encounter

    id: UUID4
    status: str | None
    period: dict[str, str | None]
    priority: str | None

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        mapping["period"] = {
            key: value for key, value in obj.period.items() if key in ("start", "end")
        }
