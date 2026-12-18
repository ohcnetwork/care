import hashlib
import json

from django.core.management.base import BaseCommand
from django.db import transaction

from care.emr.models import Questionnaire


def to_config(question):
    """3.0 slug string -> 3.1 ValueSetConfig dict; an empty slug is dropped."""
    value_set = question.get("answer_value_set")
    if not isinstance(value_set, str):
        return False
    if value_set:
        question["answer_value_set"] = {"slug": value_set}
    else:
        del question["answer_value_set"]
    return True


def to_slug(question):
    """3.1 slug-only ValueSetConfig dict -> 3.0 slug string."""
    value_set = question.get("answer_value_set")
    if (
        not isinstance(value_set, dict)
        or not value_set.get("slug")
        or value_set.get("external_id")
    ):
        return False
    question["answer_value_set"] = value_set["slug"]
    return True


def convert_questions(questions, undo):
    """Convert every question, nested ones included. Returns True if any changed."""
    changed = False
    for question in questions or []:
        if not isinstance(question, dict):
            continue
        if undo:
            changed |= to_slug(question)
        else:
            changed |= to_config(question)
        changed |= convert_questions(question.get("questions"), undo)
    return changed


class Command(BaseCommand):
    help = (
        "Convert questionnaire answer_value_set from 3.0 slug strings to 3.1 "
        "{'slug': ...} objects. Use --undo to convert back."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--undo",
            action="store_true",
            help="Convert slug-only {'slug': ...} objects back to slug strings",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="Report changes without saving"
        )

    def handle(self, *args, **options):
        updated = 0
        with transaction.atomic():
            # _base_manager includes soft-deleted rows and older revisions.
            questionnaires = Questionnaire._base_manager.all()  # noqa: SLF001
            for questionnaire in questionnaires.iterator(chunk_size=500):
                if not isinstance(questionnaire.questions, list):
                    continue
                if not convert_questions(questionnaire.questions, options["undo"]):
                    continue
                updated += 1
                if options["dry_run"]:
                    continue
                # Keep the hash in sync so the next edit doesn't create a spurious revision.
                questionnaire.questions_hash = hashlib.sha256(
                    json.dumps(questionnaire.questions, sort_keys=True).encode("utf-8")
                ).hexdigest()
                questionnaire.save(update_fields=["questions", "questions_hash"])
        verb = "Would update" if options["dry_run"] else "Updated"
        self.stdout.write(f"{verb} {updated} questionnaire(s)")
