from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase
from pydantic import ValidationError

from care.emr.cdss.base import EvaluationResult, Evidence, ResourceCode, ResourceType
from care.emr.cdss.evaluators.medication import ActiveMedication
from care.emr.cdss.evaluators.observation import ObservationQuantity
from care.emr.cdss.spec import RuleExpression
from care.emr.models.observation import Observation

OBSERVATION = {
    "type": "observation_quantity",
    "coding": {"system": "urn:test:observations", "code": "reading"},
    "operator": "gte",
    "threshold": "5.2",
    "unit": {"system": "urn:test:units", "code": "unit"},
}
MEDICATION = {
    "type": "active_medication",
    "coding": {"system": "urn:test:medications", "code": "medication"},
}


class CDSSRuleExpressionTests(SimpleTestCase):
    def setUp(self):
        self.encounter = SimpleNamespace(pk=11, patient_id=22)
        self.observation = Evidence(ResourceType.OBSERVATION, uuid4())
        self.medication = Evidence(ResourceType.MEDICATION_REQUEST, uuid4())

    def test_nested_rules_collect_unique_dependencies_and_evidence(self):
        expression = RuleExpression.model_validate(
            {
                "type": "and",
                "conditions": [
                    {"type": "or", "conditions": [OBSERVATION, MEDICATION]},
                    MEDICATION,
                    OBSERVATION,
                ],
            }
        )
        self.assertEqual(
            expression.dependencies(),
            {
                ResourceCode(
                    ResourceType.OBSERVATION, "urn:test:observations", "reading"
                ),
                ResourceCode(
                    ResourceType.MEDICATION_REQUEST,
                    "urn:test:medications",
                    "medication",
                ),
            },
        )
        with (
            patch.object(
                ObservationQuantity,
                "evaluate",
                return_value=EvaluationResult(
                    matched=True, evidence=(self.observation,)
                ),
            ) as observation,
            patch.object(
                ActiveMedication,
                "evaluate",
                return_value=EvaluationResult(
                    matched=True, evidence=(self.medication,)
                ),
            ) as medication,
        ):
            result = expression.evaluate(self.encounter)
        self.assertEqual(
            result,
            EvaluationResult(
                matched=True, evidence=(self.observation, self.medication)
            ),
        )
        self.assertEqual(observation.call_count, 2)
        medication.assert_called_once_with(self.encounter)

    def test_and_stops_and_drops_partial_evidence_after_a_false_child(self):
        expression = RuleExpression.model_validate(
            {"type": "and", "conditions": [OBSERVATION, MEDICATION, OBSERVATION]}
        )
        with (
            patch.object(
                ObservationQuantity,
                "evaluate",
                return_value=EvaluationResult(
                    matched=True, evidence=(self.observation,)
                ),
            ) as observation,
            patch.object(
                ActiveMedication,
                "evaluate",
                return_value=EvaluationResult(matched=False),
            ),
        ):
            self.assertEqual(
                expression.evaluate(self.encounter), EvaluationResult(matched=False)
            )
        observation.assert_called_once_with(self.encounter)

    def test_or_evaluates_next_child_after_a_false_child(self):
        expression = RuleExpression.model_validate(
            {"type": "or", "conditions": [OBSERVATION, MEDICATION]}
        )
        with (
            patch.object(
                ObservationQuantity,
                "evaluate",
                return_value=EvaluationResult(matched=False),
            ),
            patch.object(
                ActiveMedication,
                "evaluate",
                return_value=EvaluationResult(
                    matched=True, evidence=(self.medication,)
                ),
            ),
        ):
            self.assertEqual(
                expression.evaluate(self.encounter),
                EvaluationResult(matched=True, evidence=(self.medication,)),
            )

    def test_invalid_rule_shapes_fail_validation(self):
        invalid_conditions = (
            {"type": "and", "conditions": []},
            {"type": "unsupported", "coding": MEDICATION["coding"]},
            {**OBSERVATION, "operator": "between"},
            {**OBSERVATION, "threshold": "NaN"},
            {**OBSERVATION, "unit": {"code": "unit"}},
            {**MEDICATION, "coding": {"system": "x" * 256, "code": "medication"}},
            {**MEDICATION, "unrecognized": True},
        )
        for condition in invalid_conditions:
            with self.subTest(condition=condition), self.assertRaises(ValidationError):
                RuleExpression.model_validate(condition)

    def test_latest_observation_requires_exact_unit_and_finite_value(self):
        expression = RuleExpression.model_validate(OBSERVATION)
        for value in (
            {"value": "99", "unit": {"system": "urn:test:other-units", "code": "unit"}},
            {"value": "99", "unit": {"system": "urn:test:units", "code": "UNIT"}},
            {"value": "invalid", "unit": OBSERVATION["unit"]},
            {"value": "Infinity", "unit": OBSERVATION["unit"]},
        ):
            with (
                self.subTest(value=value),
                patch.object(Observation.objects, "filter") as query,
            ):
                first = (
                    query.return_value.order_by.return_value.values.return_value.first
                )
                first.return_value = {
                    "external_id": self.observation.resource_id,
                    "value": value,
                }
                self.assertEqual(
                    expression.evaluate(self.encounter), EvaluationResult(matched=False)
                )
                first.assert_called_once_with()

    def test_latest_observation_returns_its_id_when_quantity_matches(self):
        expression = RuleExpression.model_validate(OBSERVATION)
        with patch.object(Observation.objects, "filter") as query:
            first = query.return_value.order_by.return_value.values.return_value.first
            first.return_value = {
                "external_id": self.observation.resource_id,
                "value": {"value": "5.20", "unit": OBSERVATION["unit"]},
            }
            self.assertEqual(
                expression.evaluate(self.encounter),
                EvaluationResult(matched=True, evidence=(self.observation,)),
            )
