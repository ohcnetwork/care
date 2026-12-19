from care.security.authorization.base import (
    AuthorizationController,
    AuthorizationHandler,
)
from care.security.permissions.actions import ActionConfigurationPermissions


class ActionConfigurationAccess(AuthorizationHandler):
    def can_write_facility_action_configuration(self, user, facility):
        return self.check_permission_in_facility_organization(
            [
                ActionConfigurationPermissions.can_write_facility_action_configuration.name
            ],
            user,
            facility=facility,
            root=True,
        )


AuthorizationController.register_internal_controller(ActionConfigurationAccess)
