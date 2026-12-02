import os
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from django.core.management import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from care.emr.models.patient import Patient
from care.fixtures.demo_3_1 import stable_id
from care.fixtures.demo_3_1.attachments import seed_attachments
from care.fixtures.demo_3_1.seed_care31 import main
from care.users.models import User


@override_settings(IS_PRODUCTION=False)
class DemoSeedTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(connection.settings_dict, NAME="care31_demo"))
        self.enterContext(
            patch.dict(
                os.environ,
                CARE_DEMO_DATE="2026-12-03",
                CARE_DEMO_PATIENTS="144",
                CARE_DEMO_PASSWORD="test-presenter-password",
            )
        )

    def test_presenter_chart_id_is_stable_across_rehearsals(self):
        expected = UUID("36eda95f-e8ec-4d50-b704-b1b91a680bbb")
        self.assertEqual(stable_id("emr.Patient", "patient-0"), expected)
        self.assertEqual(stable_id("emr.patient", "patient-0"), expected)
        self.assertNotEqual(stable_id("emr.Patient", "patient-1"), expected)
        self.assertNotEqual(stable_id("emr.Encounter", "patient-0"), expected)

    @override_settings(IS_PRODUCTION=True)
    def test_refuses_production_even_if_database_name_matches(self):
        with self.assertRaisesRegex(CommandError, "care31_demo"):
            main()

    def test_refuses_other_databases(self):
        with (
            patch.dict(connection.settings_dict, NAME="care"),
            self.assertRaisesRegex(CommandError, "care31_demo"),
        ):
            main()

    def test_rejects_unsupported_populations(self):
        for population in ("23", "601", "twenty-four"):
            with (
                self.subTest(population=population),
                patch.dict(os.environ, CARE_DEMO_PATIENTS=population),
                self.assertRaisesRegex(CommandError, "CARE_DEMO_PATIENTS"),
            ):
                main()

    def test_rejects_invalid_date(self):
        with (
            patch.dict(os.environ, CARE_DEMO_DATE="2026-02-30"),
            self.assertRaisesRegex(CommandError, "CARE_DEMO_DATE"),
        ):
            main()

    def test_requires_presenter_password(self):
        for password in ("", "too-short"):
            with (
                self.subTest(password=password),
                patch.dict(os.environ, CARE_DEMO_PASSWORD=password),
                self.assertRaisesRegex(CommandError, "CARE_DEMO_PASSWORD"),
            ):
                main()

    @override_settings(
        BUCKET_PROVIDER="AWS_ROLE_BASED",
        FILE_UPLOAD_BUCKET="patient-bucket",
        FILE_UPLOAD_BUCKET_ENDPOINT="http://minio:9000",
    )
    def test_rejects_cloud_provider_that_ignores_the_local_storage_endpoint(self):
        with self.assertRaisesRegex(CommandError, "local MinIO"):
            seed_attachments(SimpleNamespace(patients=[]))


@override_settings(IS_PRODUCTION=False)
class DemoSeedReplayTests(TestCase):
    def test_refuses_to_mix_dates_or_populations_on_rerun(self):
        saved_config = {"day": "2026-12-03", "population": 144}
        marker = Patient.objects.create(
            external_id=stable_id("emr.Patient", "patient-0"),
            meta={"care31_fixture": saved_config},
        )
        # The active connection already points to Django's transaction-isolated test DB.
        with patch.dict(connection.settings_dict, NAME="care31_demo"):
            for day, population in (("2026-12-04", "144"), ("2026-12-03", "24")):
                with (
                    self.subTest(day=day, population=population),
                    patch.dict(
                        os.environ,
                        CARE_DEMO_DATE=day,
                        CARE_DEMO_PATIENTS=population,
                        CARE_DEMO_PASSWORD="test-presenter-password",
                    ),
                    self.assertRaisesRegex(
                        CommandError, "different population or date"
                    ),
                ):
                    main()
        marker.refresh_from_db()
        self.assertEqual(marker.meta["care31_fixture"], saved_config)
        self.assertFalse(User.objects.filter(username="care31_presenter").exists())
