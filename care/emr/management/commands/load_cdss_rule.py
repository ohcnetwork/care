from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from pydantic import ValidationError
from redis.exceptions import RedisError

from care.emr.cdss.rules import RuleDefinition, save_rule


class Command(BaseCommand):
    help = "Create or replace a CDSS Lite rule and its dependencies from a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)

    def handle(self, *args, **options):
        try:
            definition = RuleDefinition.model_validate_json(
                options["path"].read_bytes()
            )
        except (OSError, ValidationError) as exc:
            raise CommandError(str(exc)) from exc

        try:
            rule = save_rule(definition)
        except RedisError as exc:
            message = (
                f"Rule {definition.slug} was saved, but its Redis index could not be "
                f"refreshed. Run rebuild_cdss_rule_index after Redis is available. {exc}"
            )
            raise CommandError(message) from exc
        state = "enabled" if rule.enabled else "disabled"
        self.stdout.write(self.style.SUCCESS(f"Loaded CDSS rule {rule.slug} ({state})"))
