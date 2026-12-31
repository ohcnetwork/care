from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep

from django.db import connection, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from model_bakery import baker
from rest_framework.test import APIRequestFactory, force_authenticate

from care.emr.api.viewsets.tag_config import TagConfigViewSet
from care.emr.models.tag_config import TagConfig
from care.emr.resources.base import model_from_cache
from care.emr.resources.tag.config_spec import TagConfigReadSpec


@skipUnlessDBFeature("has_select_for_no_key_update")
class TagConfigConcurrencyTests(TransactionTestCase):
    def test_concurrent_rename_evicts_cached_child_after_commit(self):
        root = baker.make(TagConfig, display="Root")
        child = baker.make(TagConfig, parent=root, display="Child")

        def rename():
            try:
                with transaction.atomic():
                    root.display = "Renamed"
                    root.save(update_fields=["display"])
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as executor, transaction.atomic():
            before = model_from_cache(TagConfigReadSpec, id=child.pk)
            self.assertEqual(before["parent"]["display"], "Root")
            with self.assertNumQueries(0):
                self.assertEqual(
                    model_from_cache(TagConfigReadSpec, id=child.pk), before
                )
            executor.submit(rename).result(timeout=5)

        after = model_from_cache(TagConfigReadSpec, id=child.pk)
        self.assertEqual(after["parent"]["display"], "Renamed")

    def wait_for_blocked_writer(self, pid, writer):
        deadline = monotonic() + 5
        with connection.cursor() as cursor:
            while monotonic() < deadline:
                if writer.done():
                    writer.result()
                    self.fail("Writer completed while the root was locked")
                cursor.execute(
                    "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid]
                )
                if cursor.fetchone()[0]:
                    return
                sleep(0.01)
        self.fail("Writer did not wait for the root lock")

    def test_api_locks_root_first_and_refreshes_descendants_before_commit(self):
        root = baker.make(TagConfig, display="Root")
        parent = baker.make(TagConfig, parent=root, display="Parent")
        child = baker.make(TagConfig, parent=parent, display="Child")
        request = APIRequestFactory().put(
            "/",
            {
                "display": "Edited parent",
                "status": "active",
                "category": "clinical",
                "description": None,
            },
            format="json",
        )
        force_authenticate(request, user=baker.make("users.User", is_superuser=True))
        view = TagConfigViewSet.as_view({"put": "update"})
        writer_pid = Queue()

        def update():
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    writer_pid.put(cursor.fetchone()[0])
                    response = view(request, external_id=parent.external_id)
                    self.assertEqual(response.status_code, 200, response.data)
                    child.refresh_from_db()
                    self.assertEqual(
                        child.cached_parent_json["display"], "Edited parent"
                    )
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                TagConfig.objects.select_for_update(no_key=True).get(pk=root.pk)
                writer = executor.submit(update)
                self.wait_for_blocked_writer(writer_pid.get(timeout=5), writer)
                # The writer must wait at the root before locking the target.
                target = TagConfig.objects.select_for_update(nowait=True).get(
                    pk=parent.pk
                )
                self.assertEqual(target.display, "Parent")
                TagConfig.objects.filter(pk=target.pk).update(history={"version": 2})
            writer.result(timeout=5)

        parent.refresh_from_db()
        self.assertEqual(parent.display, "Edited parent")
        self.assertEqual(parent.history, {"version": 2})
