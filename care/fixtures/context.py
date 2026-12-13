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


@contextmanager
def fixture_time(at):
    """Run dated API operations with the same clock for CARE and Django."""
    with (
        patch("django.utils.timezone.now", return_value=at),
        patch("care.utils.time_util.now", return_value=at),
    ):
        yield


class _NoOpLock:
    """Bypass create locks inside an outer transaction."""

    def __init__(self, *args, **kwargs):
        pass

    def acquire(self):
        pass

    def release(self):
        pass


@contextmanager
def care_fixture_context(base_cls: type[CareFixtureBase] = CareFixtureBase):
    if not settings.DEBUG or settings.IS_PRODUCTION:
        msg = "This command should not be run in production. Exiting..."
        raise RuntimeError(msg)

    audit_logger = logging.getLogger("audit_log")
    original_level = audit_logger.level
    audit_logger.setLevel(logging.WARNING)

    try:
        call_command("sync_permissions_roles")
        call_command("sync_valueset")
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
            if created:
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
            yield fixture_base
    finally:
        audit_logger.setLevel(original_level)
