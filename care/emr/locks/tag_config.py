from contextlib import contextmanager

from django.db import transaction
from django.db.models import Q

from care.emr.models.tag_config import TagConfig


def tag_hierarchy(tag):
    tags = TagConfig._base_manager.order_by("level_cache")  # noqa: SLF001
    if tag.pk:
        return tags.filter(
            Q(pk__in=[*tag.parent_cache, tag.pk]) | Q(parent_cache__overlap=[tag.pk])
        )
    # Before an insert, only the ancestors exist.
    if tag.parent_id:
        return tags.filter(pk__in=[*tag.parent.parent_cache, tag.parent_id])
    return tags.none()


@contextmanager
def lock_tag_hierarchy(tag):
    with transaction.atomic():
        rows = tag_hierarchy(tag).select_for_update(no_key=True)
        list(rows.values_list("pk", flat=True))
        yield
