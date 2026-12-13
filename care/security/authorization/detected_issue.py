from care.emr.resources.encounter.constants import COMPLETED_CHOICES
from care.security.authorization.base import (
    AuthorizationController,
    AuthorizationHandler,
)
from care.security.authorization.encounter import EncounterAccess
from care.security.permissions.detected_issue import DetectedIssuePermissions


class DetectedIssueAccess(AuthorizationHandler):
    """
    Detected issues are encounter-level only for now: every check goes through
    the encounter's facility organizations (and its current location's).
    """

    def can_read_encounter_detected_issue(self, user, encounter):
        if not user.is_authenticated:
            return False
        return EncounterAccess().check_permission_in_encounter(
            user, encounter, DetectedIssuePermissions.can_read_detected_issue.name
        )

    def can_write_encounter_detected_issue(self, user, encounter):
        if not user.is_authenticated or encounter.status in COMPLETED_CHOICES:
            return False
        return EncounterAccess().check_permission_in_encounter(
            user, encounter, DetectedIssuePermissions.can_write_detected_issue.name
        )


AuthorizationController.register_internal_controller(DetectedIssueAccess)
