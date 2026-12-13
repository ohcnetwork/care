import enum

from care.security.permissions.constants import Permission, PermissionContext
from care.security.roles.role import (
    ADMIN_ROLE,
    ADMINISTRATOR,
    DOCTOR_ROLE,
    FACILITY_ADMIN_ROLE,
    NURSE_ROLE,
    PHARMACIST_ROLE,
    STAFF_ROLE,
    VOLUNTEER_ROLE,
)


class DetectedIssuePermissions(enum.Enum):
    can_write_detected_issue = Permission(
        "Can Write Detected Issues",
        "Create and update detected issues of an encounter, with their resources "
        "and mitigations",
        PermissionContext.ENCOUNTER,
        [FACILITY_ADMIN_ROLE, ADMIN_ROLE, DOCTOR_ROLE, NURSE_ROLE],
    )
    can_read_detected_issue = Permission(
        "Can Read Detected Issues",
        "Read detected issues of an encounter",
        PermissionContext.ENCOUNTER,
        [
            FACILITY_ADMIN_ROLE,
            ADMINISTRATOR,
            ADMIN_ROLE,
            STAFF_ROLE,
            DOCTOR_ROLE,
            NURSE_ROLE,
            VOLUNTEER_ROLE,
            PHARMACIST_ROLE,
        ],
    )
