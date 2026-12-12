import logging
from enum import Enum
from os import getenv

from django.conf import settings
from django.core.exceptions import FieldError, ValidationError
from django.db.models import Q
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    TypeAdapter,
    model_validator,
)

from care.emr.api.viewsets.base import EMRBaseViewSet
from config.patient_otp_authentication import (
    JWTTokenPatientAuthentication,
    OTPAuthenticatedPermission,
)

logger = logging.getLogger(__name__)
RANGE_BOUND_COUNT = 2


class OTPResourceType(str, Enum):
    diagnostic_report = "diagnostic_report"
    medication_request = "medication_request"
    medication_request_prescription = "medication_request_prescription"
    observation = "observation"


class OTPBaseViewset(EMRBaseViewSet):
    """
    Base viewset for OTP authenticated endpoints.
    """

    authentication_classes = [JWTTokenPatientAuthentication]
    permission_classes = [OTPAuthenticatedPermission]


class OTPReadFilterProperties(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    lookup_expr: str = Field(default="exact", min_length=1)
    value: JsonValue

    @model_validator(mode="after")
    def validate_lookup_value(self):
        if "__" in self.lookup_expr:
            raise ValueError("Put field paths and transforms in name")
        if self.lookup_expr == "in" and not isinstance(self.value, list):
            raise ValueError("The in lookup requires a list")
        if self.lookup_expr == "range" and (
            not isinstance(self.value, list) or len(self.value) != RANGE_BOUND_COUNT
        ):
            raise ValueError("The range lookup requires a list of two values")
        if self.lookup_expr == "isnull" and not isinstance(self.value, bool):
            raise ValueError("The isnull lookup requires a boolean")
        return self


class OTPReadFilter(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)
    properties: OTPReadFilterProperties


otp_read_filter_list = TypeAdapter(list[OTPReadFilter])


def get_otp_read_queryset(queryset, resource_type: OTPResourceType):
    """Apply optional deployment filters in addition to the mandatory patient scope."""
    if not settings.OTP_QUERYSET_ENABLED:
        return queryset.none()

    config_key = f"OTP_{resource_type.value.upper()}_FILTERS"
    config = getenv(config_key, "").strip()

    try:
        rules = otp_read_filter_list.validate_json(config) if config else []
        if not rules:
            return queryset

        predicate = Q()
        for rule in rules:
            properties = rule.properties
            lookup = f"{rule.name}__{properties.lookup_expr}"
            predicate &= Q(**{lookup: properties.value})
        return queryset.filter(predicate).distinct()
    except (FieldError, ValidationError, ValueError, TypeError, OverflowError):
        logger.error("Invalid OTP read filters in %s", config_key)
        return queryset.none()


class OTPClinicalReadScopeMixin:
    def get_queryset(self):
        queryset = (
            super()
            .get_queryset()
            .filter(
                patient__phone_number=self.request.user.phone_number,
                patient__deleted=False,
            )
            .select_related("encounter")
        )
        return get_otp_read_queryset(queryset, self.resource_type)
