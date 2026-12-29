from functools import partial

from django.core.cache import cache
from django.db import connection, transaction

from care.emr.models.tag_config import TagConfig
from care.emr.resources.base import model_cache_key, model_string


def invalidate_tag_config_cache(tags):
    """Evict both forms of the TagConfigReadSpec lookup key."""
    cache_keys = [
        model_cache_key(model_string(TagConfig), "TagConfigReadSpec", key)
        for tag in tags
        for key in (tag.pk, tag.external_id)
    ]
    cache.delete_many(cache_keys)
    if connection.in_atomic_block:
        # Other requests can repopulate these keys with the old data until commit.
        transaction.on_commit(partial(cache.delete_many, cache_keys))
