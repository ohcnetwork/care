import json
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone
from model_bakery import baker
from redis.exceptions import ConnectionError as RedisConnectionError

from care.emr.cdss.base import ResourceCode, ResourceType
from care.emr.cdss.index import dependency_key, matching_rule_ids
from care.emr.cdss.rules import RuleDefinition, save_rule
from care.emr.cdss.service import evaluate_event, has_matching_rules
from care.emr.models.detected_issue import DetectedIssue, DetectedIssueMitigation
from care.emr.models.medication_request import MedicationRequest
from care.emr.models.observation import Observation
from care.security.permissions.detected_issue import DetectedIssuePermissions
from care.utils.tests.base import CareAPITestBase

SYSTEM = "https://example.com/cdss-test-codes"
UNIT = {"system": "http://unitsofmeasure.org", "code": "mg"}
OBSERVATION = ResourceCode(ResourceType.OBSERVATION, SYSTEM, "measurement")
MEDICATION = ResourceCode(ResourceType.MEDICATION_REQUEST, SYSTEM, "medication")


def quantity_condition(code="measurement"):
    return {
        "type": "observation_quantity",
        "coding": {"system": SYSTEM, "code": code},
        "operator": "gt",
        "threshold": "5.2",
        "unit": UNIT,
    }


def rule_data(**fields):
    return {
        "slug": "example-rule",
        "name": "Example CDSS rule",
        "category": "OBSA",
        "severity": "moderate",
        "condition": {
            "type": "and",
            "conditions": [
                quantity_condition(),
                {
                    "type": "active_medication",
                    "coding": {"system": SYSTEM, "code": "medication"},
                },
            ],
        },
        **fields,
    }


class LoadCDSSRuleCommandTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.path = Path(self.enterContext(TemporaryDirectory())) / "rule.json"
        self.save_rule = self.enterContext(
            patch(
                "care.emr.management.commands.load_cdss_rule.save_rule",
                side_effect=lambda definition: definition,
            )
        )

    def test_validated_rule_defaults_to_disabled(self):
        self.path.write_text(json.dumps(rule_data()), encoding="utf-8")
        output = StringIO()

        call_command("load_cdss_rule", str(self.path), stdout=output)

        self.save_rule.assert_called_once()
        (definition,) = self.save_rule.call_args.args
        self.assertIsInstance(definition, RuleDefinition)
        self.assertFalse(definition.enabled)
        self.assertEqual(definition.condition.dependencies(), {OBSERVATION, MEDICATION})
        self.assertIn("example-rule (disabled)", output.getvalue())

    def test_invalid_condition_raises_command_error_before_saving(self):
        self.path.write_text(
            json.dumps(rule_data(condition={"type": "unknown_predicate"})),
            encoding="utf-8",
        )

        with self.assertRaisesMessage(CommandError, "unknown_predicate"):
            call_command("load_cdss_rule", str(self.path))

        self.save_rule.assert_not_called()


class CDSSRoutingTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.redis = self.enterContext(
            patch("care.emr.cdss.index.get_redis_connection")
        ).return_value

    def test_unrelated_event_on_warm_index_does_not_touch_database(self):
        indexed_rules = {dependency_key(MEDICATION): b"[7]"}
        self.redis.hmget.side_effect = lambda key, fields: [
            indexed_rules.get(field) for field in fields
        ]

        evaluate_event(1, [OBSERVATION])

        self.redis.hmget.assert_called_once()
        self.assertFalse(has_matching_rules([OBSERVATION]))
        self.assertTrue(has_matching_rules([MEDICATION]))

    def test_cold_index_does_not_touch_database(self):
        self.redis.hmget.return_value = [None]

        evaluate_event(1, [OBSERVATION])

        self.redis.hmget.assert_called_once()
        self.assertFalse(has_matching_rules([OBSERVATION]))

    def test_unavailable_redis_does_not_fall_back_to_database(self):
        self.redis.hmget.side_effect = RedisConnectionError("Redis is unavailable")

        with self.assertRaisesMessage(RedisConnectionError, "Redis is unavailable"):
            evaluate_event(1, [OBSERVATION])

        self.redis.hmget.assert_called_once()

    def test_matching_rule_ids_batches_codes_and_deduplicates_rule_ids(self):
        redis_data = {
            dependency_key(OBSERVATION): b"[1, 2]",
            dependency_key(MEDICATION): b"[2, 3]",
        }
        self.redis.hmget.side_effect = lambda key, fields: [
            redis_data.get(field) for field in fields
        ]

        self.assertCountEqual(
            matching_rule_ids([OBSERVATION, MEDICATION, OBSERVATION]), [1, 2, 3]
        )

        self.redis.hmget.assert_called_once()
        self.assertCountEqual(self.redis.hmget.call_args.args[1], redis_data)

    def test_only_redis_selected_rule_ids_reach_evaluation(self):
        redis_data = {dependency_key(MEDICATION): b"[7, 9]"}
        self.redis.hmget.side_effect = lambda key, fields: [
            redis_data.get(field) for field in fields
        ]

        with patch("care.emr.cdss.service._evaluate_rules") as evaluate_rules:
            evaluate_event(1, [OBSERVATION, MEDICATION])

        evaluate_rules.assert_called_once_with(1, {OBSERVATION, MEDICATION}, {7, 9})


