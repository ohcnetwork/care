import json
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, transaction
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from model_bakery import baker

from care.emr.api.viewsets.questionnaire_response import (
    _mark_observations_entered_in_error,
)
from care.emr.cdss.base import ResourceCode, ResourceType
from care.emr.cdss.events import queue_observation_events
from care.emr.models.medication_request import MedicationRequest
from care.emr.models.observation import Observation
from care.emr.models.questionnaire import Questionnaire
from care.emr.resources.questionnaire.utils import handle_response
from care.emr.resources.questionnaire_response.spec import QuestionnaireSubmitRequest
from care.utils.tests.base import CareAPITestBase


class CDSSPublishTests(SimpleTestCase):
    @patch("care.emr.api.viewsets.questionnaire_response.connection")
    @patch("care.emr.cdss.events.transaction.on_commit")
    @patch("care.emr.cdss.events._publish_event")
    def test_questionnaire_invalidation_dispatches_codes_from_the_update(
        self, publish, on_commit, db_connection
    ):
        db_connection.alias = "default"
        cursor = db_connection.cursor.return_value.__enter__.return_value
        coding = {"system": "https://example.org/cdss-tests", "code": "measurement"}
        cursor.__iter__.return_value = [
            (42, json.dumps(coding), False, "decimal"),
            (42, json.dumps(coding | {"code": 123}), False, "decimal"),
        ]

        _mark_observations_entered_in_error(9)

        db_connection.cursor.assert_called_once_with()
        cursor.execute.assert_called_once()
        sql, params = cursor.execute.call_args.args
        self.assertTrue(sql.strip().startswith("UPDATE emr_observation"))
        self.assertIn("RETURNING", sql)
        self.assertEqual(params, ["entered_in_error", 9])
        publish.assert_not_called()
        on_commit.assert_called_once()
        self.assertEqual(on_commit.call_args.kwargs["using"], db_connection.alias)
        on_commit.call_args.args[0]()
        publish.assert_called_once_with(
            42, frozenset({ResourceCode(ResourceType.OBSERVATION, **coding)})
        )

    @patch("care.emr.cdss.events.transaction.on_commit")
    @patch("care.emr.cdss.service.has_matching_rules", return_value=False)
    @patch("care.emr.tasks.cdss.evaluate_cdss_event.apply_async")
    def test_observation_dispatch_gates_coded_event_on_matching_rules(
        self, send_task, has_matching_rules, on_commit
    ):
        coding = {"system": "https://example.org/cdss-tests", "code": "measurement"}
        measurement = Observation(
            encounter_id=42, main_code=coding, value_type="decimal"
        )
        group = Observation(
            encounter_id=42, main_code=coding | {"code": "group"}, value_type="group"
        )
        uncoded = Observation(encounter_id=42, main_code={}, value_type="decimal")
        oversized = Observation(
            encounter_id=42,
            main_code=coding | {"code": "a" * 256},
            value_type="decimal",
        )
        queue_observation_events([measurement, measurement, group, uncoded, oversized])

        on_commit.assert_called_once()
        callback = on_commit.call_args.args[0]
        self.assertTrue(on_commit.call_args.kwargs["robust"])
        has_matching_rules.assert_not_called()
        send_task.assert_not_called()

        callback()
        has_matching_rules.assert_called_once_with(
            frozenset({ResourceCode(ResourceType.OBSERVATION, **coding)})
        )
        send_task.assert_not_called()

        has_matching_rules.return_value = True
        callback()
        send_task.assert_called_once_with(
            args=(
                42,
                [(ResourceType.OBSERVATION.value, coding["system"], coding["code"])],
            ),
            retry=False,
        )


