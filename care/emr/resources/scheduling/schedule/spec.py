import datetime
from datetime import UTC
from enum import Enum

from django.conf import settings
from django.db.models import Q, Sum
from django.utils import timezone
from pydantic import UUID4, Field, field_validator, model_validator
from pydantic.experimental.missing_sentinel import MISSING
from rest_framework.exceptions import ValidationError

from care.emr.extensions.base import ExtensionResource
from care.emr.extensions.validator import (
    ExtensionListRenderer,
    ExtensionRetrieveRenderer,
    ExtensionValidator,
)
from care.emr.models.organization import FacilityOrganization, FacilityOrganizationUser
from care.emr.models.scheduling.booking import TokenSlot
from care.emr.models.scheduling.schedule import Availability, Schedule
from care.emr.resources.base import EMRResource
from care.emr.resources.charge_item_definition.spec import ChargeItemDefinitionReadSpec
from care.emr.resources.encounter.care_team import EncounterCareTeamMemberSpec
from care.emr.resources.encounter.constants import ClassChoices
from care.emr.resources.facility_organization.spec import FacilityOrganizationReadSpec
from care.emr.resources.referral.common import (
    deserialize_care_team,
    serialize_care_team,
)
from care.facility.models import Facility
from care.utils.time_util import care_now


class SlotTypeOptions(str, Enum):
    open = "open"
    appointment = "appointment"
    closed = "closed"


class SchedulableResourceTypeOptions(str, Enum):
    practitioner = "practitioner"
    location = "location"
    healthcare_service = "healthcare_service"


class AvailabilityDateTimeSpec(EMRResource):
    day_of_week: int = Field(le=6)
    start_time: datetime.time
    end_time: datetime.time


class AvailabilityBaseSpec(EMRResource):
    __model__ = Availability
    __exclude__ = ["schedule"]

    id: UUID4 | None = None

    # TODO Check if Availability Types are coinciding at any point


class AvailabilityForScheduleSpec(AvailabilityBaseSpec):
    name: str
    slot_type: SlotTypeOptions
    slot_size_in_minutes: int | None = Field(ge=1)
    tokens_per_slot: int | None = Field(ge=1)
    create_tokens: bool = False
    reason: str = ""
    availability: list[AvailabilityDateTimeSpec]

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, availabilities: list[AvailabilityDateTimeSpec]):
        if has_overlapping_availability(availabilities):
            raise ValueError("Availability time ranges are overlapping")
        for availability in availabilities:
            if availability.start_time >= availability.end_time:
                raise ValueError("Start time must be earlier than end time")
        return availabilities

    @model_validator(mode="after")
    def validate_for_slot_type(self):
        if self.slot_type == "appointment":
            if not self.slot_size_in_minutes:
                raise ValueError(
                    "Slot size in minutes is required for appointment slots"
                )
            if not self.tokens_per_slot:
                raise ValueError("Tokens per slot is required for appointment slots")

            for availability in self.availability:
                start_time = datetime.datetime.combine(
                    datetime.datetime.now(tz=UTC).date(), availability.start_time
                )
                end_time = datetime.datetime.combine(
                    datetime.datetime.now(tz=UTC).date(), availability.end_time
                )
                availability_duration_in_seconds = (
                    end_time - start_time
                ).total_seconds()
                slot_size_in_seconds = self.slot_size_in_minutes * 60
                total_slots = availability_duration_in_seconds / slot_size_in_seconds
                if total_slots > settings.MAX_SLOTS_PER_AVAILABILITY:
                    error_message = f"Too many slots per availability. Maximum allowed is {settings.MAX_SLOTS_PER_AVAILABILITY} slots per availability session."
                    raise ValueError(error_message)
                if availability_duration_in_seconds % slot_size_in_seconds != 0:
                    raise ValueError(
                        "Availability duration must be a multiple of slot size in minutes"
                    )
        else:
            self.slot_size_in_minutes = None
            self.tokens_per_slot = None
        return self


class AvailabilityCreateSpec(AvailabilityForScheduleSpec):
    schedule: UUID4

    @model_validator(mode="after")
    def check_for_overlaps(self):
        availabilities = Availability.objects.filter(
            schedule__external_id=self.schedule
        )
        all_availabilities = [*self.availability]
        for availability in availabilities:
            all_availabilities.extend(
                [
                    AvailabilityDateTimeSpec(
                        day_of_week=availability["day_of_week"],
                        start_time=availability["start_time"],
                        end_time=availability["end_time"],
                    )
                    for availability in availability.availability
                ]
            )
        if has_overlapping_availability(all_availabilities):
            raise ValueError("Availability time ranges are overlapping")
        return self


