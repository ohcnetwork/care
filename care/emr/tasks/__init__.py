from celery import Celery, current_app
from celery.schedules import crontab
from django.conf import settings

from care.emr.tagging.base import autohandle_expired_tasks
from care.emr.tasks.cdss import evaluate_cdss_event, refresh_cdss_rule_index
from care.emr.tasks.cleanup_expired_otps import cleanup_expired_otps
from care.emr.tasks.cleanup_expired_token_slots import cleanup_expired_token_slots
from care.emr.tasks.cleanup_incomplete_file_uploads import (
    cleanup_incomplete_file_uploads,
)


@current_app.on_after_finalize.connect
def setup_periodic_tasks(sender: Celery, **kwargs):
    sender.add_periodic_task(
        crontab(minute="*/5"),
        refresh_cdss_rule_index.s(),
        name="refresh_cdss_rule_index",
    )

    sender.add_periodic_task(
        crontab(hour="0", minute="0"),
        cleanup_expired_token_slots.s(),
        name="cleanup_expired_token_slots",
    )

    sender.add_periodic_task(
        crontab(hour="0", minute="0"),
        cleanup_expired_otps.s(),
        name="cleanup_expired_otps",
    )

    sender.add_periodic_task(
        crontab(minute="0"),
        autohandle_expired_tasks.s(),
        name="autohandle_expired_tasks",
    )

    if cleanup_file_upload_hours := settings.FILE_UPLOAD_EXPIRY_HOURS:
        sender.add_periodic_task(
            cleanup_file_upload_hours * 3600,  # convert hours to seconds
            cleanup_incomplete_file_uploads.s(),
            name="cleanup_incomplete_file_uploads",
        )
