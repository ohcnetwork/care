import hashlib
import json

from django.db import migrations


def convert_questions(questions):
    changed = False
    for question in questions or []:
        if not isinstance(question, dict):
            continue
        value_set = question.get("answer_value_set")
        if isinstance(value_set, str):
            if value_set:
                question["answer_value_set"] = {"slug": value_set}
            else:
                # Drop it, matching how 3.1 saves questions with no value set.
                del question["answer_value_set"]
            changed = True
        if convert_questions(question.get("questions")):
            changed = True
    return changed


def forwards(apps, schema_editor):
    Questionnaire = apps.get_model("emr", "Questionnaire")
    # Historical manager includes soft-deleted rows and older revisions too.
    for questionnaire in Questionnaire.objects.iterator(chunk_size=500):
        if not isinstance(questionnaire.questions, list):
            continue
        if not convert_questions(questionnaire.questions):
            continue
        # Keep the hash in sync so the next edit doesn't create a spurious revision.
        questionnaire.questions_hash = hashlib.sha256(
            json.dumps(questionnaire.questions, sort_keys=True).encode("utf-8")
        ).hexdigest()
        questionnaire.save(update_fields=["questions", "questions_hash"])


class Migration(migrations.Migration):
    dependencies = [
        ("emr", "0090_detectedissue_note"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
