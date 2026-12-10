from unittest.mock import patch

from django.test import SimpleTestCase

from care.emr.cdss.base import ResourceCode, ResourceType
from care.emr.cdss.events import discard_unsaved_cdss_fields, queue_saved_cdss_event
from care.emr.models.medication_request import MedicationRequest
from care.emr.models.observation import Observation

SYSTEM = "https://example.org/cdss-capture"


class CDSSEventCaptureTests(SimpleTestCase):
    def dispatch_update_signals(self, instance, fields):
        sender = type(instance)
        discard_unsaved_cdss_fields(sender, instance)
        queue_saved_cdss_event(
            sender,
            instance,
            using="default",
            raw=False,
            created=False,
            update_fields=fields,
        )

    @patch("care.emr.cdss.events._publish_event")
    @patch("care.emr.cdss.events.transaction.on_commit")
    def test_in_place_code_edits_capture_each_previous_code(self, on_commit, publish):
        observation = Observation.from_db(
            "default",
            ["id", "is_group", "main_code", "encounter_id", "value_type"],
            [1, False, {"system": SYSTEM, "code": "first"}, 42, "quantity"],
        )

        for old_code, new_code in (("first", "second"), ("second", "third")):
            observation.main_code["code"] = new_code
            self.dispatch_update_signals(observation, {"main_code"})

            on_commit.assert_called_once()
            on_commit.call_args.args[0]()
            publish.assert_called_once_with(
                42,
                frozenset(
                    ResourceCode(ResourceType.OBSERVATION, SYSTEM, code)
                    for code in (old_code, new_code)
                ),
            )
            on_commit.reset_mock()
            publish.reset_mock()

    @patch("care.emr.tasks.cdss.evaluate_cdss_event.apply_async")
    @patch("care.emr.cdss.service.has_matching_rules", return_value=False)
    @patch("care.emr.cdss.events.transaction.on_commit")
    def test_unmatched_status_only_save_uses_persisted_code(
        self, on_commit, has_matching_rules, send_task
    ):
        medication = MedicationRequest.from_db(
            "default",
            ["id", "medication", "encounter_id"],
            [1, {"system": SYSTEM, "code": "persisted"}, 42],
        )
        medication.medication["code"] = "unsaved"
        medication.status = "active"

        self.dispatch_update_signals(medication, {"status"})

        on_commit.assert_called_once()
        on_commit.call_args.args[0]()
        has_matching_rules.assert_called_once_with(
            frozenset(
                {ResourceCode(ResourceType.MEDICATION_REQUEST, SYSTEM, "persisted")}
            )
        )
        send_task.assert_not_called()

    @patch("care.emr.cdss.events.transaction.on_commit")
    def test_deferred_routing_fields_are_not_loaded(self, on_commit):
        observation = Observation.from_db(
            "default",
            ["id", "is_group", "encounter_id", "value_type"],
            [1, False, 42, "quantity"],
        )
        observation.status = "entered_in_error"

        self.dispatch_update_signals(observation, {"status"})

        self.assertIn("main_code", observation.get_deferred_fields())
        on_commit.assert_not_called()

    @patch("care.emr.cdss.events.transaction.on_commit")
    def test_constructed_primary_key_does_not_imply_loaded_code(self, on_commit):
        medication = MedicationRequest(
            id=1, encounter_id=42, medication={"system": SYSTEM, "code": "unsaved"}
        )

        self.dispatch_update_signals(medication, {"status"})

        on_commit.assert_not_called()
