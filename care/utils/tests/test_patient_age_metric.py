from datetime import date

from django.test import SimpleTestCase
from freezegun import freeze_time

from care.emr.models.patient import Patient
from care.utils.evaluators.evaluation_metric.patient_age import PatientAgeMetric


@freeze_time("2026-11-15 12:00:00")
class PatientAgeMetricTests(SimpleTestCase):
    def assert_age(self, date_of_birth, value_type, age):
        metric = PatientAgeMetric(Patient(date_of_birth=date_of_birth))
        self.assertTrue(
            metric.evaluate_equality({"value": age, "value_type": value_type})
        )

    def test_age_in_days_counts_calendar_days(self):
        self.assert_age(date(2026, 11, 15), "days", 0)
        self.assert_age(date(2026, 10, 15), "days", 31)
        self.assert_age(date(2025, 11, 16), "days", 364)

    def test_age_in_months_and_years_counts_completed_units(self):
        self.assert_age(date(2025, 11, 16), "months", 11)
        self.assert_age(date(2025, 11, 15), "months", 12)
        self.assert_age(date(2025, 11, 16), "years", 0)
        self.assert_age(date(2025, 11, 15), "years", 1)

    def test_child_older_than_a_neonatal_range_does_not_match_it(self):
        metric = PatientAgeMetric(Patient(date_of_birth=date(2026, 10, 15)))

        self.assertFalse(
            metric.evaluate_in_range({"min": 0, "max": 30, "value_type": "days"})
        )
