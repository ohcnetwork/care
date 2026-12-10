from collections.abc import Iterable

from django.db import transaction
from django.db.models import Exists, OuterRef

from care.emr.cdss.base import ResourceCode
from care.emr.cdss.index import matching_rule_ids
from care.emr.cdss.spec import RuleExpression
from care.emr.models.cdss import CDSSRule
from care.emr.models.detected_issue import DetectedIssue, DetectedIssueResource
from care.emr.models.encounter import Encounter
from care.emr.resources.detected_issue.constants import DetectedIssueStatusOptions
from care.emr.resources.encounter.constants import COMPLETED_CHOICES

RULE_CODE_SYSTEM = "https://care.ohc.network/CodeSystem/cdss-rule"


def has_matching_rules(codes: Iterable[ResourceCode]) -> bool:
    return bool(matching_rule_ids(codes))


def evaluate_event(encounter_id: int, codes: Iterable[ResourceCode]) -> None:
    changed_codes = set(codes)
    rule_ids = matching_rule_ids(changed_codes)
    if rule_ids:
        _evaluate_rules(encounter_id, changed_codes, rule_ids)


@transaction.atomic
def _evaluate_rules(
    encounter_id: int, codes: set[ResourceCode], rule_ids: set[int]
) -> None:
    encounter = (
        Encounter.objects.select_for_update(no_key=True)
        .exclude(status__in=COMPLETED_CHOICES)
        .filter(pk=encounter_id)
        .first()
    )
    if encounter is None:
        return

    # Include soft-deleted issues so repeated events respect a clinician's dismissal.
    previous_issue = DetectedIssue._base_manager.filter(  # noqa: SLF001
        encounter=encounter, cdss_rule_id=OuterRef("pk")
    )
    rules = (
        CDSSRule.objects.filter(pk__in=rule_ids, enabled=True)
        .filter(~Exists(previous_issue))
        .order_by("pk")
    )
    for rule in rules:
        expression = RuleExpression.model_validate(rule.condition)
        # A rule load may have committed while its Redis update is still in flight.
        if codes.isdisjoint(expression.dependencies()):
            continue
        result = expression.evaluate(encounter)
        if not result.matched:
            continue

        # Coordinate with rule loads and recheck the definition before issuing an alert.
        current_rule = (
            CDSSRule.objects.select_for_update(no_key=True)
            .filter(pk=rule.pk, enabled=True, condition=rule.condition)
            .first()
        )
        if current_rule is None:
            continue

        issue = DetectedIssue.objects.create(
            patient_id=encounter.patient_id,
            encounter=encounter,
            cdss_rule=current_rule,
            status=DetectedIssueStatusOptions.active.value,
            category=current_rule.category,
            severity=current_rule.severity,
            code={
                "system": RULE_CODE_SYSTEM,
                "code": current_rule.slug,
                "display": current_rule.name,
            },
        )
        DetectedIssueResource.objects.bulk_create(
            DetectedIssueResource(
                detected_issue=issue,
                resource_type=evidence.resource_type.value,
                resource_id=evidence.resource_id,
            )
            for evidence in result.evidence
        )
