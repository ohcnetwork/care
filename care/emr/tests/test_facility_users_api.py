from django.urls import reverse

from care.security.permissions.user import UserPermissions
from care.utils.tests.base import CareAPITestBase


class TestFacilityUsersViewSet(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.facility_organization = self.create_facility_organization(
            facility=self.facility
        )
        self.other_user = self.create_user()
        self.other_facility = self.create_facility(user=self.other_user)
        self.url = reverse(
            "facility-users-list",
            kwargs={"facility_external_id": self.facility.external_id},
        )

    def _grant_list_permission(self):
        role = self.create_role_with_permissions([UserPermissions.can_list_user.name])
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )

    def test_list_facility_users_without_permission(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_list_facility_users_of_another_facility_without_permission(self):
        self._grant_list_permission()
        self.client.force_authenticate(user=self.user)
        response = self.client.get(
            reverse(
                "facility-users-list",
                kwargs={"facility_external_id": self.other_facility.external_id},
            )
        )
        self.assertEqual(response.status_code, 403)

    def test_list_facility_users_with_permission(self):
        self._grant_list_permission()
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        usernames = [user["username"] for user in response.json()["results"]]
        self.assertIn(self.user.username, usernames)
