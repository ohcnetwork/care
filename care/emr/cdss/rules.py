from typing import Annotated, Literal

from django.db import transaction
from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints

from care.emr.cdss.index import rebuild_rule_index
from care.emr.cdss.spec import RuleExpression
from care.emr.models.cdss import CDSSRule, CDSSRuleDependency
from care.emr.resources.detected_issue.constants import (
    DetectedIssueCategoryOptions,
    DetectedIssueSeverityOptions,
)


class RuleDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Annotated[
        str,
        StringConstraints(min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$"),
    ]
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ]
    condition: RuleExpression
    category: DetectedIssueCategoryOptions
    severity: DetectedIssueSeverityOptions
    enabled: StrictBool = False


class RuleAlreadyExistsError(Exception):
    pass


@transaction.atomic
def save_rule(
    definition: RuleDefinition,
    *,
    operation: Literal["upsert", "create", "update"] = "upsert",
    robust_index_refresh: bool = False,
) -> CDSSRule:
    fields = definition.model_dump(mode="json", exclude={"slug"})
    if operation == "create":
        rule, created = CDSSRule.objects.get_or_create(
            slug=definition.slug, defaults=fields
        )
        if not created:
            raise RuleAlreadyExistsError(definition.slug)
    elif operation == "update":
        rule = CDSSRule.objects.select_for_update().get(slug=definition.slug)
        for name, value in fields.items():
            setattr(rule, name, value)
        rule.save(update_fields=fields.keys())
    else:
        rule, _ = CDSSRule.objects.update_or_create(
            slug=definition.slug, defaults=fields
        )
    rule.dependencies.all().delete()
    CDSSRuleDependency.objects.bulk_create(
        CDSSRuleDependency(
            rule=rule,
            resource_type=dependency.resource_type.value,
            system=dependency.system,
            code=dependency.code,
        )
        for dependency in definition.condition.dependencies()
    )
    transaction.on_commit(rebuild_rule_index, robust=robust_index_refresh)
    return rule
