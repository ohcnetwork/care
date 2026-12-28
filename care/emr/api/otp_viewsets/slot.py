from drf_spectacular.utils import extend_schema
from pydantic import UUID4, BaseModel
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from care.emr.api.viewsets.base import EMRBaseViewSet, EMRRetrieveMixin
from care.emr.api.viewsets.scheduling import (
    AppointmentBookingSpec,
    SlotsForDayRequestSpec,
    SlotViewSet,
)
from care.emr.api.viewsets.scheduling.booking import TokenBookingViewSet
from care.emr.models.patient import Patient
from care.emr.models.scheduling import TokenBooking, TokenSlot
from care.emr.resources.scheduling.slot.spec import (
    BookingStatusChoices,
    TokenBookingOTPReadSpec,
    TokenSlotBaseSpec,
)
from care.utils.shortcuts import get_object_or_404
from config.patient_otp_authentication import (
    JWTTokenPatientAuthentication,
    OTPAuthenticatedPermission,
)


class SlotsForDayRequestSpec(SlotsForDayRequestSpec):
    facility: UUID4


class CancelAppointmentSpec(BaseModel):
    patient: UUID4
    appointment: UUID4


class OTPSlotViewSet(EMRRetrieveMixin, EMRBaseViewSet):
    authentication_classes = [JWTTokenPatientAuthentication]
    permission_classes = [OTPAuthenticatedPermission]
    database_model = TokenSlot
    pydantic_read_model = TokenSlotBaseSpec

    def get_queryset(self):
        return TokenSlot.objects.filter(
            availability__schedule__is_public=True,
        )

    @extend_schema(
        request=SlotsForDayRequestSpec,
    )
    @action(detail=False, methods=["POST"])
    def get_slots_for_day(self, request, *args, **kwargs):
        request_data = SlotsForDayRequestSpec(**request.data)
        return SlotViewSet.get_slots_for_day_handler(
            request_data.facility, request.data, is_public=True
        )

    @extend_schema(
        request=AppointmentBookingSpec,
    )
    @action(detail=True, methods=["POST"])
    def create_appointment(self, request, *args, **kwargs):
        request_data = AppointmentBookingSpec(**request.data)
        if not Patient.objects.filter(
            external_id=request_data.patient, phone_number=request.user.phone_number
        ).exists():
            raise ValidationError("Patient not allowed")
        appointment = SlotViewSet.create_appointment_handler(
            self.get_object(), request.data, None
        )
        return Response(TokenBookingOTPReadSpec.serialize(appointment).to_json())

    @extend_schema(
        request=CancelAppointmentSpec,
    )
    @action(detail=False, methods=["POST"])
    def cancel_appointment(self, request, *args, **kwargs):
        request_data = CancelAppointmentSpec(**request.data)
        patient = get_object_or_404(
            Patient,
            external_id=request_data.patient,
            phone_number=request.user.phone_number,
        )
        token_booking = get_object_or_404(
            TokenBooking, external_id=request_data.appointment, patient=patient
        )
        appointment = TokenBookingViewSet.cancel_appointment_handler(
            token_booking, {"reason": BookingStatusChoices.cancelled}, None
        )
        return Response(TokenBookingOTPReadSpec.serialize(appointment).to_json())

    @action(detail=False, methods=["GET"])
    def get_appointments(self, request, *args, **kwargs):
        appointments = TokenBooking.objects.filter(
            patient__phone_number=request.user.phone_number, patient__deleted=False
        ).select_related("associated_encounter", "token_slot__resource")
        return Response(
            {
                "results": [
                    TokenBookingOTPReadSpec.serialize(obj).to_json()
                    for obj in appointments
                ]
            }
        )
