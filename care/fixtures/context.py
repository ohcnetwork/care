import logging
import warnings
from contextlib import contextmanager
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db import transaction
from rest_framework.test import APIClient

from .base import CareFixtureBase
from .cohort import cohort_options, lock_cohort


def sync_reference_data():
    call_command("sync_permissions_roles")
    call_command("sync_valueset")


class _NoOpLock:
    """Bypass create locks inside an outer transaction."""

    def __init__(self, *args, **kwargs):
        pass

    def acquire(self):
        pass

    def release(self):
        pass


@contextmanager
def care_fixture_context(
    base_cls: type[CareFixtureBase] = CareFixtureBase, *, default_cohort=False
):
    if not settings.DEBUG or settings.IS_PRODUCTION:
        msg = "This command should not be run in production. Exiting..."
        raise RuntimeError(msg)

    audit_logger = logging.getLogger("audit_log")
    original_level = audit_logger.level
    audit_logger.setLevel(logging.WARNING)

    try:
        if not default_cohort:
            sync_reference_data()
        with (
            transaction.atomic(),
            patch(
                "care.emr.utils.valueset_coding_type.validate_valueset",
                new=lambda _field, _slug, coding: coding,
            ),
            patch("care.emr.api.viewsets.patient.PatientCreateLock", _NoOpLock),
            patch(
                "care.emr.api.viewsets.encounter.FacilityEncounterCreateLock",
                _NoOpLock,
            ),
            warnings.catch_warnings(),
        ):
            if default_cohort:
                # Validate explicit overrides before writing roles, value sets or users.
                # initialize_cohort also checks them against the saved scenario under lock.
                cohort_options({})
                lock_cohort()
                sync_reference_data()

            warnings.filterwarnings(
                "ignore",
                message=r".*received a naive datetime.*",
                category=RuntimeWarning,
            )

            user_model = get_user_model()
            superuser, created = user_model.objects.get_or_create(
                username="admin",
                defaults={
                    "first_name": "Admin",
                    "last_name": "User",
                    "email": "admin@care.test",
                    "is_superuser": True,
                    "is_staff": True,
                },
            )
            if created or not default_cohort:
                superuser.set_password("admin")
                superuser.is_superuser = True
                superuser.is_staff = True
                superuser.save()
            elif not superuser.is_superuser or not superuser.is_active:
                raise CommandError(
                    "The existing fixture admin must be an active superuser."
                )

            client = APIClient()
            client.force_authenticate(user=superuser)

            fixture_base = base_cls(client)
            fixture_base.user = superuser
            fixture_base.cohort_lock_held = default_cohort
            try:
                yield fixture_base
            finally:
                fixture_base.cohort_lock_held = False
    finally:
        audit_logger.setLevel(original_level)
