from django.contrib.auth.models import AnonymousUser
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from care.audit_log.middleware import AuditLogMiddleware
from care.audit_log.receivers import pre_save_signal
from care.emr.models.file_upload import FileUpload


@override_settings(AUDIT_LOG_ENABLED=True)
class AuditSignalTests(TestCase):
    def setUp(self):
        AuditLogMiddleware.cleanup()
        self.addCleanup(AuditLogMiddleware.cleanup)

    def start_request(self):
        request = RequestFactory().post("/")
        request.user = AnonymousUser()
        AuditLogMiddleware.save(request)

    @override_settings(AUDIT_LOG_ENABLED=False)
    def test_disabled_audit_skips_transaction(self):
        with self.assertNumQueries(0):
            pre_save_signal(FileUpload, FileUpload())

    def test_excluded_model_skips_transaction(self):
        self.start_request()
        with self.assertNumQueries(0):
            pre_save_signal(ContentType, ContentType())

    def test_background_delete_query_count_does_not_grow_per_upload(self):
        def delete_uploads(count):
            uploads = FileUpload.objects.bulk_create(
                [FileUpload(name="test") for _ in range(count)]
            )
            queryset = FileUpload.objects.filter(pk__in=[item.pk for item in uploads])
            with CaptureQueriesContext(connection) as queries:
                deleted, _ = queryset.delete()
            self.assertEqual(deleted, count)
            return len(queries)

        self.assertEqual(delete_uploads(1), delete_uploads(10))

    def test_request_still_logs_changed_fields(self):
        upload = FileUpload.objects.create(name="original")
        self.start_request()
        upload.name = "updated"
        with self.assertLogs("care.audit_log.receivers") as logs:
            upload.save(update_fields=["name"])
        self.assertIn(f"|update|emr.FileUpload|ID:{upload.pk}|", logs.output[0])
        self.assertIn('"name": "updated"', logs.output[0])