class ScheduleBaseSpec(EMRResource):
    __model__ = Schedule
    __exclude__ = ["resource", "facility"]
    ___extension_resource_type__ = ExtensionResource.schedule

    id: UUID4 | None = None
    is_public: bool
    encounter_type: ClassChoices | None = None
    questionnaire_id: str | None = None


class ScheduleWriteSpec(ExtensionValidator, ScheduleBaseSpec):
    __exclude__ = [*ScheduleBaseSpec.__exclude__, "organizations", "care_team"]

    organizations: list[UUID4] = Field(default_factory=list)
    care_team: list[EncounterCareTeamMemberSpec] = Field(default_factory=list)
    encounter_type: ClassChoices | None | MISSING = MISSING
    questionnaire_id: str | None | MISSING = MISSING

    def perform_extra_deserialization(self, is_update, obj):
        facility_id = obj.resource.facility_id if is_update else obj.facility.id
        if "organizations" in self.model_fields_set:
            organizations = list(
                FacilityOrganization.objects.filter(
                    external_id__in=self.organizations, facility_id=facility_id
                ).values_list("id", flat=True)
            )
            if len(organizations) != len(set(self.organizations)):
                raise ValidationError(
                    "Organizations must belong to the schedule facility"
                )
            obj.organizations = organizations
        if "care_team" in self.model_fields_set:
            care_team = deserialize_care_team(self.care_team)
            user_ids = {member["user_id"] for member in care_team}
            facility_users = set(
                FacilityOrganizationUser.objects.filter(
                    organization__facility_id=facility_id,
                    organization__deleted=False,
                    user_id__in=user_ids,
                ).values_list("user_id", flat=True)
            )
            if user_ids != facility_users:
                raise ValidationError(
                    "Care team members must belong to the schedule facility"
                )
            obj.care_team = care_team


class ScheduleCreateSpec(ScheduleWriteSpec):
    facility: UUID4
    name: str
    valid_from: datetime.datetime
    valid_to: datetime.datetime
    availabilities: list[AvailabilityForScheduleSpec]
    resource_type: SchedulableResourceTypeOptions
    resource_id: UUID4

    @field_validator("valid_from", "valid_to")
    @classmethod
    def validate_dates(cls, value):
        date = (
            timezone.localtime(value).date()
            if timezone.is_aware(value)
            else value.date()
        )
        if date < timezone.localdate(care_now()):
            raise ValueError("Date cannot be before the current date")
        return value

    @model_validator(mode="after")
    def validate_period(self):
        if self.valid_from > self.valid_to:
            raise ValueError("Valid from cannot be greater than valid to")
        return self

    @field_validator("availabilities")
    @classmethod
    def validate_availabilities_not_overlapping(
        cls, availabilities: list[AvailabilityForScheduleSpec]
    ):
        all_availabilities = []
        for availability in availabilities:
            all_availabilities.extend(availability.availability)
        if has_overlapping_availability(all_availabilities):
            raise ValueError("Availability time ranges are overlapping")
        return availabilities

    def perform_extra_deserialization(self, is_update, obj):
        obj.facility = Facility.objects.get(external_id=self.facility)
        obj._resource_id = self.resource_id  # noqa SLF001
        obj._resource_type = self.resource_type  # noqa SLF001
        obj.availabilities = self.availabilities
        super().perform_extra_deserialization(is_update, obj)


