import uuid

from django.urls import reverse
from model_bakery import baker
from rest_framework_simplejwt.tokens import AccessToken

from care.emr.resources.tag.config_spec import (
    TagCategoryChoices,
    TagResource,
    TagStatus,
)
from care.security.permissions.tag_config import TagConfigPermissions
from care.utils.tests.base import CareAPITestBase


class TestTagConfigAPI(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user(username="testuser")
        self.superuser = self.create_super_user(username="testsuperuser")
        self.facility = self.create_facility(name="Test Facility", user=self.superuser)
        self.facility_organization = self.create_facility_organization(
            facility=self.facility, name="Test Facility Org", org_type="root"
        )
        self.organization = self.create_organization(
            name="Test Organization", user=self.superuser
        )
        self.base_url = reverse("tag_config-list")
        self.role = self.create_role_with_permissions(
            permissions=[
                TagConfigPermissions.can_read_tag_config.name,
                TagConfigPermissions.can_write_tag_config.name,
            ],
        )

    def generate_tag_config_data(
        self, status=None, category=None, resource=None, slug=None, **kwargs
    ):
        return {
            "status": status or TagStatus.active.value,
            "display": "Test Tag",
            "description": "This is a test tag config",
            "category": category or TagCategoryChoices.clinical.value,
            "priority": 1,
            "resource": resource or TagResource.encounter.value,
            **kwargs,
        }

    def get_detail_url(self, external_id):
        return reverse("tag_config-detail", kwargs={"external_id": external_id})

    def create_tag_config(self, status=None, category=None, resource=None, **kwargs):
        tag_config_data = self.generate_tag_config_data(
            **kwargs,
            status=status,
            category=category,
            resource=resource,
        )
        return baker.make("emr.TagConfig", **tag_config_data)

    # Test cases for create tagconfig

    def test_create_tag_config_with_organization_as_superuser(self):
        """Test creating a tag config with organization as superuser"""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(organization=self.organization.external_id),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)

    def test_create_tag_config_with_facility_as_superuser(self):
        """Test creating a tag config with facility as superuser"""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(facility=self.facility.external_id),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)

    def test_create_tag_config_global_as_superuser(self):
        """Test creating a global tag config as superuser"""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.base_url, self.generate_tag_config_data(), format="json"
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])

    def test_create_tag_config_with_only_facility_organization_as_superuser(self):
        """Test creating a tag config with only facility organization as superuser"""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                facility_organization=self.facility_organization.external_id
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "Facility Organization not allowed in instance level tag configs",
            status_code=400,
        )

    def test_create_tag_config_with_organization_as_user_with_permission(self):
        """Test creating a tag config with organization as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(organization=self.organization.external_id),
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to write tag configs", status_code=403
        )

    def test_create_tag_config_with_facility_as_user_with_permission(self):
        """Test creating a tag config with facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(facility=self.facility.external_id),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])

    def test_create_tag_config_with_facility_organization_as_user_with_permission(self):
        """Test creating a tag config with facility organization as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                facility=self.facility.external_id,
                facility_organization=self.facility_organization.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])

    def test_create_tag_config_as_user_without_permission(self):
        """Test creating a tag config as user without permission"""
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                facility=self.facility.external_id,
                facility_organization=self.facility_organization.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to write tag configs", status_code=403
        )

    def test_create_tag_config_as_user_with_invalid_facility(self):
        """Test creating a tag config as user with invalid facility"""
        self.client.force_authenticate(self.user)
        invalid_facility = str(uuid.uuid4())
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(facility=invalid_facility),
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertContains(
            response, "No Facility matches the given query.", status_code=404
        )

    def test_create_tag_config_as_user_with_invalid_facility_organization(self):
        """Test creating a tag config as user with invalid facility organization"""
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                facility=self.facility.external_id,
                facility_organization=str(uuid.uuid4()),
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response, "Facility Organization not found", status_code=400
        )

    def test_create_tag_config_as_user_with_invalid_organization(self):
        """Test creating a tag config as user with invalid organization"""
        self.client.force_authenticate(self.user)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(organization=str(uuid.uuid4())),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Organization not found", status_code=400)

    def test_create_tag_config_with_parent_with_same_resource_globally(self):
        """Test creating a tag config with parent with same resource globally"""
        self.client.force_authenticate(user=self.superuser)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
        )
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                resource=TagResource.encounter,
                parent=parent_tag.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])
        parent_tag.refresh_from_db()
        self.assertTrue(parent_tag.has_children)

    def test_create_tag_config_with_parent_with_different_resource_globally(self):
        """Test creating a tag config with parent with different resource globally"""
        self.client.force_authenticate(user=self.superuser)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
        )
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                resource=TagResource.patient.value,
                parent=parent_tag.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Parent tag config not found", status_code=400)

    def test_create_tag_config_with_parent_with_same_resource_in_facility(self):
        """Test creating a tag config with parent with same resource in facility"""
        self.client.force_authenticate(user=self.user)
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                resource=TagResource.encounter,
                parent=parent_tag.external_id,
                facility=self.facility.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])

    def test_create_tag_config_with_parent_with_different_resource_in_facility(self):
        """Test creating a tag config with parent with different resource in facility"""
        self.client.force_authenticate(user=self.user)
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                resource=TagResource.patient.value,
                parent=parent_tag.external_id,
                facility=self.facility.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Parent tag config not found", status_code=400)

    def test_create_tag_config_with_parent_with_same_resource_in_different_facility(
        self,
    ):
        """Test creating a tag config with parent with same resource in different facility"""
        self.client.force_authenticate(user=self.user)
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        another_facility = self.create_facility(user=self.superuser)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                resource=TagResource.encounter,
                parent=parent_tag.external_id,
                facility=another_facility.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Parent tag config not found", status_code=400)

    def test_create_tag_config_with_parent_with_same_resource_in_organization(self):
        """Test creating a tag config with parent with same resource in organization"""
        self.client.force_authenticate(user=self.superuser)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                resource=TagResource.encounter,
                parent=parent_tag.external_id,
                organization=self.organization.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])

    def test_create_tag_config_with_parent_with_different_resource_in_organization(
        self,
    ):
        """Test creating a tag config with parent with different resource in organization"""
        self.client.force_authenticate(user=self.superuser)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                resource=TagResource.patient.value,
                parent=parent_tag.external_id,
                organization=self.organization.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Parent tag config not found", status_code=400)

    # Test cases for update tagconfig

    # Duplicate tag name validation
    # Blocked cases

    def assert_duplicate_blocked(self, response):
        self.assertContains(
            response, "A tag config with this name already exists", status_code=400
        )

    def test_create_duplicate_instance_tag_config(self):
        """Instance tag with the same name as another instance tag is blocked"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP")
        response = self.client.post(
            self.base_url, self.generate_tag_config_data(display="VIP"), format="json"
        )
        self.assert_duplicate_blocked(response)

    def test_create_duplicate_tag_config_ignores_case_and_whitespace(self):
        """Name comparison ignores case and surrounding whitespace"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP")
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(display="  vip "),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_create_tag_config_after_padded_name_is_stored(self):
        """Padded names are stored trimmed, so a later plain name is blocked"""
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(display="  vip "),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["display"], "vip")
        response = self.client.post(
            self.base_url, self.generate_tag_config_data(display="VIP"), format="json"
        )
        self.assert_duplicate_blocked(response)

    def test_create_duplicate_tag_config_in_same_facility(self):
        """Facility tag with the same name as another tag in that facility is blocked"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP", facility=self.facility)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                display="VIP", facility=self.facility.external_id
            ),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_create_facility_tag_config_with_instance_tag_name(self):
        """Facility tag with the same name as an instance tag is blocked"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP")
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                display="VIP", facility=self.facility.external_id
            ),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_create_duplicate_child_tag_config_under_same_parent(self):
        """Instance child tag with the same name under the same parent is blocked"""
        self.client.force_authenticate(user=self.superuser)
        parent = self.create_tag_config(display="Severity")
        self.create_tag_config(display="High", parent=parent)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(display="High", parent=parent.external_id),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_create_duplicate_child_tag_config_under_same_parent_in_facility(self):
        """Facility child tag with the same name under the same parent is blocked"""
        self.client.force_authenticate(user=self.superuser)
        parent = self.create_tag_config(display="Severity", facility=self.facility)
        self.create_tag_config(display="High", parent=parent, facility=self.facility)
        response = self.client.post(
            self.base_url,
            self.generate_tag_config_data(
                display="High",
                parent=parent.external_id,
                facility=self.facility.external_id,
            ),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_create_tag_config_with_archived_tag_name(self):
        """Archived tags still reserve their name"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP", status=TagStatus.archived.value)
        response = self.client.post(
            self.base_url, self.generate_tag_config_data(display="VIP"), format="json"
        )
        self.assert_duplicate_blocked(response)

    def test_update_instance_tag_config_to_duplicate_name(self):
        """Renaming an instance tag to an existing instance tag name is blocked"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP")
        tag_config = self.create_tag_config(display="Other")
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(display="vip"),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_update_facility_tag_config_to_duplicate_name_in_same_facility(self):
        """Renaming a facility tag to another name in that facility is blocked"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP", facility=self.facility)
        tag_config = self.create_tag_config(display="Other", facility=self.facility)
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(display="VIP"),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_update_facility_tag_config_to_instance_tag_name(self):
        """Renaming a facility tag to an instance tag name is blocked"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP")
        tag_config = self.create_tag_config(display="Other", facility=self.facility)
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(display="VIP"),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    def test_update_child_tag_config_to_sibling_name(self):
        """Renaming a child tag to a sibling's name is blocked"""
        self.client.force_authenticate(user=self.superuser)
        parent = self.create_tag_config(display="Severity")
        self.create_tag_config(display="High", parent=parent)
        tag_config = self.create_tag_config(display="Low", parent=parent)
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(display="High"),
            format="json",
        )
        self.assert_duplicate_blocked(response)

    # Allowed cases

    def assert_create_allowed(self, **data):
        response = self.client.post(
            self.base_url, self.generate_tag_config_data(**data), format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_create_tag_config_with_same_name_for_different_resource(self):
        """Same name is allowed for a different resource"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP", resource=TagResource.patient.value)
        self.assert_create_allowed(display="VIP", resource=TagResource.encounter.value)

    def test_create_tag_config_with_same_name_under_different_parent(self):
        """Same name is allowed under a different parent"""
        self.client.force_authenticate(user=self.superuser)
        severity = self.create_tag_config(display="Severity")
        priority = self.create_tag_config(display="Priority")
        self.create_tag_config(display="High", parent=severity)
        self.assert_create_allowed(display="High", parent=priority.external_id)

    def test_create_child_tag_config_with_same_name_as_root_tag(self):
        """Same name is allowed for a root tag and a child tag"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="High")
        parent = self.create_tag_config(display="Severity")
        self.assert_create_allowed(display="High", parent=parent.external_id)

    def test_create_tag_config_with_same_name_in_different_facility(self):
        """Same name is allowed in a different facility"""
        self.client.force_authenticate(user=self.superuser)
        other_facility = self.create_facility(
            name="Other Facility", user=self.superuser
        )
        self.create_tag_config(display="VIP", facility=other_facility)
        self.assert_create_allowed(display="VIP", facility=self.facility.external_id)

    def test_create_instance_tag_config_with_facility_tag_name(self):
        """Instance tag with the same name as a facility tag is allowed"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP", facility=self.facility)
        self.assert_create_allowed(display="VIP")

    def test_create_tag_config_with_deleted_tag_name(self):
        """Deleted tags do not reserve their name"""
        self.client.force_authenticate(user=self.superuser)
        self.create_tag_config(display="VIP", deleted=True)
        self.assert_create_allowed(display="VIP")

    def test_update_tag_config_without_changing_name(self):
        """Updating a tag without renaming it does not match itself"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(display="VIP", facility=self.facility)
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(display="VIP", priority=5),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_batch_get_descendant_sees_earlier_root_update(self):
        root = self.create_tag_config(display="Root")
        child = self.create_tag_config(display="Child", parent=root)
        leaf = self.create_tag_config(display="Leaf", parent=child)
        requests = [
            {
                "reference_id": "rename-root",
                "method": "PUT",
                "url": self.get_detail_url(root.external_id),
                "body": self.generate_tag_config_data(display="Renamed"),
            },
            {
                "reference_id": "read-leaf",
                "method": "GET",
                "url": self.get_detail_url(leaf.external_id),
            },
        ]
        response = self.client.post(
            reverse("batch-requests-list"),
            {"requests": requests},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.superuser)}",
        )
        self.assertEqual(response.status_code, 200, response.data)
        parent = response.data["results"][1]["data"]["parent"]
        self.assertEqual(parent["display"], "Child")
        self.assertEqual(parent["parent"]["display"], "Renamed")

    def test_update_tag_config_as_superuser(self):
        """Test updating a tag config as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                category=TagCategoryChoices.lab.value,
                status=TagStatus.archived.value,
                priority=5,
                description="",
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])
        self.assertEqual(get_response.data["priority"], 5)
        self.assertEqual(get_response.data["status"], TagStatus.archived.value)
        self.assertEqual(get_response.data["description"], "")

    def test_update_tag_config_clears_organization_when_omitted(self):
        """
        Verify that updating a tag config without supplying `organization`
        clears the existing organization to None (the [ENG-580] behavior).
        Previously, omitting the field would leave it unchanged; now it
        explicitly nullifies it.
        """
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        self.assertEqual(tag_config.organization, self.organization)

        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        tag_config.refresh_from_db()
        self.assertIsNone(tag_config.organization)

    def test_update_tag_config_clears_facility_organization_when_omitted(self):
        """
        Verify that updating a tag config without supplying
        `facility_organization` clears the existing value to None.
        """
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
            facility_organization=self.facility_organization,
        )
        self.assertEqual(tag_config.facility_organization, self.facility_organization)

        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                facility=self.facility.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        tag_config.refresh_from_db()
        self.assertIsNone(tag_config.facility_organization)

    def test_update_tag_config_as_with_facility_as_superuser(self):
        """Test updating a tag config with facility as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                facility=self.facility.external_id,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])
        self.assertEqual(get_response.data["status"], TagStatus.archived.value)

    def test_update_tag_config_as_with_organization_as_superuser(self):
        """Test updating a tag config with organization as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                organization=self.organization.external_id,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])
        self.assertEqual(get_response.data["status"], TagStatus.archived.value)

    def test_update_tag_config_as_with_global_as_superuser(self):
        """Test updating a global tag config as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])
        self.assertEqual(get_response.data["status"], TagStatus.archived.value)

    def test_update_tag_config_with_facility_as_user_with_permission(self):
        """Test updating a tag config with facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                facility=self.facility.external_id,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])
        self.assertEqual(get_response.data["status"], TagStatus.archived.value)

    def test_update_tag_config_with_organization_as_user_without_permission(self):
        """Test updating a tag config with organization as user without permission"""
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                organization=self.organization.external_id,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to write tag configs", status_code=403
        )

    def test_update_tag_config_with_organization_as_user_with_permission(self):
        """Test updating a tag config with organization as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to write tag configs", status_code=403
        )

    def test_update_tag_config_with_facility_organization_as_user_with_permission(self):
        """Test updating a tag config with facility organization as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
            organization=self.organization,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        get_response = self.client.get(self.get_detail_url(response.data["id"]))
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(response.data["id"], get_response.data["id"])
        self.assertEqual(get_response.data["status"], TagStatus.archived.value)

    def test_update_tag_config_with_facility_user_without_permission(self):
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.put(
            self.get_detail_url(tag_config.external_id),
            self.generate_tag_config_data(
                resource=TagResource.encounter.value,
                status=TagStatus.archived.value,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to write tag configs", status_code=403
        )
        tag_config.refresh_from_db()
        self.assertEqual(tag_config.status, TagStatus.active.value)

    # Test cases for retrieve tagconfig

    def test_retrieve_tag_config_as_superuser(self):
        """Test retrieving a tag config as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["priority"], 1)
        self.assertEqual(response.data["category"], TagCategoryChoices.clinical.value)

    def test_retrieve_tag_config_with_facility_as_superuser(self):
        """Test retrieving a tag config with facility as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(tag_config.external_id))

    def test_retrieve_tag_config_with_organization_as_superuser(self):
        """Test retrieving a tag config with organization as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(tag_config.external_id))

    def test_retrieve_tag_config_with_global_as_superuser(self):
        """Test retrieving a global tag config as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(tag_config.external_id))
        self.assertIsNone(response.data.get("facility"))
        self.assertIsNone(response.data.get("organization"))

    def test_retrieve_tag_config_with_facility_as_user_with_permission(self):
        """Test retrieving a tag config with facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(tag_config.external_id))

    def test_retrieve_tag_config_with_facility_as_user_without_permission(self):
        """Test retrieving a tag config with facility as user without permission"""
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            facility=self.facility,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_retrieve_tag_config_with_organization_as_user_without_permission(self):
        """Test retrieving a tag config with organization as user without permission"""
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
            organization=self.organization,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(tag_config.external_id))

    def test_retrieve_tag_config_global_as_user_with_permission(self):
        """Test retrieving a global tag config as user with permission"""
        self.client.force_authenticate(self.user)
        tag_config = self.create_tag_config(
            resource=TagResource.encounter,
        )
        response = self.client.get(self.get_detail_url(tag_config.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(tag_config.external_id))

    # Testcases for listing & filtering tag configs

    def test_list_tag_configs_global_as_superuser(self):
        """Test listing global tag configs as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config1 = self.create_tag_config(resource=TagResource.encounter, priority=1)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            facility=self.facility,
        )

        response = self.client.get(self.base_url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_facility_as_superuser(self):
        """Test listing tag configs with facility as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        self.create_tag_config(resource=TagResource.encounter, priority=2)

        response = self.client.get(
            self.base_url,
            {"facility": self.facility.external_id, "facility_only": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_global_as_user(self):
        """Test listing global tag configs as user"""
        self.client.force_authenticate(user=self.user)
        tag_config1 = self.create_tag_config(resource=TagResource.encounter, priority=1)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            facility=self.facility,
        )

        response = self.client.get(self.base_url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_facility_as_user_with_permission(self):
        """Test listing tag configs with facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        self.create_tag_config(resource=TagResource.encounter, priority=2)

        response = self.client.get(
            self.base_url,
            {"facility": self.facility.external_id, "facility_only": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_facility_as_user_without_permission(self):
        """Test listing tag configs with facility as user without permission"""
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        self.create_tag_config(resource=TagResource.encounter, priority=2)

        response = self.client.get(
            self.base_url, {"facility": self.facility.external_id}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_organization_as_superuser(self):
        """Test listing tag configs with organization as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            organization=self.organization,
        )
        self.create_tag_config(resource=TagResource.encounter, priority=2)
        response = self.client.get(
            self.base_url,
            {"organization": self.organization.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_organization_as_user_with_permission(self):
        """Test listing tag configs with organization as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            organization=self.organization,
        )
        tag_config2 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            organization=self.organization,
        )
        response = self.client.get(
            self.base_url,
            {"organization": self.organization.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config2.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_organization_as_user_without_permission(self):
        """Test listing tag configs with organization as user without permission"""
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            organization=self.organization,
        )
        self.create_tag_config(slug="tag2", resource=TagResource.encounter, priority=2)
        response = self.client.get(
            self.base_url,
            {"organization": self.organization.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_global_tag_configs_with_resource_as_user(self):
        """Test listing global tag configs with resource as user"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            organization=self.organization,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            organization=self.organization,
        )
        self.create_tag_config(
            resource=TagResource.patient,
            priority=3,
            organization=self.organization,
        )
        response = self.client.get(
            self.base_url, {"resource": TagResource.encounter}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertEqual(tag["resource"], TagResource.encounter.value)

    def test_list_tag_configs_with_resource_in_a_facility_as_user_with_permission(self):
        """Test listing tag configs with resource in a facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.patient,
            priority=3,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"resource": TagResource.encounter, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertEqual(tag["resource"], TagResource.encounter.value)

    def test_list_tag_configs_with_resource_in_a_facility_as_user_without_permission(
        self,
    ):
        """Test listing tag configs with resource in a facility as user without permission"""
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"resource": TagResource.encounter, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_status_global(self):
        """Test listing tag configs with status global"""
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            status=TagStatus.active,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            status=TagStatus.archived,
        )
        response = self.client.get(
            self.base_url, {"status": TagStatus.active}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_status_in_a_facility_as_user_with_permission(self):
        """Test listing tag configs with status in a facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            status=TagStatus.active,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            status=TagStatus.archived,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"status": TagStatus.active, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_facility_organization_as_user_with_permission(self):
        """Test listing tag configs with facility organization as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            status=TagStatus.active,
            facility=self.facility,
            facility_organization=self.facility_organization,
        )
        tag_config2 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            status=TagStatus.archived,
            facility=self.facility,
            facility_organization=self.facility_organization,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=3,
            status=TagStatus.archived,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {
                "facility_organization": self.facility_organization.external_id,
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config2.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_facility_organization_as_user_without_permission(
        self,
    ):
        """Test listing tag configs with facility organization as user without permission"""
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            status=TagStatus.active,
            facility=self.facility,
            facility_organization=self.facility_organization,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            status=TagStatus.archived,
            facility=self.facility,
            facility_organization=self.facility_organization,
        )
        response = self.client.get(
            self.base_url,
            {
                "facility_organization": self.facility_organization.external_id,
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_facility_organization_as_superuser(self):
        """Test listing tag configs with facility organization as superuser"""
        self.client.force_authenticate(self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            status=TagStatus.active,
            facility=self.facility,
            facility_organization=self.facility_organization,
        )
        tag_config2 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            status=TagStatus.archived,
            facility=self.facility,
            facility_organization=self.facility_organization,
        )
        response = self.client.get(
            self.base_url,
            {
                "facility_organization": self.facility_organization.external_id,
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config2.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_category_as_superuser(self):
        """Test listing tag configs with category as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            category=TagCategoryChoices.lab.value,
        )
        response = self.client.get(
            self.base_url,
            {"category": TagCategoryChoices.clinical.value},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_category_in_a_facility_as_user_with_permission(self):
        """Test listing tag configs with category in a facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            category=TagCategoryChoices.lab.value,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {
                "category": TagCategoryChoices.clinical.value,
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_category_in_a_facility_as_user_without_permission(
        self,
    ):
        """Test listing tag configs with category in a facility as user without permission"""
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            category=TagCategoryChoices.lab.value,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {
                "category": TagCategoryChoices.clinical.value,
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_category_in_a_facility_as_superuser(self):
        """Test listing tag configs with category in a facility as superuser"""
        self.client.force_authenticate(self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            category=TagCategoryChoices.lab.value,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {
                "category": TagCategoryChoices.clinical.value,
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_parent_as_superuser(self):
        """Test listing tag configs with parent as superuser"""
        self.client.force_authenticate(user=self.superuser)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
        )
        response = self.client.get(
            self.base_url, {"parent": parent_tag.external_id}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertEqual(tag["parent"]["id"], str(parent_tag.external_id))

    def test_list_tag_configs_with_parent_in_a_facility_as_user_with_permission(self):
        """Test listing tag configs with parent in a facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"parent": parent_tag.external_id, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertEqual(tag["parent"]["id"], str(parent_tag.external_id))

    def test_list_tag_configs_with_parent_in_a_facility_as_user_without_permission(
        self,
    ):
        """Test listing tag configs with parent in a facility as user without permission"""
        self.client.force_authenticate(self.user)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"parent": parent_tag.external_id, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_parent_in_a_facility_as_superuser(self):
        """Test listing tag configs with parent in a facility as superuser"""
        self.client.force_authenticate(self.superuser)
        parent_tag = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            category=TagCategoryChoices.clinical.value,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            parent=parent_tag,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"parent": parent_tag.external_id, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertEqual(tag["parent"]["id"], str(parent_tag.external_id))

    def test_list_tag_configs_with_parent_null_as_superuser(self):
        """Test listing tag configs with parent null as superuser"""
        self.client.force_authenticate(user=self.superuser)
        tag_config1 = self.create_tag_config(resource=TagResource.encounter, priority=3)
        self.create_tag_config(
            resource=TagResource.encounter, priority=2, parent=tag_config1
        )
        tag_config3 = self.create_tag_config(resource=TagResource.encounter, priority=1)
        response = self.client.get(
            self.base_url, {"parent_is_null": True}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config3.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_parent_null_as_true_in_a_facility_as_user_with_permission(
        self,
    ):
        """Test listing tag configs with parent null as true in a facility as user with permission to fetch only parent tags"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=3,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            parent=tag_config1,
            facility=self.facility,
        )
        tag_config3 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"parent_is_null": True, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config3.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_parent_null_in_a_facility_as_user_without_permission(
        self,
    ):
        """Test listing tag configs with parent null in a facility as user without permission"""
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=3,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            parent=tag_config1,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"parent_is_null": True, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_parent_null_as_true_in_a_facility_as_superuser(self):
        """Test listing tag configs with parent null as true in a facility as superuser to fetch only parent tags"""
        self.client.force_authenticate(self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=3,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            parent=tag_config1,
            facility=self.facility,
        )
        tag_config3 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"parent_is_null": True, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config3.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_parent_null_as_false_in_a_facility_as_superuser(
        self,
    ):
        """Test listing tag configs with parent null as false in a facility as superuser to fetch only child tags"""
        self.client.force_authenticate(self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=3,
            facility=self.facility,
        )
        tag_config2 = self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            parent=tag_config1,
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"parent_is_null": False, "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config2.external_id)
        )

    def test_list_tag_configs_with_display_as_user(self):
        """Test listing tag configs with display in a facility as user"""
        self.client.force_authenticate(user=self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            display="Test Tag 1",
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            display="Test Tag 2",
        )
        response = self.client.get(
            self.base_url, {"display": "Test Tag"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertIn("Test Tag", tag["display"])

    def test_list_tag_configs_with_display_in_a_facility_as_user_with_permission(self):
        """Test listing tag configs with display in a facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            display="Test Tag 1",
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            display="Test Tag 2",
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"display": "Test Tag", "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertIn("Test Tag", tag["display"])

    def test_list_tag_configs_with_display_in_a_facility_as_user_without_permission(
        self,
    ):
        """Test listing tag configs with display in a facility as user without permission"""
        self.client.force_authenticate(self.user)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            display="Test Tag 1",
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            display="Test Tag 2",
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"display": "Test Tag", "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_display_in_a_facility_as_superuser(self):
        """Test listing tag configs with display in a facility as superuser"""
        self.client.force_authenticate(self.superuser)
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=1,
            display="Test Tag 1",
            facility=self.facility,
        )
        self.create_tag_config(
            resource=TagResource.encounter,
            priority=2,
            display="Test Tag 2",
            facility=self.facility,
        )
        response = self.client.get(
            self.base_url,
            {"display": "Test Tag", "facility": self.facility.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        for tag in response.data["results"]:
            self.assertIn("Test Tag", tag["display"])

    def test_list_tag_configs_with_ids_as_user(self):
        """Test listing tag configs with ids in a facility as user"""
        self.client.force_authenticate(user=self.user)
        tag_config1 = self.create_tag_config(resource=TagResource.encounter)
        tag_config2 = self.create_tag_config(resource=TagResource.encounter)
        self.create_tag_config(slug="tag3", resource=TagResource.encounter)
        response = self.client.get(
            self.base_url,
            {"ids": f"{tag_config1.external_id},{tag_config2.external_id}"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config2.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_ids_in_a_facility_as_user_with_permission(self):
        """Test listing tag configs with ids in a facility as user with permission"""
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, self.role
        )
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter, facility=self.facility
        )
        tag_config2 = self.create_tag_config(
            resource=TagResource.encounter, facility=self.facility
        )
        self.create_tag_config(resource=TagResource.encounter, facility=self.facility)
        response = self.client.get(
            self.base_url,
            {
                "ids": f"{tag_config1.external_id},{tag_config2.external_id}",
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config2.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )

    def test_list_tag_configs_with_ids_in_a_facility_as_user_without_permission(self):
        """Test listing tag configs with ids in a facility as user without permission"""
        self.client.force_authenticate(self.user)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter, facility=self.facility
        )
        tag_config2 = self.create_tag_config(
            resource=TagResource.encounter, facility=self.facility
        )
        self.create_tag_config(resource=TagResource.encounter, facility=self.facility)
        response = self.client.get(
            self.base_url,
            {
                "ids": f"{tag_config1.external_id},{tag_config2.external_id}",
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(
            response, "You do not have permission to read tag configs", status_code=403
        )

    def test_list_tag_configs_with_ids_in_a_facility_as_superuser(self):
        """Test listing tag configs with ids in a facility as superuser"""
        self.client.force_authenticate(self.superuser)
        tag_config1 = self.create_tag_config(
            resource=TagResource.encounter, facility=self.facility
        )
        tag_config2 = self.create_tag_config(
            resource=TagResource.encounter, facility=self.facility
        )
        self.create_tag_config(resource=TagResource.encounter, facility=self.facility)
        response = self.client.get(
            self.base_url,
            {
                "ids": f"{tag_config1.external_id},{tag_config2.external_id}",
                "facility": self.facility.external_id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertEqual(
            response.data["results"][0]["id"], str(tag_config2.external_id)
        )
        self.assertEqual(
            response.data["results"][1]["id"], str(tag_config1.external_id)
        )