class CDSSLiteTests(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.index_fields = {}
        redis = self.enterContext(
            patch("care.emr.cdss.index.get_redis_connection")
        ).return_value
        redis.hmget.side_effect = lambda _key, fields: [
            self.index_fields.get(field) for field in fields
        ]
        redis.transaction.side_effect = lambda callback, *_args, **_kwargs: callback(
            redis
        )
        redis.delete.side_effect = lambda _key: self.index_fields.clear()
        redis.hset.side_effect = lambda _key, *, mapping: self.index_fields.update(
            mapping
        )
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.create_user())
        self.organization = self.create_facility_organization(facility=self.facility)
        self.patient = self.create_patient()
        self.encounter = self.create_test_encounter(self.patient)

    def create_test_encounter(self, patient):
        return self.create_encounter(
            patient=patient, facility=self.facility, organization=self.organization
        )

    def save_test_rule(self, **fields):
        with self.captureOnCommitCallbacks(execute=True):
            return save_rule(RuleDefinition.model_validate(rule_data(**fields)))

    def create_observation(self, quantity="6", **fields):
        return baker.make(
            Observation,
            patient=self.patient,
            encounter=self.encounter,
            **{
                "status": "final",
                "main_code": {"system": SYSTEM, "code": "measurement"},
                "subject_type": "encounter",
                "subject_id": self.encounter.external_id,
                "effective_datetime": timezone.now(),
                "value_type": "quantity",
                "value": {"value": quantity, "unit": UNIT},
                **fields,
            },
        )

    def create_medication(self, **fields):
        return baker.make(
            MedicationRequest,
            **{
                "patient": self.patient,
                "encounter": self.encounter,
                "status": "active",
                "do_not_perform": False,
                "medication": {"system": SYSTEM, "code": "medication"},
                **fields,
            },
        )

    def test_matching_rule_creates_detected_issue_with_latest_evidence(self):
        rule = self.save_test_rule(enabled=True)
        self.create_observation(effective_datetime=timezone.now() - timedelta(hours=1))
        latest = self.create_observation(quantity="7")
        medication = self.create_medication()

        evaluate_event(self.encounter.pk, [MEDICATION])

        issue = DetectedIssue.objects.get()
        self.assertEqual(issue.cdss_rule_id, rule.pk)
        self.assertEqual(issue.patient_id, self.patient.pk)
        self.assertEqual(issue.encounter_id, self.encounter.pk)
        self.assertEqual(issue.status, "active")
        self.assertEqual(issue.category, "OBSA")
        self.assertEqual(issue.severity, "moderate")

        self.client.force_authenticate(user=self.user)
        issue_url = reverse(
            "detected-issue-detail",
            kwargs={
                "patient_external_id": self.patient.external_id,
                "external_id": issue.external_id,
            },
        )
        self.assertEqual(self.client.get(issue_url).status_code, 403)

        role = self.create_role_with_permissions(
            [DetectedIssuePermissions.can_read_detected_issue.name]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        response = self.client.get(issue_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["code"]["code"], "example-rule")
        self.assertEqual(response.data["code"]["display"], "Example CDSS rule")
        self.assertCountEqual(
            [
                (attachment["resource_type"], attachment["resource_id"])
                for attachment in response.data["resources"]
            ],
            [
                ("observation", str(latest.external_id)),
                ("medication_request", str(medication.external_id)),
            ],
        )

    def test_latest_nonmatching_observation_supersedes_old_match(self):
        self.save_test_rule(enabled=True)
        self.create_observation(effective_datetime=timezone.now() - timedelta(hours=1))
        self.create_observation(quantity="4")
        self.create_medication()

        evaluate_event(self.encounter.pk, [OBSERVATION])

        self.assertFalse(DetectedIssue.objects.exists())

    def test_observation_requires_matching_unit_and_finite_quantity(self):
        self.save_test_rule(enabled=True)
        self.create_medication()

        for invalid_value in (
            {"value": "7", "unit": {**UNIT, "code": "g"}},
            {"value": "7", "unit": {**UNIT, "system": "https://example.net"}},
            {"value": "Infinity", "unit": UNIT},
            {"value": "unrecorded", "unit": UNIT},
        ):
            with self.subTest(invalid_value=invalid_value):
                self.create_observation(value=invalid_value)
                evaluate_event(self.encounter.pk, [OBSERVATION])
                self.assertFalse(DetectedIssue.objects.exists())

    def test_medication_must_be_an_active_order_to_perform(self):
        self.save_test_rule(enabled=True)
        self.create_observation()
        self.create_medication(status="stopped")
        self.create_medication(do_not_perform=True)

        evaluate_event(self.encounter.pk, [MEDICATION])

        self.assertFalse(DetectedIssue.objects.exists())

    def test_matching_resources_must_belong_to_encounter_and_patient(self):
        self.save_test_rule(enabled=True)
        self.create_observation()
        self.create_medication(encounter=self.create_test_encounter(self.patient))
        self.create_medication(patient=self.create_patient())

        evaluate_event(self.encounter.pk, [OBSERVATION, MEDICATION])

        self.assertFalse(DetectedIssue.objects.exists())

    def test_disabled_rule_and_unrelated_events_are_ignored(self):
        self.save_test_rule()
        self.create_observation()
        self.create_medication()

        self.assertFalse(has_matching_rules([OBSERVATION, MEDICATION]))
        evaluate_event(self.encounter.pk, [OBSERVATION, MEDICATION])
        self.assertFalse(DetectedIssue.objects.exists())

        self.save_test_rule(enabled=True)
        for unrelated in (
            ResourceCode(
                ResourceType.OBSERVATION, "https://example.net", "measurement"
            ),
            ResourceCode(ResourceType.MEDICATION_REQUEST, SYSTEM, "measurement"),
        ):
            with self.subTest(unrelated=unrelated):
                self.assertFalse(has_matching_rules([unrelated]))
                evaluate_event(self.encounter.pk, [unrelated])
                self.assertFalse(DetectedIssue.objects.exists())

    def test_rule_update_replaces_dependencies(self):
        rule = self.save_test_rule(enabled=True)
        self.assertTrue(has_matching_rules([OBSERVATION]))

        updated = self.save_test_rule(
            enabled=True, condition=quantity_condition("replacement")
        )

        self.assertEqual(updated.pk, rule.pk)
        self.assertFalse(has_matching_rules([OBSERVATION, MEDICATION]))
        self.assertTrue(
            has_matching_rules(
                [ResourceCode(ResourceType.OBSERVATION, SYSTEM, "replacement")]
            )
        )

    def test_worker_rechecks_current_dependencies_for_stale_index_hits(self):
        rule = self.save_test_rule(enabled=True)
        self.save_test_rule(enabled=True, condition=quantity_condition("replacement"))
        self.create_observation(main_code={"system": SYSTEM, "code": "replacement"})
        self.index_fields[dependency_key(OBSERVATION)] = json.dumps([rule.pk])

        evaluate_event(self.encounter.pk, [OBSERVATION])

        self.assertFalse(DetectedIssue.objects.exists())

        evaluate_event(
            self.encounter.pk,
            [ResourceCode(ResourceType.OBSERVATION, SYSTEM, "replacement")],
        )

        self.assertEqual(DetectedIssue.objects.get().cdss_rule_id, rule.pk)

    def test_repeated_events_preserve_clinician_changes_and_deletion(self):
        self.save_test_rule(enabled=True)
        self.create_observation()
        self.create_medication()
        evaluate_event(self.encounter.pk, [OBSERVATION])
        issue = DetectedIssue.objects.get()
        issue.status = "inactive"
        issue.save(update_fields=["status"])
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue, note="Reviewed", created_by=self.user
        )

        evaluate_event(self.encounter.pk, [MEDICATION])

        self.assertEqual(DetectedIssue.objects.get().pk, issue.pk)
        issue.refresh_from_db()
        self.assertEqual(issue.status, "inactive")
        self.assertEqual(issue.mitigation.get().pk, mitigation.pk)
        issue.delete()

        evaluate_event(self.encounter.pk, [OBSERVATION])

        self.assertFalse(DetectedIssue.objects.exists())

    def test_completed_encounter_is_skipped(self):
        self.save_test_rule(enabled=True)
        self.create_observation()
        self.create_medication()
        self.encounter.status = "completed"
        self.encounter.save(update_fields=["status"])

        evaluate_event(self.encounter.pk, [OBSERVATION])

        self.assertFalse(DetectedIssue.objects.exists())
