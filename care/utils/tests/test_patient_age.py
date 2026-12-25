from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from freezegun import freeze_time
from rest_framework.exceptions import ValidationError

from care.emr.api.viewsets.patient import PatientViewSet
from care.emr.models import Organization
from care.emr.models.patient import Patient
from care.emr.resources.patient.otp_based_flow import PatientOTPWriteSpec
from care.emr.resources.patient.spec import PatientCreateSpec, PatientUpdateSpec
from care.utils.evaluators.evaluation_metric.patient_age import PatientAgeMetric


@override_settings(TIME_ZONE="Asia/Kolkata")
class PatientAgeLocalDateTests(SimpleTestCase):
    # 02:30 on 24 December in India, still 23 December in UTC
    AFTER_LOCAL_MIDNIGHT = datetime(2026, 12, 23, 21, 0, tzinfo=UTC)

    def assert_age_in_range(self, patient, value_type, age):
        rule = {"min": age, "max": age, "value_type": value_type}
        self.assertTrue(PatientAgeMetric(patient).evaluate_in_range(rule))

    @freeze_time(AFTER_LOCAL_MIDNIGHT)
    def test_newborn_is_zero_days_old_after_local_midnight(self):
        patient = Patient(date_of_birth=date(2026, 12, 24))

        self.assert_age_in_range(patient, "days", 0)

    @freeze_time(AFTER_LOCAL_MIDNIGHT)
    def test_age_increases_at_local_midnight_on_the_birthday(self):
        patient = Patient(date_of_birth=date(2008, 12, 24))

        self.assert_age_in_range(patient, "years", 18)
        self.assertEqual(patient.age, 18)
        self.assertEqual(patient.get_age(), "18 years")

    def test_age_at_death_uses_the_local_date(self):
        patient = Patient(
            date_of_birth=date(2008, 12, 24),
            deceased_datetime=self.AFTER_LOCAL_MIDNIGHT,
        )

        self.assert_age_in_range(patient, "years", 18)
        self.assertEqual(patient.age, 18)
        self.assertEqual(patient.get_age(), "18 years")

    # 02:30 on 1 January 2027 in India, still 2026 in UTC
    @freeze_time(datetime(2026, 12, 31, 21, 0, tzinfo=UTC))
    def test_submitted_age_is_kept_after_local_new_year(self):
        for spec_class, is_update in (
            (PatientCreateSpec, False),
            (PatientUpdateSpec, True),
            (PatientOTPWriteSpec, False),
        ):
            with (
                self.subTest(spec_class.__name__),
                patch.object(Organization.objects, "get", return_value=Organization()),
            ):
                patient = Patient()
                spec = spec_class.model_construct(
                    age=18, geo_organization=uuid4(), pincode=682001
                )
                spec.perform_extra_deserialization(is_update, patient)

                self.assertEqual(patient.age, 18)
                self.assert_age_in_range(patient, "years", 18)

    def validate_dates(self, deceased_datetime, date_of_birth=None, age=None):
        PatientViewSet().validate_data(
            SimpleNamespace(
                date_of_birth=date_of_birth,
                age=age,
                deceased_datetime=deceased_datetime,
            )
        )

    def test_birth_and_death_on_the_same_local_day_is_valid(self):
        self.validate_dates(self.AFTER_LOCAL_MIDNIGHT, date_of_birth=date(2026, 12, 24))

    @freeze_time(datetime(2026, 12, 31, 21, 0, tzinfo=UTC))
    def test_birth_year_after_death_is_rejected_after_local_new_year(self):
        with self.assertRaises(ValidationError):
            self.validate_dates(datetime(2025, 6, 1, 12, 0, tzinfo=UTC), age=1)
