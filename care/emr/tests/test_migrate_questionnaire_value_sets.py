from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from care.emr.models import Questionnaire

LEGACY = [
    {"id": "a", "type": "choice", "answer_value_set": "system-codes"},
    {
        "id": "g",
        "type": "group",
        "questions": [{"id": "b", "type": "choice", "answer_value_set": "nested"}],
    },
    {"id": "c", "type": "string"},
]
CONVERTED = [
    {"id": "a", "type": "choice", "answer_value_set": {"slug": "system-codes"}},
    {
        "id": "g",
        "type": "group",
        "questions": [
            {"id": "b", "type": "choice", "answer_value_set": {"slug": "nested"}}
        ],
    },
    {"id": "c", "type": "string"},
]

EMPTY_DROPPED = {"id": "e", "type": "quantity"}


class MigrateQuestionnaireValueSetsTests(TestCase):
    def make(self, questions, **kwargs):
        return Questionnaire.objects.create(
            questions_hash="stale",
            version="1.0",
            title="Q",
            subject_type="patient",
            status="active",
            questions=questions,
            **kwargs,
        )

    def run_command(self, *args):
        out = StringIO()
        call_command("migrate_questionnaire_value_sets", *args, stdout=out)
        return out.getvalue()

    def reload(self, obj):
        return Questionnaire._base_manager.get(pk=obj.pk)  # noqa: SLF001

    def test_convert_and_undo(self):
        legacy = self.make(
            [*LEGACY, {"id": "e", "type": "quantity", "answer_value_set": ""}]
        )
        deleted = self.make(LEGACY, deleted=True)
        by_id = [
            {
                "id": "x",
                "type": "choice",
                "answer_value_set": {
                    "external_id": "6f1c3c1e-6f0e-4b1e-9b1a-1c2d3e4f5a6b"
                },
            }
        ]
        external = self.make(by_id)

        self.assertIn("Updated 2", self.run_command())
        self.assertEqual(self.reload(legacy).questions, [*CONVERTED, EMPTY_DROPPED])
        self.assertNotEqual(self.reload(legacy).questions_hash, "stale")
        self.assertEqual(self.reload(deleted).questions, CONVERTED)
        self.assertEqual(self.reload(external).questions_hash, "stale")

        # Re-running is a no-op.
        self.assertIn("Updated 0", self.run_command())

        self.assertIn("Updated 2", self.run_command("--undo"))
        # The dropped empty slug is not restored.
        self.assertEqual(self.reload(legacy).questions, [*LEGACY, EMPTY_DROPPED])
        self.assertEqual(self.reload(deleted).questions, LEGACY)
        self.assertEqual(self.reload(external).questions, by_id)

    def test_dry_run_saves_nothing(self):
        legacy = self.make(LEGACY)
        self.assertIn("Would update 1", self.run_command("--dry-run"))
        self.assertEqual(self.reload(legacy).questions, LEGACY)
        self.assertEqual(self.reload(legacy).questions_hash, "stale")
