import datetime
from secrets import choice
from unittest.mock import patch
from uuid import uuid4

import phonenumbers
from django.db import transaction
from django.test import override_settings
from django.urls import reverse
from model_bakery import baker
from phonenumbers import PhoneNumberFormat, PhoneNumberType
from rest_framework import status

from care.emr.locks.billing import PatientCreateLock
from care.emr.models.patient import (
    Patient,
    PatientIdentifier,
    PatientIdentifierConfig,
    PatientUser,
)
from care.emr.models.tag_config import TagConfig
from care.emr.resources.patient.spec import BloodGroupChoices, GenderChoices
from care.emr.signals.patient.facility_name_identifier import (
    FacilityPatientNameIdentifierConfig,
)
from care.emr.signals.patient.name_identifier import NameIdentifierConfig
from care.emr.signals.patient.phone_number_identifier import PhoneNumberIdentifierConfig
from care.security.permissions.patient import PatientPermissions
from care.security.permissions.patient_identifier_config import (
    PatientIdentifierConfigPermissions,
)
from care.security.permissions.schedule import SchedulePermissions
from care.security.permissions.tag_config import TagConfigPermissions
from care.security.permissions.token import TokenPermissions
from care.utils.lock import ObjectLocked
from care.utils.pagination.care_pagination import CareLimitOffsetPagination
from care.utils.tests.base import CareAPITestBase
from care.utils.time_util import care_now

PATIENT_WRITE_PERMISSIONS = [
    PatientPermissions.can_create_patient.name,
    PatientPermissions.can_write_patient.name,
    PatientPermissions.can_list_patients.name,
]


def generate_random_valid_phone_number() -> str:
    regions = ["US", "IN", "GB", "DE", "FR", "JP", "AU", "CA"]
    example_number = phonenumbers.example_number_for_type(
        choice(regions), PhoneNumberType.MOBILE
    )
    if example_number:
        return phonenumbers.format_number(example_number, PhoneNumberFormat.E164)
    raise ValueError("Unable to generate a valid phone number")


class TestPatientViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        NameIdentifierConfig.CACHED_CONFIG = {}
        PhoneNumberIdentifierConfig.CACHED_CONFIG = {}
        FacilityPatientNameIdentifierConfig.CACHED_CONFIG = {}
        PatientCreateLock().release()

        self.base_url = reverse("patient-list")
        self.user = self.create_user()
        self.superuser = self.create_super_user()
        self.role = self.create_role_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.geo_organization = self.create_organization(org_type="govt")
        self.facility = self.create_facility(user=self.superuser)
        self.facility_organization = self.create_facility_organization(
            facility=self.facility, org_type="govt"
        )

    # Helpers

    def create_user_with_permissions(self, permissions, organization=None):
        user = self.create_user()
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(
            organization or self.geo_organization, user, role
        )
        return user

    def create_facility_user_with_permissions(self, permissions, user=None):
        user = user or self.create_user()
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(
            self.facility_organization, user, role
        )
        return user

    def generate_patient_data(self, **kwargs):
        data = {
            "name": self.fake.name(),
            "gender": choice(list(GenderChoices)),
            "address": self.fake.address(),
            "permanent_address": self.fake.address(),
            "pincode": self.fake.random_int(min=100000, max=999999),
            "blood_group": choice(list(BloodGroupChoices)),
            "phone_number": generate_random_valid_phone_number(),
            "emergency_phone_number": generate_random_valid_phone_number(),
            "geo_organization": str(self.geo_organization.external_id),
            "date_of_birth": "1990-01-01",
        }
        data.update(kwargs)
        return data

    def create_patient_via_api(self, user, **kwargs):
        self.client.force_authenticate(user=user)
        PatientCreateLock().release()
        return self.client.post(
            self.base_url, self.generate_patient_data(**kwargs), format="json"
        )

    def make_patient(self, **kwargs):
        data = {
            "name": self.fake.name(),
            "gender": GenderChoices.female.value,
            "phone_number": generate_random_valid_phone_number(),
            "blood_group": BloodGroupChoices.unknown.value,
            "date_of_birth": datetime.date(1990, 1, 1),
            "geo_organization": self.geo_organization,
            "created_by": self.superuser,
        }
        data.update(kwargs)
        return Patient.objects.create(**data)

    def get_detail_url(self, patient):
        return reverse("patient-detail", kwargs={"external_id": patient.external_id})

    def get_action_url(self, action, patient=None):
        if patient is None:
            return reverse(f"patient-{action}")
        return reverse(f"patient-{action}", kwargs={"external_id": patient.external_id})

    def get_result_ids(self, response):
        return [result["id"] for result in response.data["results"]]

    def get_identifier_values(self, identifiers, config):
        # Only look at the given config, auto maintained identifiers (e.g. phone
        # number) may also be present depending on the environment settings
        return [
            identifier["value"]
            for identifier in identifiers
            if str(
                identifier["config"]["id"]
                if isinstance(identifier["config"], dict)
                else identifier["config"]
            )
            == str(config.external_id)
        ]

    def create_identifier_config(self, facility=None, **config):
        return PatientIdentifierConfig.objects.create(
            status="active",
            facility=facility,
            config={
                "use": "official",
                "system": f"test-identifier-{uuid4()}",
                "required": False,
                "unique": False,
                "regex": "",
                "display": "Test Identifier",
                **config,
            },
        )

    def create_tag_config(self, **kwargs):
        data = {
            "status": "active",
            "display": "Test Tag",
            "category": "clinical",
            "resource": "patient",
        }
        data.update(kwargs)
        return TagConfig.objects.create(**data)

    def create_schedulable_resource(self, facility):
        return baker.make(
            "emr.SchedulableResource",
            facility=facility,
            resource_type="practitioner",
            user=self.create_user(),
        )

    def create_booking(self, patient, facility):
        resource = self.create_schedulable_resource(facility)
        schedule = baker.make("emr.Schedule", resource=resource)
        slot = baker.make(
            "emr.TokenSlot",
            resource=resource,
            availability=baker.make("emr.Availability", schedule=schedule),
            start_datetime=care_now(),
            end_datetime=care_now() + datetime.timedelta(hours=1),
        )
        return baker.make(
            "emr.TokenBooking",
            token_slot=slot,
            patient=patient,
            booked_by=self.superuser,
            status="booked",
            note="",
        )

    def create_token(self, patient, facility):
        resource = self.create_schedulable_resource(facility)
        return baker.make(
            "emr.Token",
            patient=patient,
            facility=facility,
            queue=baker.make("emr.TokenQueue", facility=facility, resource=resource),
            category=baker.make(
                "emr.TokenCategory", facility=facility, resource_type="practitioner"
            ),
            number=1,
            status="CREATED",
            note="",
            created_by=self.superuser,
        )

    # Create

    def test_create_patient_unauthenticated(self):
        """Unauthenticated users cannot create a patient."""
        response = self.client.post(self.base_url, {}, format="json")
        self.assertContains(
            response,
            "Authentication credentials were not provided.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_create_patient_with_empty_data(self):
        """Creating a patient with an empty payload reports every required field."""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(self.base_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = {error["loc"][0]: error["msg"] for error in response.data["errors"]}
        self.assertEqual(
            errors,
            {
                "name": "Field required",
                "gender": "Field required",
                "phone_number": "Field required",
                "geo_organization": "Field required",
            },
        )

    def test_create_patient_with_permission(self):
        """A user with create permission in a geo organization can create a patient."""
        user = self.create_user_with_permissions(
            [PatientPermissions.can_create_patient.name]
        )
        response = self.create_patient_via_api(user, name="John Doe")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient = Patient.objects.get(external_id=response.data["id"])
        self.assertEqual(patient.name, "John Doe")
        self.assertEqual(patient.created_by, user)
        self.assertEqual(patient.year_of_birth, 1990)

    def test_create_patient_with_facility_organization_permission(self):
        """A user with create permission in a facility organization can create a patient."""
        user = self.create_facility_user_with_permissions(
            [PatientPermissions.can_create_patient.name]
        )
        response = self.create_patient_via_api(user)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_patient_without_permission(self):
        """A user without create permission cannot create a patient."""
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        response = self.create_patient_via_api(user)
        self.assertContains(
            response,
            "Cannot Create Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_create_patient_with_invalid_phone_number(self):
        """Invalid phone numbers are rejected."""
        for phone_number in ["12345", "abcdef", "+1234567890123456", ""]:
            with self.subTest(phone_number=phone_number):
                response = self.create_patient_via_api(
                    self.superuser, phone_number=phone_number
                )
            self.assertContains(
                response,
                "value is not a valid phone number",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    def test_create_patient_with_valid_phone_number(self):
        """Valid mobile numbers from different regions are accepted."""
        for _ in range(5):
            phone_number = generate_random_valid_phone_number()
            with self.subTest(phone_number=phone_number):
                response = self.create_patient_via_api(
                    self.superuser, phone_number=phone_number
                )
                self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_patient_with_invalid_geo_organization(self):
        """Unknown or non-govt geo organizations are rejected."""
        non_govt_organization = self.create_organization(org_type="team")
        for geo_organization in [str(uuid4()), str(non_govt_organization.external_id)]:
            with self.subTest(geo_organization=geo_organization):
                response = self.create_patient_via_api(
                    self.superuser, geo_organization=geo_organization
                )
                self.assertContains(
                    response,
                    "Geo Organization does not exist",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

    def test_create_patient_with_age(self):
        """Creating with age clears date of birth and derives year of birth."""
        response = self.create_patient_via_api(self.superuser, age=30)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["date_of_birth"])
        self.assertEqual(response.data["year_of_birth"], care_now().year - 30)

    def test_create_patient_with_missing_optional_fields(self):
        """Optional fields default to empty values when omitted."""
        self.client.force_authenticate(user=self.superuser)
        data = self.generate_patient_data()
        data.pop("pincode")
        data.pop("blood_group")
        response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["pincode"])
        self.assertFalse(response.data["blood_group"])
        self.assertIsNone(response.data["deceased_datetime"])

    def test_create_patient_with_tags(self):
        """Instance tags sent during creation are applied to the patient."""
        tag = self.create_tag_config()
        response = self.create_patient_via_api(
            self.superuser, tags=[{"tag": str(tag.external_id)}]
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        tags = [t["display"] for t in response.data["instance_tags"]]
        self.assertEqual(tags, ["Test Tag"])

    def test_create_patient_when_lock_is_held(self):
        """Creation fails without saving when the patient create lock is held."""
        patient_count = Patient.objects.count()
        self.client.force_authenticate(user=self.superuser)
        with patch("care.emr.api.viewsets.patient.PatientCreateLock") as lock_class:
            lock_class.return_value.acquire.side_effect = ObjectLocked
            response = self.client.post(
                self.base_url, self.generate_patient_data(), format="json"
            )
        self.assertContains(
            response,
            "Patient creation failed, try again after a while",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(Patient.objects.count(), patient_count)

    def test_create_patient_releases_lock_after_commit(self):
        """The create lock is released only after the transaction commits."""
        self.client.force_authenticate(user=self.superuser)
        with (
            patch("care.emr.api.viewsets.patient.PatientCreateLock") as lock_class,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                self.base_url, self.generate_patient_data(), format="json"
            )
            lock_class.return_value.release.assert_not_called()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        lock_class.return_value.release.assert_called_once()

    def test_create_patient_failure_rolls_back_and_releases_lock(self):
        """A failure during creation rolls back the patient and releases the lock."""
        # A facility scoped config passes validation but is rejected while saving
        facility_config = self.create_identifier_config(facility=self.facility)
        patient_count = Patient.objects.count()
        self.client.force_authenticate(user=self.superuser)
        data = self.generate_patient_data(
            identifiers=[{"config": str(facility_config.external_id), "value": "X"}]
        )
        with patch("care.emr.api.viewsets.patient.PatientCreateLock") as lock_class:
            response = self.client.post(self.base_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Patient.objects.count(), patient_count)
        lock_class.return_value.release.assert_called_once()

    # Create - identifiers

    @override_settings(MAINTAIN_PATIENT_PHONE_NUMBER_IDENTIFIER=True)
    def test_phone_identifier_config_is_cached_only_after_commit(self):
        self.addCleanup(PhoneNumberIdentifierConfig.CACHED_CONFIG.clear)
        with transaction.atomic():
            self.make_patient()
            transaction.set_rollback(True)
        self.assertFalse(PhoneNumberIdentifierConfig.CACHED_CONFIG)

        with self.captureOnCommitCallbacks(execute=True):
            patient = self.make_patient()
            self.assertFalse(PhoneNumberIdentifierConfig.CACHED_CONFIG)

        identifier = PatientIdentifier.objects.get(
            patient=patient,
            config__config__system=PhoneNumberIdentifierConfig.IDENTIFIER_SYSTEM,
        )
        self.assertEqual(identifier.value, patient.phone_number)
        self.assertIn(
            identifier.config, PhoneNumberIdentifierConfig.CACHED_CONFIG.values()
        )

    def test_create_patient_with_identifier(self):
        """Identifiers sent during creation are saved for the patient."""
        config = self.create_identifier_config()
        response = self.create_patient_via_api(
            self.superuser,
            identifiers=[{"config": str(config.external_id), "value": "ID-1"}],
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            PatientIdentifier.objects.filter(
                patient__external_id=response.data["id"], config=config, value="ID-1"
            ).exists()
        )

    def test_create_patient_with_duplicate_unique_identifier(self):
        """A unique identifier value cannot be reused by another patient."""
        config = self.create_identifier_config(unique=True)
        identifiers = [{"config": str(config.external_id), "value": "UNIQUE-1"}]
        response = self.create_patient_via_api(self.superuser, identifiers=identifiers)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        response = self.create_patient_via_api(self.superuser, identifiers=identifiers)
        self.assertContains(
            response,
            f"Identifier config {config.config['system']} is not unique",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_create_patient_with_duplicate_non_unique_identifier(self):
        """A non-unique identifier value can be shared by patients."""
        config = self.create_identifier_config(unique=False)
        identifiers = [{"config": str(config.external_id), "value": "SHARED-1"}]
        for _ in range(2):
            response = self.create_patient_via_api(
                self.superuser, identifiers=identifiers
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_patient_with_empty_unique_identifier(self):
        """Empty values skip the uniqueness check of an identifier."""
        config = self.create_identifier_config(unique=True)
        identifiers = [{"config": str(config.external_id), "value": ""}]
        for _ in range(2):
            response = self.create_patient_via_api(
                self.superuser, identifiers=identifiers
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_patient_with_empty_required_identifier(self):
        """A required identifier cannot be empty."""
        config = self.create_identifier_config(required=True)
        response = self.create_patient_via_api(
            self.superuser,
            identifiers=[{"config": str(config.external_id), "value": ""}],
        )
        self.assertContains(
            response,
            f"Identifier config {config.config['system']} is required",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_create_patient_with_identifier_not_matching_regex(self):
        """Identifier values must match the configured regex."""
        config = self.create_identifier_config(regex=r"^\d{3}$")
        response = self.create_patient_via_api(
            self.superuser,
            identifiers=[{"config": str(config.external_id), "value": "abc"}],
        )
        self.assertContains(
            response,
            f"Identifier config {config.config['system']} is not valid",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_create_patient_ignores_auto_maintained_identifier_value(self):
        """Auto maintained identifiers use the default value, not the request value."""
        config = self.create_identifier_config(
            auto_maintained=True, default_value="'GENERATED'"
        )
        response = self.create_patient_via_api(
            self.superuser,
            identifiers=[{"config": str(config.external_id), "value": "OVERRIDE"}],
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        identifier = PatientIdentifier.objects.get(
            patient__external_id=response.data["id"], config=config
        )
        self.assertEqual(identifier.value, "GENERATED")

    # Create / update - date of birth and death validations

    def test_create_patient_with_date_of_birth_after_death(self):
        """Date of birth cannot be after the date of death."""
        response = self.create_patient_via_api(
            self.superuser,
            date_of_birth=(care_now() - datetime.timedelta(days=365))
            .date()
            .isoformat(),
            deceased_datetime=care_now() - datetime.timedelta(days=730),
        )
        self.assertContains(
            response,
            "Date of birth cannot be after the date of death",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_create_patient_with_future_deceased_datetime(self):
        """Deceased datetime cannot be in the future."""
        response = self.create_patient_via_api(
            self.superuser,
            deceased_datetime=care_now() + datetime.timedelta(days=10),
        )
        self.assertContains(
            response,
            "Deceased datetime cannot be in the future",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_create_patient_with_age_still_validates_date_of_birth(self):
        """Date of birth is validated against death even when age is sent."""
        response = self.create_patient_via_api(
            self.superuser,
            age=30,
            date_of_birth="2000-01-01",
            deceased_datetime=care_now().replace(year=1999),
        )
        self.assertContains(
            response,
            "Date of birth cannot be after the date of death",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_update_patient_with_age_after_death_year(self):
        """Updating age cannot place the birth year after the death year."""
        patient = self.make_patient(
            date_of_birth=datetime.date(1950, 1, 1),
            deceased_datetime=care_now() - datetime.timedelta(days=730),
        )
        self.client.force_authenticate(user=self.superuser)
        response = self.client.patch(
            self.get_detail_url(patient), {"age": 0}, format="json"
        )
        self.assertContains(
            response,
            "Year of birth cannot be after the year of death",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_update_patient_deceased_before_existing_date_of_birth(self):
        """Deceased datetime cannot be before the stored date of birth."""
        patient = self.make_patient(date_of_birth=datetime.date(2000, 1, 1))
        self.client.force_authenticate(user=self.superuser)
        response = self.client.patch(
            self.get_detail_url(patient),
            {"deceased_datetime": care_now().replace(year=1999).isoformat()},
            format="json",
        )
        self.assertContains(
            response,
            "Date of birth cannot be after the date of death",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # Retrieve

    def test_retrieve_patient_as_superuser(self):
        """A superuser can retrieve any patient."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(patient.external_id))

    def test_retrieve_patient_with_list_permission(self):
        """A user with list permission in the patient's organization can retrieve it."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_retrieve_patient_with_clinical_data_permission(self):
        """A user with clinical data permission can retrieve the patient."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_view_clinical_data.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_retrieve_patient_linked_directly_to_user(self):
        """A user linked directly to the patient can retrieve it."""
        patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        user = self.create_user()
        PatientUser.objects.create(
            user=user, patient=patient, role=self.create_role_with_permissions([])
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_retrieve_patient_from_another_organization(self):
        """A user cannot retrieve a patient from another organization."""
        patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_retrieve_patient_without_permission(self):
        """A user without any patient permission cannot retrieve it."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(PATIENT_GLOBAL_EDIT_ACCESS_ENABLED=True)
    def test_retrieve_patient_with_global_edit_access(self):
        """Global edit access allows retrieving any patient."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_retrieve_nonexistent_patient(self):
        """Retrieving an unknown patient returns 404."""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(
            reverse("patient-detail", kwargs={"external_id": uuid4()})
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_retrieve_patient_with_facility_without_tag_permission(self):
        """Facility context requires permission to read facility tags."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(
            self.get_detail_url(patient), {"facility": self.facility.external_id}
        )
        self.assertContains(
            response,
            "Cannot view facility tags",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_retrieve_patient_with_facility_with_tag_permission(self):
        """Facility tags are returned when the user can read facility tags."""
        tag = self.create_tag_config(facility=self.facility, display="Facility Tag")
        patient = self.make_patient(facility_tags={str(self.facility.id): [tag.id]})
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.create_facility_user_with_permissions(
            [TagConfigPermissions.can_read_tag_config.name], user=user
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(
            self.get_detail_url(patient), {"facility": self.facility.external_id}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [t["display"] for t in response.data["facility_tags"]], ["Facility Tag"]
        )

    # List

    def test_list_patients_as_superuser(self):
        """A superuser can list all patients."""
        patients = [self.make_patient(), self.make_patient()]
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        result_ids = self.get_result_ids(response)
        for patient in patients:
            self.assertIn(str(patient.external_id), result_ids)

    def test_list_patients_only_from_user_organization(self):
        """Users only see patients from their organizations."""
        patient = self.make_patient()
        other_patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(str(patient.external_id), self.get_result_ids(response))
        self.assertNotIn(str(other_patient.external_id), self.get_result_ids(response))

    def test_list_patients_without_permission(self):
        """A user without list permission gets an empty list."""
        self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"], [])

    def test_list_patients_linked_directly_to_user(self):
        """Patients linked directly to a user are listed for that user."""
        patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        user = self.create_user()
        PatientUser.objects.create(
            user=user, patient=patient, role=self.create_role_with_permissions([])
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.base_url)
        self.assertEqual(self.get_result_ids(response), [str(patient.external_id)])

    def test_list_patients_filter_by_organization(self):
        """The organization filter includes patients of child organizations."""
        child_organization = self.create_organization(
            org_type="govt", parent=self.geo_organization
        )
        parent_patient = self.make_patient()
        child_patient = self.make_patient(geo_organization=child_organization)
        self.client.force_authenticate(user=self.superuser)

        response = self.client.get(
            self.base_url, {"organization": self.geo_organization.external_id}
        )
        self.assertCountEqual(
            self.get_result_ids(response),
            [str(parent_patient.external_id), str(child_patient.external_id)],
        )

        response = self.client.get(
            self.base_url, {"organization": child_organization.external_id}
        )
        self.assertEqual(
            self.get_result_ids(response), [str(child_patient.external_id)]
        )

    def test_list_patients_filter_by_invalid_organization(self):
        """Filtering by an unknown organization returns 404."""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(self.base_url, {"organization": uuid4()})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_list_patients_filter_by_name_and_phone_number(self):
        """Patients can be filtered by name and phone number."""
        patient = self.make_patient(name=f"Alice {uuid4()}")
        self.make_patient(name="Bob")
        self.client.force_authenticate(user=self.superuser)

        response = self.client.get(self.base_url, {"name": patient.name.lower()})
        self.assertEqual(self.get_result_ids(response), [str(patient.external_id)])

        response = self.client.get(
            self.base_url, {"phone_number": patient.phone_number}
        )
        self.assertIn(str(patient.external_id), self.get_result_ids(response))

    # Update

    def test_update_patient_as_superuser(self):
        """A superuser can update any patient."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Updated Name")

    def test_update_patient_with_write_permission(self):
        """A user with write permission can update the patient."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient.refresh_from_db()
        self.assertEqual(patient.name, "Updated Name")
        self.assertEqual(patient.updated_by, user)

    def test_update_patient_linked_directly_with_write_role(self):
        """A user linked directly with a write role can update the patient."""
        patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        user = self.create_user()
        PatientUser.objects.create(
            user=user,
            patient=patient,
            role=self.create_role_with_permissions(PATIENT_WRITE_PERMISSIONS),
        )
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_update_patient_through_active_encounter_in_facility(self):
        """Facility users can update patients with an active encounter there."""
        patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        self.create_encounter(patient, self.facility, self.facility_organization)
        user = self.create_facility_user_with_permissions(
            [
                *PATIENT_WRITE_PERMISSIONS,
                PatientPermissions.can_view_clinical_data.name,
            ]
        )
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @override_settings(PATIENT_GLOBAL_EDIT_ACCESS_ENABLED=True)
    def test_update_patient_from_another_organization_with_global_edit_access(self):
        """Global edit access allows updating patients from other organizations."""
        patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @override_settings(PATIENT_GLOBAL_EDIT_ACCESS_ENABLED=False)
    def test_update_patient_from_another_organization(self):
        """Without global edit access, patients from other organizations are hidden."""
        patient = self.make_patient(
            geo_organization=self.create_organization(org_type="govt")
        )
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_update_patient_without_write_permission(self):
        """A user without write permission cannot update the patient."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [
                PatientPermissions.can_create_patient.name,
                PatientPermissions.can_list_patients.name,
            ]
        )
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertContains(
            response, "Cannot Update Patient", status_code=status.HTTP_403_FORBIDDEN
        )

    def test_update_patient_with_only_list_permission(self):
        """A user with only list permission cannot update the patient."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_update_patient_age_and_date_of_birth(self):
        """Updating age clears date of birth and updating date of birth sets year of birth."""
        patient = self.make_patient(date_of_birth=datetime.date(1993, 1, 10))
        self.client.force_authenticate(user=self.superuser)
        url = self.get_detail_url(patient)

        response = self.client.patch(url, {"age": 33}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["date_of_birth"])
        self.assertEqual(response.data["year_of_birth"], care_now().year - 33)

        response = self.client.patch(
            url, {"date_of_birth": "1992-01-10"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["date_of_birth"], "1992-01-10")
        self.assertEqual(response.data["year_of_birth"], 1992)

    def test_update_patient_keeps_fields_missing_from_request(self):
        """Fields missing from a partial update keep their values."""
        patient = self.make_patient(
            blood_group=BloodGroupChoices.A_positive.value,
            deceased_datetime=care_now() - datetime.timedelta(days=2),
        )
        self.client.force_authenticate(user=self.superuser)
        response = self.client.patch(
            self.get_detail_url(patient), {"name": "Updated Name"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["blood_group"], BloodGroupChoices.A_positive)
        self.assertIsNotNone(response.data["deceased_datetime"])

    def test_update_patient_geo_organization(self):
        """The geo organization of a patient can be changed."""
        patient = self.make_patient()
        new_organization = self.create_organization(org_type="govt")
        self.client.force_authenticate(user=self.superuser)
        response = self.client.patch(
            self.get_detail_url(patient),
            {"geo_organization": str(new_organization.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["geo_organization"]["id"], str(new_organization.external_id)
        )

    def test_update_patient_identifiers(self):
        """Identifiers can be added, changed and removed through update."""
        patient = self.make_patient()
        config = self.create_identifier_config()
        url = self.get_detail_url(patient)
        self.client.force_authenticate(user=self.superuser)

        def update_identifier(value):
            response = self.client.patch(
                url,
                {"identifiers": [{"config": str(config.external_id), "value": value}]},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            return list(
                PatientIdentifier.objects.filter(
                    patient=patient, config=config
                ).values_list("value", flat=True)
            )

        self.assertEqual(update_identifier("NEW"), ["NEW"])
        self.assertEqual(update_identifier("UPDATED"), ["UPDATED"])
        self.assertEqual(update_identifier(""), [])
        # Removing an identifier that does not exist is a no-op
        self.assertEqual(update_identifier(""), [])

    def test_update_patient_ignores_auto_maintained_identifier(self):
        """Auto maintained identifiers are not changed through update."""
        patient = self.make_patient()
        config = self.create_identifier_config(auto_maintained=True)
        identifier = PatientIdentifier.objects.create(
            patient=patient, config=config, value="MAINTAINED"
        )
        self.client.force_authenticate(user=self.superuser)
        response = self.client.patch(
            self.get_detail_url(patient),
            {"identifiers": [{"config": str(config.external_id), "value": "IGNORE"}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        identifier.refresh_from_db()
        self.assertEqual(identifier.value, "MAINTAINED")

    def test_update_patient_deceased_as_superuser(self):
        """A superuser can mark a patient as deceased."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.patch(
            self.get_detail_url(patient),
            {"deceased_datetime": care_now() - datetime.timedelta(days=2)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data["deceased_datetime"])

    def test_update_patient_deceased_with_write_permission(self):
        """A user with write permission can mark a patient as deceased."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient),
            {"deceased_datetime": care_now() - datetime.timedelta(days=2)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data["deceased_datetime"])

    def test_update_patient_deceased_without_write_permission(self):
        """A user without write permission cannot mark a patient as deceased."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient),
            {"deceased_datetime": care_now() - datetime.timedelta(days=2)},
            format="json",
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_update_patient_cannot_clear_deceased_datetime(self):
        """Deceased datetime cannot be cleared through update."""
        patient = self.make_patient(
            deceased_datetime=care_now() - datetime.timedelta(days=2)
        )
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.patch(
            self.get_detail_url(patient), {"deceased_datetime": None}, format="json"
        )
        self.assertContains(
            response, "deceased_datetime", status_code=status.HTTP_400_BAD_REQUEST
        )

    # Delete

    def test_delete_patient_as_superuser(self):
        """A superuser can delete a patient."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.delete(self.get_detail_url(patient))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Patient.objects.filter(id=patient.id).exists())

    def test_delete_patient_as_non_superuser(self):
        """Only superusers can delete a patient."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.delete(self.get_detail_url(patient))
        self.assertContains(
            response, "Cannot delete patient", status_code=status.HTTP_403_FORBIDDEN
        )
        self.assertTrue(Patient.objects.filter(id=patient.id).exists())

    # Search

    def test_search_without_phone_number_or_config(self):
        """Search needs either a phone number or an identifier config."""
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(self.get_action_url("search"), {}, format="json")
        self.assertContains(
            response,
            "Either phone number or config is required",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_search_by_phone_number(self):
        """Searching by phone number returns partial patient details."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search"),
            {"phone_number": patient.phone_number},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["partial"])
        partial_ids = [r["partial_id"] for r in response.data["results"]]
        self.assertIn(str(patient.external_id)[:5], partial_ids)
        self.assertNotIn("address", response.data["results"][0])

    def test_search_respects_page_size(self):
        """Search returns at most page_size results."""
        phone_number = generate_random_valid_phone_number()
        for _ in range(3):
            self.make_patient(phone_number=phone_number)
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search"),
            {"phone_number": phone_number, "page_size": 2},
            format="json",
        )
        self.assertEqual(len(response.data["results"]), 2)

    def test_search_with_unknown_config(self):
        """Searching with an unknown identifier config fails."""
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search"),
            {"config": str(uuid4()), "value": "ID-1"},
            format="json",
        )
        self.assertContains(
            response, "Config not found", status_code=status.HTTP_400_BAD_REQUEST
        )

    def test_search_by_config_without_value(self):
        """Searching by identifier config needs a value."""
        config = self.create_identifier_config()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search"),
            {"config": str(config.external_id)},
            format="json",
        )
        self.assertContains(
            response, "Value is required", status_code=status.HTTP_400_BAD_REQUEST
        )

    def test_search_by_identifier_exact_match(self):
        """Identifier search matches the full value by default."""
        patient = self.make_patient()
        config = self.create_identifier_config()
        PatientIdentifier.objects.create(patient=patient, config=config, value="AB 12")
        self.client.force_authenticate(user=self.create_user())
        url = self.get_action_url("search")

        response = self.client.post(
            url, {"config": str(config.external_id), "value": "AB 12"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["partial"])
        self.assertEqual(self.get_result_ids(response), [str(patient.external_id)])

        response = self.client.post(
            url, {"config": str(config.external_id), "value": "AB"}, format="json"
        )
        self.assertEqual(response.data["results"], [])

    def test_search_by_identifier_partial_match(self):
        """Partial search matches when every term is in the value."""
        patient = self.make_patient()
        config = self.create_identifier_config(
            retrieve_config={"retrieve_partial_search": True}
        )
        PatientIdentifier.objects.create(
            patient=patient, config=config, value="John Smith"
        )
        self.client.force_authenticate(user=self.create_user())
        url = self.get_action_url("search")

        response = self.client.post(
            url, {"config": str(config.external_id), "value": "smith jo"}, format="json"
        )
        self.assertEqual(self.get_result_ids(response), [str(patient.external_id)])

        # Every term must match
        response = self.client.post(
            url, {"config": str(config.external_id), "value": "john doe"}, format="json"
        )
        self.assertEqual(response.data["results"], [])

    def test_search_by_identifier_with_year_of_birth_returns_partial(self):
        """Configs that need year of birth return partial details."""
        patient = self.make_patient()
        config = self.create_identifier_config(
            retrieve_config={"retrieve_with_year_of_birth": True}
        )
        PatientIdentifier.objects.create(patient=patient, config=config, value="ID-1")
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search"),
            {"config": str(config.external_id), "value": "ID-1"},
            format="json",
        )
        self.assertTrue(response.data["partial"])
        self.assertEqual(
            response.data["results"][0]["partial_id"], str(patient.external_id)[:5]
        )

    def test_search_by_facility_config_without_permission(self):
        """Facility identifier configs need read permission in the facility."""
        config = self.create_identifier_config(facility=self.facility)
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search"),
            {"config": str(config.external_id), "value": "ID-1"},
            format="json",
        )
        self.assertContains(
            response,
            "Cannot search for patient identifier configs in this facility",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_search_by_facility_config_with_permission(self):
        """Facility identifier configs can be searched with read permission."""
        config = self.create_identifier_config(facility=self.facility)
        user = self.create_facility_user_with_permissions(
            [PatientIdentifierConfigPermissions.can_read_patient_identifier_config.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("search"),
            {"config": str(config.external_id), "value": "ID-1"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    # Search retrieve

    def test_search_retrieve_success(self):
        """The patient is returned when phone, year of birth and partial id match."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search-retrieve"),
            {
                "phone_number": patient.phone_number,
                "year_of_birth": patient.year_of_birth,
                "partial_id": str(patient.external_id)[:5],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(patient.external_id))

    def test_search_retrieve_with_wrong_details(self):
        """Search retrieve fails when any detail does not match."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        valid_data = {
            "phone_number": patient.phone_number,
            "year_of_birth": patient.year_of_birth,
            "partial_id": str(patient.external_id)[:5],
        }
        for field, wrong_value in [
            ("phone_number", "+19876543210"),
            ("year_of_birth", 1900),
            ("partial_id", "xxxxx"),
        ]:
            with self.subTest(field=field):
                response = self.client.post(
                    self.get_action_url("search-retrieve"),
                    {**valid_data, field: wrong_value},
                    format="json",
                )
                self.assertContains(
                    response,
                    "No valid patients found",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

    def test_search_retrieve_with_missing_fields(self):
        """Search retrieve reports every missing field."""
        self.client.force_authenticate(user=self.create_user())
        response = self.client.post(
            self.get_action_url("search-retrieve"), {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = {error["loc"][0]: error["msg"] for error in response.data["errors"]}
        self.assertEqual(
            errors,
            {
                "phone_number": "Field required",
                "year_of_birth": "Field required",
                "partial_id": "Field required",
            },
        )

    # Patient users

    def test_add_user_to_patient(self):
        """A superuser can link a user to a patient."""
        patient = self.make_patient()
        other_user = self.create_user()
        role = self.create_role_with_permissions([])
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("add-user", patient),
            {"user": str(other_user.external_id), "role": str(role.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            PatientUser.objects.filter(user=other_user, patient=patient).exists()
        )

    def test_add_user_to_patient_with_write_permission(self):
        """A user with write permission can link a user to a patient."""
        patient = self.make_patient()
        other_user = self.create_user()
        role = self.create_role_with_permissions([])
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("add-user", patient),
            {"user": str(other_user.external_id), "role": str(role.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            PatientUser.objects.filter(user=other_user, patient=patient).exists()
        )

    def test_add_duplicate_user_to_patient(self):
        """The same user cannot be linked twice."""
        patient = self.make_patient()
        other_user = self.create_user()
        role = self.create_role_with_permissions([])
        PatientUser.objects.create(user=other_user, patient=patient, role=role)
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("add-user", patient),
            {"user": str(other_user.external_id), "role": str(role.external_id)},
            format="json",
        )
        self.assertContains(
            response, "User already exists", status_code=status.HTTP_400_BAD_REQUEST
        )

    def test_add_unknown_user_to_patient(self):
        """Linking an unknown user returns 404."""
        patient = self.make_patient()
        role = self.create_role_with_permissions([])
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("add-user", patient),
            {"user": str(uuid4()), "role": str(role.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_add_user_to_patient_without_write_permission(self):
        """A user without write permission cannot link users."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        role = self.create_role_with_permissions([])
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("add-user", patient),
            {
                "user": str(self.create_user().external_id),
                "role": str(role.external_id),
            },
            format="json",
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_get_users_of_patient(self):
        """Users linked to the patient are listed."""
        patient = self.make_patient()
        other_user = self.create_user()
        PatientUser.objects.create(
            user=other_user, patient=patient, role=self.create_role_with_permissions([])
        )
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(self.get_action_url("get-users", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.get_result_ids(response), [str(other_user.external_id)])

    def test_get_users_of_patient_with_list_permission(self):
        """A user with list permission can view linked users."""
        patient = self.make_patient()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.get_action_url("get-users", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_get_users_of_patient_without_permission(self):
        """A user without permission cannot view linked users."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(self.get_action_url("get-users", patient))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_delete_user_from_patient(self):
        """A superuser can unlink a user from a patient."""
        patient = self.make_patient()
        other_user = self.create_user()
        PatientUser.objects.create(
            user=other_user, patient=patient, role=self.create_role_with_permissions([])
        )
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("delete-user", patient),
            {"user": str(other_user.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(
            PatientUser.objects.filter(user=other_user, patient=patient).exists()
        )

    def test_delete_user_from_patient_with_write_permission(self):
        """A user with write permission can unlink a user."""
        patient = self.make_patient()
        other_user = self.create_user()
        PatientUser.objects.create(
            user=other_user, patient=patient, role=self.create_role_with_permissions([])
        )
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("delete-user", patient),
            {"user": str(other_user.external_id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(
            PatientUser.objects.filter(user=other_user, patient=patient).exists()
        )

    def test_delete_user_not_linked_to_patient(self):
        """Unlinking a user that is not linked fails."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("delete-user", patient),
            {"user": str(self.create_user().external_id)},
            format="json",
        )
        self.assertContains(
            response, "User does not exist", status_code=status.HTTP_400_BAD_REQUEST
        )

    def test_delete_user_from_patient_without_write_permission(self):
        """A user without write permission cannot unlink users."""
        patient = self.make_patient()
        other_user = self.create_user()
        PatientUser.objects.create(
            user=other_user, patient=patient, role=self.create_role_with_permissions([])
        )
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("delete-user", patient),
            {"user": str(other_user.external_id)},
            format="json",
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )
        self.assertTrue(
            PatientUser.objects.filter(user=other_user, patient=patient).exists()
        )

    # Appointments

    def test_get_appointments_of_patient(self):
        """All appointments of the patient are listed across facilities."""
        patient = self.make_patient()
        other_facility = self.create_facility(user=self.superuser)
        bookings = [
            self.create_booking(patient, self.facility),
            self.create_booking(patient, other_facility),
        ]
        self.create_booking(self.make_patient(), self.facility)
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(self.get_action_url("get-appointments", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertCountEqual(
            self.get_result_ids(response),
            [str(booking.external_id) for booking in bookings],
        )

    def test_get_appointments_of_patient_without_pagination(self):
        """Appointments are returned as a plain list when pagination is disabled."""
        patient = self.make_patient()
        booking = self.create_booking(patient, self.facility)
        self.client.force_authenticate(user=self.superuser)
        with patch.object(CareLimitOffsetPagination, "default_limit", None):
            response = self.client.get(self.get_action_url("get-appointments", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [result["id"] for result in response.data], [str(booking.external_id)]
        )

    def test_get_appointments_of_patient_in_facility(self):
        """The facility filter only returns the patient's appointments in that facility."""
        patient = self.make_patient()
        booking = self.create_booking(patient, self.facility)
        self.create_booking(patient, self.create_facility(user=self.superuser))
        self.create_booking(self.make_patient(), self.facility)
        user = self.create_facility_user_with_permissions(
            [SchedulePermissions.can_list_booking.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(
            self.get_action_url("get-appointments", patient),
            {"facility": self.facility.external_id},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.get_result_ids(response), [str(booking.external_id)])

    def test_get_appointments_of_patient_with_list_permission(self):
        """A user with list permission can view the patient's appointments."""
        patient = self.make_patient()
        booking = self.create_booking(patient, self.facility)
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.get_action_url("get-appointments", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.get_result_ids(response), [str(booking.external_id)])

    def test_get_appointments_of_patient_without_permission(self):
        """A user without permission cannot view the patient's appointments."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(self.get_action_url("get-appointments", patient))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_get_appointments_in_facility_without_permission(self):
        """Listing facility appointments needs booking list permission."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(
            self.get_action_url("get-appointments", patient),
            {"facility": self.facility.external_id},
        )
        self.assertContains(
            response, "Cannot list bookings", status_code=status.HTTP_403_FORBIDDEN
        )

    def test_get_appointments_in_unknown_facility(self):
        """Filtering appointments by an unknown facility returns 404."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(
            self.get_action_url("get-appointments", patient), {"facility": uuid4()}
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # Tokens

    def test_get_tokens_of_patient(self):
        """All tokens of the patient are listed across facilities."""
        patient = self.make_patient()
        other_facility = self.create_facility(user=self.superuser)
        tokens = [
            self.create_token(patient, self.facility),
            self.create_token(patient, other_facility),
        ]
        self.create_token(self.make_patient(), self.facility)
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(self.get_action_url("get-tokens", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertCountEqual(
            self.get_result_ids(response),
            [str(token.external_id) for token in tokens],
        )

    def test_get_tokens_of_patient_without_pagination(self):
        """Tokens are returned as a plain list when pagination is disabled."""
        patient = self.make_patient()
        token = self.create_token(patient, self.facility)
        self.client.force_authenticate(user=self.superuser)
        with patch.object(CareLimitOffsetPagination, "default_limit", None):
            response = self.client.get(self.get_action_url("get-tokens", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [result["id"] for result in response.data], [str(token.external_id)]
        )

    def test_get_tokens_of_patient_in_facility(self):
        """The facility filter only returns the patient's tokens in that facility."""
        patient = self.make_patient()
        token = self.create_token(patient, self.facility)
        self.create_token(patient, self.create_facility(user=self.superuser))
        self.create_token(self.make_patient(), self.facility)
        user = self.create_facility_user_with_permissions(
            [TokenPermissions.can_list_token.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(
            self.get_action_url("get-tokens", patient),
            {"facility": self.facility.external_id},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.get_result_ids(response), [str(token.external_id)])

    def test_get_tokens_of_patient_with_list_permission(self):
        """A user with list permission can view the patient's tokens."""
        patient = self.make_patient()
        token = self.create_token(patient, self.facility)
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.get(self.get_action_url("get-tokens", patient))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.get_result_ids(response), [str(token.external_id)])

    def test_get_tokens_of_patient_without_permission(self):
        """A user without permission cannot view the patient's tokens."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(self.get_action_url("get-tokens", patient))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_get_tokens_in_facility_without_permission(self):
        """Listing facility tokens needs token list permission."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.create_user())
        response = self.client.get(
            self.get_action_url("get-tokens", patient),
            {"facility": self.facility.external_id},
        )
        self.assertContains(
            response, "Cannot list tokens", status_code=status.HTTP_403_FORBIDDEN
        )

    def test_get_tokens_in_unknown_facility(self):
        """Filtering tokens by an unknown facility returns 404."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.get(
            self.get_action_url("get-tokens", patient), {"facility": uuid4()}
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # Update identifier

    def test_update_identifier_creates_identifier(self):
        """A new identifier is created for the patient."""
        patient = self.make_patient()
        config = self.create_identifier_config()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": "ID-1"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.get_identifier_values(response.data["instance_identifiers"], config),
            ["ID-1"],
        )

    def test_update_identifier_with_write_permission(self):
        """A user with write permission can update an identifier."""
        patient = self.make_patient()
        config = self.create_identifier_config()
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": "ID-1"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            PatientIdentifier.objects.filter(
                patient=patient, config=config, value="ID-1"
            ).exists()
        )

    def test_update_identifier_changes_existing_value(self):
        """An existing identifier value is replaced."""
        patient = self.make_patient()
        config = self.create_identifier_config()
        PatientIdentifier.objects.create(patient=patient, config=config, value="OLD")
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": "NEW"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            list(
                PatientIdentifier.objects.filter(
                    patient=patient, config=config
                ).values_list("value", flat=True)
            ),
            ["NEW"],
        )

    def test_update_identifier_with_empty_value_removes_identifier(self):
        """An empty value removes the identifier."""
        patient = self.make_patient()
        config = self.create_identifier_config()
        PatientIdentifier.objects.create(patient=patient, config=config, value="OLD")
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": ""},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(
            PatientIdentifier.objects.filter(patient=patient, config=config).exists()
        )
        self.assertEqual(
            self.get_identifier_values(response.data["instance_identifiers"], config),
            [],
        )

    def test_update_identifier_with_empty_required_value(self):
        """A required identifier cannot be set to empty."""
        patient = self.make_patient()
        config = self.create_identifier_config(required=True)
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": ""},
            format="json",
        )
        self.assertContains(
            response, "Value is required", status_code=status.HTTP_400_BAD_REQUEST
        )

    def test_update_identifier_auto_maintained(self):
        """Auto maintained identifiers cannot be updated."""
        patient = self.make_patient()
        config = self.create_identifier_config(auto_maintained=True)
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": "ID-1"},
            format="json",
        )
        self.assertContains(
            response,
            "Cannot update auto maintained identifier",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_update_identifier_with_facility_config(self):
        """Facility identifiers are stored against the facility."""
        patient = self.make_patient()
        config = self.create_identifier_config(facility=self.facility)
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": "FAC-1"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        identifier = PatientIdentifier.objects.get(patient=patient, config=config)
        self.assertEqual(identifier.facility, self.facility)
        patient.refresh_from_db()
        self.assertEqual(
            self.get_identifier_values(
                patient.facility_identifiers[str(self.facility.id)], config
            ),
            ["FAC-1"],
        )

    def test_update_identifier_without_write_permission(self):
        """A user without write permission cannot update identifiers."""
        patient = self.make_patient()
        config = self.create_identifier_config()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("update-identifier", patient),
            {"config": str(config.external_id), "value": "ID-1"},
            format="json",
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    # Tags

    def test_set_instance_tags(self):
        """A superuser can set instance tags on a patient."""
        patient = self.make_patient()
        tag = self.create_tag_config()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("set-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [t["display"] for t in response.data["instance_tags"]], ["Test Tag"]
        )

    def test_set_instance_tags_with_write_and_apply_tag_permission(self):
        """A user with write and apply tag permissions can set instance tags."""
        patient = self.make_patient()
        tag = self.create_tag_config()
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.create_facility_user_with_permissions(
            [TagConfigPermissions.can_apply_tag_config.name], user=user
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("set-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [t["display"] for t in response.data["instance_tags"]], ["Test Tag"]
        )

    def test_set_instance_tags_without_apply_tag_permission(self):
        """Setting instance tags needs apply tag permission."""
        patient = self.make_patient()
        tag = self.create_tag_config()
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("set-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertContains(
            response,
            "You do not have permission to apply tag",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_set_instance_tag_already_set(self):
        """A tag that is already set cannot be set again."""
        tag = self.create_tag_config()
        patient = self.make_patient(instance_tags=[tag.id])
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("set-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertContains(
            response, "Tag already set", status_code=status.HTTP_400_BAD_REQUEST
        )

    def test_set_instance_tag_for_another_resource(self):
        """Tags of another resource type cannot be set on a patient."""
        patient = self.make_patient()
        tag = self.create_tag_config(resource="encounter")
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("set-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertContains(
            response,
            "Tag resource does not match resource type",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def test_set_instance_tags_without_write_permission(self):
        """A user without write permission cannot set instance tags."""
        patient = self.make_patient()
        tag = self.create_tag_config()
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("set-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_remove_instance_tags(self):
        """A superuser can remove instance tags from a patient."""
        tag = self.create_tag_config()
        patient = self.make_patient(instance_tags=[tag.id])
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("remove-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["instance_tags"], [])

    def test_remove_instance_tags_with_write_and_apply_tag_permission(self):
        """A user with write and apply tag permissions can remove instance tags."""
        tag = self.create_tag_config()
        patient = self.make_patient(instance_tags=[tag.id])
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.create_facility_user_with_permissions(
            [TagConfigPermissions.can_apply_tag_config.name], user=user
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("remove-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["instance_tags"], [])

    def test_remove_instance_tags_without_write_permission(self):
        """A user without write permission cannot remove instance tags."""
        tag = self.create_tag_config()
        patient = self.make_patient(instance_tags=[tag.id])
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("remove-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_remove_instance_tag_not_set(self):
        """Removing a tag that is not set fails."""
        patient = self.make_patient()
        tag = self.create_tag_config()
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("remove-instance-tags", patient),
            {"tags": [{"tag": str(tag.external_id)}]},
            format="json",
        )
        self.assertContains(
            response, "Tag not set", status_code=status.HTTP_400_BAD_REQUEST
        )

    def test_set_facility_tags(self):
        """A superuser can set facility tags on a patient."""
        patient = self.make_patient()
        tag = self.create_tag_config(facility=self.facility, display="Facility Tag")
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.get_action_url("set-facility-tags", patient),
            {
                "tags": [{"tag": str(tag.external_id)}],
                "facility": str(self.facility.external_id),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [t["display"] for t in response.data["facility_tags"]], ["Facility Tag"]
        )

    def test_set_facility_tags_with_write_and_tag_permissions(self):
        """A user with write and tag permissions can set facility tags."""
        patient = self.make_patient()
        tag = self.create_tag_config(facility=self.facility, display="Facility Tag")
        user = self.create_user_with_permissions(PATIENT_WRITE_PERMISSIONS)
        self.create_facility_user_with_permissions(
            [
                TagConfigPermissions.can_apply_tag_config.name,
                TagConfigPermissions.can_read_tag_config.name,
            ],
            user=user,
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("set-facility-tags", patient),
            {
                "tags": [{"tag": str(tag.external_id)}],
                "facility": str(self.facility.external_id),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [t["display"] for t in response.data["facility_tags"]], ["Facility Tag"]
        )

    def test_set_facility_tags_without_write_permission(self):
        """A user without write permission cannot set facility tags."""
        patient = self.make_patient()
        tag = self.create_tag_config(facility=self.facility)
        user = self.create_user_with_permissions(
            [PatientPermissions.can_list_patients.name]
        )
        self.client.force_authenticate(user=user)
        response = self.client.post(
            self.get_action_url("set-facility-tags", patient),
            {
                "tags": [{"tag": str(tag.external_id)}],
                "facility": str(self.facility.external_id),
            },
            format="json",
        )
        self.assertContains(
            response,
            "Cannot Update Patient",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    def test_remove_facility_tags(self):
        """A superuser can remove facility tags from a patient."""
        patient = self.make_patient()
        tag = self.create_tag_config(facility=self.facility)
        data = {
            "tags": [{"tag": str(tag.external_id)}],
            "facility": str(self.facility.external_id),
        }
        self.client.force_authenticate(user=self.superuser)
        self.client.post(
            self.get_action_url("set-facility-tags", patient), data, format="json"
        )
        response = self.client.post(
            self.get_action_url("remove-facility-tags", patient), data, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["facility_tags"], [])

    def test_remove_unknown_tag(self):
        """Removing a tag that does not exist fails without an internal error."""
        patient = self.make_patient()
        self.client.force_authenticate(user=self.superuser)
        for action, data in (
            ("remove-instance-tags", {}),
            ("remove-facility-tags", {"facility": str(self.facility.external_id)}),
        ):
            with self.subTest(action=action):
                response = self.client.post(
                    self.get_action_url(action, patient),
                    {"tags": [{"tag": str(uuid4())}], **data},
                    format="json",
                )
                self.assertContains(
                    response, "Tag not set", status_code=status.HTTP_400_BAD_REQUEST
                )

    def test_facility_tags_require_facility(self):
        """Facility tags cannot be set or removed without a facility."""
        patient = self.make_patient()
        tag = self.create_tag_config(facility=self.facility)
        self.client.force_authenticate(user=self.superuser)
        for action in ("set-facility-tags", "remove-facility-tags"):
            with self.subTest(action=action):
                response = self.client.post(
                    self.get_action_url(action, patient),
                    {"tags": [{"tag": str(tag.external_id)}]},
                    format="json",
                )
                self.assertContains(
                    response,
                    "Field required",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

    # Resurrect

    def test_resurrect_deceased_patient_as_superuser(self):
        """A superuser can resurrect a deceased patient."""
        self.client.force_authenticate(user=self.superuser)
        geo_organization = self.create_organization(org_type="govt")
        deceased_datetime = care_now() - datetime.timedelta(days=2)
        patient_data = self.generate_patient_data(
            geo_organization=geo_organization.external_id,
            deceased_datetime=deceased_datetime,
        )
        PatientCreateLock().release()
        response = self.client.post(self.base_url, patient_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient_id = response.data["id"]

        resurrect_url = reverse("patient-resurrect", kwargs={"external_id": patient_id})
        response = self.client.post(resurrect_url, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["deceased_datetime"])

    def test_resurrect_deceased_patient_as_non_superuser(self):
        """Only superusers can resurrect a patient."""
        self.client.force_authenticate(user=self.user)
        self.attach_role_facility_organization_user(
            facility_organization=self.facility_organization,
            user=self.user,
            role=self.role,
        )
        geo_organization = self.create_organization(org_type="govt")
        deceased_datetime = care_now() - datetime.timedelta(days=2)
        patient_data = self.generate_patient_data(
            geo_organization=geo_organization.external_id,
            deceased_datetime=deceased_datetime,
        )
        PatientCreateLock().release()
        response = self.client.post(self.base_url, patient_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient_id = response.data["id"]

        resurrect_url = reverse("patient-resurrect", kwargs={"external_id": patient_id})
        response = self.client.post(resurrect_url, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("detail", response.data)
        self.assertEqual(
            response.data["detail"],
            "User does not have permission to resurrect this patient",
        )

    def test_resurrect_non_deceased_patient(self):
        """Resurrecting a patient who is not deceased is a no-op."""
        self.client.force_authenticate(user=self.superuser)
        geo_organization = self.create_organization(org_type="govt")
        patient_data = self.generate_patient_data(
            geo_organization=geo_organization.external_id,
        )
        PatientCreateLock().release()
        response = self.client.post(self.base_url, patient_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient_id = response.data["id"]

        resurrect_url = reverse("patient-resurrect", kwargs={"external_id": patient_id})
        response = self.client.post(resurrect_url, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["deceased_datetime"])

    def test_update_patient_as_deceased_superuser(self):
        """A superuser can mark a patient as deceased."""
        self.client.force_authenticate(user=self.superuser)
        geo_organization = self.create_organization(org_type="govt")
        deceased_datetime = care_now() - datetime.timedelta(days=2)
        patient_data = self.generate_patient_data(
            geo_organization=geo_organization.external_id,
        )
        PatientCreateLock().release()
        response = self.client.post(self.base_url, patient_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient_id = response.data["id"]

        update_data = {"deceased_datetime": deceased_datetime}
        update_url = reverse("patient-detail", kwargs={"external_id": patient_id})
        response = self.client.patch(update_url, update_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data["deceased_datetime"])

    def test_update_patient_as_deceased_user_with_permission(self):
        """A user with write permission can mark a patient as deceased."""
        self.client.force_authenticate(user=self.user)
        geo_organization = self.create_organization(org_type="govt")
        deceased_datetime = care_now() - datetime.timedelta(days=2)
        patient_data = self.generate_patient_data(
            geo_organization=geo_organization.external_id,
        )
        role = self.create_role_with_permissions(
            permissions=[
                PatientPermissions.can_list_patients.name,
                PatientPermissions.can_create_patient.name,
                PatientPermissions.can_write_patient.name,
            ]
        )
        self.attach_role_organization_user(geo_organization, self.user, role)
        PatientCreateLock().release()
        response = self.client.post(self.base_url, patient_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient_id = response.data["id"]

        update_data = {"deceased_datetime": deceased_datetime}
        update_url = reverse("patient-detail", kwargs={"external_id": patient_id})
        response = self.client.patch(update_url, update_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data["deceased_datetime"])

    def test_update_patient_as_deceased_user_without_permission(self):
        """A user without write permission cannot mark a patient as deceased."""
        self.client.force_authenticate(user=self.user)
        geo_organization = self.create_organization(org_type="govt")
        role = self.create_role_with_permissions(
            permissions=[
                PatientPermissions.can_list_patients.name,
                PatientPermissions.can_create_patient.name,
            ]
        )
        self.attach_role_organization_user(geo_organization, self.user, role)
        deceased_datetime = care_now() - datetime.timedelta(days=2)
        patient_data = self.generate_patient_data(
            geo_organization=geo_organization.external_id,
        )
        PatientCreateLock().release()
        response = self.client.post(self.base_url, patient_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient_id = response.data["id"]

        update_data = {"deceased_datetime": deceased_datetime}
        update_url = reverse("patient-detail", kwargs={"external_id": patient_id})
        response = self.client.patch(update_url, update_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["detail"], "Cannot Update Patient")

    def test_update_deceased_patient_not_with_resurrect_endpoint(self):
        """Deceased datetime can only be cleared with the resurrect endpoint."""
        self.client.force_authenticate(user=self.user)
        geo_organization = self.create_organization(org_type="govt")
        role = self.create_role_with_permissions(
            permissions=[
                PatientPermissions.can_list_patients.name,
                PatientPermissions.can_create_patient.name,
                PatientPermissions.can_write_patient.name,
            ]
        )
        self.attach_role_organization_user(geo_organization, self.user, role)
        deceased_datetime = care_now() - datetime.timedelta(days=2)
        patient_data = self.generate_patient_data(
            geo_organization=geo_organization.external_id,
            deceased_datetime=deceased_datetime,
        )
        PatientCreateLock().release()
        response = self.client.post(self.base_url, patient_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        patient_id = response.data["id"]

        update_data = {"deceased_datetime": None}
        update_url = reverse("patient-detail", kwargs={"external_id": patient_id})
        response = self.client.patch(update_url, update_data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["errors"][0]["msg"], "Input should be a valid datetime"
        )
        self.assertIn("deceased_datetime", str(response.data))
