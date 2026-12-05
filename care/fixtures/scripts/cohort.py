"""Stable identities and replay settings for CARE's default fixture cohort."""

import hashlib
import os
from contextlib import contextmanager
from datetime import date, datetime, time
from uuid import UUID

from django.apps import apps
from django.core.management import CommandError
from django.db import connection, transaction
from django.utils import timezone

from care.emr.models.patient import Patient

DEFAULT_POPULATION = 144
MIN_PATIENTS = 24
MAX_PATIENTS = 600
# Keep the documented range for clinic dates and allow follow-up in the next year.
MIN_CLINIC_YEAR = 1983
MAX_CLINIC_YEAR = date.max.year - 1
MARKER_KEY = "care_default_fixtures"
COHORT_VERSION = 2


def stable_id(model, key):
    # Read specs require UUID4. The version and variant bits are set after hashing.
    digest = hashlib.sha256(
        f"ohcn-care31-demo-v1/{model.lower()}/{key}".encode()
    ).digest()
    return UUID(bytes=digest[:16], version=4)


def lock_cohort():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [310928])


def cohort_options(saved):
    day_setting = os.environ.get("CARE_DEMO_DATE", saved.get("day"))
    count_setting = os.environ.get(
        "CARE_DEMO_PATIENTS", saved.get("population", DEFAULT_POPULATION)
    )
    try:
        day = (
            date.fromisoformat(day_setting)
            if day_setting is not None
            else timezone.localdate(timezone=timezone.get_default_timezone())
        )
    except (TypeError, ValueError) as exc:
        raise CommandError(
            "Set CARE_DEMO_DATE to a date in YYYY-MM-DD format."
        ) from exc
    if not MIN_CLINIC_YEAR <= day.year <= MAX_CLINIC_YEAR:
        message = f"Set CARE_DEMO_DATE to a clinic date from {MIN_CLINIC_YEAR} through {MAX_CLINIC_YEAR}."
        raise CommandError(message)
    try:
        count = int(count_setting)
    except (ValueError, TypeError) as exc:
        raise CommandError(
            "Set CARE_DEMO_PATIENTS to an integer between 24 and 600."
        ) from exc
    if not MIN_PATIENTS <= count <= MAX_PATIENTS:
        raise CommandError("CARE_DEMO_PATIENTS must be between 24 and 600.")
    if saved and (
        saved.get("day") != day.isoformat() or saved.get("population") != count
    ):
        raise CommandError("The existing fixture has a different population or date.")
    return day, count


class DefaultCohort:
    """Historical records and replay state for the bundled fixture script."""

    def __init__(self, api):
        self.api = api
        self.user = api.user
        self.departments = []
        self.pharmacists = {}
        self.field_cache = {}
        self.staff = []

    @contextmanager
    def initialize_cohort(self):
        """Load the default cohort as one unit, remembering its dates and stock IDs."""
        with transaction.atomic(savepoint=False):
            lock_cohort()
            patient_id = stable_id("emr.Patient", "patient-0")
            meta = (
                Patient._base_manager.filter(external_id=patient_id)  # noqa: SLF001 -- include soft-deleted fixture records.
                .values_list("meta", flat=True)
                .first()
                or {}
            )
            saved = meta.get(MARKER_KEY, {})
            if not saved and "care31_fixture" in meta:
                raise CommandError(
                    "This database contains the standalone Care 3.1 demo hospital. "
                    "Run the default fixtures in a separate development database."
                )
            if saved and saved.get("version") != COHORT_VERSION:
                # Preview builds linked posted charges to orders and dispenses that
                # have since changed. Reusing their IDs would rewrite that history.
                raise CommandError(
                    "This database contains a different version of the default demo cohort. "
                    "Use a separate development database for this version."
                )
            day, self.population = cohort_options(saved)
            self.cohort_exists = bool(saved)
            self.cohort_metadata = dict(saved.get("anchors", {}))
            self.at = datetime.combine(
                day, time(9, 30), tzinfo=timezone.get_default_timezone()
            )
            self.facilities, self.teams, self.locations, self.beds = [], [], [], []
            self.staff, self.patients, self.encounters, self.service_requests = (
                [],
                [],
                [],
                [],
            )
            self.conditions, self.first_vitals, self.reports = [], [], []
            self.cases, self.stays = [], []
            yield self
            if (
                len(self.encounters) != self.population
                or len(self.service_requests) != self.population
            ):
                raise CommandError("Incomplete primary patient cohort.")
            primary = Patient.objects.get(external_id=patient_id)
            primary.meta = {
                **meta,
                **primary.meta,
                MARKER_KEY: {
                    "version": COHORT_VERSION,
                    "day": day.isoformat(),
                    "population": self.population,
                    "anchors": self.cohort_metadata,
                },
            }
            primary.save(update_fields=["meta"])

    def put(self, model, key, **fields):
        """Update only the record owned by this fixture's stable model/key pair."""
        obj, _ = self.put_with_status(model, key, **fields)
        return obj

    def put_with_status(self, model, key, *, initial_fields=None, **fields):
        """Return the object and creation flag. Initialize workflow fields only at creation."""
        if isinstance(model, str):
            model = apps.get_model(model)
        meta = model._meta  # noqa: SLF001 -- Django model metadata API
        if model not in self.field_cache:
            self.field_cache[model] = {field.name for field in meta.fields}
        if self.staff and meta.label_lower != "users.user":
            for field in ("created_by", "updated_by"):
                if field in self.field_cache[model]:
                    fields.setdefault(field, self.staff[0])
        if "deleted" in self.field_cache[model]:
            fields.setdefault("deleted", False)
        # The default manager hides soft-deleted rows, which still own their unique UUIDs.
        return model._base_manager.update_or_create(  # noqa: SLF001 -- Django's unfiltered manager.
            external_id=stable_id(meta.label, key),
            defaults=fields,
            create_defaults={**fields, **(initial_fields or {})},
        )

    @staticmethod
    def stamp(obj, at):
        obj.__class__.objects.filter(pk=obj.pk).update(
            created_date=at, modified_date=at
        )
        obj.created_date = obj.modified_date = at
