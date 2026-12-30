from django.core.management.base import BaseCommand
from django.db import transaction

from care.emr.models.tag_config import TagConfig
from care.emr.resources.tag.cache_invalidation import invalidate_tag_config_cache
from care.emr.signals.tag_config import build_parent_json, set_tag_path


class Command(BaseCommand):
    help = (
        "Rebuild tag hierarchy caches from parent links and evict cached serializers."
    )

    def handle(self, *args, **options):
        tags = TagConfig._base_manager  # noqa: SLF001
        roots = (
            tags.filter(parent_id__isnull=True)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        count = 0
        for root_id in roots.iterator():
            count += self.resync_tree(root_id)
        self.stdout.write(self.style.SUCCESS(f"Resynced {count} tag configs."))

    @transaction.atomic
    def resync_tree(self, root_id):
        tags = TagConfig._base_manager  # noqa: SLF001
        rows = tags.select_for_update(no_key=True).only(
            "parent_id", "external_id", "display", "description", "category", "deleted"
        )
        level = list(rows.filter(pk=root_id))
        by_id = {}
        while level:
            for tag in level:
                parent = by_id.get(tag.parent_id)
                set_tag_path(tag, parent)
                tag.cached_parent_json = build_parent_json(parent)
                tag.has_children = False
                if parent and not tag.deleted:
                    parent.has_children = True
                by_id[tag.pk] = tag
            level = list(rows.filter(parent_id__in=[tag.pk for tag in level]))

        tags.bulk_update(
            by_id.values(),
            [
                "parent_cache",
                "level_cache",
                "root_tag_config",
                "cached_parent_json",
                "has_children",
            ],
            batch_size=500,
        )
        invalidate_tag_config_cache(by_id.values())
        return len(by_id)
