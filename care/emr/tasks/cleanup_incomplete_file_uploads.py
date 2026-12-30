from datetime import timedelta
from logging import Logger

from celery import shared_task
from celery.utils.log import get_task_logger
from django.conf import settings
from django.utils import timezone

from care.emr.models import FileUpload
from care.utils.csp.config import CSProvider

logger: Logger = get_task_logger(__name__)


def _delete_files(files):
    file_manager = FileUpload.files_manager
    if len(files) > 1 and CSProvider.GCP.value != settings.BUCKET_PROVIDER:
        try:
            result = file_manager.delete_objects(files, quiet=True)
        except NotImplementedError:
            pass  # Some S3-compatible providers only support single deletes.
        else:
            # S3 can return HTTP 200 with errors for individual keys.
            for error in result.get("Errors", []):
                if error.get("Code") != "NoSuchKey":
                    msg = f"Failed to delete incomplete uploads: {error.get('Code')}"
                    raise RuntimeError(msg)
            return

    for file in files:
        file_manager.delete_object(file, quiet=True)


@shared_task()
def cleanup_incomplete_file_uploads():
    """
    Hard-deletes FileUpload objects that have not been completed.
    """
    threshold = timezone.now() - timedelta(hours=settings.FILE_UPLOAD_EXPIRY_HOURS)
    logger.info("Cleaning up incomplete file uploads")
    page_size = 1000  # S3 DeleteObjects limit
    expired = FileUpload.objects.filter(
        upload_completed=False,
        created_date__lte=threshold,
    ).exclude(internal_name="")

    while files := list(expired[:page_size]):
        _delete_files(files)
        deleted_count, _ = expired.filter(id__in=[file.id for file in files]).delete()
        logger.info("Deleted %d incomplete file uploads", deleted_count)

    logger.info("Completed cleanup of incomplete file uploads")
    return True
