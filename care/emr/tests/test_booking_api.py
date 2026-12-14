from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache.backends.locmem import LocMemCache
from django.test.utils import ignore_warnings, override_settings
from django.urls import reverse
from django.utils import timezone

from care.emr.models import (
    Availability,
    AvailabilityException,
    SchedulableResource,
    Schedule,
    TokenBooking,
    TokenSlot,
)
from care.emr.models.action import Action
from care.emr.models.scheduling.token import Token, TokenCategory, TokenQueue
from care.emr.resources.encounter.constants import ClassChoices, StatusChoices
from care.emr.resources.scheduling.schedule.spec import (
    SchedulableResourceTypeOptions,
    SlotTypeOptions,
)
from care.emr.resources.scheduling.slot.spec import (
    CANCELLED_STATUS_CHOICES,
    BookingStatusChoices,
)
from care.security.permissions.schedule import SchedulePermissions
from care.utils.tests.base import CareAPITestBase
from config.patient_otp_authentication import PatientOtpObject


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestBookingViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        action_cache = patch(
            "care.emr.models.action.cache", LocMemCache(str(uuid4()), {})
        )
        action_cache.start()
        self.addCleanup(action_cache.stop)
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.patient = self.create_patient()
        self.resource = self.create_resource(user=self.user, facility=self.facility)
        self.schedule = self.create_schedule(resource=self.resource)
        self.availability = self.create_availability(schedule=self.schedule)
        self.slot = self.create_slot(
            resource=self.resource, availability=self.availability
        )
        self.client.force_authenticate(user=self.user)

        self.base_url = reverse(
            "appointments-list",
            kwargs={"facility_external_id": self.facility.external_id},
        )

    def _get_booking_url(self, booking_id):
        """Helper to get the detail URL for a specific booking."""
        return reverse(
            "appointments-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking_id,
            },
        )

    def create_booking(self, **kwargs):
        data = {
            "token_slot": self.slot,
            "patient": self.patient,
            "booked_by": self.user,
            "status": BookingStatusChoices.booked.value,
        }
        data.update(kwargs)
        if data["status"] not in CANCELLED_STATUS_CHOICES:
            slot = data["token_slot"]
            slot.allocated += 1
            slot.save()
        return TokenBooking.objects.create(**data)

    def create_slot(self, **kwargs):
        data = {
            "resource": self.resource,
            "availability": self.availability,
            "start_datetime": datetime.now(UTC) + timedelta(minutes=30),
            "end_datetime": datetime.now(UTC) + timedelta(minutes=60),
            "allocated": 0,
        }
        data.update(kwargs)
        return TokenSlot.objects.create(**data)

    def create_resource(self, **kwargs):
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "user": self.user,
            "facility": self.facility,
        }
        data.update(kwargs)
        return SchedulableResource.objects.create(**data)

    def create_schedule(self, **kwargs):
        data = {
            "resource": self.resource,
            "name": "Test Schedule",
            "valid_from": datetime.now(UTC) - timedelta(days=30),
            "valid_to": datetime.now(UTC) + timedelta(days=30),
            "is_public": True,
        }
        data.update(kwargs)
        return Schedule.objects.create(**data)

    def create_availability(self, **kwargs):
        data = {
            "schedule": self.schedule,
            "name": "Test Availability",
            "slot_type": SlotTypeOptions.appointment.value,
            "slot_size_in_minutes": 120,
            "tokens_per_slot": 30,
            "create_tokens": False,
            "reason": "",
            "availability": [
                {"day_of_week": 0, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 1, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 2, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 3, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 4, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 5, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 6, "start_time": "09:00:00", "end_time": "13:00:00"},
            ],
        }
        data.update(kwargs)
        return Availability.objects.create(**data)

    def create_action_configuration(self, message="Welcome", **kwargs):
        return Action.objects.create(
            **(
                {
                    "name": "Appointment notification",
                    "action_context": "APPOINTMENT",
                    "performable": True,
                    "actions": [
                        {
                            "condition": "True",
                            "instructions": [
                                {
                                    "slug": "show_message",
                                    "context": "self",
                                    "params": {"message": message},
                                }
                            ],
                        }
                    ],
                }
                | kwargs
            )
        )

    def execute_action_url(self, booking):
        return reverse(
            "appointments-execute-action",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )

    def test_execute_action_resolves_booking_patient_fields(self):
        role = self.create_role_with_permissions(
            [SchedulePermissions.can_write_booking.name]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        booking = self.create_booking()
        action = self.create_action_configuration("{{'Hello ' + patient['name']}}")
        response = self.client.post(
            self.execute_action_url(booking),
            {"action": str(action.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data,
            [
                {
                    "slug": "show_message",
                    "instruction_type": "NOTIFY",
                    "results": {"message": f"Hello {self.patient.name}"},
                }
            ],
        )

    def test_execute_action_requires_booking_write_permission(self):
        role = self.create_role_with_permissions(
            [SchedulePermissions.can_list_booking.name]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        booking = self.create_booking()
        action = self.create_action_configuration()
        response = self.client.post(
            self.execute_action_url(booking),
            {"action": str(action.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.assertIn("update bookings", str(response.data))

    def test_execute_action_rejects_nonperformable_wrong_context_and_unknown_actions(
        self,
    ):
        self.client.force_authenticate(self.create_super_user())
        booking = self.create_booking()
        unavailable = self.create_action_configuration(performable=False)
        patient_action = self.create_action_configuration(action_context="PATIENT")
        for action_id in (unavailable.external_id, patient_action.external_id, uuid4()):
            with self.subTest(action_id=action_id):
                response = self.client.post(
                    self.execute_action_url(booking),
                    {"action": str(action_id)},
                    format="json",
                )
                self.assertEqual(response.status_code, 404, response.data)

    def test_appointment_creation_runs_only_instance_and_matching_facility_actions(
        self,
    ):
        role = self.create_role_with_permissions(
            [SchedulePermissions.can_write_booking.name]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        self.create_action_configuration("Instance notification")
        self.create_action_configuration(
            "Facility notification", facility=self.facility
        )
        self.create_action_configuration(
            "Other facility", facility=self.create_facility(user=self.user)
        )
        self.create_action_configuration("Other context", action_context="PATIENT")
        response = self.client.post(
            reverse(
                "slot-create-appointment",
                kwargs={
                    "facility_external_id": self.facility.external_id,
                    "external_id": self.slot.external_id,
                },
            ),
            {"patient": str(self.patient.external_id), "note": "Action evaluation"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [actions[0]["results"]["message"] for actions in response.data["_actions"]],
            ["Instance notification", "Facility notification"],
        )
        booking = TokenBooking.objects.get(external_id=response.data["id"])
        self.assertEqual(booking.patient, self.patient)
        self.assertEqual(booking.token_slot, self.slot)
        self.slot.refresh_from_db()
        self.assertEqual(self.slot.allocated, 1)

    def test_list_booking_with_permissions(self):
        """Users with can_list_user_booking permission can list bookings."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_ids": self.user.external_id,
            },
        )
        self.assertEqual(response.status_code, 200)

    def test_list_booking_with_multiple_organizations(self):
        """Appointments from all selected organizations should be returned."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)

        # Give the requesting user access to the first organization.
        self.attach_role_facility_organization_user(
            self.organization, self.user, role
        )

        # Create a second organization in the same facility.
        organization_2 = self.create_facility_organization(
            facility=self.facility
        )
        self.attach_role_facility_organization_user(
            organization_2, self.user, role
        )

        # Create a second practitioner and associate them with organization 2.
        practitioner_2 = self.create_user()
        self.attach_role_facility_organization_user(
            organization_2, practitioner_2, role
        )

        resource_2 = self.create_resource(user=practitioner_2)

        # Create a schedule and appointment for the second practitioner.
        schedule_2 = self.create_schedule(resource=resource_2)
        availability_2 = self.create_availability(schedule=schedule_2)
        slot_2 = self.create_slot(
            resource=resource_2,
            availability=availability_2,
        )

        # Create one appointment for each organization.
        booking_1 = self.create_booking()
        booking_2 = self.create_booking(token_slot=slot_2)

        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "organization_ids": (
                    f"{self.organization.external_id},"
                    f"{organization_2.external_id}"
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        returned_ids = {
            str(booking["id"]) for booking in response.data["results"]
        }

        self.assertIn(str(booking_1.external_id), returned_ids)
        self.assertIn(str(booking_2.external_id), returned_ids)
        self.assertEqual(len(returned_ids), 2)

    def test_list_booking_without_permissions(self):
        """Users without can_list_user_booking permission cannot list bookings."""
        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_ids": self.user.external_id,
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_list_booking_filtered_by_non_schedulable_user(self):
        """Users can list bookings filtered by non-schedulable user resource, but it'd be empty queryset."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        non_schedulable_user = self.create_user()
        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_ids": non_schedulable_user.external_id,
            },
        )
        self.assertContains(
            response, "Schedule User is not part of the facility", status_code=400
        )

    def test_retrieve_booking_with_permissions(self):
        """Users with can_list_user_booking permission can retrieve bookings."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        response = self.client.get(self._get_booking_url(booking.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(
            response.data["token_slot"]["availability"]["schedule"]["encounter_type"]
        )

    def test_retrieve_booking_includes_current_schedule_metadata(self):
        role = self.create_role_with_permissions(
            [SchedulePermissions.can_list_booking.name]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        care_team_role = {"code": "TREATING_DOCTOR", "system": "local"}
        self.schedule.organizations = [self.organization.id]
        self.schedule.care_team = [{"user_id": self.user.id, "role": care_team_role}]
        self.schedule.save(update_fields=["organizations", "care_team"])
        booking = self.create_booking()

        for encounter_type, questionnaire_id in (
            (ClassChoices.amb.value, str(uuid4())),
            (ClassChoices.imp.value, "allergy_intolerance"),
            (None, None),
        ):
            with self.subTest(
                encounter_type=encounter_type, questionnaire_id=questionnaire_id
            ):
                self.schedule.encounter_type = encounter_type
                self.schedule.questionnaire_id = questionnaire_id
                self.schedule.save(update_fields=["encounter_type", "questionnaire_id"])
                response = self.client.get(self._get_booking_url(booking.external_id))
                self.assertEqual(response.status_code, 200, response.data)
                schedule = response.data["token_slot"]["availability"]["schedule"]
                self.assertEqual(schedule["encounter_type"], encounter_type)
                self.assertEqual(schedule["questionnaire_id"], questionnaire_id)
                self.assertEqual(
                    [organization["id"] for organization in schedule["organizations"]],
                    [str(self.organization.external_id)],
                )
                self.assertEqual(len(schedule["care_team"]), 1)
                self.assertEqual(
                    schedule["care_team"][0]["member"]["id"],
                    str(self.user.external_id),
                )
                self.assertEqual(schedule["care_team"][0]["role"], care_team_role)

    def test_retrieve_booking_without_permissions(self):
        """Users without can_list_user_booking permission cannot retrieve bookings."""
        booking = self.create_booking()
        response = self.client.get(self._get_booking_url(booking.external_id))
        self.assertEqual(response.status_code, 403)

    def test_update_with_permissions(self):
        """Users with can_write_user_booking permission can update bookings."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        update_data = {
            "status": BookingStatusChoices.checked_in.value,
            "note": "Booking updated to checked-in",
        }
        response = self.client.put(
            self._get_booking_url(booking.external_id), update_data, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], BookingStatusChoices.checked_in.value)

    def test_update_without_permissions(self):
        """Users without can_write_user_booking permission cannot update bookings."""
        permissions = [
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

    def test_cancel_booking_via_update(self):
        """Users cannot cancel bookings via update."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        update_data = {
            "status": BookingStatusChoices.cancelled.value,
            "note": "Cancelled via update",
        }
        response = self.client.put(
            self._get_booking_url(booking.external_id), update_data, format="json"
        )
        self.assertContains(
            response,
            status_code=400,
            text="Cannot cancel a booking. Use the cancel endpoint",
        )

    def test_cancel_booking_with_permission(self):
        """Users with proper permissions can cancel bookings via the cancel endpoint."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        tokens_allocated_before = booking.token_slot.allocated

        cancel_url = reverse(
            "appointments-cancel",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {"reason": BookingStatusChoices.cancelled.value}
        response = self.client.post(cancel_url, data, format="json")
        self.assertEqual(response.status_code, 200)

        booking.token_slot.refresh_from_db()
        tokens_allocated_after = booking.token_slot.allocated
        self.assertEqual(tokens_allocated_before - 1, tokens_allocated_after)

    def test_cancel_booking_without_permission(self):
        """Users without proper permissions cannot cancel bookings via the cancel endpoint."""
        permissions = [
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        cancel_url = reverse(
            "appointments-cancel",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {"reason": BookingStatusChoices.cancelled.value}
        response = self.client.post(cancel_url, data, format="json")
        self.assertContains(
            response,
            status_code=403,
            text="You do not have permission to update bookings",
        )

    def test_cancel_booking_in_consultation_status(self):
        """Users cannot cancel a appointment which is in In-consultation status"""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking(status=BookingStatusChoices.in_consultation.value)
        cancel_url = reverse(
            "appointments-cancel",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {"reason": BookingStatusChoices.cancelled.value}
        response = self.client.post(cancel_url, data, format="json")
        self.assertContains(
            response,
            status_code=400,
            text="You cannot cancel an appointment In-Consultation",
        )

    def test_cancel_cancelled_booking(self):
        """Users can cancel bookings to another cancelled status even if already cancelled. However, tokens allocated on slot won't be changed."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        cancel_url = reverse(
            "appointments-cancel",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )

        data = {"reason": BookingStatusChoices.cancelled.value}
        response = self.client.post(cancel_url, data, format="json")
        self.assertEqual(response.status_code, 200)

        booking.token_slot.refresh_from_db()
        tokens_allocated_before = booking.token_slot.allocated

        data = {"reason": BookingStatusChoices.entered_in_error.value}
        response = self.client.post(cancel_url, data, format="json")
        self.assertEqual(response.status_code, 200)

        booking.token_slot.refresh_from_db()
        tokens_allocated_after = booking.token_slot.allocated
        self.assertEqual(tokens_allocated_before, tokens_allocated_after)

    def test_reschedule_booking_with_permission(self):
        """Users with proper permissions can reschedule bookings via the re-schedule endpoint."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
            SchedulePermissions.can_reschedule_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        new_slot = self.create_slot()
        old_note = "old note"
        new_note = "new note"
        booking = self.create_booking(note=old_note)
        reschedule_url = reverse(
            "appointments-reschedule",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {
            "new_slot": new_slot.external_id,
            "new_booking_note": new_note,
            "previous_booking_note": old_note,
        }
        response = self.client.post(reschedule_url, data, format="json")
        self.assertEqual(response.status_code, 200)

        booking.refresh_from_db()
        self.assertEqual(booking.note, old_note)
        self.assertEqual(response.data["note"], new_note)

    def test_reschedule_booking_without_permission(self):
        """Users without proper permissions cannot reschedule bookings via the re-schedule endpoint."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        new_slot = self.create_slot()
        booking = self.create_booking()
        reschedule_url = reverse(
            "appointments-reschedule",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {
            "new_slot": new_slot.external_id,
            "new_booking_note": "note",
        }
        response = self.client.post(reschedule_url, data, format="json")
        self.assertContains(
            response,
            status_code=403,
            text="You do not have permission to reschedule appointments",
        )

    def test_reschedule_booking_to_another_user_resource_of_same_facility(self):
        """Users can reschedule bookings via the re-schedule endpoint with another user resource of same facility."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
            SchedulePermissions.can_reschedule_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        new_user = self.create_user()
        new_resource = self.create_resource(user=new_user, facility=self.facility)
        new_slot = self.create_slot(resource=new_resource)
        booking = self.create_booking()
        reschedule_url = reverse(
            "appointments-reschedule",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {
            "new_slot": new_slot.external_id,
            "new_booking_note": "note",
        }
        response = self.client.post(reschedule_url, data, format="json")
        self.assertEqual(response.status_code, 200)

    def test_reschedule_booking_to_another_user_resource_of_another_facility(self):
        """Users cannot reschedule bookings via the re-schedule endpoint with another user resource of different facility."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
            SchedulePermissions.can_reschedule_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        new_user = self.create_user()
        new_facility = self.create_facility(user=self.user)
        new_resource = self.create_resource(user=new_user, facility=new_facility)
        new_slot = self.create_slot(resource=new_resource)
        booking = self.create_booking()
        reschedule_url = reverse(
            "appointments-reschedule",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {
            "new_slot": new_slot.external_id,
            "new_booking_note": "note",
        }
        response = self.client.post(reschedule_url, data, format="json")
        self.assertEqual(response.status_code, 404)

    def test_reschedule_booking_with_slot_in_past(self):
        """Users cannot reschedule bookings to slots that are in the past."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
            SchedulePermissions.can_reschedule_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        new_slot = self.create_slot(
            start_datetime=datetime.now(UTC) - timedelta(minutes=30),
            end_datetime=datetime.now(UTC) - timedelta(minutes=15),
        )
        booking = self.create_booking()
        reschedule_url = reverse(
            "appointments-reschedule",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking.external_id,
            },
        )
        data = {
            "new_slot": new_slot.external_id,
            "new_booking_note": "note",
        }
        response = self.client.post(reschedule_url, data, format="json")
        self.assertContains(
            response,
            status_code=400,
            text="Slot is already past",
        )

    def test_list_available_users(self):
        """Users can list available schedulable users and ensure deleted users are not listed"""
        deleted_user = self.create_user()
        self.create_resource(user=deleted_user)
        deleted_user.deleted = True
        deleted_user.save()

        available_users_url = reverse(
            "appointments-available-users",
            kwargs={"facility_external_id": self.facility.external_id},
        )
        response = self.client.get(available_users_url)
        self.assertContains(response, self.user.external_id)
        self.assertNotContains(response, deleted_user.external_id)

    def test_list_booking_for_user_with_schedules_in_multiple_facilities(self):
        """Appointments for a user with schedules in multiple facilities are filtered correctly."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        # Create 2nd facility, organization, resource and role
        facility_2 = self.create_facility(user=self.user)
        organization_2 = self.create_facility_organization(facility=facility_2)
        resource_2 = self.create_resource(user=self.user, facility=facility_2)
        self.attach_role_facility_organization_user(organization_2, self.user, role)

        # Create the first schedule
        schedule_1 = self.create_schedule(
            resource=self.resource,
            name="Schedule in Facility 1",
        )

        # Create the second schedule
        schedule_2 = self.create_schedule(
            resource=resource_2,
            name="Schedule in Facility 2",
        )

        # Create availability for first schedule
        availability_1 = self.create_availability(
            schedule=schedule_1,
            name="Availability in Facility 1",
        )

        # Create availability for 2nd schedule
        availability_2 = self.create_availability(
            schedule=schedule_2,
            name="Availability in Facility 2",
        )

        # Create a booking for the first schedule
        self.create_booking(
            token_slot=self.create_slot(
                resource=self.resource,
                availability=availability_1,
            ),
        )

        # Create a booking for the second schedule
        self.create_booking(
            token_slot=self.create_slot(
                resource=resource_2,
                availability=availability_2,
            ),
        )

        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_ids": self.user.external_id,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        url = reverse(
            "appointments-list",
            kwargs={"facility_external_id": facility_2.external_id},
        )
        response = self.client.get(
            url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_ids": self.user.external_id,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestSlotViewSetAppointmentApi(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.patient = self.create_patient()
        self.resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=self.user,
            facility=self.facility,
        )
        self.schedule = Schedule.objects.create(
            resource=self.resource,
            name="Test Schedule",
            valid_from=datetime.now(UTC) - timedelta(days=30),
            valid_to=datetime.now(UTC) + timedelta(days=30),
            is_public=True,
        )
        self.availability = self.create_availability()
        self.slot = self.create_slot()
        self.client.force_authenticate(user=self.user)

    def _get_create_appointment_url(self, slot_id):
        """Helper to get the detail URL for a specific booking."""
        return reverse(
            "slot-create-appointment",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": slot_id,
            },
        )

    def create_appointment(self, **kwargs):
        data = {
            "token_slot": self.slot,
            "patient": self.patient,
            "booked_by": self.user,
            "status": BookingStatusChoices.booked.value,
        }
        data.update(kwargs)
        return TokenBooking.objects.create(**data)

    def create_slot(self, **kwargs):
        data = {
            "resource": self.resource,
            "availability": self.availability,
            "start_datetime": datetime.now(UTC) + timedelta(minutes=30),
            "end_datetime": datetime.now(UTC) + timedelta(minutes=60),
            "allocated": 0,
        }
        data.update(kwargs)
        return TokenSlot.objects.create(**data)

    def create_availability(self, **kwargs):
        return Availability.objects.create(
            schedule=self.schedule,
            name=kwargs.get("name", "Test Availability"),
            slot_type=kwargs.get("slot_type", SlotTypeOptions.appointment.value),
            slot_size_in_minutes=kwargs.get("slot_size_in_minutes", 30),
            tokens_per_slot=kwargs.get("tokens_per_slot", 1),
            create_tokens=kwargs.get("create_tokens", False),
            reason=kwargs.get("reason", "Regular schedule"),
            availability=kwargs.get(
                "availability",
                [
                    {
                        "day_of_week": 0,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 1,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 2,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 3,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 4,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 5,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 6,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                ],
            ),
        )

    def get_appointment_data(self, **kwargs):
        data = {
            "patient": self.patient.external_id,
            "note": "Testing",
        }
        data.update(kwargs)
        return data

    @override_settings(MAX_APPOINTMENTS_PER_PATIENT=1)
    def test_create_appointment_with_permission(self):
        """Users with can_create_appointment permission can create appointments."""
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = self.get_appointment_data()
        response = self.client.post(
            self._get_create_appointment_url(self.create_slot().external_id),
            data,
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            self._get_create_appointment_url(self.create_slot().external_id),
            data,
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        error = response.json()["errors"][0]
        self.assertEqual(error["type"], "validation_error")
        self.assertIn(
            "Patient already has maximum number of appointments (1)", error["msg"]
        )

    def test_create_appointment_without_permission(self):
        """Users without can_create_appointment permission cannot create appointments."""
        data = self.get_appointment_data()
        response = self.client.post(
            self._get_create_appointment_url(self.slot.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_create_appointment_with_invalid_patient(self):
        """Users cannot create appointments for invalid patients."""
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = self.get_appointment_data(patient="76aab2d8-93ef-4c9b-b344-b48167a082d0")
        response = self.client.post(
            self._get_create_appointment_url(self.slot.external_id), data, format="json"
        )
        self.assertContains(response, status_code=400, text="Patient not found")

    def test_create_appointment_with_slot_in_past(self):
        """Users cannot create appointments for slots that are in the past."""
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        slot = self.create_slot(
            start_datetime=datetime.now(UTC) - timedelta(minutes=30),
            end_datetime=datetime.now(UTC) - timedelta(minutes=15),
        )
        data = self.get_appointment_data()
        response = self.client.post(
            self._get_create_appointment_url(slot.external_id), data, format="json"
        )
        self.assertContains(response, status_code=400, text="Slot is already past")

    def test_create_appointment_ongoing_slot(self):
        """Users can create appointments for a slot that's currently ongoing."""
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        slot = self.create_slot(
            start_datetime=datetime.now(UTC) - timedelta(minutes=5),
            end_datetime=datetime.now(UTC) + timedelta(minutes=5),
        )
        data = self.get_appointment_data()
        response = self.client.post(
            self._get_create_appointment_url(slot.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_create_multiple_appointments_on_same_slot(self):
        """Users cannot create multiple appointments on the same slot for the same patient."""
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_appointment()

        data = self.get_appointment_data()
        response = self.client.post(
            self._get_create_appointment_url(self.slot.external_id), data, format="json"
        )
        self.assertContains(
            response,
            status_code=400,
            text="Patient already has a booking for this slot",
        )

    def test_cancel_and_create_appointment_on_same_slot(self):
        """Users can create a new appointment on a slot after cancelling the previous one."""
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_appointment(status=BookingStatusChoices.cancelled.value)

        data = self.get_appointment_data()
        response = self.client.post(
            self._get_create_appointment_url(self.slot.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_over_booking_a_slot(self):
        """Users cannot create appointments on slots that are already fully booked."""
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        availability = self.create_availability(tokens_per_slot=10)
        slot = self.create_slot(availability=availability, allocated=10)

        data = self.get_appointment_data()
        response = self.client.post(
            self._get_create_appointment_url(slot.external_id), data, format="json"
        )
        self.assertContains(response, status_code=400, text="Slot is already full")


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestSlotViewSetSlotStatsApis(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.patient = self.create_patient()
        self.resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=self.user,
            facility=self.facility,
        )
        self.schedule = Schedule.objects.create(
            resource=self.resource,
            name="Test Schedule",
            valid_from=datetime.now(UTC) - timedelta(days=30),
            valid_to=datetime.now(UTC) + timedelta(days=30),
            is_public=True,
        )
        self.availability = self.create_availability()
        self.client.force_authenticate(user=self.user)

    def create_availability(self, **kwargs):
        return Availability.objects.create(
            schedule=self.schedule,
            name=kwargs.get("name", "Test Availability"),
            slot_type=kwargs.get("slot_type", SlotTypeOptions.appointment.value),
            slot_size_in_minutes=kwargs.get("slot_size_in_minutes", 30),
            tokens_per_slot=kwargs.get("tokens_per_slot", 1),
            create_tokens=kwargs.get("create_tokens", False),
            reason=kwargs.get("reason", "Regular schedule"),
            availability=kwargs.get(
                "availability",
                [
                    {
                        "day_of_week": 0,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 1,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 2,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 3,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 4,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 5,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 6,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                ],
            ),
        )

    def _get_slot_for_day_url(self, facility_id=None):
        return reverse(
            "slot-get-slots-for-day",
            kwargs={
                "facility_external_id": facility_id or self.facility.external_id,
            },
        )

    def _get_availability_stats_url(self, facility_id=None):
        return reverse(
            "slot-availability-stats",
            kwargs={"facility_external_id": facility_id or self.facility.external_id},
        )

    def _get_create_appointment_url(self, slot_id):
        """Helper to get the detail URL for a specific booking."""
        return reverse(
            "slot-create-appointment",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": slot_id,
            },
        )

    def create_appointment(self, slot_id: str):
        return self.client.post(
            self._get_create_appointment_url(slot_id),
            {
                "tags": [],
                "note": "",
                "patient": self.patient.external_id,
            },
            format="json",
        )

    def test_get_slots_for_day(self):
        """Users can get available slots for a specific day."""
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(self._get_slot_for_day_url(), data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 8)

    def test_get_slots_for_day_on_past_day_does_not_create_objects(self):
        """If get_slots_for_day API is called on a past day, new TokenSlot objects should not be created."""
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(self._get_slot_for_day_url(), data, format="json")
        self.assertEqual(len(response.data["results"]), 0)

    def test_hit_on_get_slots_for_day_does_not_cause_duplicate_slots(self):
        """Multiple requests to get slots for a day should not create duplicate slots."""
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        url = self._get_slot_for_day_url()

        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 8)

        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 8)

    def test_get_slots_for_day_for_non_schedulable_user(self):
        """Cannot get slots for users that are not schedulable."""
        user = self.create_user()
        facility = self.create_facility(user=user)
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": datetime.now(UTC).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_slot_for_day_url(facility.external_id), data, format="json"
        )
        self.assertContains(
            response, status_code=400, text="Schedule User is not part of the facility"
        )

    def test_get_slots_for_day_with_full_day_exception(self):
        """No slots should be available for days with full day exceptions."""
        AvailabilityException.objects.create(
            resource=self.resource,
            name="Test Exception",
            valid_from=datetime.now(UTC) - timedelta(days=1),
            valid_to=datetime.now(UTC) + timedelta(days=1),
            start_time="00:00:00",
            end_time="23:59:59",
        )
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": datetime.now(UTC).strftime("%Y-%m-%d"),
        }
        response = self.client.post(self._get_slot_for_day_url(), data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 0)

    def test_get_slots_for_day_with_exception_left_overlap(self):
        """Fewer slots should be available when there is an exception overlapping the start of the day."""
        AvailabilityException.objects.create(
            resource=self.resource,
            name="Test Exception",
            valid_from=datetime.now(UTC) - timedelta(days=1),
            valid_to=datetime.now(UTC) + timedelta(days=2),
            start_time="00:00:00",
            end_time="12:00:00",
        )
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(self._get_slot_for_day_url(), data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)

    def test_get_slots_for_day_with_exception_right_overlap(self):
        """Fewer slots should be available when there is an exception overlapping the end of the day."""
        AvailabilityException.objects.create(
            resource=self.resource,
            name="Test Exception",
            valid_from=datetime.now(UTC) - timedelta(days=1),
            valid_to=datetime.now(UTC) + timedelta(days=2),
            start_time="10:00:00",
            end_time="23:59:59",
        )
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(self._get_slot_for_day_url(), data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)

    def test_get_slots_for_day_with_exception_overlap_in_between(self):
        """Fewer slots should be available when there is an exception overlapping the middle of the day."""
        AvailabilityException.objects.create(
            resource=self.resource,
            name="Test Exception",
            valid_from=datetime.now(UTC) - timedelta(days=1),
            valid_to=datetime.now(UTC) + timedelta(days=2),
            start_time="10:00:00",
            end_time="12:00:00",
        )
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(self._get_slot_for_day_url(), data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 4)

    def test_get_slots_for_day_with_availabilities_having_same_availability_composition(
        self,
    ):
        """Slots having the same start and end time across availabilities should also show up."""
        self.create_availability()  # creates another availability for the resource that'd yield 8 more slots
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(self._get_slot_for_day_url(), data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 16)

    def test_availability_stats_with_permission(self):
        """Users can get availability statistics for a date range."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "from_date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "to_date": (datetime.now(UTC) + timedelta(days=10)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_availability_stats_without_permission(self):
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "from_date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "to_date": (datetime.now(UTC) + timedelta(days=10)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_availability_stats_partially_outside_schedule_validity(self):
        """Users can get availability statistics for date ranges partially outside schedule validity."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "from_date": (datetime.now(UTC) + timedelta(days=25)).strftime("%Y-%m-%d"),
            "to_date": (datetime.now(UTC) + timedelta(days=35)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_availability_stats_invalid_period(self):
        """Users cannot get availability statistics when from_date is after to_date."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "from_date": (datetime.now(UTC) + timedelta(days=10)).strftime("%Y-%m-%d"),
            "to_date": (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertContains(
            response, status_code=400, text="From Date cannot be after To Date"
        )

    def test_availability_stats_exceed_period(self):
        """Users cannot get availability statistics for periods longer than the maximum allowed days."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "from_date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "to_date": (datetime.now(UTC) + timedelta(days=40)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertContains(
            response, status_code=400, text="Period cannot be be greater than 32 days"
        )

    def test_availability_stats_for_invalid_user(self):
        """Users cannot get availability statistics for invalid users."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": "98c763ba-5bbb-44b9-ac03-56414fbb3021",
            "from_date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "to_date": (datetime.now(UTC) + timedelta(days=10)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_availability_stats_for_non_schedulable_user(self):
        """Users cannot get availability statistics for non-schedulable users."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        non_schedulable_user = self.create_user()
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": non_schedulable_user.external_id,
            "from_date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "to_date": (datetime.now(UTC) + timedelta(days=10)).strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertContains(
            response, status_code=400, text="Schedule User is not part of the facility"
        )

    def test_availability_heatmap_slots_same_as_get_slots_for_day_without_exceptions(
        self,
    ):
        """Availability heatmap slot counts should match individual day slot counts when there are no exceptions."""
        permissions = [
            SchedulePermissions.can_list_booking.name,
            SchedulePermissions.can_write_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        from_date = datetime.now(UTC).date() + timedelta(days=1)
        end_date = from_date + timedelta(days=7)

        # create appointment for each day
        date = from_date
        while date <= end_date:
            # hit the get_slots_for_day API so that slots are generated in-order for appointments to be created
            data = {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": self.user.external_id,
                "day": date.strftime("%Y-%m-%d"),
            }
            slots_for_day_response = self.client.post(
                self._get_slot_for_day_url(), data, format="json"
            )

            slot_id = slots_for_day_response.data["results"][0]["id"]
            appointment_response = self.create_appointment(slot_id)
            self.assertEqual(appointment_response.status_code, 200)

            date += timedelta(days=1)

        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "from_date": from_date.strftime("%Y-%m-%d"),
            "to_date": end_date.strftime("%Y-%m-%d"),
        }
        response = self.client.post(
            self._get_availability_stats_url(), data, format="json"
        )
        self.assertEqual(response.status_code, 200)

        # verify all days are present
        date = from_date
        while date <= end_date:
            self.assertContains(response, text=date.strftime("%Y-%m-%d"))
            date += timedelta(days=1)

        # verify booked slots and total slots from get slots for day matches heatmap
        for day, slot_stats in response.data.items():
            data = {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": self.user.external_id,
                "day": day,
            }
            response = self.client.post(
                self._get_slot_for_day_url(), data, format="json"
            )
            self.assertEqual(response.status_code, 200)
            booked_slots_for_day = sum(x["allocated"] for x in response.data["results"])
            total_slots_for_day = sum(
                x["availability"]["tokens_per_slot"] for x in response.data["results"]
            )
            self.assertEqual(slot_stats["booked_slots"], booked_slots_for_day)
            self.assertEqual(slot_stats["total_slots"], total_slots_for_day)

    def test_availability_heatmap_slots_same_as_get_slots_for_day_with_exceptions(self):
        """Availability heatmap slot counts should match individual day slot counts even with exceptions."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        AvailabilityException.objects.create(
            resource=self.resource,
            name="Test Exception",
            valid_from=datetime.now(UTC),
            valid_to=datetime.now(UTC) + timedelta(days=1),
            start_time="00:00:00",
            end_time="23:59:59",
        )
        AvailabilityException.objects.create(
            resource=self.resource,
            name="Test Exception",
            valid_from=datetime.now(UTC) + timedelta(days=2),
            valid_to=datetime.now(UTC) + timedelta(days=3),
            start_time="12:00:00",
            end_time="14:00:00",
        )
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "from_date": timezone.make_naive(timezone.now()).strftime("%Y-%m-%d"),
            "to_date": (
                timezone.make_naive(timezone.now()) + timedelta(days=7)
            ).strftime("%Y-%m-%d"),
        }
        availability_stats_url = reverse(
            "slot-availability-stats",
            kwargs={"facility_external_id": self.facility.external_id},
        )
        response = self.client.post(availability_stats_url, data, format="json")
        self.assertEqual(response.status_code, 200)

        slots_for_day_url = reverse(
            "slot-get-slots-for-day",
            kwargs={"facility_external_id": self.facility.external_id},
        )
        for day, slot_stats in response.data.items():
            data = {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": self.user.external_id,
                "day": day,
            }
            response = self.client.post(slots_for_day_url, data, format="json")
            self.assertEqual(response.status_code, 200)
            booked_slots_for_day = sum(x["allocated"] for x in response.data["results"])
            total_slots_for_day = sum(
                x["availability"]["tokens_per_slot"] for x in response.data["results"]
            )
            self.assertEqual(slot_stats["booked_slots"], booked_slots_for_day)
            self.assertEqual(slot_stats["total_slots"], total_slots_for_day)


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestOtpSlotViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.patient = self.create_patient(phone_number="+917777777777")
        self.resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=self.user,
            facility=self.facility,
        )
        self.schedule = Schedule.objects.create(
            resource=self.resource,
            name="Test Schedule",
            valid_from=datetime.now(UTC) - timedelta(days=30),
            valid_to=datetime.now(UTC) + timedelta(days=30),
            is_public=True,
        )
        self.availability = self.create_availability()
        self.slot = self.create_slot()
        self.client.force_authenticate(user=self.get_patient_otp_object())

    def get_patient_otp_object(self):
        obj = PatientOtpObject()
        obj.phone_number = self.patient.phone_number
        return obj

    def create_appointment(self, **kwargs):
        data = {
            "token_slot": self.slot,
            "patient": self.patient,
            "booked_by": self.user,
            "status": BookingStatusChoices.booked.value,
        }
        data.update(kwargs)
        return TokenBooking.objects.create(**data)

    def create_appointment_with_encounter(self, status, *, encounter_patient=None):
        encounter = self.create_encounter(
            patient=encounter_patient or self.patient,
            facility=self.facility,
            organization=self.organization,
            status=status,
            external_identifier="internal-encounter-reference",
        )
        return self.create_appointment(associated_encounter=encounter)

    def create_slot(self, **kwargs):
        data = {
            "resource": self.resource,
            "availability": self.availability,
            "start_datetime": datetime.now(UTC) + timedelta(minutes=30),
            "end_datetime": datetime.now(UTC) + timedelta(minutes=60),
            "allocated": 0,
        }
        data.update(kwargs)
        return TokenSlot.objects.create(**data)

    def create_availability(self, **kwargs):
        return Availability.objects.create(
            schedule=self.schedule,
            name=kwargs.get("name", "Test Availability"),
            slot_type=kwargs.get("slot_type", SlotTypeOptions.appointment.value),
            slot_size_in_minutes=kwargs.get("slot_size_in_minutes", 30),
            tokens_per_slot=kwargs.get("tokens_per_slot", 1),
            create_tokens=kwargs.get("create_tokens", False),
            reason=kwargs.get("reason", "Regular schedule"),
            availability=kwargs.get(
                "availability",
                [
                    {
                        "day_of_week": 0,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 1,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 2,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 3,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 4,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 5,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                    {
                        "day_of_week": 6,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    },
                ],
            ),
        )

    def test_get_slots_for_day(self):
        """OTP authenticated users can get available slots for a specific day."""
        url = reverse("otp-slots-get-slots-for-day")
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": datetime.now(UTC).strftime("%Y-%m-%d"),
            "facility": self.facility.external_id,
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 200)

    def test_get_slots_for_day_without_facility(self):
        """OTP authenticated users cannot get slots without specifying a facility."""
        url = reverse("otp-slots-get-slots-for-day")
        data = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": self.user.external_id,
            "day": datetime.now(UTC).strftime("%Y-%m-%d"),
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 400)

    def test_create_appointment(self):
        """OTP authenticated users can create appointments."""
        data = {
            "patient": self.patient.external_id,
            "note": "Test Reason",
        }
        url = reverse(
            "otp-slots-create-appointment",
            kwargs={"external_id": self.slot.external_id},
        )
        response = self.client.post(url, data, format="json")
        self.assertContains(response, BookingStatusChoices.booked.value)
        self.assertEqual(response.data["associated_encounter"], {})

    def test_create_appointment_of_another_patient(self):
        """OTP authenticated users cannot create appointments for other patients."""
        other_patient = self.create_patient(phone_number="+917777777778")
        data = {
            "patient": other_patient.external_id,
            "note": "Test Reason",
        }
        url = reverse(
            "otp-slots-create-appointment",
            kwargs={"external_id": self.slot.external_id},
        )
        response = self.client.post(url, data, format="json")
        self.assertContains(response, "Patient not allowed", status_code=400)

    def test_cancel_appointment(self):
        """OTP authenticated users can cancel their own appointments."""
        booking = self.create_appointment()
        url = reverse("otp-slots-cancel-appointment")
        data = {
            "patient": booking.patient.external_id,
            "appointment": booking.external_id,
        }
        response = self.client.post(url, data, format="json")
        self.assertContains(response, BookingStatusChoices.cancelled.value)

    def test_cancel_appointment_patient_in_consultation_status(self):
        booking = self.create_appointment(status=BookingStatusChoices.in_consultation)
        url = reverse("otp-slots-cancel-appointment")
        data = {
            "patient": booking.patient.external_id,
            "appointment": booking.external_id,
        }
        response = self.client.post(url, data, format="json")
        self.assertContains(
            response,
            "You cannot cancel an appointment In-Consultation",
            status_code=400,
        )

    @override_settings(OTP_QUERYSET_ENABLED=False)
    def test_cancel_appointment_returns_linked_encounter(self):
        booking = self.create_appointment_with_encounter(StatusChoices.in_progress)
        response = self.client.post(
            reverse("otp-slots-cancel-appointment"),
            {
                "patient": booking.patient.external_id,
                "appointment": booking.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["associated_encounter"]["id"],
            str(booking.associated_encounter.external_id),
        )

    def test_cancel_appointment_of_another_patient(self):
        """OTP authenticated users cannot cancel appointments of other patients."""
        other_patient = self.create_patient(phone_number="+917777777778")
        booking = self.create_appointment(patient=other_patient)
        url = reverse("otp-slots-cancel-appointment")
        data = {
            "patient": booking.patient.external_id,
            "appointment": booking.external_id,
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 404)

    def test_get_appointments(self):
        """OTP authenticated users can get their own appointments."""
        booking = self.create_appointment()
        url = reverse("otp-slots-get-appointments")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["id"], str(booking.external_id))

    def test_get_appointments_of_another_patient(self):
        """OTP authenticated users cannot get appointments of other patients."""
        other_patient = self.create_patient(phone_number="+917777777778")
        self.create_appointment(patient=other_patient)
        url = reverse("otp-slots-get-appointments")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 0)

    @override_settings(OTP_QUERYSET_ENABLED=False)
    def test_get_appointments_returns_linked_encounters(self):
        completed = self.create_appointment_with_encounter(StatusChoices.completed)
        in_progress = self.create_appointment_with_encounter(StatusChoices.in_progress)
        same_phone_patient = self.create_patient(phone_number=self.patient.phone_number)
        inconsistent = self.create_appointment_with_encounter(
            StatusChoices.completed, encounter_patient=same_phone_patient
        )
        deleted = self.create_appointment_with_encounter(StatusChoices.completed)
        deleted.associated_encounter.delete()
        response = self.client.get(reverse("otp-slots-get-appointments"))

        self.assertEqual(response.status_code, 200)
        results = {
            booking["id"]: booking["associated_encounter"]
            for booking in response.data["results"]
        }
        for booking in (completed, in_progress):
            with self.subTest(booking=booking.external_id):
                encounter = booking.associated_encounter
                self.assertEqual(
                    results[str(booking.external_id)],
                    {
                        "id": str(encounter.external_id),
                        "status": encounter.status,
                        "period": {},
                        "priority": encounter.priority,
                    },
                )
        self.assertEqual(results[str(inconsistent.external_id)], {})
        self.assertEqual(results[str(deleted.external_id)], {})


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestGenerateTokenApi(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.patient = self.create_patient()
        self.resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=self.user,
            facility=self.facility,
        )
        self.schedule = Schedule.objects.create(
            resource=self.resource,
            name="Test Schedule",
            valid_from=datetime.now(UTC) - timedelta(days=30),
            valid_to=datetime.now(UTC) + timedelta(days=30),
            is_public=True,
        )
        self.availability = self.create_availability()
        self.slot = self.create_slot()
        self.category = self.create_token_category()
        self.client.force_authenticate(user=self.user)

    def create_availability(self, **kwargs):
        return Availability.objects.create(
            schedule=self.schedule,
            name=kwargs.get("name", "Test Availability"),
            slot_type=kwargs.get("slot_type", SlotTypeOptions.appointment.value),
            slot_size_in_minutes=kwargs.get("slot_size_in_minutes", 30),
            tokens_per_slot=kwargs.get("tokens_per_slot", 1),
            create_tokens=kwargs.get("create_tokens", False),
            reason=kwargs.get("reason", "Regular schedule"),
            availability=kwargs.get(
                "availability",
                [
                    {"day_of_week": i, "start_time": "00:00:00", "end_time": "23:59:00"}
                    for i in range(7)
                ],
            ),
        )

    def create_slot(self, **kwargs):
        data = {
            "resource": self.resource,
            "availability": self.availability,
            "start_datetime": datetime.now(UTC) + timedelta(minutes=30),
            "end_datetime": datetime.now(UTC) + timedelta(minutes=60),
            "allocated": 0,
        }
        data.update(kwargs)
        return TokenSlot.objects.create(**data)

    def create_booking(self, **kwargs):
        data = {
            "token_slot": self.slot,
            "patient": self.patient,
            "booked_by": self.user,
            "status": BookingStatusChoices.booked.value,
        }
        data.update(kwargs)
        slot = data["token_slot"]
        slot.allocated += 1
        slot.save()
        return TokenBooking.objects.create(**data)

    def create_token_category(self, **kwargs):
        data = {
            "facility": self.facility,
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "name": "General",
            "shorthand": "G",
        }
        data.update(kwargs)
        return TokenCategory.objects.create(**data)

    def _get_generate_token_url(self, booking_id):
        return reverse(
            "appointments-generate-token",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": booking_id,
            },
        )

    def test_generate_token_with_permission(self):
        """Users with can_write_booking permission can generate tokens."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        data = {"category": str(self.category.external_id)}
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("number", response.data)

    def test_generate_token_without_permission(self):
        """Users without can_write_booking permission cannot generate tokens."""
        permissions = [SchedulePermissions.can_list_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        data = {"category": str(self.category.external_id)}
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_generate_token_without_any_permission(self):
        """Users without any permission cannot generate tokens."""
        booking = self.create_booking()
        data = {"category": str(self.category.external_id)}
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 403)

    @override_settings(USE_TZ=True, TIME_ZONE="Asia/Kolkata")
    def test_generate_token_date_matches_slot_date_in_ist(self):
        """
        Token queue date should match the slot's date in IST timezone.

        When a slot starts at 00:00 IST (which is 18:30 UTC previous day),
        the token's queue date should be the IST date, not the UTC date.
        """
        import zoneinfo

        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        ist = zoneinfo.ZoneInfo("Asia/Kolkata")

        # Create a slot that starts at 00:30 IST on a specific date
        # This is 19:00 UTC the previous day
        ist_date = datetime(2026, 1, 15, tzinfo=ist).date()
        slot_start_ist = datetime(2026, 1, 15, 0, 30, tzinfo=ist)
        slot_end_ist = datetime(2026, 1, 15, 23, 59, tzinfo=ist)

        slot = self.create_slot(
            start_datetime=slot_start_ist,
            end_datetime=slot_end_ist,
        )
        booking = self.create_booking(token_slot=slot)

        data = {"category": str(self.category.external_id)}
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 200)

        # Verify that the token queue was created with the correct IST date
        queue = TokenQueue.objects.get(facility=self.facility, resource=self.resource)
        self.assertEqual(queue.date, ist_date)

    def test_generate_token_does_not_reuse_deleted_token_number(self):
        """Numbers of deleted tokens are not given to newly generated tokens."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        data = {"category": str(self.category.external_id)}

        numbers = []
        for _ in range(2):
            booking = self.create_booking(patient=self.create_patient())
            response = self.client.post(
                self._get_generate_token_url(booking.external_id), data, format="json"
            )
            self.assertEqual(response.status_code, 200)
            numbers.append(response.data["number"])
        self.assertEqual(numbers, [1, 2])

        Token.objects.get(number=1, category=self.category).delete()

        booking = self.create_booking(patient=self.create_patient())
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["number"], 3)

    def test_generate_token_already_generated(self):
        """Cannot generate token if already generated for booking."""
        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        data = {"category": str(self.category.external_id)}

        # Generate first token
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, 200)

        # Try to generate second token - should fail
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertContains(response, "Token already generated", status_code=400)

    def test_generate_token_invalid_category(self):
        """Cannot generate token with invalid category."""
        import uuid

        permissions = [
            SchedulePermissions.can_write_booking.name,
            SchedulePermissions.can_list_booking.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        booking = self.create_booking()
        data = {"category": str(uuid.uuid4())}
        response = self.client.post(
            self._get_generate_token_url(booking.external_id), data, format="json"
        )
        self.assertContains(response, "Category not found", status_code=400)

    def _evaluate_generate_token_instruction(self, context):
        from care.action_evaluator.instruction_engine.instructions.generate_token import (
            GenerateTokenInstruction,
        )

        params = {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "category": str(self.category.external_id),
            "note": "From action",
        }
        return GenerateTokenInstruction(
            None, self.user, context, params, {}, {}
        ).evaluate()

    def test_generate_token_instruction_uses_appointment_context(self):
        permissions = [SchedulePermissions.can_write_booking.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        booking = self.create_booking()

        result = self._evaluate_generate_token_instruction(booking)

        self.assertTrue(result["performed"])
        booking.refresh_from_db()
        self.assertEqual(booking.token.number, result["token"])
        self.assertEqual(booking.token.note, "From action")
        self.assertEqual(booking.token.patient, self.patient)

        result = self._evaluate_generate_token_instruction(booking)
        self.assertFalse(result["performed"])
        self.assertEqual(result["message"], "Token already generated")

    def test_generate_token_instruction_without_permission(self):
        booking = self.create_booking()

        result = self._evaluate_generate_token_instruction(booking)

        self.assertFalse(result["performed"])
        self.assertEqual(Token.objects.count(), 0)

    def test_generate_token_instruction_authorize_checks_resource_type(self):
        from rest_framework.exceptions import ValidationError

        from care.action_evaluator.instruction_engine.instructions.generate_token import (
            GenerateTokenInstruction,
        )

        category = str(self.category.external_id)
        practitioner = SchedulableResourceTypeOptions.practitioner.value
        location = SchedulableResourceTypeOptions.location.value

        self.assertTrue(
            GenerateTokenInstruction.authorize(
                None, self.user, {"resource_type": practitioner, "category": category}
            )
        )
        with self.assertRaisesMessage(ValidationError, "is not a location category"):
            GenerateTokenInstruction.authorize(
                None, self.user, {"resource_type": location, "category": category}
            )
        with self.assertRaisesMessage(ValidationError, "Unknown resource type"):
            GenerateTokenInstruction.authorize(
                None, self.user, {"resource_type": "invalid", "category": category}
            )
