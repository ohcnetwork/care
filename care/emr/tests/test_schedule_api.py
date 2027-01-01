from datetime import UTC, datetime, time, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.test.utils import ignore_warnings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from care.emr.models import (
    Availability,
    AvailabilityException,
    SchedulableResource,
    Schedule,
    TokenBooking,
    TokenSlot,
)
from care.emr.resources.scheduling.schedule.spec import (
    SchedulableResourceTypeOptions,
    SlotTypeOptions,
)
from care.emr.resources.scheduling.slot.spec import (
    CANCELLED_STATUS_CHOICES,
    BookingStatusChoices,
    TokenBookingOTPReadSpec,
)
from care.security.permissions.schedule import SchedulePermissions
from care.utils.tests.base import CareAPITestBase


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestScheduleViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=self.user,
            facility=self.facility,
        )
        self.patient = self.create_patient()
        self.schedule = Schedule.objects.create(
            resource=self.resource,
            name="Test Schedule",
            valid_from=datetime.now(UTC) - timedelta(days=30),
            valid_to=datetime.now(UTC) + timedelta(days=30),
            is_public=True,
        )
        self.availability = Availability.objects.create(
            schedule=self.schedule,
            name="Test Availability",
            slot_type=SlotTypeOptions.appointment.value,
            slot_size_in_minutes=120,
            tokens_per_slot=30,
            create_tokens=False,
            reason="",
            availability=[
                {"day_of_week": 0, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 1, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 2, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 3, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 4, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 5, "start_time": "09:00:00", "end_time": "13:00:00"},
                {"day_of_week": 6, "start_time": "09:00:00", "end_time": "13:00:00"},
            ],
        )
        self.slot = self.create_slot()

        self.client.force_authenticate(user=self.user)
        self.base_url = reverse(
            "schedule-list", kwargs={"facility_external_id": self.facility.external_id}
        )

    def _get_schedule_url(self, schedule_id):
        """Helper to get the detail URL for a specific schedule."""
        return reverse(
            "schedule-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": schedule_id,
            },
        )

    def create_schedule(self, **kwargs):
        from care.emr.models import Schedule

        schedule = Schedule.objects.create(
            resource=self.resource,
            name=kwargs.get("name", "Test Schedule"),
            valid_from=kwargs.get("valid_from", datetime.now(UTC)),
            valid_to=kwargs.get("valid_to", datetime.now(UTC) + timedelta(days=30)),
        )
        for availability in kwargs.get("availabilities", []):
            schedule.availabilities.create(**availability)
        return schedule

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
        if data["status"] not in CANCELLED_STATUS_CHOICES:
            slot = data["token_slot"]
            slot.allocated += 1
            slot.save()
        return TokenBooking.objects.create(**data)

    def generate_schedule_data(self, **kwargs):
        """Helper to generate valid schedule data."""
        valid_from = timezone.make_naive(timezone.now())
        valid_to = valid_from + timedelta(minutes=30)

        return {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": str(self.user.external_id),
            "name": "Test Schedule",
            "is_public": False,
            "valid_from": valid_from.isoformat(),
            "valid_to": valid_to.isoformat(),
            "availabilities": [
                {
                    "name": "Morning Slot",
                    "slot_type": SlotTypeOptions.appointment.value,
                    "slot_size_in_minutes": 30,
                    "tokens_per_slot": 1,
                    "create_tokens": True,
                    "reason": "Regular schedule",
                    "availability": [
                        {
                            "day_of_week": 1,
                            "start_time": "09:00:00",
                            "end_time": "13:00:00",
                        }
                    ],
                }
            ],
            **kwargs,
        }

    # LIST TESTS
    def test_list_schedule_with_permissions(self):
        """Users with can_list_user_schedule permission can list schedules."""
        permissions = [SchedulePermissions.can_list_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_list_schedule_without_permissions(self):
        """Users without can_list_user_schedule permission cannot list schedules."""
        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_schedule_filtered_by_month_range(self):
        """Test various valid_from and valid_to edge cases"""

        permissions = [SchedulePermissions.can_list_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        filter_from = datetime(2025, 6, 1, 0, 0, tzinfo=UTC)
        filter_to = filter_from + timedelta(days=29)

        within_range = self.create_schedule(valid_from=filter_from, valid_to=filter_to)

        left_overlap = self.create_schedule(
            valid_from=filter_from - timedelta(days=5), valid_to=filter_to
        )

        right_overlap = self.create_schedule(
            valid_from=filter_from, valid_to=filter_to + timedelta(days=5)
        )

        outside_range = self.create_schedule(
            valid_from=filter_to + timedelta(days=2),
            valid_to=filter_to + timedelta(days=20),
        )

        response = self.client.get(
            self.base_url,
            {
                "valid_from": filter_from.isoformat(),
                "valid_to": filter_to.isoformat(),
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": str(self.user.external_id),
            },
            format="json",
        )

        self.assertContains(response, str(within_range.external_id), status_code=200)
        self.assertContains(response, str(left_overlap.external_id), status_code=200)
        self.assertContains(response, str(right_overlap.external_id), status_code=200)
        self.assertNotContains(
            response, str(outside_range.external_id), status_code=200
        )

    def test_create_schedule_with_permissions(self):
        """Users with can_write_user_schedule permission can create schedules."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        schedule_data = self.generate_schedule_data(
            valid_from=timezone.localdate().isoformat()
        )
        response = self.client.post(self.base_url, schedule_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], schedule_data["name"])
        self.assertEqual(response.data["organizations"], [])
        self.assertEqual(response.data["care_team"], [])
        self.assertIsNone(response.data["encounter_type"])
        self.assertIsNone(response.data["questionnaire_id"])

    def test_create_schedule_without_permissions(self):
        """Users without can_write_user_schedule permission cannot create schedules."""
        schedule_data = self.generate_schedule_data()
        response = self.client.post(self.base_url, schedule_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    @patch.dict(
        "os.environ",
        {
            "CORE_EXTENSIONS_SCHEDULE_WRITE": (
                '{"type": "object", "properties": {"label": {"type": "string"}}, '
                '"required": ["label"]}'
            )
        },
    )
    def test_schedule_extensions(self):
        self._grant_schedule_defaults_permissions()
        extensions = {"core": {"label": "Morning clinic"}}
        data = self.generate_schedule_data(
            valid_from=(timezone.localdate() + timedelta(days=1)).isoformat(),
            valid_to=(timezone.localdate() + timedelta(days=2)).isoformat(),
        )
        response = self.client.post(
            self.base_url, {**data, "extensions": extensions}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["extensions"], extensions)
        schedule = Schedule.objects.get(external_id=response.data["id"])
        self.assertEqual(schedule.extensions, extensions)

        url = self._get_schedule_url(schedule.external_id)
        updated = {"core": {"label": "Afternoon clinic"}}
        for changes, code in [
            ({"extensions": updated}, status.HTTP_200_OK),
            ({}, status.HTTP_200_OK),
            ({"extensions": {"core": {"label": 5}}}, status.HTTP_400_BAD_REQUEST),
        ]:
            with self.subTest(changes=changes):
                response = self.client.put(url, {**data, **changes}, format="json")
                self.assertEqual(response.status_code, code)
                schedule.refresh_from_db()
                self.assertEqual(schedule.extensions, updated)

        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["extensions"], updated)

        response = self.client.get(
            self.base_url,
            {
                "resource_type": self.resource.resource_type,
                "resource_id": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        schedules = {item["id"]: item for item in response.data["results"]}
        self.assertEqual(schedules[str(schedule.external_id)]["extensions"], updated)

    def _grant_schedule_defaults_permissions(self):
        role = self.create_role_with_permissions(
            [
                SchedulePermissions.can_write_schedule.name,
                SchedulePermissions.can_list_schedule.name,
                SchedulePermissions.can_list_booking.name,
            ]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        return role

    @staticmethod
    def _care_team_member(user, role_code="NURSE", *, internal=False):
        return {
            "user_id": user.id if internal else str(user.external_id),
            "role": {
                "code": role_code,
                "system": "local",
                "version": None,
                "display": None,
            },
        }

    def test_schedule_encounter_type_and_questionnaire_are_stored_and_returned(self):
        self._grant_schedule_defaults_permissions()
        questionnaire_id = "test-appointment-intake"
        data = self.generate_schedule_data(
            valid_from=(timezone.localdate() + timedelta(days=1)).isoformat(),
            valid_to=(timezone.localdate() + timedelta(days=2)).isoformat(),
            encounter_type="amb",
            questionnaire_id=questionnaire_id,
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        schedule = Schedule.objects.get(external_id=response.data["id"])
        self.assertEqual(schedule.encounter_type, "amb")
        self.assertEqual(schedule.questionnaire_id, questionnaire_id)
        self.assertEqual(response.data["encounter_type"], "amb")
        self.assertEqual(response.data["questionnaire_id"], questionnaire_id)

        response = self.client.get(self._get_schedule_url(schedule.external_id))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["encounter_type"], "amb")
        self.assertEqual(response.data["questionnaire_id"], questionnaire_id)

        response = self.client.get(
            self.base_url,
            {
                "resource_type": self.resource.resource_type,
                "resource_id": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        schedules = {item["id"]: item for item in response.data["results"]}
        listed_schedule = schedules[str(schedule.external_id)]
        self.assertEqual(listed_schedule["encounter_type"], "amb")
        self.assertEqual(listed_schedule["questionnaire_id"], questionnaire_id)

    def test_update_schedule_encounter_type_and_questionnaire(self):
        self._grant_schedule_defaults_permissions()
        data = {
            "name": self.schedule.name,
            "is_public": self.schedule.is_public,
            "valid_from": self.schedule.valid_from,
            "valid_to": self.schedule.valid_to,
        }
        questionnaire_id = "test-appointment-intake"
        updated_questionnaire_id = str(uuid4())
        for changes, expected_encounter_type, expected_questionnaire_id in [
            (
                {"encounter_type": "amb", "questionnaire_id": questionnaire_id},
                "amb",
                questionnaire_id,
            ),
            ({}, "amb", questionnaire_id),
            ({"encounter_type": "imp"}, "imp", questionnaire_id),
            (
                {"questionnaire_id": updated_questionnaire_id},
                "imp",
                updated_questionnaire_id,
            ),
            ({"encounter_type": None, "questionnaire_id": None}, None, None),
        ]:
            with self.subTest(changes=changes):
                response = self.client.put(
                    self._get_schedule_url(self.schedule.external_id),
                    {**data, **changes},
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.schedule.refresh_from_db()
                self.assertEqual(self.schedule.encounter_type, expected_encounter_type)
                self.assertEqual(
                    response.data["encounter_type"], expected_encounter_type
                )
                self.assertEqual(
                    self.schedule.questionnaire_id, expected_questionnaire_id
                )
                self.assertEqual(
                    response.data["questionnaire_id"], expected_questionnaire_id
                )

    def test_schedule_rejects_invalid_encounter_type(self):
        self._grant_schedule_defaults_permissions()
        data = self.generate_schedule_data(
            valid_from=(timezone.localdate() + timedelta(days=1)).isoformat(),
            valid_to=(timezone.localdate() + timedelta(days=2)).isoformat(),
            encounter_type="invalid-type",
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Schedule.objects.count(), 1)

        response = self.client.put(
            self._get_schedule_url(self.schedule.external_id), data, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.schedule.refresh_from_db()
        self.assertIsNone(self.schedule.encounter_type)

    def test_create_schedule_with_organizations_and_care_team(self):
        role = self._grant_schedule_defaults_permissions()
        organization = self.create_facility_organization(facility=self.facility)
        member = self.create_user()
        for member_organization in [self.organization, organization]:
            self.attach_role_facility_organization_user(
                member_organization, member, role
            )

        response = self.client.post(
            self.base_url,
            self.generate_schedule_data(
                organizations=[
                    str(organization.external_id),
                    str(self.organization.external_id),
                    str(organization.external_id),
                ],
                care_team=[
                    self._care_team_member(member),
                    self._care_team_member(self.user, "TREATING_DOCTOR"),
                ],
            ),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        schedule = Schedule.objects.get(external_id=response.data["id"])
        self.assertCountEqual(
            schedule.organizations, [organization.id, self.organization.id]
        )
        self.assertEqual(
            schedule.care_team,
            [
                self._care_team_member(member, internal=True),
                self._care_team_member(self.user, "TREATING_DOCTOR", internal=True),
            ],
        )
        self.assertCountEqual(
            [organization["id"] for organization in response.data["organizations"]],
            [str(organization.external_id), str(self.organization.external_id)],
        )
        self.assertEqual(
            [member["member"]["id"] for member in response.data["care_team"]],
            [str(member.external_id), str(self.user.external_id)],
        )
        self.assertEqual(
            [member["role"] for member in response.data["care_team"]],
            [
                self._care_team_member(member)["role"],
                self._care_team_member(self.user, "TREATING_DOCTOR")["role"],
            ],
        )

    def test_update_schedule_defaults_can_be_replaced_preserved_and_cleared(self):
        role = self._grant_schedule_defaults_permissions()
        self.schedule.organizations = [self.organization.id]
        self.schedule.care_team = [self._care_team_member(self.user, internal=True)]
        self.schedule.save()
        organization = self.create_facility_organization(facility=self.facility)
        member = self.create_user()
        self.attach_role_facility_organization_user(organization, member, role)
        url = self._get_schedule_url(self.schedule.external_id)
        data = {
            "name": self.schedule.name,
            "is_public": self.schedule.is_public,
            "valid_from": self.schedule.valid_from,
            "valid_to": self.schedule.valid_to,
        }

        for changes, expected_organizations, expected_care_team in [
            (
                {"organizations": [str(organization.external_id)]},
                [organization.id],
                [self._care_team_member(self.user, internal=True)],
            ),
            ({}, [organization.id], [self._care_team_member(self.user, internal=True)]),
            (
                {"care_team": [self._care_team_member(member, "TREATING_DOCTOR")]},
                [organization.id],
                [self._care_team_member(member, "TREATING_DOCTOR", internal=True)],
            ),
            ({"organizations": [], "care_team": []}, [], []),
        ]:
            with self.subTest(changes=changes):
                response = self.client.put(url, {**data, **changes}, format="json")
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.schedule.refresh_from_db()
                self.assertEqual(self.schedule.organizations, expected_organizations)
                self.assertEqual(self.schedule.care_team, expected_care_team)

    def test_schedule_defaults_are_exposed_in_staff_details_and_omitted_from_lists(
        self,
    ):
        role = self._grant_schedule_defaults_permissions()
        url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["organizations"], [])
        self.assertEqual(response.data["care_team"], [])

        member = self.create_user()
        self.attach_role_facility_organization_user(self.organization, member, role)
        self.schedule.organizations = [self.organization.id]
        self.schedule.care_team = [
            self._care_team_member(self.user, "TREATING_DOCTOR", internal=True),
            self._care_team_member(member, internal=True),
        ]
        self.schedule.save()
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        organizations = response.data["organizations"]
        care_team = response.data["care_team"]
        self.assertEqual(organizations[0]["id"], str(self.organization.external_id))
        self.assertEqual(organizations[0]["name"], self.organization.name)
        self.assertEqual(care_team[0]["member"]["id"], str(self.user.external_id))
        self.assertEqual(care_team[0]["member"]["username"], self.user.username)
        self.assertEqual(
            care_team[0]["role"],
            self._care_team_member(self.user, "TREATING_DOCTOR")["role"],
        )
        self.assertEqual(care_team[1]["member"]["id"], str(member.external_id))
        self.assertEqual(care_team[1]["role"], self._care_team_member(member)["role"])

        response = self.client.get(
            self.base_url,
            {
                "resource_type": self.resource.resource_type,
                "resource_id": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("organizations", response.data["results"][0])
        self.assertNotIn("care_team", response.data["results"][0])

        booking = self.create_booking()
        response = self.client.get(
            reverse(
                "appointments-detail",
                kwargs={
                    "facility_external_id": self.facility.external_id,
                    "external_id": booking.external_id,
                },
            )
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        appointment_schedule = response.data["token_slot"]["availability"]["schedule"]
        self.assertEqual(appointment_schedule["organizations"], organizations)
        self.assertEqual(appointment_schedule["care_team"], care_team)

        response = self.client.get(
            reverse(
                "appointments-list",
                kwargs={"facility_external_id": self.facility.external_id},
            ),
            {
                "resource_type": self.resource.resource_type,
                "resource_ids": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        appointment_schedule = response.data["results"][0]["token_slot"][
            "availability"
        ]["schedule"]
        self.assertNotIn("organizations", appointment_schedule)
        self.assertNotIn("care_team", appointment_schedule)

        otp_schedule = TokenBookingOTPReadSpec.serialize(booking).to_json()[
            "token_slot"
        ]["availability"]["schedule"]
        self.assertNotIn("organizations", otp_schedule)
        self.assertNotIn("care_team", otp_schedule)

    def test_create_schedule_rejects_invalid_organizations_and_care_team(self):
        role = self._grant_schedule_defaults_permissions()
        other_facility = self.create_facility(user=self.user)
        other_organization = self.create_facility_organization(facility=other_facility)
        deleted_organization = self.create_facility_organization(
            facility=self.facility, deleted=True
        )
        unaffiliated_user = self.create_user()
        other_user = self.create_user()
        deleted_user = self.create_user(deleted=True)
        inactive_user = self.create_user(is_active=False)
        self.attach_role_facility_organization_user(
            other_organization, other_user, role
        )
        self.attach_role_facility_organization_user(
            self.organization, deleted_user, role
        )
        self.attach_role_facility_organization_user(
            self.organization, inactive_user, role
        )

        for field, invalid_ids in [
            (
                "organizations",
                [
                    uuid4(),
                    other_organization.external_id,
                    deleted_organization.external_id,
                ],
            ),
            (
                "care_team",
                [
                    uuid4(),
                    unaffiliated_user.external_id,
                    other_user.external_id,
                    deleted_user.external_id,
                    inactive_user.external_id,
                ],
            ),
        ]:
            for invalid_id in invalid_ids:
                with self.subTest(field=field, invalid_id=invalid_id):
                    value = str(invalid_id)
                    if field == "care_team":
                        value = {
                            "user_id": value,
                            "role": self._care_team_member(self.user)["role"],
                        }
                    response = self.client.post(
                        self.base_url,
                        self.generate_schedule_data(**{field: [value]}),
                        format="json",
                    )
                    self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Schedule.objects.count(), 1)

    def test_update_schedule_rejects_invalid_defaults_without_saving(self):
        self._grant_schedule_defaults_permissions()
        self.schedule.organizations = [self.organization.id]
        self.schedule.care_team = [self._care_team_member(self.user, internal=True)]
        self.schedule.save()
        data = {
            "name": "Invalid update",
            "is_public": self.schedule.is_public,
            "valid_from": self.schedule.valid_from,
            "valid_to": self.schedule.valid_to,
        }
        for field in ["organizations", "care_team"]:
            with self.subTest(field=field):
                value = str(uuid4())
                if field == "care_team":
                    value = {
                        "user_id": value,
                        "role": self._care_team_member(self.user)["role"],
                    }
                response = self.client.put(
                    self._get_schedule_url(self.schedule.external_id),
                    {**data, field: [value]},
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.schedule.refresh_from_db()
                self.assertEqual(self.schedule.name, "Test Schedule")
                self.assertEqual(self.schedule.organizations, [self.organization.id])
                self.assertEqual(
                    self.schedule.care_team,
                    [self._care_team_member(self.user, internal=True)],
                )

    def test_create_schedule_rejects_duplicate_members_and_invalid_roles(self):
        self._grant_schedule_defaults_permissions()
        member = self._care_team_member(self.user)
        for care_team in [
            [member, self._care_team_member(self.user, "TREATING_DOCTOR")],
            [{"user_id": str(self.user.external_id)}],
            [{**member, "role": {"system": "local"}}],
            [{**member, "role": "NURSE"}],
        ]:
            with self.subTest(care_team=care_team):
                response = self.client.post(
                    self.base_url,
                    self.generate_schedule_data(care_team=care_team),
                    format="json",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Schedule.objects.count(), 1)

    def test_create_schedule_with_overlapping_availability(self):
        """Schedule creation fails when availability sessions overlap"""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        schedule_data = self.generate_schedule_data(
            availabilities=[
                {
                    "name": "Availability 1",
                    "slot_type": SlotTypeOptions.appointment.value,
                    "slot_size_in_minutes": 30,
                    "tokens_per_slot": 1,
                    "create_tokens": True,
                    "reason": "Regular schedule",
                    "availability": [
                        {
                            "day_of_week": 1,
                            "start_time": "09:00:00",
                            "end_time": "13:00:00",
                        },
                    ],
                },
                {
                    "name": "Availability 2",
                    "slot_type": SlotTypeOptions.appointment.value,
                    "slot_size_in_minutes": 30,
                    "tokens_per_slot": 1,
                    "create_tokens": True,
                    "reason": "Regular schedule",
                    "availability": [
                        {
                            "day_of_week": 1,
                            "start_time": "08:00:00",
                            "end_time": "10:00:00",
                        },
                    ],
                },
            ]
        )
        response = self.client.post(self.base_url, schedule_data, format="json")
        self.assertContains(
            response, "Availability time ranges are overlapping", status_code=400
        )

    def test_create_schedule_with_user_not_part_of_facility(self):
        """Users cannot write schedules for user not belonging to the facility."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        user = self.create_user()
        schedule_data = self.generate_schedule_data(
            resource_id=user.external_id,
        )
        response = self.client.post(self.base_url, schedule_data, format="json")
        self.assertContains(
            response, "Schedule User is not part of the facility", status_code=400
        )

    def test_create_schedule_with_valid_from_date_less_than_current_date(self):
        """Users cannot create schedules starting before today's date."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        schedule_data = self.generate_schedule_data(
            valid_from=(timezone.localdate() - timedelta(days=1)).isoformat()
        )
        response = self.client.post(self.base_url, schedule_data, format="json")
        self.assertContains(
            response,
            "Date cannot be before the current date",
            status_code=400,
        )

    def test_create_schedule_with_valid_to_date_less_than_current_date(self):
        """Users cannot create schedules ending before today's date."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        schedule_data = self.generate_schedule_data(
            valid_to=(timezone.localdate() - timedelta(days=1)).isoformat()
        )
        response = self.client.post(self.base_url, schedule_data, format="json")
        self.assertContains(
            response,
            "Date cannot be before the current date",
            status_code=400,
        )

    def test_create_schedule_with_valid_to_date_less_than_valid_from_date(self):
        """Users cannot create schedule with valid_to date less than valid_from date"""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        now = timezone.make_naive(timezone.now())
        schedule_data = self.generate_schedule_data(
            valid_to=now + timedelta(minutes=10),
            valid_from=now + timedelta(minutes=30),
        )
        response = self.client.post(self.base_url, schedule_data, format="json")
        self.assertContains(
            response,
            "Valid from cannot be greater than valid to",
            status_code=400,
        )

    def test_update_schedule_with_permissions(self):
        """Users with can_write_user_schedule permission can update schedules."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        updated_data = {
            "name": "Updated Schedule Name",
            "is_public": False,
            "valid_from": self.schedule.valid_from,
            "valid_to": self.schedule.valid_to,
        }
        update_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.put(update_url, updated_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Updated Schedule Name")

    def test_update_schedule_with_valid_from_after_valid_to_fails(self):
        """Updating a schedule with valid_from greater than valid_to should fail with 400."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        updated_data = {
            "name": "Updated Schedule Name",
            "is_public": False,
            "valid_from": self.schedule.valid_to,
            "valid_to": self.schedule.valid_from,
        }
        update_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.put(update_url, updated_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertContains(
            response,
            "Valid from cannot be greater than valid to",
            status_code=400,
        )

    def test_update_schedule_with_valid_from_after_valid_to_with_bookings_fails(self):
        """Updating a schedule with bookings where valid_from > valid_to returns 400 with period error."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_booking()

        updated_data = {
            "name": "Updated Schedule Name",
            "is_public": False,
            "valid_from": self.schedule.valid_to,
            "valid_to": self.schedule.valid_from,
        }
        update_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.put(update_url, updated_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertContains(
            response,
            "Valid from cannot be greater than valid to",
            status_code=400,
        )

    def test_update_schedule_with_mixed_timezone_validity_fails(self):
        """Updating a schedule with mixed timezone awareness for valid_from and valid_to returns 400."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        update_url = self._get_schedule_url(self.schedule.external_id)

        # Case 1: valid_from is timezone-aware, valid_to is naive
        updated_data = {
            "name": "Updated Schedule Name",
            "is_public": False,
            "valid_from": "2026-11-20T00:00:00Z",
            "valid_to": "2026-11-25T00:00:00",
        }
        response = self.client.put(update_url, updated_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertContains(
            response,
            "Valid from and valid to must both include or omit timezone information",
            status_code=400,
        )

        # Case 2: valid_from is naive, valid_to is timezone-aware
        updated_data["valid_from"] = "2026-11-20T00:00:00"
        updated_data["valid_to"] = "2026-11-25T00:00:00Z"
        response = self.client.put(update_url, updated_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertContains(
            response,
            "Valid from and valid to must both include or omit timezone information",
            status_code=400,
        )

    def test_update_schedule_without_permissions(self):
        """Users without can_write_user_schedule permission cannot update schedules."""
        # First create a schedule with permissions
        permissions = [
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        updated_data = {
            "name": "Updated Schedule Name",
            "is_public": False,
            "valid_from": self.schedule.valid_from,
            "valid_to": self.schedule.valid_to,
        }
        update_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.put(update_url, updated_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    # DELETE TESTS
    def test_delete_schedule_with_permissions(self):
        """Users with can_write_user_schedule permission can delete schedules."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        delete_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        self.availability.refresh_from_db()
        self.slot.refresh_from_db()

        self.assertTrue(self.availability.deleted)
        self.assertTrue(self.slot.deleted)

    def test_delete_schedule_without_permissions(self):
        """Users without can_write_user_schedule permission cannot delete schedules."""
        # First create a schedule with permissions
        permissions = [
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        delete_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_update_schedule_validity_with_booking_within_new_validity(self):
        """Test that schedule validity can be updated when bookings fall within the new validity period."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_booking()
        updated_data = {
            "name": "Updated Schedule Name",
            "is_public": False,
            "valid_from": self.schedule.valid_from,
            "valid_to": self.schedule.valid_to - timedelta(days=1),
        }
        update_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.put(update_url, updated_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_update_schedule_validity_with_booking_outside_new_validity(self):
        """Test that schedule validity cannot be updated when bookings fall outside the new validity period."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_booking(
            token_slot=self.create_slot(
                start_datetime=datetime.now(UTC) + timedelta(days=4),
                end_datetime=datetime.now(UTC) + timedelta(days=5),
            )
        )
        updated_data = {
            "name": "Updated Schedule Name",
            "is_public": False,
            "valid_from": self.schedule.valid_from,
            "valid_to": self.schedule.valid_from + timedelta(days=1),
        }
        update_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.put(update_url, updated_data, format="json")
        self.assertContains(
            response,
            status_code=400,
            text="Cannot modify schedule validity as it would exclude some allocated slots. Old range has 1 allocated slots while new range has 0 allocated slots.",
        )

    def test_delete_schedule_with_future_bookings(self):
        """Users cannot delete schedules with bookings present in the future."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_booking(
            token_slot=self.create_slot(
                start_datetime=datetime.now(UTC) + timedelta(days=4),
                end_datetime=datetime.now(UTC) + timedelta(days=5),
            )
        )
        delete_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.delete(delete_url)
        self.assertContains(
            response,
            status_code=400,
            text="Cannot delete schedule as there are future bookings associated with it",
        )

    def test_delete_schedule_with_future_cancelled_bookings(self):
        """Users cannot delete schedules with bookings present in the future."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_booking(
            token_slot=self.create_slot(
                start_datetime=datetime.now(UTC) + timedelta(days=4),
                end_datetime=datetime.now(UTC) + timedelta(days=5),
            ),
            status=BookingStatusChoices.cancelled.value,
        )
        delete_url = self._get_schedule_url(self.schedule.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestAvailabilityExceptionsViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=self.user,
            facility=self.facility,
        )
        self.client.force_authenticate(user=self.user)

        self.base_url = reverse(
            "schedule-exceptions-list",
            kwargs={"facility_external_id": self.facility.external_id},
        )

    def _get_exception_url(self, exception_id):
        """Helper to get the detail URL for a specific availability exception."""
        return reverse(
            "schedule-exceptions-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": exception_id,
            },
        )

    def create_exception(self, **kwargs):
        from care.emr.models import AvailabilityException

        valid_from = kwargs.get("valid_from", datetime.now(UTC).date())
        valid_to = kwargs.get(
            "valid_to", (datetime.now(UTC) + timedelta(days=1)).date()
        )
        return AvailabilityException.objects.create(
            resource=self.resource,
            valid_from=valid_from,
            valid_to=valid_to,
            start_time=kwargs.get("start_time", "09:00:00"),
            end_time=kwargs.get("end_time", "17:00:00"),
            reason=kwargs.get("reason", "Out of office"),
        )

    def generate_exception_data(self, **kwargs):
        """Helper to generate valid availability exception data."""
        valid_from = datetime.now(UTC).date()
        valid_to = (datetime.now(UTC) + timedelta(days=1)).date()

        return {
            "resource_type": SchedulableResourceTypeOptions.practitioner.value,
            "resource_id": str(self.user.external_id),
            "reason": "Out of office",
            "valid_from": valid_from.isoformat(),
            "valid_to": valid_to.isoformat(),
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            **kwargs,
        }

    def test_list_exceptions_with_permissions(self):
        """Users with can_list_user_schedule permission can list exceptions."""
        permissions = [SchedulePermissions.can_list_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_list_exceptions_without_permissions(self):
        """Users without can_list_user_schedule permission cannot list exceptions."""
        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": str(self.user.external_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_exceptions_filtered_by_month_range(self):
        """Test various valid_from and valid_to edge cases"""

        permissions = [SchedulePermissions.can_list_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        filter_from = datetime(2025, 6, 1).date()
        filter_to = filter_from + timedelta(days=29)

        within_range = self.create_exception(valid_from=filter_from, valid_to=filter_to)

        left_overlap = self.create_exception(
            valid_from=filter_from - timedelta(days=5),
            valid_to=filter_to,
        )

        right_overlap = self.create_exception(
            valid_from=filter_from,
            valid_to=filter_to + timedelta(days=5),
        )

        outside_range = self.create_exception(
            valid_from=filter_to + timedelta(days=5),
            valid_to=filter_to + timedelta(days=25),
        )

        response = self.client.get(
            self.base_url,
            {
                "resource_type": SchedulableResourceTypeOptions.practitioner.value,
                "resource_id": str(self.user.external_id),
                "valid_from": filter_from.isoformat(),
                "valid_to": filter_to.isoformat(),
            },
            format="json",
        )

        self.assertContains(response, str(within_range.external_id), status_code=200)
        self.assertContains(response, str(left_overlap.external_id), status_code=200)
        self.assertContains(response, str(right_overlap.external_id), status_code=200)
        self.assertNotContains(
            response, str(outside_range.external_id), status_code=200
        )

    def test_create_exception_with_permissions(self):
        """Users with can_write_user_schedule permission can create exceptions."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        exception_data = self.generate_exception_data()
        response = self.client.post(self.base_url, exception_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["reason"], exception_data["reason"])

    def test_create_exception_without_permissions(self):
        """Users without can_write_user_schedule permission cannot create exceptions."""
        exception_data = self.generate_exception_data()
        response = self.client.post(self.base_url, exception_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_exception_with_invalid_user_resource(self):
        """Users with can_write_user_schedule permission can create exceptions."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)

        user = self.create_user()
        facility = self.create_facility(user=user)
        organization = self.create_facility_organization(facility=facility)
        self.attach_role_facility_organization_user(organization, user, role)

        exception_data = self.generate_exception_data(resource_id=user.external_id)
        response = self.client.post(self.base_url, exception_data, format="json")
        self.assertContains(
            response, "Schedule User is not part of the facility", status_code=400
        )

    def test_create_exception_with_valid_from_date_less_than_current_date(self):
        """Users cannot create exception with valid_from date less than now date"""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        exception_data = self.generate_exception_data(
            valid_from=(datetime.now(UTC).date() - timedelta(days=1)).isoformat()
        )
        response = self.client.post(self.base_url, exception_data, format="json")
        self.assertContains(
            response,
            "Date cannot be before the current date",
            status_code=400,
        )

    def test_create_exception_with_valid_to_date_less_than_current_date(self):
        """Users cannot create exception with valid_to date less than now date"""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        exception_data = self.generate_exception_data(
            valid_to=(datetime.now(UTC).date() - timedelta(days=1)).isoformat()
        )
        response = self.client.post(self.base_url, exception_data, format="json")
        self.assertContains(
            response,
            "Date cannot be before the current date",
            status_code=400,
        )

    def test_create_exception_with_valid_to_date_less_than_valid_from_date(self):
        """Users cannot create exception with valid_to date less than now valid_from date"""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        exception_data = self.generate_exception_data(
            valid_to=(datetime.now(UTC).date() + timedelta(days=1)).isoformat(),
            valid_from=(datetime.now(UTC).date() + timedelta(days=4)).isoformat(),
        )
        response = self.client.post(self.base_url, exception_data, format="json")
        self.assertContains(
            response,
            "Valid from cannot be greater than valid to",
            status_code=400,
        )

    def test_delete_exception_with_permissions(self):
        """Users with can_write_user_schedule permission can delete exceptions."""
        permissions = [
            SchedulePermissions.can_write_schedule.name,
            SchedulePermissions.can_list_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        # First create an exception
        exception = self.create_exception()

        # Then delete it
        delete_url = self._get_exception_url(exception.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_delete_exception_without_permissions(self):
        """Users without can_write_user_schedule permission cannot delete exceptions."""
        role = self.create_role_with_permissions([])
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        exception = self.create_exception()

        delete_url = self._get_exception_url(exception.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_exception_with_bookings(self):
        """Test that creating an exception fails when there are conflicting bookings."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        # Create a schedule
        schedule = Schedule.objects.create(
            resource=self.resource,
            name="Test Schedule",
            valid_from=datetime.now(UTC) - timedelta(days=30),
            valid_to=datetime.now(UTC) + timedelta(days=30),
        )

        # Create an availability
        availability = Availability.objects.create(
            schedule=schedule,
            name="Test Availability",
            slot_type=SlotTypeOptions.appointment.value,
            slot_size_in_minutes=30,
            tokens_per_slot=1,
            create_tokens=False,
            reason="Regular schedule",
            availability=[
                {
                    "day_of_week": datetime.now(UTC).weekday(),
                    "start_time": "09:00:00",
                    "end_time": "17:00:00",
                }
            ],
        )

        # Create a slot for today
        slot_start = datetime.now(UTC).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        slot = TokenSlot.objects.create(
            resource=self.resource,
            availability=availability,
            start_datetime=slot_start,
            end_datetime=slot_start + timedelta(minutes=30),
            allocated=1,
        )

        # Create a booking for the slot
        patient = self.create_patient()
        TokenBooking.objects.create(
            token_slot=slot,
            patient=patient,
            booked_by=self.user,
            status=BookingStatusChoices.booked.value,
        )

        # Try to create an exception that overlaps with the booking
        exception_data = self.generate_exception_data(
            valid_from=slot_start.date().isoformat(),
            valid_to=slot_start.date().isoformat(),
            start_time="09:00:00",
            end_time="17:00:00",
        )

        response = self.client.post(self.base_url, exception_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertContains(
            response,
            "There are bookings during this exception",
            status_code=400,
        )

    def _setup_overlap_test(self):
        role = self.create_role_with_permissions(
            [SchedulePermissions.can_write_schedule.name]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        self.day = timezone.localdate() + timedelta(days=2)

    def _overlap_datetime(self, value, day_offset=0):
        return datetime.combine(
            self.day + timedelta(days=day_offset),
            time.fromisoformat(value),
            tzinfo=timezone.get_current_timezone(),
        )

    def _overlap_slot(
        self, start, end, allocated=0, day_offset=0, end_day_offset=None, resource=None
    ):
        return TokenSlot.objects.create(
            resource=resource or self.resource,
            start_datetime=self._overlap_datetime(start, day_offset),
            end_datetime=self._overlap_datetime(
                end, day_offset if end_day_offset is None else end_day_offset
            ),
            allocated=allocated,
        )

    def _post_overlap_exception(self, start="09:30", end="10:30", days=0):
        return self.client.post(
            self.base_url,
            self.generate_exception_data(
                valid_from=self.day.isoformat(),
                valid_to=(self.day + timedelta(days=days)).isoformat(),
                start_time=start,
                end_time=end,
            ),
            format="json",
        )

    def test_exception_rejects_overlapping_booked_slots_and_preserves_other_slots(self):
        self._setup_overlap_test()
        cases = [
            ("09:00", "10:00"),
            ("10:00", "11:00"),
            ("09:45", "10:15"),
            ("09:00", "11:00"),
            ("09:30", "10:30"),
            ("09:00", "09:30:01"),
            ("10:29:59", "11:00"),
        ]
        for start, end in cases:
            with self.subTest(start=start, end=end):
                try:
                    free_slot = self._overlap_slot("09:45", "10:00")
                    booked = self._overlap_slot(start, end, allocated=1)
                    patient = self.create_patient()
                    booking = TokenBooking.objects.create(
                        token_slot=booked,
                        patient=patient,
                        booked_by=self.user,
                        status=BookingStatusChoices.booked.value,
                    )
                    response = self._post_overlap_exception()
                    self.assertContains(
                        response,
                        "There are bookings during this exception",
                        status_code=400,
                    )
                    booked.refresh_from_db()
                    free_slot.refresh_from_db()
                    booking.refresh_from_db()
                    self.assertFalse(booked.deleted)
                    self.assertFalse(free_slot.deleted)
                    self.assertEqual(booking.status, BookingStatusChoices.booked.value)
                    self.assertFalse(
                        AvailabilityException.objects.filter(
                            resource=self.resource
                        ).exists()
                    )
                finally:
                    TokenSlot.objects.filter(resource=self.resource).update(
                        deleted=True
                    )
                    AvailabilityException.objects.filter(resource=self.resource).update(
                        deleted=True
                    )

    def test_exception_removes_overlapping_unbooked_slots(self):
        self._setup_overlap_test()
        slots = [
            self._overlap_slot(start, end)
            for start, end in [
                ("09:00", "10:00"),
                ("10:00", "11:00"),
                ("09:45", "10:15"),
                ("09:00", "11:00"),
                ("09:30", "10:30"),
            ]
        ]
        response = self._post_overlap_exception()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for slot in slots:
            slot.refresh_from_db()
            self.assertTrue(slot.deleted)

    def test_exception_preserves_adjacent_and_disjoint_slots(self):
        self._setup_overlap_test()
        for allocated in [0, 1]:
            with self.subTest(allocated=allocated):
                slots = [
                    self._overlap_slot(start, end, allocated=allocated)
                    for start, end in [
                        ("08:00", "09:00"),
                        ("08:30", "09:30"),
                        ("10:30", "11:30"),
                        ("11:30", "12:00"),
                    ]
                ]
                response = self._post_overlap_exception()
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                for slot in slots:
                    slot.refresh_from_db()
                    self.assertFalse(slot.deleted)
                    slot.delete()

    def test_exception_overlap_respects_date_range_and_resource(self):
        self._setup_overlap_test()
        other_user = self.create_user()
        other_facility = self.create_facility(user=other_user)
        other_resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=other_user,
            facility=other_facility,
        )
        unaffected = [
            self._overlap_slot("09:00", "10:00", allocated=1, day_offset=-1),
            self._overlap_slot("09:00", "10:00", allocated=1, day_offset=3),
            self._overlap_slot("09:00", "10:00", allocated=1, resource=other_resource),
        ]
        affected = [
            self._overlap_slot("09:00", "10:00", day_offset=offset)
            for offset in range(3)
        ]
        response = self._post_overlap_exception(days=2)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for slot in unaffected:
            slot.refresh_from_db()
            self.assertFalse(slot.deleted)
        for slot in affected:
            slot.refresh_from_db()
            self.assertTrue(slot.deleted)

    def test_exception_overlap_uses_local_time_across_utc_midnight(self):
        self._setup_overlap_test()
        with timezone.override("Asia/Kolkata"):
            overlapping = self._overlap_slot("01:00", "02:00")
            adjacent = self._overlap_slot("02:30", "03:30", allocated=1)
            response = self._post_overlap_exception("01:30", "02:30")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        overlapping.refresh_from_db()
        adjacent.refresh_from_db()
        self.assertTrue(overlapping.deleted)
        self.assertFalse(adjacent.deleted)

    def test_exception_rejects_booked_slot_crossing_midnight(self):
        self._setup_overlap_test()
        slot = self._overlap_slot("23:00", "00:00", allocated=1, end_day_offset=1)
        response = self._post_overlap_exception("23:30", "23:59:59")
        self.assertContains(
            response, "There are bookings during this exception", status_code=400
        )
        slot.refresh_from_db()
        self.assertFalse(slot.deleted)

    def test_exception_rejects_booked_slot_continuing_from_previous_day(self):
        self._setup_overlap_test()
        slot = self._overlap_slot("23:00", "01:00", allocated=1, end_day_offset=1)
        self.day += timedelta(days=1)
        response = self._post_overlap_exception("00:30", "01:30")
        self.assertContains(
            response, "There are bookings during this exception", status_code=400
        )
        slot.refresh_from_db()
        self.assertFalse(slot.deleted)

    def test_exception_preserves_slots_ending_when_next_day_exception_starts(self):
        self._setup_overlap_test()
        previous = self._overlap_slot("23:00", "00:30", allocated=1, end_day_offset=1)
        self.day += timedelta(days=1)
        response = self._post_overlap_exception("00:30", "01:30")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        previous.refresh_from_db()
        self.assertFalse(previous.deleted)

    def test_exception_removes_multiday_slot_overlapping_only_next_day(self):
        self._setup_overlap_test()
        overlapping = self._overlap_slot("11:00", "10:00", end_day_offset=1)
        outside_range = self._overlap_slot(
            "11:00", "12:00", day_offset=2, end_day_offset=3
        )
        response = self._post_overlap_exception(days=1)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        overlapping.refresh_from_db()
        outside_range.refresh_from_db()
        self.assertTrue(overlapping.deleted)
        self.assertFalse(outside_range.deleted)

    def test_empty_or_reversed_exception_preserves_slots(self):
        self._setup_overlap_test()
        slot = self._overlap_slot("09:00", "11:00", allocated=1)
        for start, end in [("10:00", "10:00"), ("10:30", "09:30")]:
            with self.subTest(start=start, end=end):
                response = self._post_overlap_exception(start, end)
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                slot.refresh_from_db()
                self.assertFalse(slot.deleted)


@ignore_warnings(category=RuntimeWarning, message=r".*received a naive datetime.*")
class TestAvailabilityViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.client.force_authenticate(user=self.user)
        self.resource = SchedulableResource.objects.create(
            resource_type=SchedulableResourceTypeOptions.practitioner.value,
            user=self.user,
            facility=self.facility,
        )
        self.schedule = self.create_schedule()
        self.availability = self.create_availability()
        self.slot = self.create_slot()

        self.base_url = reverse(
            "schedule-availability-list",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "schedule_external_id": self.schedule.external_id,
            },
        )

    def _get_availability_url(self, availability_id):
        """Helper to get the detail url for a specific availability."""
        return reverse(
            "schedule-availability-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "schedule_external_id": self.schedule.external_id,
                "external_id": availability_id,
            },
        )

    def create_schedule(self, **kwargs):
        from care.emr.models import Schedule

        schedule = Schedule.objects.create(
            resource=self.resource,
            name=kwargs.get("name", "Test Schedule"),
            valid_from=kwargs.get("valid_from", datetime.now(UTC)),
            valid_to=kwargs.get("valid_to", datetime.now(UTC) + timedelta(days=30)),
            is_public=kwargs.get("is_public", True),
        )
        for availability in kwargs.get("availabilities", []):
            schedule.availabilities.create(**availability)
        return schedule

    def create_availability(self, **kwargs):
        from care.emr.models import Availability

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
                        "day_of_week": 1,
                        "start_time": "09:00:00",
                        "end_time": "13:00:00",
                    }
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

    def generate_availability_data(self, **kwargs):
        """Helper to generate valid availability data."""
        return {
            "name": "Morning Slot",
            "slot_type": SlotTypeOptions.appointment.value,
            "slot_size_in_minutes": 30,
            "tokens_per_slot": 1,
            "create_tokens": True,
            "reason": "Regular schedule",
            "availability": [
                {
                    "day_of_week": 2,
                    "start_time": "09:00:00",
                    "end_time": "13:00:00",
                }
            ],
            **kwargs,
        }

    def test_create_availability_with_permissions(self):
        """Users with can_write_user_schedule permission can create availability."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        availability_data = self.generate_availability_data()
        response = self.client.post(self.base_url, availability_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], availability_data["name"])

    def test_create_availability_overlapping_with_existing_availabilities(self):
        """Users cannot create availability that overlaps with existing availabilities."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_availability(
            availability=[
                {"day_of_week": 1, "start_time": "08:00:00", "end_time": "10:00:00"},
            ]
        )

        availability_data = self.generate_availability_data()
        response = self.client.post(self.base_url, availability_data, format="json")
        self.assertContains(
            response, "Availability time ranges are overlapping", status_code=400
        )

    def test_create_availability_not_overlapping_with_existing_availabilities(self):
        """Users can create availability that does not overlap with existing availabilities."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        self.create_availability(
            availability=[
                {"day_of_week": 1, "start_time": "14:00:00", "end_time": "20:00:00"},
            ]
        )

        availability_data = self.generate_availability_data()
        response = self.client.post(self.base_url, availability_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_availability_without_permissions(self):
        """Users without can_write_user_schedule permission cannot create availability."""
        availability_data = self.generate_availability_data()
        response = self.client.post(self.base_url, availability_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_availability_with_permissions(self):
        """Users with can_write_user_schedule permission can delete availability."""
        permissions = [
            SchedulePermissions.can_list_schedule.name,
            SchedulePermissions.can_write_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        delete_url = self._get_availability_url(self.availability.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        self.availability.refresh_from_db()
        self.slot.refresh_from_db()

        self.assertTrue(self.availability.deleted)
        self.assertTrue(self.slot.deleted)

    def test_delete_availability_without_permissions(self):
        """Users without can_write_user_schedule permission cannot delete availability."""
        permissions = [SchedulePermissions.can_list_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        delete_url = self._get_availability_url(self.availability.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_availability_without_queryset_list_permissions(self):
        """Users without can_list_user_schedule permission cannot delete availability."""
        delete_url = self._get_availability_url(self.availability.external_id)
        response = self.client.delete(delete_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_availability_with_future_bookings(self):
        """Users cannot delete availability with future bookings."""
        permissions = [
            SchedulePermissions.can_list_schedule.name,
            SchedulePermissions.can_write_schedule.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        token_slot = TokenSlot.objects.create(
            resource=self.resource,
            availability=self.availability,
            start_datetime=datetime.now(UTC) + timedelta(days=4),
            end_datetime=datetime.now(UTC) + timedelta(days=5),
        )
        TokenBooking.objects.create(
            token_slot=token_slot,
            patient=self.create_patient(),
            booked_by=self.user,
        )
        token_slot.allocated = 1
        token_slot.save()
        delete_url = self._get_availability_url(self.availability.external_id)
        response = self.client.delete(delete_url)
        self.assertContains(
            response,
            status_code=400,
            text="Cannot delete availability as there are future bookings associated with it",
        )

    def test_create_availability_validate_availability(self):
        """Test validation rules for overlapping time ranges when creating availability slots."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        # Try to create availability with overlapping time ranges for same day
        data = self.generate_availability_data(
            availability=[
                {
                    "day_of_week": 2,  # Monday
                    "start_time": "09:00:00",
                    "end_time": "13:00:00",
                },
                {
                    "day_of_week": 2,  # Same day (Monday)
                    "start_time": "12:00:00",  # Overlaps with previous range
                    "end_time": "17:00:00",
                },
            ]
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertContains(
            response, "Availability time ranges are overlapping", status_code=400
        )
        # Verify that non-overlapping ranges on same day are allowed
        data = self.generate_availability_data(
            availability=[
                {
                    "day_of_week": 2,
                    "start_time": "09:00:00",
                    "end_time": "12:00:00",
                },
                {
                    "day_of_week": 2,
                    "start_time": "13:00:00",  # No overlap
                    "end_time": "17:00:00",
                },
            ]
        )

        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Verify that overlapping times on different days are allowed
        data = self.generate_availability_data(
            availability=[
                {
                    "day_of_week": 3,  # Tuesday
                    "start_time": "09:00:00",
                    "end_time": "17:00:00",
                },
                {
                    "day_of_week": 4,  # Wednesday
                    "start_time": "09:00:00",  # Same time range but different day
                    "end_time": "17:00:00",
                },
            ]
        )

        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_availability_validate_duration_multiple_of_slot_size_in_minutes(
        self,
    ):
        """Test validation rules for ensuring availability duration is multiple of slot size in minutes."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        # Try to create availability with duration not multiple of slot size
        data = self.generate_availability_data(
            availability=[
                {
                    "day_of_week": 2,  # Monday
                    "start_time": "09:00:00",
                    "end_time": "13:13:00",
                },
            ]
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertContains(
            response,
            "Availability duration must be a multiple of slot size in minutes",
            status_code=400,
        )

    def test_create_availability_start_time_greater_than_end_time(self):
        """Test validation rules for ensuring start time is before end time."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        # Try to create availability with end time before start time
        data = self.generate_availability_data(
            availability=[
                {
                    "day_of_week": 1,  # Monday
                    "start_time": "13:00:00",
                    "end_time": "09:00:00",
                },
            ]
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertContains(
            response,
            "Start time must be earlier than end time",
            status_code=400,
        )

    def test_create_availability_total_slots_greater_than_max_slots(self):
        """Test validation rules for ensuring total_slots is not greater than maximum slots."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = self.generate_availability_data(
            slot_size_in_minutes=10,
            availability=[
                {
                    "day_of_week": 1,
                    "start_time": "10:00:00",
                    "end_time": "22:00:00",
                },
            ],
        )
        expected_error = f"Too many slots per availability. Maximum allowed is {settings.MAX_SLOTS_PER_AVAILABILITY} slots per availability session."
        response = self.client.post(self.base_url, data, format="json")
        self.assertContains(
            response,
            expected_error,
            status_code=400,
        )

    def test_create_availability_total_slots_equal_to_max_slots(self):
        """Test validation rules for ensuring total_slots is equal to maximum slots."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = self.generate_availability_data(
            slot_size_in_minutes=10,
            availability=[
                {
                    "day_of_week": 2,
                    "start_time": "09:00:00",
                    "end_time": "14:00:00",
                },
            ],
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_availability_total_slots_less_than_to_max_slots(self):
        """Test validation rules for ensuring total_slots is equal to maximum slots."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        data = self.generate_availability_data(
            slot_size_in_minutes=10,
            availability=[
                {
                    "day_of_week": 2,
                    "start_time": "09:00:00",
                    "end_time": "13:00:00",
                },
            ],
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_availability_validate_slot_type(self):
        """Test validation rules for different slot types when creating availability slots."""
        permissions = [SchedulePermissions.can_write_schedule.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(self.organization, self.user, role)

        # Test appointment type without slot_size_in_minutes
        data = self.generate_availability_data(
            slot_type=SlotTypeOptions.appointment.value,
            slot_size_in_minutes=None,
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertContains(
            response,
            "Slot size in minutes is required for appointment slots",
            status_code=400,
        )

        # Test appointment type without tokens_per_slot
        data = self.generate_availability_data(
            slot_type=SlotTypeOptions.appointment.value,
            tokens_per_slot=None,
        )
        response = self.client.post(self.base_url, data, format="json")
        self.assertContains(
            response,
            "Tokens per slot is required for appointment slots",
            status_code=400,
        )

        # Test open slot type (should accept without slot_size and tokens)
        data = self.generate_availability_data(
            slot_type=SlotTypeOptions.open.value,
            slot_size_in_minutes=30,  # These should be ignored
            tokens_per_slot=1,  # These should be ignored
        )

        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["slot_size_in_minutes"])
        self.assertIsNone(response.data["tokens_per_slot"])
