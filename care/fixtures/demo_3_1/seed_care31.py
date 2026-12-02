"""A deterministic Care fixture. Run with manage.py load_fixtures --path (see README)."""

import json
import os
import sys
from collections import Counter
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.apps import apps
from django.conf import settings
from django.core.management import CommandError
from django.db import connection, transaction

from care.fixtures.demo_3_1 import stable_id
from care.fixtures.demo_3_1.attachments import seed_attachments
from care.fixtures.demo_3_1.clinical import (
    seed_clinical,
    seed_history_and_medicines,
    seed_referrals,
)
from care.fixtures.demo_3_1.configuration import seed_configuration, seed_specimens
from care.fixtures.demo_3_1.extras import seed_extras
from care.fixtures.demo_3_1.infrastructure import seed_network
from care.fixtures.demo_3_1.operations import seed_operations

MIN_PATIENTS = 24
MAX_PATIENTS = 600
MIN_PASSWORD_LENGTH = 12
TZ = ZoneInfo("Asia/Kolkata")


class Seed:
    def __init__(self, day, population, password):
        self.at = datetime.combine(day, time(9, 30), tzinfo=TZ)
        self.population = population
        self.password = password
        self.facilities, self.teams, self.locations, self.beds = [], [], [], []
        self.staff, self.patients, self.encounters, self.service_requests = (
            [],
            [],
            [],
            [],
        )
        self.conditions, self.first_vitals, self.reports = [], [], []
        self.writes = Counter()
        self.field_cache = {}

    def put(self, model, key, **fields):
        if isinstance(model, str):
            model = apps.get_model(model)
        meta = model._meta  # noqa: SLF001 -- Django model metadata API
        label = meta.label
        if model not in self.field_cache:
            self.field_cache[model] = {f.name for f in meta.fields}
        if self.staff and meta.label_lower != "users.user":
            for field in ("created_by", "updated_by"):
                if field in self.field_cache[model]:
                    fields.setdefault(field, self.staff[0])
        external_id = stable_id(label, key)
        obj, _ = model.objects.update_or_create(
            external_id=external_id, defaults=fields
        )
        self.writes[label] += 1
        return obj

    @staticmethod
    def stamp(obj, at):
        obj.__class__.objects.filter(pk=obj.pk).update(
            created_date=at, modified_date=at
        )
        obj.created_date = obj.modified_date = at


def main():
    # A demo administrator is created. Require the isolated, dedicated DB by name
    # even if the surrounding process accidentally inherited a different DATABASE_URL.
    if settings.IS_PRODUCTION or connection.settings_dict["NAME"] != "care31_demo":
        raise CommandError(
            "Use the dedicated, non-production PostgreSQL database care31_demo."
        )
    try:
        day = date.fromisoformat(os.environ.get("CARE_DEMO_DATE", "2026-12-03"))
    except ValueError as exc:
        raise CommandError(
            "Set CARE_DEMO_DATE to a date in YYYY-MM-DD format."
        ) from exc
    try:
        count = int(os.environ.get("CARE_DEMO_PATIENTS", "144"))
    except ValueError as exc:
        raise CommandError(
            "Set CARE_DEMO_PATIENTS to an integer between 24 and 600."
        ) from exc
    if not MIN_PATIENTS <= count <= MAX_PATIENTS:
        raise CommandError("CARE_DEMO_PATIENTS must be between 24 and 600.")
    password = os.environ.get("CARE_DEMO_PASSWORD", "")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise CommandError(
            "Set CARE_DEMO_PASSWORD to at least 12 characters for the presenter."
        )
    ctx = Seed(day, count, password)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [310928])
        # Refuse to silently leave a mixture of two populations or event dates.
        existing = (
            apps.get_model("emr", "Patient")
            .objects.filter(external_id=stable_id("emr.Patient", "patient-0"))
            .first()
        )
        if existing and existing.meta.get("care31_fixture") != {
            "day": str(day),
            "population": count,
        }:
            raise CommandError(
                "The existing fixture has a different population or date. Use a fresh dedicated demo database."
            )
        stages = [
            seed_network,
            seed_clinical,
            seed_configuration,
            seed_specimens,
            seed_referrals,
            seed_operations,
            seed_history_and_medicines,
            seed_extras,
        ]
        if os.environ.get("CARE_DEMO_FILES") == "1":
            stages.append(seed_attachments)
        for fn in stages:
            sys.stdout.write(f"Loading {fn.__name__}\n")
            sys.stdout.flush()
            fn(ctx)
        if len(ctx.encounters) != count or len(ctx.service_requests) != count:
            raise CommandError("Incomplete primary patient cohort.")
    sys.stdout.write(
        json.dumps(
            {
                "event_date": str(day),
                "presenter": ctx.staff[0].username,
                "hero_patient": str(ctx.patients[0].external_id),
                "hero_encounter": str(ctx.encounters[0].external_id),
                "facilities": {f.name: str(f.external_id) for f in ctx.facilities},
                "records_upserted_by_model": dict(sorted(ctx.writes.items())),
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
