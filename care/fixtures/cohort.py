"""Stable identities and replay settings for CARE's default fixture cohort."""

import hashlib
import os
from datetime import date
from uuid import UUID

DEFAULT_POPULATION = 144
MIN_PATIENTS = 24
MAX_PATIENTS = 600
# Maya was born in 1982. Stock lot expiry dates can fall in the following year.
MIN_CLINIC_YEAR = 1983
MAX_CLINIC_YEAR = date.max.year - 1
MARKER_KEY = "care_default_fixtures"


def stable_id(model, key):
    # Read specs require UUID4. The version and variant bits are set after hashing.
    digest = hashlib.sha256(
        f"ohcn-care31-demo-v1/{model.lower()}/{key}".encode()
    ).digest()
    return UUID(bytes=digest[:16], version=4)


def lock_cohort():
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [310928])


def cohort_options(saved):
    from django.core.management import CommandError
    from django.utils import timezone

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
