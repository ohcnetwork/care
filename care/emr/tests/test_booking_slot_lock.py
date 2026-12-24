from concurrent.futures import ThreadPoolExecutor, wait
from datetime import timedelta

from django.db import close_old_connections, connections, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from model_bakery import baker
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from care.emr.api.viewsets.scheduling import lock_create_appointment
from care.emr.api.viewsets.scheduling.booking import TokenBookingViewSet
from care.emr.models.scheduling.booking import TokenBooking, TokenSlot
from care.utils.time_util import care_now


@skipUnlessDBFeature("has_select_for_update_nowait", "has_select_for_no_key_update")
class BookingSlotLockTests(TransactionTestCase):
    def setUp(self):
        self.user = baker.make("users.User", is_superuser=True)
        self.facility = baker.make("facility.Facility", created_by=self.user)
        self.resource = baker.make(
            "emr.SchedulableResource",
            facility=self.facility,
            user=self.user,
            resource_type="practitioner",
        )
        self.schedule = baker.make("emr.Schedule", resource=self.resource)

    def create_slot(self, tokens_per_slot):
        return baker.make(
            TokenSlot,
            resource=self.resource,
            availability=baker.make(
                "emr.Availability",
                schedule=self.schedule,
                tokens_per_slot=tokens_per_slot,
            ),
            start_datetime=care_now() + timedelta(hours=1),
            end_datetime=care_now() + timedelta(hours=2),
        )

    def post(self, name, external_id, data):
        client = APIClient()
        client.force_authenticate(user=self.user)
        return client.post(
            reverse(
                name,
                kwargs={
                    "facility_external_id": self.facility.external_id,
                    "external_id": external_id,
                },
            ),
            data,
            format="json",
        )

    def book(self, slot):
        patient = baker.make("emr.Patient")
        return self.post(
            "slot-create-appointment",
            slot.external_id,
            {"patient": str(patient.external_id), "note": ""},
        )

    def cancel(self, booking):
        return self.post(
            "appointments-cancel", booking.external_id, {"reason": "cancelled"}
        )

    def overlap(self, first, second):
        """Send the second request before the transaction of the first one ends."""

        def run():
            close_old_connections()
            try:
                return second().status_code
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=1) as executor:
            # Test settings do not enable ATOMIC_REQUESTS.
            with transaction.atomic():
                first_status = first().status_code
                future = executor.submit(run)
                wait([future], timeout=2)
            return first_status, future.result(timeout=10)

    def assert_allocated(self, slot, expected):
        slot.refresh_from_db()
        booked = TokenBooking.objects.filter(token_slot=slot, status="booked")
        self.assertEqual((slot.allocated, booked.count()), (expected, expected))

    def test_last_place_is_not_booked_twice(self):
        slot = self.create_slot(tokens_per_slot=1)
        responses = self.overlap(lambda: self.book(slot), lambda: self.book(slot))
        self.assert_allocated(slot, 1)
        self.assertEqual(responses, (status.HTTP_200_OK, status.HTTP_423_LOCKED))

    def test_cancel_keeps_the_count_of_a_booking_in_progress(self):
        slot = self.create_slot(tokens_per_slot=3)
        self.book(slot)
        booking = TokenBooking.objects.get(token_slot=slot)
        responses = self.overlap(lambda: self.book(slot), lambda: self.cancel(booking))
        self.assert_allocated(slot, 2)
        self.assertEqual(responses, (status.HTTP_200_OK, status.HTTP_423_LOCKED))

    def test_booking_uses_the_current_count(self):
        slot = self.create_slot(tokens_per_slot=1)
        stale_slot = TokenSlot.objects.get(pk=slot.pk)
        self.book(slot)
        with self.assertRaisesMessage(ValidationError, "Slot is already full"):
            lock_create_appointment(
                stale_slot, baker.make("emr.Patient"), self.user, ""
            )
        self.assert_allocated(slot, 1)

    def test_cancelling_twice_frees_one_place(self):
        slot = self.create_slot(tokens_per_slot=3)
        self.book(slot)
        booking = TokenBooking.objects.get(token_slot=slot)
        self.book(slot)
        self.cancel(booking)
        TokenBookingViewSet.cancel_appointment_handler(
            booking, {"reason": "cancelled"}, self.user
        )
        self.assert_allocated(slot, 1)

    def test_booking_of_a_deleted_slot_can_be_cancelled(self):
        slot = self.create_slot(tokens_per_slot=1)
        self.book(slot)
        booking = TokenBooking.objects.get(token_slot=slot)
        slot.delete()
        self.assertEqual(self.cancel(booking).status_code, status.HTTP_200_OK)
        self.assert_allocated(slot, 0)
