from django.db.models import Exists, OuterRef
from django.db.models.signals import post_save
from django.dispatch import receiver

from care.emr.locks.tag_config import tag_hierarchy
from care.emr.models.tag_config import TagConfig
from care.emr.resources.tag.cache_invalidation import invalidate_tag_config_cache


def set_tag_path(tag, parent):
    tag.parent_cache = [*parent.parent_cache, parent.pk] if parent else []
    tag.level_cache = len(tag.parent_cache)
    tag.root_tag_config_id = tag.parent_cache[0] if tag.parent_cache else None


def build_parent_json(parent):
    if parent is None:
        return {}
    return {
        "id": str(parent.external_id),
        "display": parent.display,
        "description": parent.description,
        "category": parent.category,
        "parent": parent.cached_parent_json,
        "level_cache": parent.level_cache,
    }


@receiver(post_save, sender=TagConfig)
def refresh_tag_cache(sender, instance, created, raw, **kwargs):
    if raw:
        return

    tags = TagConfig._base_manager  # noqa: SLF001
    if created and instance.parent_id:
        parent = tags.only("parent_cache").get(pk=instance.parent_id)
        set_tag_path(instance, parent)
        tags.filter(pk=instance.pk).update(
            parent_cache=instance.parent_cache,
            level_cache=instance.level_cache,
            root_tag_config_id=instance.root_tag_config_id,
        )

    # Read again after acquiring the locks so a waiting writer sees committed edits.
    affected = (
        tag_hierarchy(instance)
        .only(
            "parent_id",
            "external_id",
            "display",
            "description",
            "category",
            "level_cache",
        )
        .annotate(
            children_exist=Exists(tags.filter(parent_id=OuterRef("pk"), deleted=False))
        )
    )
    by_id = {}
    for tag in affected:
        tag.cached_parent_json = build_parent_json(by_id.get(tag.parent_id))
        tag.has_children = tag.children_exist
        by_id[tag.pk] = tag

    tags.bulk_update(
        by_id.values(), ["cached_parent_json", "has_children"], batch_size=500
    )
    refreshed = by_id[instance.pk]
    # Keep instance in track with database
    instance.cached_parent_json = refreshed.cached_parent_json
    instance.has_children = refreshed.has_children
    invalidate_tag_config_cache(by_id.values())
