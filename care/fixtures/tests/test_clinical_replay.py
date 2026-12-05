import os
from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.condition import Condition
from care.emr.models.consent import Consent
from care.emr.models.encounter import Encounter
from care.emr.models.notes import NoteMessage, NoteThread
from care.emr.models.observation import Observation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.patient import Patient
from care.emr.models.procedure import Procedure
from care.emr.models.service_request import ServiceRequest
from care.emr.models.specimen import Specimen
from care.fixtures.scripts.cohort import stable_id


@override_settings(DEBUG=True, IS_PRODUCTION=False)
class ClinicalReplayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.load_cohort()

    @staticmethod
    def load_cohort():
        with patch.dict(
            os.environ,
            CARE_DEMO_DATE="2025-06-09",
            CARE_DEMO_PATIENTS="24",
            CARE_DEMO_FILES="0",
        ):
            call_command("load_fixtures", stdout=StringIO())

    def test_shortened_stays_preserve_edits_and_do_not_recreate_late_events(self):
        # The PCI admission ends before triage, the examination and consent.
        # The dengue admission ends after its ward CBC order but before collection.
        for index, minutes in [(13, 2), (18, 55)]:
            visit = Encounter.objects.get(
                external_id=stable_id("emr.Encounter", f"encounter-{index}")
            )
            end = datetime.fromisoformat(visit.period["start"]) + timedelta(
                minutes=minutes
            )
            visit.period["end"] = end.isoformat()
            visit.status = "completed"
            visit.save(update_fields=["period", "status"])
        patient = Patient.objects.get(
            external_id=stable_id("emr.Patient", "patient-13")
        )
        patient.name = "Edited chart"
        patient.phone_number = "+442079460000"
        patient.save(update_fields=["name", "phone_number"])
        condition = Condition.objects.get(
            external_id=stable_id("emr.Condition", "condition-13")
        )
        condition.note = "Consultant addendum"
        condition.save(update_fields=["note"])
        late_records = [
            (Observation, "13-pulse"),
            (Procedure, "procedure-13"),
            (NoteThread, "ward-notes-13"),
            (NoteMessage, "ward-note-13-0"),
            (NoteMessage, "ward-note-13-1"),
            (Procedure, "stay-procedure-13"),
            (Consent, "stay-consent-13"),
            (Specimen, "stay-lab-18-0-specimen"),
        ]
        for model, key in late_records:
            self.assertEqual(
                model.objects.filter(
                    external_id=stable_id(f"emr.{model.__name__}", key)
                ).update(deleted=True),
                1,
            )
        self.load_cohort()
        patient.refresh_from_db()
        condition.refresh_from_db()
        with self.subTest(edit="demographics"):
            self.assertEqual(
                (patient.name, patient.phone_number), ("Edited chart", "+442079460000")
            )
        with self.subTest(edit="condition note"):
            self.assertEqual(condition.note, "Consultant addendum")
        for model, key in late_records:
            with self.subTest(key=key):
                self.assertFalse(
                    model.objects.filter(
                        external_id=stable_id(f"emr.{model.__name__}", key)
                    ).exists()
                )

    def test_edited_catalogue_requirements_and_recollection_on_completed_order(self):
        rejected = Specimen.objects.get(
            external_id=stable_id("emr.Specimen", "lab-specimen-1")
        )
        self.assertEqual(rejected.status, "unsatisfactory")
        replacement = Specimen.objects.get(
            service_request=rejected.service_request, status="draft"
        )
        facility = rejected.facility
        cbc = ActivityDefinition.objects.get(
            facility=facility, title="Complete Blood Count (CBC) Panel", latest=True
        )
        local = ObservationDefinition.objects.get(facility=facility, title="Hemoglobin")
        local.permitted_data_type = "string"
        local.permitted_unit = None
        local.save(update_fields=["permitted_data_type", "permitted_unit"])
        cbc.observation_result_requirements.remove(local.pk)
        cbc.observation_result_requirements.insert(0, local.pk)
        cbc.save(update_fields=["observation_result_requirements"])
        glucose = ActivityDefinition.objects.get(
            facility=facility, title="Fasting Blood Glucose", latest=True
        )
        tube, panel = (
            glucose.specimen_requirements[0],
            glucose.observation_result_requirements[0],
        )
        glucose.specimen_requirements = []
        glucose.observation_result_requirements = []
        glucose.save(
            update_fields=["specimen_requirements", "observation_result_requirements"]
        )
        visit = rejected.encounter
        visit.status = "completed"
        visit.save(update_fields=["status"])
        self.load_cohort()
        local.refresh_from_db()
        self.assertEqual(local.permitted_data_type, "string")
        self.assertIsNone(local.permitted_unit)
        glucose.refresh_from_db()
        self.assertIn(tube, glucose.specimen_requirements)
        self.assertIn(panel, glucose.observation_result_requirements)
        reading = Observation.objects.get(
            diagnostic_report__service_request=rejected.service_request,
            main_code__code="718-7",
        )
        self.assertNotEqual(reading.observation_definition_id, local.pk)
        self.assertEqual(reading.value_type, "quantity")
        self.assertEqual(reading.value["unit"]["code"], "g/dL")
        self.assertFalse(Specimen.objects.filter(pk=replacement.pk).exists())
        self.assertEqual(
            ServiceRequest.objects.get(pk=rejected.service_request_id).status,
            "completed",
        )
