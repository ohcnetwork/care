from django_filters import rest_framework as filters
from drf_spectacular.utils import extend_schema
from pydantic import UUID4, BaseModel
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from care.emr.api.viewsets.base import EMRModelViewSet
from care.emr.api.viewsets.condition import ValidateEncounterMixin
from care.emr.api.viewsets.encounter_authz_base import EncounterBasedAuthorizationBase
from care.emr.models.consent import Consent
from care.emr.resources.base import PeriodSpec
from care.emr.resources.consent.spec import (
    ConsentCreateSpec,
    ConsentListSpec,
    ConsentRetrieveSpec,
    ConsentUpdateSpec,
    ConsentVerificationSpec,
    validate_period_start,
)
from care.utils.time_util import care_now


class ConsentFilters(filters.FilterSet):
    encounter = filters.UUIDFilter(field_name="encounter__external_id")


class ConsentViewSet(
    ValidateEncounterMixin,
    EncounterBasedAuthorizationBase,
    EMRModelViewSet,
):
    database_model = Consent
    pydantic_model = ConsentCreateSpec
    pydantic_read_model = ConsentListSpec
    pydantic_update_model = ConsentUpdateSpec
    pydantic_retrieve_model = ConsentRetrieveSpec
    filter_backends = (filters.DjangoFilterBackend,)
    filterset_class = ConsentFilters

    def get_queryset(self):
        self.authorize_read_encounter()
        return (
            super()
            .get_queryset()
            .filter(encounter__patient__external_id=self.kwargs["patient_external_id"])
            .select_related("encounter", "created_by", "updated_by")
        )

    def validate_data(self, instance, model_obj=None):
        super().validate_data(instance, model_obj)
        if not model_obj:
            return
        # Compare with the stored values, as an update may send only one of them
        stored_period = PeriodSpec(**model_obj.period)
        date = instance.date or model_obj.date
        period = instance.period or stored_period
        # Consents saved before this check can still be edited
        if date != model_obj.date or period != stored_period:
            validate_period_start(period, date)

    @extend_schema(request=ConsentVerificationSpec)
    @action(detail=True, methods=["POST"])
    def add_verification(self, request, *args, **kwargs):
        instance = self.get_object()
        self.authorize_update(None, instance)
        request_data = ConsentVerificationSpec(**request.data)

        request_data.verified_by = str(self.request.user.external_id)
        request_data.verification_date = care_now().isoformat()

        if request_data.verified_by in [
            verification.get("verified_by")
            for verification in instance.verification_details
        ]:
            raise ValidationError("Consent is already verified by the user")

        instance.verification_details.append(request_data.model_dump())
        instance.updated_by = self.request.user
        instance.save(
            update_fields=["verification_details", "updated_by", "modified_date"]
        )

        serialized = ConsentRetrieveSpec.serialize(instance).to_json()
        return Response(serialized)

    class VerificationRemovalSchema(BaseModel):
        verified_by: UUID4 | None = None

    @extend_schema(request=VerificationRemovalSchema)
    @action(detail=True, methods=["POST"])
    def remove_verification(self, request, *args, **kwargs):
        instance = self.get_object()
        request_data = self.VerificationRemovalSchema(**request.data)
        self.authorize_update(None, instance)
        if not request_data.verified_by:
            request_data.verified_by = str(self.request.user.external_id)
        match = None
        for verification in instance.verification_details:
            if str(verification.get("verified_by")) == str(request_data.verified_by):
                match = verification
                break

        if not match:
            raise ValidationError("Consent is not verified by the user")

        instance.verification_details.remove(match)
        instance.updated_by = self.request.user
        instance.save(
            update_fields=["verification_details", "updated_by", "modified_date"]
        )

        serialized = ConsentRetrieveSpec.serialize(instance).to_json()
        return Response(serialized)
