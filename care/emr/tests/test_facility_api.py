import json
from datetime import UTC, datetime, timedelta
from unittest import mock

from django.urls import reverse
from rest_framework import status

from care.emr.models.facility_config import FacilityMonetoryConfig
from care.emr.models.scheduling.booking import TokenSlot
from care.emr.models.scheduling.schedule import (
    Availability,
    AvailabilityException,
    SchedulableResource,
    Schedule,
)
from care.emr.resources.scheduling.schedule.spec import (
    SchedulableResourceTypeOptions,
    SlotTypeOptions,
)
from care.facility.models.facility import REVERSE_FACILITY_TYPES
from care.utils.tests.base import CareAPITestBase

test_facility_extensions = json.dumps(
    {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Facility Alternate ID",
        "type": "object",
        "properties": {"alternate_id": {"type": "string"}},
        "additionalProperties": False,
    }
)


class TestFacilityViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.superuser = self.create_super_user()
        self.user = self.create_user()
        self.geo_organization = self.create_organization(org_type="govt")
        self.facility = self.create_facility(
            user=self.superuser,
            name="Test Facility",
            facility_type=2,
            pincode=123456,
        )
        self.client.force_authenticate(user=self.superuser)
        self.base_url = reverse("facility-list")

    def _get_detail_url(self, facility_id):
        return reverse(
            "facility-detail",
            kwargs={"external_id": facility_id},
        )

    def _get_facility_data(self, **overrides):
        data = {
            "name": "New Facility",
            "description": "Test desc",
            "facility_type": REVERSE_FACILITY_TYPES[2],
            "address": "Test Address",
            "pincode": 123456,
            "phone_number": "+911234567890",
            "is_public": True,
            "geo_organization": str(self.geo_organization.external_id),
            "features": [],
        }
        data.update(overrides)
        return data

    def test_create_facility(self):
        data = self._get_facility_data()
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "New Facility")

    def test_create_facility_duplicate_name(self):
        data = self._get_facility_data(name="Test Facility")
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_facilities(self):
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data["results"]), 1)

    def test_retrieve_facility(self):
        url = self._get_detail_url(self.facility.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(self.facility.external_id))

    def test_update_facility(self):
        url = self._get_detail_url(self.facility.external_id)
        data = self._get_facility_data(name="Updated Facility")
        response = self.client.put(url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Updated Facility")

    def test_invalid_billing_settings_do_not_create_facility_config(self):
        configs = FacilityMonetoryConfig.objects.filter(facility=self.facility)
        for action in (
            "facility-set-monetary-config",
            "facility-set-invoice-expression",
        ):
            with self.subTest(action=action):
                url = reverse(action, args=[self.facility.external_id])
                response = self.client.post(url, {}, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(response.data["errors"][0]["type"], "missing")
                self.assertFalse(configs.exists())

    def test_delete_facility_as_superuser(self):
        facility = self.create_facility(
            user=self.superuser, name="To Delete", facility_type=2
        )
        url = self._get_detail_url(facility.external_id)
        response = self.client.delete(url)
        self.assertIn(response.status_code, [204, 200])

    def test_delete_facility_as_non_superuser(self):
        self.client.force_authenticate(user=self.user)
        url = self._get_detail_url(self.facility.external_id)
        response = self.client.delete(url)
        self.assertIn(response.status_code, [403, 404])

    def test_create_facility_without_permission(self):
        self.client.force_authenticate(user=self.user)
        data = self._get_facility_data(name="Unauth Facility")
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_filter_by_name(self):
        response = self.client.get(self.base_url, {"name": "Test"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for r in response.data["results"]:
            self.assertIn("Test", r["name"])

    def test_filter_by_phone_number(self):
        facility = self.create_facility(
            user=self.superuser, phone_number="+919876543210"
        )
        response = self.client.get(self.base_url, {"phone_number": "+919876543210"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            any(r["id"] == str(facility.external_id) for r in response.data["results"])
        )

    def test_delete_cover_image_when_none(self):
        url = reverse("facility-cover-image", args=[self.facility.external_id])
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 404)
        self.assertIn("No cover image to delete", str(response.data))

    @mock.patch.dict(
        "os.environ", {"CORE_EXTENSIONS_FACILITY_WRITE": test_facility_extensions}
    )
    def test_facility_extensions(self):
        data = self._get_facility_data()
        data["extensions"] = {"core": {"alternate_id": "ALT123"}}
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "New Facility")
        self.assertEqual(response.data["extensions"]["core"]["alternate_id"], "ALT123")


class TestAllFacilityViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.superuser = self.create_super_user()
        self.facility = self.create_facility(
            user=self.superuser, name="Public Facility", is_public=True
        )
        self.private_facility = self.create_facility(
            user=self.superuser, name="Private Facility", is_public=False
        )
        self.base_url = reverse("getallfacilities-list")

    def test_list_public_facilities_unauthenticated(self):
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [r["id"] for r in response.data["results"]]
        self.assertIn(str(self.facility.external_id), ids)
        self.assertNotIn(str(self.private_facility.external_id), ids)

    def test_search_public_facilities(self):
        response = self.client.get(self.base_url, {"search": "Public"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for r in response.data["results"]:
            self.assertIn("Public", r["name"])

    def create_doctor_availability(
        self,
        facility,
        is_public=True,
        resource_type=SchedulableResourceTypeOptions.practitioner.value,
        slot_type=SlotTypeOptions.appointment.value,
        valid_from=None,
        valid_to=None,
        availability=None,
        add_membership=True,
    ):
        doctor = self.create_user()
        resource = SchedulableResource.objects.create(
            facility=facility,
            user=doctor,
            resource_type=resource_type,
        )
        if add_membership:
            role = self.create_role(name="facility doctor")
            self.attach_role_facility_organization_user(
                facility.default_internal_organization, doctor, role
            )
        now = datetime.now(UTC)
        schedule = Schedule.objects.create(
            resource=resource,
            name="Doctor appointments",
            valid_from=valid_from or now - timedelta(days=1),
            valid_to=valid_to or now + timedelta(days=30),
            is_public=is_public,
        )
        appointment_availability = Availability.objects.create(
            schedule=schedule,
            name="Appointments",
            slot_type=slot_type,
            slot_size_in_minutes=30,
            tokens_per_slot=1,
            availability=(
                availability
                if availability is not None
                else [
                    {
                        "day_of_week": day,
                        "start_time": "09:00:00",
                        "end_time": "12:00:00",
                    }
                    for day in range(7)
                ]
            ),
        )
        return resource, schedule, appointment_availability

    def test_filter_facilities_with_available_doctor(self):
        available_facility = self.create_facility(
            user=self.superuser, name="Available Facility", is_public=True
        )
        private_schedule_facility = self.create_facility(
            user=self.superuser, name="Private Schedule Facility", is_public=True
        )
        expired_schedule_facility = self.create_facility(
            user=self.superuser, name="Expired Schedule Facility", is_public=True
        )
        non_practitioner_facility = self.create_facility(
            user=self.superuser, name="Non Practitioner Facility", is_public=True
        )
        empty_availability_facility = self.create_facility(
            user=self.superuser, name="Empty Availability Facility", is_public=True
        )
        non_member_facility = self.create_facility(
            user=self.superuser, name="Non Member Facility", is_public=True
        )
        self.create_doctor_availability(available_facility)
        self.create_doctor_availability(private_schedule_facility, is_public=False)
        self.create_doctor_availability(
            expired_schedule_facility, valid_to=datetime.now(UTC) - timedelta(days=1)
        )
        self.create_doctor_availability(
            non_practitioner_facility,
            resource_type=SchedulableResourceTypeOptions.location.value,
        )
        self.create_doctor_availability(empty_availability_facility, availability=[])
        self.create_doctor_availability(non_member_facility, add_membership=False)

        response = self.client.get(
            self.base_url, {"has_doctor_availability": "true"}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result_ids = [result["id"] for result in response.data["results"]]
        self.assertEqual(result_ids, [str(available_facility.external_id)])

    def test_filter_excludes_schedules_without_a_future_bookable_slot(self):
        facility = self.create_facility(
            user=self.superuser, name="Blocked Facility", is_public=True
        )
        day = datetime.now(UTC).date() + timedelta(days=1)
        resource, _, _ = self.create_doctor_availability(
            facility,
            availability=[
                {
                    "day_of_week": day.weekday(),
                    "start_time": "09:00:00",
                    "end_time": "09:30:00",
                }
            ],
        )
        AvailabilityException.objects.create(
            resource=resource,
            name="Blocked day",
            valid_from=day,
            valid_to=day,
            start_time=datetime.strptime("08:00:00", "%H:%M:%S").time(),
            end_time=datetime.strptime("10:00:00", "%H:%M:%S").time(),
        )
        response = self.client.get(self.base_url, {"has_doctor_availability": "true"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result_ids = [result["id"] for result in response.data["results"]]
        self.assertNotIn(str(facility.external_id), result_ids)

    def test_filter_excludes_schedules_that_have_not_started_yet(self):
        facility = self.create_facility(
            user=self.superuser, name="Future Schedule Facility", is_public=True
        )
        self.create_doctor_availability(
            facility, valid_from=datetime.now(UTC) + timedelta(days=1)
        )

        available_response = self.client.get(
            self.base_url, {"has_doctor_availability": "true"}
        )
        unavailable_response = self.client.get(
            self.base_url, {"has_doctor_availability": "false"}
        )

        self.assertEqual(available_response.status_code, status.HTTP_200_OK)
        self.assertEqual(unavailable_response.status_code, status.HTTP_200_OK)
        available_ids = [item["id"] for item in available_response.data["results"]]
        unavailable_ids = [item["id"] for item in unavailable_response.data["results"]]
        self.assertNotIn(str(facility.external_id), available_ids)
        self.assertIn(str(facility.external_id), unavailable_ids)

    def test_filter_excludes_fully_booked_future_slots_for_both_values(self):
        facility = self.create_facility(
            user=self.superuser, name="Fully Booked Facility", is_public=True
        )
        day = datetime.now(UTC).date() + timedelta(days=1)
        resource, _, availability = self.create_doctor_availability(
            facility,
            availability=[
                {
                    "day_of_week": day.weekday(),
                    "start_time": "09:00:00",
                    "end_time": "09:30:00",
                }
            ],
        )
        slot_start = datetime.combine(
            day, datetime.strptime("09:00:00", "%H:%M:%S").time()
        )
        TokenSlot.objects.create(
            resource=resource,
            availability=availability,
            start_datetime=slot_start,
            end_datetime=slot_start + timedelta(minutes=30),
            allocated=availability.tokens_per_slot,
        )

        available_response = self.client.get(
            self.base_url, {"has_doctor_availability": "true"}
        )
        unavailable_response = self.client.get(
            self.base_url, {"has_doctor_availability": "false"}
        )

        self.assertEqual(available_response.status_code, status.HTTP_200_OK)
        self.assertEqual(unavailable_response.status_code, status.HTTP_200_OK)
        available_ids = [item["id"] for item in available_response.data["results"]]
        unavailable_ids = [item["id"] for item in unavailable_response.data["results"]]
        self.assertNotIn(str(facility.external_id), available_ids)
        self.assertIn(str(facility.external_id), unavailable_ids)

    def test_filter_facilities_without_available_doctor(self):
        available_facility = self.create_facility(
            user=self.superuser, name="Available Facility", is_public=True
        )
        unavailable_facility = self.create_facility(
            user=self.superuser, name="Unavailable Facility", is_public=True
        )
        self.create_doctor_availability(available_facility)

        response = self.client.get(
            self.base_url, {"has_doctor_availability": "false"}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result_ids = [result["id"] for result in response.data["results"]]
        self.assertIn(str(unavailable_facility.external_id), result_ids)
        self.assertNotIn(str(available_facility.external_id), result_ids)
