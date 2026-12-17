from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from care.emr.models import Questionnaire


class QuestionnaireValueSetMigrationTests(TransactionTestCase):
    migrate_from = [("emr", "0090_detectedissue_note")]
    migrate_to = [("emr", "0091_questionnaire_answer_value_set_config")]

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        self.latest_migrations = executor.loader.graph.leaf_nodes()
        self.addCleanup(self.restore_schema)
        executor.migrate(self.migrate_from)
        executor = MigrationExecutor(connection)
        self.old_apps = executor.loader.project_state(
            [
                node
                for node in executor.loader.applied_migrations
                if node in executor.loader.graph.nodes
            ]
        ).apps

    def restore_schema(self):
        MigrationExecutor(connection).migrate(self.latest_migrations)

    def make_questionnaire(self, questions, **kwargs):
        return self.old_apps.get_model("emr", "Questionnaire").objects.create(
            questions_hash="stale",
            version="1.0",
            title="Q",
            subject_type="patient",
            status="active",
            questions=questions,
            **kwargs,
        )

    def test_slug_strings_become_value_set_config(self):
        legacy = self.make_questionnaire(
            [
                {"id": "a", "type": "choice", "answer_value_set": "system-codes"},
                {
                    "id": "g",
                    "type": "group",
                    "questions": [
                        {"id": "b", "type": "choice", "answer_value_set": "nested-vs"}
                    ],
                },
                {"id": "c", "type": "string"},
                {"id": "f", "type": "quantity", "answer_value_set": ""},
            ]
        )
        deleted = self.make_questionnaire(
            [{"id": "d", "type": "choice", "answer_value_set": "old-vs"}],
            deleted=True,
        )
        already_new = self.make_questionnaire(
            [{"id": "e", "type": "choice", "answer_value_set": {"slug": "new-vs"}}]
        )

        MigrationExecutor(connection).migrate(self.migrate_to)
        self.restore_schema()

        legacy = Questionnaire.objects.get(pk=legacy.pk)
        self.assertEqual(
            legacy.questions[0]["answer_value_set"], {"slug": "system-codes"}
        )
        self.assertEqual(
            legacy.questions[1]["questions"][0]["answer_value_set"],
            {"slug": "nested-vs"},
        )
        self.assertNotIn("answer_value_set", legacy.questions[2])
        self.assertNotIn("answer_value_set", legacy.questions[3])
        self.assertNotEqual(legacy.questions_hash, "stale")

        deleted = Questionnaire._base_manager.get(pk=deleted.pk)  # noqa: SLF001
        self.assertEqual(deleted.questions[0]["answer_value_set"], {"slug": "old-vs"})

        already_new = Questionnaire.objects.get(pk=already_new.pk)
        self.assertEqual(already_new.questions_hash, "stale")  # untouched
