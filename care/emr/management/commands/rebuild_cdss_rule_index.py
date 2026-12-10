from django.core.management.base import BaseCommand, CommandError
from redis.exceptions import RedisError

from care.emr.cdss.index import rebuild_rule_index


class Command(BaseCommand):
    help = "Rebuild the Redis index of enabled CDSS rule dependencies."

    def handle(self, *args, **options):
        try:
            rebuild_rule_index()
        except RedisError as exc:
            message = f"Could not update the CDSS Redis index: {exc}"
            raise CommandError(message) from exc
        self.stdout.write(self.style.SUCCESS("Rebuilt the CDSS Redis index"))