class CDSSEventTests(CareAPITestBase):
    def setUp(self):
        self.user = self.create_super_user()
        self.facility = self.create_facility(user=self.user)
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.create_facility_organization(facility=self.facility),
        )
        self.publish = self.enterContext(patch("care.emr.cdss.events._publish_event"))

    @staticmethod
    def coding(code):
        return {"system": "https://example.org/cdss-tests", "code": code}

    def create_observation(self, code):
        return baker.make(
            Observation,
            patient=self.patient,
            encounter=self.encounter,
            subject_type="encounter",
            subject_id=self.encounter.external_id,
            status="final",
            main_code=self.coding(code),
            value_type="decimal",
            value={"value": "9.5"},
        )

    def assert_published(self, resource_type, *codes):
        self.publish.assert_called_once_with(
            self.encounter.pk,
            frozenset(
                ResourceCode(resource_type, **self.coding(code)) for code in codes
            ),
        )

    def test_observation_code_replacement_dispatches_both_codes_after_commit(self):
        observation = self.create_observation("initial")
        with self.captureOnCommitCallbacks(execute=True):
            observation.main_code = self.coding("corrected")
            observation.save(update_fields=["main_code"])
            self.publish.assert_not_called()

        self.assert_published(ResourceType.OBSERVATION, "initial", "corrected")

    def test_rolled_back_observation_does_not_dispatch(self):
        with self.captureOnCommitCallbacks(execute=True), transaction.atomic():
            self.create_observation("rolled-back")
            transaction.set_rollback(True)

        self.publish.assert_not_called()

    def test_medication_status_change_uses_its_persisted_code(self):
        medication = baker.make(
            MedicationRequest,
            patient=self.patient,
            encounter=self.encounter,
            status="active",
            do_not_perform=False,
            medication=self.coding("medication"),
        )
        with self.captureOnCommitCallbacks(execute=True):
            medication.status = "stopped"
            medication.medication = self.coding("unsaved")
            medication.save(update_fields=["status"])

        self.assert_published(ResourceType.MEDICATION_REQUEST, "medication")

    def test_questionnaire_submission_and_invalidation_dispatch_observation_codes(self):
        questions = [
            {
                "id": str(uuid4()),
                "link_id": f"measurement-{index}",
                "text": f"Measurement {index}",
                "type": "decimal",
                "code": self.coding("bulk"),
            }
            for index in range(2)
        ]
        questionnaire = baker.make(
            Questionnaire,
            status="active",
            subject_type="encounter",
            questions=questions,
        )
        submission = QuestionnaireSubmitRequest(
            resource_id=self.encounter.external_id,
            encounter=self.encounter.external_id,
            patient=self.patient.external_id,
            results=[
                {"question_id": question["id"], "values": [{"value": "9.5"}]}
                for question in questions
            ],
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = handle_response(questionnaire, submission, self.user)

        self.assert_published(ResourceType.OBSERVATION, "bulk")

        deleted_observation = self.create_observation("deleted")
        Observation.objects.filter(pk=deleted_observation.pk).update(
            questionnaire_response=response, deleted=True
        )
        self.publish.reset_mock()
        self.client.force_authenticate(user=self.user)
        update_url = reverse(
            "questionnaire-response-detail",
            kwargs={
                "patient_external_id": self.patient.external_id,
                "external_id": response.external_id,
            },
        )
        with (
            self.captureOnCommitCallbacks(execute=True),
            CaptureQueriesContext(connection) as queries,
        ):
            result = self.client.patch(
                update_url, {"status": "entered_in_error"}, format="json"
            )

        self.assertEqual(result.status_code, 200, result.data)
        self.assert_published(ResourceType.OBSERVATION, "bulk")
        observation_queries = [
            query for query in queries if "emr_observation" in query["sql"]
        ]
        self.assertEqual(len(observation_queries), 1, observation_queries)
        self.assertEqual(
            list(
                Observation.objects.filter(questionnaire_response=response).values_list(
                    "status", flat=True
                )
            ),
            ["entered_in_error"] * len(questions),
        )
        deleted_observation.refresh_from_db()
        self.assertEqual(deleted_observation.status, "final")