class ScheduleUpdateSpec(ScheduleWriteSpec):
    name: str
    valid_from: datetime.datetime
    valid_to: datetime.datetime

    @model_validator(mode="after")
    def validate_period(self):
        if (self.valid_from.tzinfo is None) != (self.valid_to.tzinfo is None):
            raise ValueError(
                "Valid from and valid to must both include or omit timezone information"
            )
        if self.valid_from > self.valid_to:
            raise ValueError("Valid from cannot be greater than valid to")
        return self

    def perform_extra_deserialization(self, is_update, obj):
        old_instance = Schedule.objects.get(id=obj.id)

        def _validity_date(value):
            if timezone.is_naive(value):
                return value.date()
            return timezone.localtime(value).date()

        old_from = _validity_date(old_instance.valid_from)
        old_to = _validity_date(old_instance.valid_to)
        new_from = _validity_date(self.valid_from)
        new_to = _validity_date(self.valid_to)

        allocated_slots = TokenSlot.objects.filter(
            resource=old_instance.resource,
            availability__schedule__id=obj.id,
        )

        # Get sum of allocated tokens in old date range
        old_allocated_sum = (
            allocated_slots.filter(
                start_datetime__date__gte=old_from,
                start_datetime__date__lte=old_to,
            ).aggregate(total=Sum("allocated"))["total"]
            or 0
        )

        # Get sum of allocated tokens in new validity range
        new_allocated_sum = (
            allocated_slots.filter(
                start_datetime__date__gte=new_from,
                start_datetime__date__lte=new_to,
            ).aggregate(total=Sum("allocated"))["total"]
            or 0
        )

        if old_allocated_sum != new_allocated_sum:
            msg = (
                "Cannot modify schedule validity as it would exclude some allocated slots. "
                f"Old range has {old_allocated_sum} allocated slots while new range has {new_allocated_sum} allocated slots."
            )
            raise ValidationError(msg)

        # Equal totals can still hide different slot sets: a booking on a
        # boundary day of the old range may fall outside the new range while
        # another booking inside the new range offsets the count.
        orphaned_allocated = (
            allocated_slots.filter(
                start_datetime__date__gte=old_from,
                start_datetime__date__lte=old_to,
            )
            .filter(
                Q(start_datetime__date__lt=new_from)
                | Q(start_datetime__date__gt=new_to)
            )
            .aggregate(total=Sum("allocated"))["total"]
            or 0
        )

        if orphaned_allocated:
            msg = (
                "Cannot modify schedule validity as it would orphan "
                f"{orphaned_allocated} allocated slot(s) outside the new validity range."
            )
            raise ValidationError(msg)
        super().perform_extra_deserialization(is_update, obj)


def serialize_schedule_metadata(obj):
    organizations = FacilityOrganization.objects.filter(id__in=obj.organizations)
    return {
        "organizations": [
            FacilityOrganizationReadSpec.serialize(organization).to_json()
            for organization in organizations
        ],
        "care_team": serialize_care_team(obj.care_team),
        "encounter_type": obj.encounter_type,
        "questionnaire_id": obj.questionnaire_id,
    }


class ScheduleReadSpec(ExtensionListRenderer, ScheduleBaseSpec):
    name: str
    valid_from: datetime.datetime
    valid_to: datetime.datetime
    availabilities: list = []
    resource_type: SchedulableResourceTypeOptions
    charge_item_definition: dict | None = None
    revisit_allowed_days: int | None = None
    revisit_charge_item_definition: dict | None = None
    created_by: dict = {}
    updated_by: dict = {}

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        mapping["id"] = obj.external_id

        cls.serialize_audit_users(mapping, obj)

        mapping["availabilities"] = [
            AvailabilityForScheduleSpec.serialize(o)
            for o in Availability.objects.filter(schedule=obj)
        ]
        mapping["charge_item_definition"] = (
            ChargeItemDefinitionReadSpec.serialize(obj.charge_item_definition)
            if obj.charge_item_definition
            else None
        )
        mapping["revisit_charge_item_definition"] = (
            ChargeItemDefinitionReadSpec.serialize(obj.revisit_charge_item_definition)
            if obj.revisit_charge_item_definition
            else None
        )


class ScheduleRetrieveSpec(ExtensionRetrieveRenderer, ScheduleReadSpec):
    organizations: list[dict] = Field(default_factory=list)
    care_team: list[dict] = Field(default_factory=list)

    @classmethod
    def perform_extra_serialization(cls, mapping, obj):
        super().perform_extra_serialization(mapping, obj)
        mapping.update(serialize_schedule_metadata(obj))


def has_overlapping_availability(availabilities: list[AvailabilityDateTimeSpec]):
    for i in range(len(availabilities)):
        for j in range(i + 1, len(availabilities)):
            # Skip checking for overlap if it's not the same day of week
            if availabilities[i].day_of_week != availabilities[j].day_of_week:
                continue
            # Check if time ranges overlap
            if (
                availabilities[i].start_time <= availabilities[j].end_time
                and availabilities[j].start_time <= availabilities[i].end_time
            ):
                return True
    return False
