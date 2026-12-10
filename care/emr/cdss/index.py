import json
from collections import defaultdict
from collections.abc import Iterable

from django.core.cache import cache
from django_redis import get_redis_connection

from care.emr.cdss.base import ResourceCode, ResourceType
from care.emr.models.cdss import CDSSRuleDependency

KEY = "cdss:enabled-rule-dependencies:v1"


def dependency_key(coding: ResourceCode) -> str:
    return json.dumps((coding.resource_type.value, coding.system, coding.code))


def matching_rule_ids(codes: Iterable[ResourceCode]) -> set[int]:
    fields = list({dependency_key(coding) for coding in codes})
    if not fields:
        return set()

    entries = get_redis_connection("default").hmget(cache.make_key(KEY), fields)
    return {rule_id for entry in entries if entry for rule_id in json.loads(entry)}


def rebuild_rule_index() -> None:
    key = cache.make_key(KEY)
    redis = get_redis_connection("default")

    def publish_snapshot(pipe):
        dependencies = CDSSRuleDependency.objects.filter(rule__enabled=True)
        rules_by_code = defaultdict(list)
        for resource_type, system, code, rule_id in dependencies.values_list(
            "resource_type", "system", "code", "rule_id"
        ).iterator():
            field = dependency_key(
                ResourceCode(ResourceType(resource_type), system, code)
            )
            rules_by_code[field].append(rule_id)

        # Keep an empty snapshot as a Redis hash too.
        snapshot = {"ready": "1"}
        snapshot.update(
            {field: json.dumps(rule_ids) for field, rule_ids in rules_by_code.items()}
        )
        pipe.multi()
        pipe.delete(key)
        pipe.hset(key, mapping=snapshot)

    # If another writer publishes while we read PostgreSQL, rebuild from a new read.
    redis.transaction(publish_snapshot, key, watch_delay=0.05)
