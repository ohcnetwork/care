from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from care.emr.models.tag_config import TagConfig
from care.emr.resources.base import model_cache_key, model_from_cache, model_string
from care.emr.resources.tag.config_spec import TagConfigReadSpec


class TestTagConfigCache(TransactionTestCase):
    def setUp(self):
        fields = {"status": "active", "category": "clinical", "resource": "encounter"}
        self.root = TagConfig.objects.create(display="Root", **fields)
        self.child = TagConfig.objects.create(
            display="Child", parent=self.root, **fields
        )
        self.leaf = TagConfig.objects.create(
            display="Leaf",
            parent=TagConfig.objects.only("id").get(pk=self.child.pk),
            **fields,
        )

    def test_creating_leaf_preserves_parent_ancestry(self):
        self.child.refresh_from_db()
        self.leaf.refresh_from_db()
        self.assertTrue(self.child.has_children)
        self.assertEqual(self.child.get_parent_json()["display"], "Root")
        self.assertEqual(self.leaf.parent_cache, [self.root.pk, self.child.pk])
        self.assertEqual(self.leaf.root_tag_config_id, self.root.pk)
        with self.assertNumQueries(0):
            parent = TagConfigReadSpec.serialize(self.leaf).parent
        self.assertEqual(parent["display"], "Child")
        self.assertEqual(parent["parent"]["display"], "Root")
        self.assertNotIn("cache_expiry", parent)
        self.assertNotIn("cache_expiry", parent["parent"])

    def test_resync_rebuilds_paths_and_evicts_both_cached_lookups(self):
        modified_date = self.leaf.modified_date
        TagConfig.objects.filter(pk=self.child.pk).update(
            cached_parent_json={"display": "Stale", "cache_expiry": "old"},
            has_children=False,
        )
        TagConfig.objects.filter(pk=self.leaf.pk).update(
            cached_parent_json={}, parent_cache=[], level_cache=0, root_tag_config=None
        )
        lookups = [{"id": self.leaf.pk}, {"external_id": self.leaf.external_id}]
        for lookup in lookups:
            self.assertNotIn("parent", model_from_cache(TagConfigReadSpec, **lookup))

        call_command("resync_tag_caches", stdout=StringIO())

        self.child.refresh_from_db()
        self.leaf.refresh_from_db()
        self.assertTrue(self.child.has_children)
        self.assertEqual(self.leaf.parent_cache, [self.root.pk, self.child.pk])
        self.assertEqual(self.leaf.level_cache, 2)
        self.assertEqual(self.leaf.root_tag_config_id, self.root.pk)
        self.assertEqual(self.leaf.modified_date, modified_date)
        for lookup in lookups:
            parent = model_from_cache(TagConfigReadSpec, **lookup)["parent"]
            self.assertEqual(parent["display"], "Child")
            self.assertEqual(parent["parent"]["display"], "Root")
            self.assertNotIn("cache_expiry", parent["parent"])

    def test_resync_covers_multiple_roots_and_ignores_deleted_children(self):
        fields = {"status": "active", "category": "clinical", "resource": "encounter"}
        other = TagConfig.objects.create(display="Other", **fields)
        child = TagConfig.objects.create(display="Deleted", parent=other, **fields)
        TagConfig.objects.filter(pk=child.pk).update(deleted=True)
        TagConfig.objects.filter(pk=self.root.pk).update(has_children=False)

        call_command("resync_tag_caches", stdout=StringIO())

        self.root.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(self.root.has_children)
        self.assertFalse(other.has_children)

    def test_renaming_root_refreshes_descendants_and_cached_serializer(self):
        before = model_from_cache(TagConfigReadSpec, id=self.leaf.pk)
        self.assertEqual(before["parent"]["parent"]["display"], "Root")
        key = model_cache_key(
            model_string(TagConfig), "TagConfigReadSpec", self.leaf.pk
        )

        self.root.display = "Renamed"
        self.root.description = "Unsaved"
        with transaction.atomic():
            self.root.save(update_fields=["display"])
            self.child.refresh_from_db()
            self.assertEqual(self.child.get_parent_json()["display"], "Renamed")
            self.assertIsNone(cache.get(key))
            # Another request can still read the old committed row until we commit.
            cache.set(key, before)

        after = model_from_cache(TagConfigReadSpec, id=self.leaf.pk)
        root = after["parent"]["parent"]
        self.assertEqual(root["display"], "Renamed")
        self.assertIsNone(root["description"])

    def test_saving_child_reloads_previously_fetched_parent(self):
        child = TagConfig.objects.select_related("parent").get(pk=self.child.pk)
        self.root.display = "Renamed"
        self.root.save(update_fields=["display"])

        child.display = "Edited"
        child.save()

        self.assertEqual(child.get_parent_json()["display"], "Renamed")
        child.refresh_from_db()
        self.assertEqual(child.get_parent_json()["display"], "Renamed")
        self.leaf.refresh_from_db()
        parent = self.leaf.get_parent_json()
        self.assertEqual(parent["display"], "Edited")
        self.assertEqual(parent["parent"]["display"], "Renamed")

    def test_direct_save_rolls_back_when_hierarchy_refresh_fails(self):
        self.root.display = "Renamed"
        with (
            patch(
                "care.emr.signals.tag_config.build_parent_json",
                side_effect=RuntimeError("Refresh failed"),
            ),
            self.assertRaisesMessage(RuntimeError, "Refresh failed"),
        ):
            self.root.save(update_fields=["display"])

        self.root.refresh_from_db()
        self.leaf.refresh_from_db()
        self.assertEqual(self.root.display, "Root")
        self.assertEqual(self.leaf.get_parent_json()["parent"]["display"], "Root")

    def test_direct_create_rolls_back_after_hierarchy_write(self):
        # Invalidation runs after the receiver has updated the parent's has_children.
        with (
            patch(
                "care.emr.signals.tag_config.invalidate_tag_config_cache",
                side_effect=RuntimeError("Invalidation failed"),
            ),
            self.assertRaisesMessage(RuntimeError, "Invalidation failed"),
        ):
            TagConfig.objects.create(
                parent=self.leaf,
                display="New child",
                status="active",
                category="clinical",
                resource="encounter",
            )

        self.leaf.refresh_from_db()
        self.assertFalse(self.leaf.has_children)
        self.assertFalse(TagConfig.objects.filter(parent=self.leaf).exists())

    def test_rolling_back_an_update_restores_descendant_json(self):
        lookups = [{"pk": self.leaf.pk}, {"external_id": self.leaf.external_id}]
        for lookup in lookups:
            model_from_cache(TagConfigReadSpec, **lookup)

        with transaction.atomic():
            self.root.display = "Temporary"
            self.root.save(update_fields=["display"])

            self.leaf.refresh_from_db()
            self.assertEqual(
                self.leaf.get_parent_json()["parent"]["display"], "Temporary"
            )
            for key in (self.leaf.pk, self.leaf.external_id):
                self.assertIsNone(
                    cache.get(
                        model_cache_key(
                            model_string(TagConfig), "TagConfigReadSpec", key
                        )
                    )
                )
            transaction.set_rollback(True)

        self.leaf.refresh_from_db()
        self.assertEqual(self.leaf.get_parent_json()["parent"]["display"], "Root")
        for lookup in lookups:
            leaf = model_from_cache(TagConfigReadSpec, **lookup)
            self.assertEqual(leaf["parent"]["parent"]["display"], "Root")

    def test_priority_change_rewrites_unchanged_caches_in_one_batch(self):
        self.root.priority = 1
        with CaptureQueriesContext(connection) as queries:
            self.root.save(update_fields=["priority"])
        cache_updates = [
            query
            for query in queries
            if query["sql"].startswith("UPDATE")
            and "cached_parent_json" in query["sql"]
        ]
        self.assertEqual(len(cache_updates), 1)

    def test_refresh_restores_json_types_that_compare_equal_in_python(self):
        # False compares equal to 0 in Python, but they serialize differently.
        TagConfig.objects.filter(pk=self.child.pk).update(
            cached_parent_json={**self.child.cached_parent_json, "level_cache": False}
        )
        self.root.save(update_fields=["priority"])

        self.child.refresh_from_db()
        level = self.child.get_parent_json()["level_cache"]
        self.assertIs(type(level), int)
        self.assertEqual(level, 0)

    def test_stale_parent_save_preserves_first_child_and_refreshes_its_cache(self):
        stale = TagConfig.objects.get(pk=self.leaf.pk)
        child = TagConfig.objects.create(
            parent=self.leaf,
            display="New child",
            status="active",
            category="clinical",
            resource="encounter",
        )
        stale.display = "Renamed leaf"
        stale.save()

        stale.refresh_from_db()
        self.assertTrue(stale.has_children)
        child.refresh_from_db()
        self.assertEqual(child.get_parent_json()["display"], "Renamed leaf")

    def test_leaf_save_repairs_stale_ancestor_and_evicts_its_cached_serializer(self):
        TagConfig.objects.filter(pk=self.child.pk).update(cached_parent_json={})
        stale = model_from_cache(TagConfigReadSpec, external_id=self.child.external_id)
        self.assertNotIn("parent", stale)
        self.leaf.priority = 2
        self.leaf.save(update_fields=["priority"])

        self.child.refresh_from_db()
        self.leaf.refresh_from_db()
        self.assertEqual(self.child.get_parent_json()["display"], "Root")
        self.assertEqual(self.leaf.get_parent_json()["parent"]["display"], "Root")
        refreshed = model_from_cache(
            TagConfigReadSpec, external_id=self.child.external_id
        )
        self.assertEqual(refreshed["parent"]["display"], "Root")

    def test_serialization_never_rebuilds_the_cache(self):
        self.leaf.refresh_from_db()
        with self.assertNumQueries(0):
            self.assertEqual(
                TagConfigReadSpec.serialize(self.leaf).parent["display"], "Child"
            )
            self.leaf.cached_parent_json = {}
            TagConfigReadSpec.serialize(self.leaf)
