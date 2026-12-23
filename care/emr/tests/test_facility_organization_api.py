from django.urls import reverse

from care.emr.models.organization import FacilityOrganizationUser
from care.security.permissions.facility_organization import (
    FacilityOrganizationPermissions,
)
from care.security.roles.role import FACILITY_ADMIN_ROLE
from care.utils.tests.base import CareAPITestBase


class FacilityOrganizationUserApiTestCases(CareAPITestBase):
    def setUp(self):
        self.facility_admin_role = self.create_role_with_permissions(
            role_name=FACILITY_ADMIN_ROLE.name,
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
                FacilityOrganizationPermissions.can_list_facility_organization_users.name,
                FacilityOrganizationPermissions.can_manage_facility_organization_users.name,
            ],
        )

        self.super_user = self.create_super_user()
        self.facility = self.create_facility(user=self.super_user)
        self.facility_root_organization = self.facility.default_internal_organization

    def test_user_can_update_role_of_user_with_subset_roles(self):
        """
        Test that a user can update the role of another user with a subset of roles.
        """

        user = self.create_user()
        self.attach_role_facility_organization_user(
            self.facility_root_organization, user, self.facility_admin_role
        )

        user_with_fewer_permissions = self.create_user()
        role_with_fewer_permissions = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
                FacilityOrganizationPermissions.can_list_facility_organization_users.name,
            ]
        )
        org_role_obj = self.attach_role_facility_organization_user(
            self.facility_root_organization,
            user_with_fewer_permissions,
            role_with_fewer_permissions,
        )

        role_to_update = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
            ]
        )

        url = reverse(
            "facility-organization-users-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "facility_organizations_external_id": self.facility_root_organization.external_id,
                "external_id": org_role_obj.external_id,
            },
        )

        self.client.force_authenticate(user)

        response = self.client.put(url, data={"role": role_to_update.external_id})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["role"]["id"],
            str(role_to_update.external_id),
            response.data,
        )

    def test_user_cannot_update_role_of_user_with_non_subset_roles(self):
        """
        Test that a user cannot update the role of another user with non-subset roles.
        """

        user = self.create_user()
        self.attach_role_facility_organization_user(
            self.facility_root_organization, user, self.facility_admin_role
        )

        user_with_fewer_permissions = self.create_user()
        role_with_fewer_permissions = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
                FacilityOrganizationPermissions.can_list_facility_organization_users.name,
            ]
        )
        org_role_obj = self.attach_role_facility_organization_user(
            self.facility_root_organization,
            user_with_fewer_permissions,
            role_with_fewer_permissions,
        )

        role_to_update = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
                FacilityOrganizationPermissions.can_delete_facility_organization.name,
            ]
        )

        url = reverse(
            "facility-organization-users-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "facility_organizations_external_id": self.facility_root_organization.external_id,
                "external_id": org_role_obj.external_id,
            },
        )

        self.client.force_authenticate(user)

        response = self.client.put(url, data={"role": role_to_update.external_id})
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(
            response.data["detail"],
            "User does not have permission for this action",
            response.data,
        )

    def test_change_role_when_user_is_only_admin_in_organization(self):
        """
        Test that a user that is the only facility admin in the organization cannot update their own role.
        """

        user = self.create_user()
        facility = self.create_facility(user=user)
        facility_root_organization = facility.default_internal_organization

        org_role_obj = FacilityOrganizationUser.objects.get(
            organization=facility_root_organization,
            user=user,
        )

        role_to_update = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
            ],
        )

        url = reverse(
            "facility-organization-users-detail",
            kwargs={
                "facility_external_id": facility.external_id,
                "facility_organizations_external_id": facility_root_organization.external_id,
                "external_id": org_role_obj.external_id,
            },
        )

        self.client.force_authenticate(user)

        response = self.client.put(url, data={"role": role_to_update.external_id})
        self.assertContains(
            response,
            "Cannot change the role of the last admin user in the root organization",
            status_code=400,
        )

    def test_change_role_when_user_is_not_only_admin_in_organization(self):
        """
        Test that a user that is not the only facility admin in the organization can update their own role.
        """

        user = self.create_user()
        facility = self.create_facility(user=user)
        facility_root_organization = facility.default_internal_organization

        other_user = self.create_user()
        self.attach_role_facility_organization_user(
            facility_root_organization, other_user, self.facility_admin_role
        )

        org_role_obj = FacilityOrganizationUser.objects.get(
            organization=facility_root_organization,
            user=user,
        )

        role_to_update = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
            ],
        )

        url = reverse(
            "facility-organization-users-detail",
            kwargs={
                "facility_external_id": facility.external_id,
                "facility_organizations_external_id": facility_root_organization.external_id,
                "external_id": org_role_obj.external_id,
            },
        )

        self.client.force_authenticate(user)

        response = self.client.put(url, data={"role": role_to_update.external_id})
        self.assertEqual(response.status_code, 200, response.data)

    def _root_user_detail_url(self, facility, organization, org_user):
        return reverse(
            "facility-organization-users-detail",
            kwargs={
                "facility_external_id": facility.external_id,
                "facility_organizations_external_id": organization.external_id,
                "external_id": org_user.external_id,
            },
        )

    def test_delete_last_admin_when_other_users_remain(self):
        """
        The only facility admin of the root organization cannot be removed,
        even when other (non-admin) users remain in it.
        """

        user = self.create_user()
        facility = self.create_facility(user=user)
        facility_root_organization = facility.default_internal_organization
        admin_org_user = FacilityOrganizationUser.objects.get(
            organization=facility_root_organization, user=user
        )

        staff_role = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
            ],
        )
        self.attach_role_facility_organization_user(
            facility_root_organization, self.create_user(), staff_role
        )

        self.client.force_authenticate(user)
        response = self.client.delete(
            self._root_user_detail_url(
                facility, facility_root_organization, admin_org_user
            )
        )
        self.assertContains(
            response,
            "Cannot delete the last admin user in the root organization",
            status_code=400,
        )
        self.assertTrue(
            FacilityOrganizationUser.objects.filter(id=admin_org_user.id).exists()
        )

    def test_delete_admin_when_another_admin_remains(self):
        """
        A facility admin can be removed while another facility admin remains.
        """

        user = self.create_user()
        facility = self.create_facility(user=user)
        facility_root_organization = facility.default_internal_organization
        admin_role = FacilityOrganizationUser.objects.get(
            organization=facility_root_organization, user=user
        ).role
        other_admin_org_user = self.attach_role_facility_organization_user(
            facility_root_organization, self.create_user(), admin_role
        )

        self.client.force_authenticate(user)
        response = self.client.delete(
            self._root_user_detail_url(
                facility, facility_root_organization, other_admin_org_user
            )
        )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            FacilityOrganizationUser.objects.filter(id=other_admin_org_user.id).exists()
        )

    def test_delete_last_user_of_root_organization(self):
        """
        The last user of the root organization cannot be removed.
        """

        user = self.create_user()
        facility = self.create_facility(user=user)
        facility_root_organization = facility.default_internal_organization
        admin_org_user = FacilityOrganizationUser.objects.get(
            organization=facility_root_organization, user=user
        )

        self.client.force_authenticate(user)
        response = self.client.delete(
            self._root_user_detail_url(
                facility, facility_root_organization, admin_org_user
            )
        )
        self.assertContains(
            response,
            "Cannot delete the last user from the root organization",
            status_code=400,
        )

    def test_upsert_through_child_organization_keeps_root_admin(self):
        """
        A role change sent through a child organization's URL cannot change a
        member of the root organization, so the root keeps its only admin.
        """

        user = self.create_user()
        facility = self.create_facility(user=user)
        facility_root_organization = facility.default_internal_organization
        admin_org_user = FacilityOrganizationUser.objects.get(
            organization=facility_root_organization, user=user
        )
        admin_role = admin_org_user.role
        child_organization = self.create_facility_organization(
            facility=facility, parent=facility_root_organization, org_type="team"
        )
        staff_role = self.create_role_with_permissions(
            permissions=[
                FacilityOrganizationPermissions.can_view_facility_organization.name,
            ],
        )

        self.client.force_authenticate(self.super_user)
        response = self.client.post(
            reverse(
                "facility-organization-users-upsert",
                kwargs={
                    "facility_external_id": facility.external_id,
                    "facility_organizations_external_id": child_organization.external_id,
                },
            ),
            data={
                "datapoints": [
                    {
                        "id": str(admin_org_user.external_id),
                        "role": str(staff_role.external_id),
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        admin_org_user.refresh_from_db()
        self.assertEqual(admin_org_user.role, admin_role)
