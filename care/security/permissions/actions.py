import enum

from care.security.permissions.constants import Permission, PermissionContext
from care.security.roles.role import (
    ADMIN_ROLE,
    FACILITY_ADMIN_ROLE,
)


class ActionConfigurationPermissions(enum.Enum):
    can_write_facility_action_configuration = Permission(
        "Can Write Facility Action Configuration",
        "",
        PermissionContext.FACILITY,
        [FACILITY_ADMIN_ROLE, ADMIN_ROLE],
    )
