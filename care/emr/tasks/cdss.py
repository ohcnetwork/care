from celery import shared_task
from django.db import OperationalError
from redis.exceptions import RedisError

from care.emr.cdss.base import ResourceCode, ResourceType


@shared_task(
    ignore_result=True,
    autoretry_for=(OperationalError, RedisError),
    retry_backoff=True,
)
def evaluate_cdss_event(encounter_id: int, encoded_codes: list[tuple[str, str, str]]):
    from care.emr.cdss.service import evaluate_event

    evaluate_event(
        encounter_id,
        [
            ResourceCode(ResourceType(resource), system, code)
            for resource, system, code in encoded_codes
        ],
    )


@shared_task(ignore_result=True)
def refresh_cdss_rule_index():
    from care.emr.cdss.index import rebuild_rule_index

    rebuild_rule_index()
