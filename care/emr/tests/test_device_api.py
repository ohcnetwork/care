import uuid
from secrets import choice
from uuid import uuid4

from django.urls import reverse

from care.emr.models import Device, FacilityLocation
from care.emr.resources.device.spec import (
    DeviceAvailabilityStatusChoices,
    DeviceStatusChoices,
)
from care.emr.resources.encounter.constants import (
    ClassChoices,
    EncounterPriorityChoices,
    StatusChoices,
)
from care.emr.resources.location.spec import FacilityLocationModeChoices
from care.emr.tests.test_location_api import FacilityLocationMixin
from care.security.permissions.device import DevicePermissions
from care.security.permissions.encounter import EncounterPermissions
from care.security.permissions.facility_organization import (
    FacilityOrganizationPermissions,
)
from care.security.permissions.location import FacilityLocationPermissions
from care.utils.tests.base import CareAPITestBase
from care.utils.time_util import care_now


class DeviceBaseTest(CareAPITestBase, FacilityLocationMixin):
    def setUp(self):
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.client.force_authenticate(user=self.user)
        self.patient = self.create_patient()
        self.super_user = self.create_super_user()

    def generate_device_data(self, **kwargs):
        data = {
            "status": choice(list(DeviceStatusChoices)).value,
            "availability_status": choice(list(DeviceAvailabilityStatusChoices)).value,
            "registered_name": self.fake.name(),
        }
        data.update(**kwargs)
        return data

    def create_device(self, **kwargs):
        facility = kwargs.pop("facility", self.facility)
        self.client.force_authenticate(self.super_user)
        url = reverse(
            "device-list", kwargs={"facility_external_id": facility.external_id}
        )
        data = self.generate_device_data(**kwargs)
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(self.user)
        return response.json()

    def add_permissions(self, permissions):
        role = self.create_role_with_permissions(permissions)
        self.attach_role_facility_organization_user(
            self.facility.default_internal_organization, self.user, role
        )

    def get_device_detail_url(self, device):
        return reverse(
            "device-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": device["id"],
            },
        )

    def get_associate_encounter_url(self, device):
        return reverse(
            "device-associate-encounter",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": device["id"],
            },
        )

    def get_associate_location_url(self, device):
        return reverse(
            "device-associate-location",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": device["id"],
            },
        )


class TestDeviceViewSet(DeviceBaseTest):
    def setUp(self):
        super().setUp()
        self.base_url = reverse(
            "device-list", kwargs={"facility_external_id": self.facility.external_id}
        )
        self.device = self.create_device()
        self.managing_org = self.create_facility_organization(self.facility)
        self.add_url = reverse(
            "device-add-managing-organization",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": self.device["id"],
            },
        )
        self.remove_url = reverse(
            "device-remove-managing-organization",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "external_id": self.device["id"],
            },
        )

    # -------------------- Device CRUD Tests --------------------

    def test_list_devices(self):
        self.add_permissions([DevicePermissions.can_list_devices.name])

        facility2 = self.create_facility(user=self.user)
        self.create_device(facility=facility2)

        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_list_devices_for_super_user(self):
        facility2 = self.create_facility(user=self.user)
        self.create_device(facility=facility2)

        self.client.force_authenticate(self.super_user)

        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_retrieve_device(self):
        self.add_permissions([DevicePermissions.can_list_devices.name])
        url = self.get_device_detail_url(self.device)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_create_device_without_permissions(self):
        data = self.generate_device_data()
        response = self.client.post(self.base_url, data=data, format="json")
        self.assertEqual(response.status_code, 403)

    def test_create_device_with_permissions(self):
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        data = self.generate_device_data()
        response = self.client.post(self.base_url, data=data, format="json")
        self.assertEqual(response.status_code, 200)

    def test_create_device_with_care_type(self):
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        data = self.generate_device_data(
            care_type="some_care_type"
        )  # invalid care type
        response = self.client.post(self.base_url, data=data, format="json")
        self.assertEqual(response.status_code, 400)
        response_data = response.json()
        self.assertEqual(response_data["errors"][0]["type"], "value_error")
        self.assertEqual(
            response_data["errors"][0]["msg"], "Value error, Invalid Device Type"
        )

        data = self.generate_device_data(care_type="camera")  # valid care type
        response = self.client.post(self.base_url, data=data, format="json")
        self.assertEqual(response.status_code, 200)

    def test_update_device_without_permissions(self):
        device = self.create_device()
        url = self.get_device_detail_url(device)
        data = self.generate_device_data()
        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 403)

    def test_update_device_with_permissions(self):
        device = self.create_device()
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        url = self.get_device_detail_url(device)
        data = self.generate_device_data()
        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["registered_name"], data["registered_name"])

    def test_update_device_with_care_plan(self):
        device = self.create_device(care_type="camera")
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        url = self.get_device_detail_url(device)
        data = self.generate_device_data()
        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["registered_name"], data["registered_name"])

    def test_update_device_default_fields(self):
        device = self.create_device(care_type="camera", lot_number="test")
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        url = self.get_device_detail_url(device)
        data = self.generate_device_data(lot_number="")
        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["lot_number"], data["lot_number"])

    def test_update_device_clears_optional_fields(self):
        device = self.create_device(
            expiration_date="2030-01-01T00:00:00Z",
            serial_number="SN-1",
            contact=[{"system": "phone", "value": "+911234567890", "use": "work"}],
        )
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        data = self.generate_device_data(
            expiration_date=None, serial_number=None, contact=[]
        )
        response = self.client.put(
            self.get_device_detail_url(device), data=data, format="json"
        )
        self.assertEqual(response.status_code, 200)
        device_instance = Device.objects.get(external_id=device["id"])
        self.assertIsNone(device_instance.expiration_date)
        self.assertIsNone(device_instance.serial_number)
        self.assertEqual(device_instance.contact, [])

    def test_update_device_keeps_omitted_fields(self):
        contact = [{"system": "phone", "value": "+911234567890", "use": "work"}]
        device = self.create_device(
            expiration_date="2030-01-01T00:00:00Z",
            serial_number="SN-1",
            contact=contact,
        )
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        response = self.client.put(
            self.get_device_detail_url(device),
            data=self.generate_device_data(),
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        device_instance = Device.objects.get(external_id=device["id"])
        self.assertIsNotNone(device_instance.expiration_date)
        self.assertEqual(device_instance.serial_number, "SN-1")
        self.assertEqual(device_instance.contact, contact)

    def test_delete_device_without_permissions(self):
        device = self.create_device()
        url = self.get_device_detail_url(device)
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 403)

    def test_delete_device_with_permissions(self):
        device = self.create_device(care_type="camera")
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        url = self.get_device_detail_url(device)
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 204)

    # ------------- Device Encounter Association Tests -------------
    def test_associate_device_encounter_without_device_permission(self):
        device = self.create_device()
        encounter = self.create_encounter(
            self.patient, self.facility, self.facility.default_internal_organization
        )
        # Only encounter permission attached (missing device permission).
        self.add_permissions(
            [DevicePermissions.can_manage_device_associations_to_encounters.name]
        )
        url = self.get_associate_encounter_url(device)
        data = {"encounter": encounter.external_id}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "You do not have permission to associate encounter to this device",
        )

    def test_associate_device_encounter_invalid_encounter(self):
        device = self.create_device()
        self.add_permissions(
            [
                EncounterPermissions.can_write_encounter.name,
                DevicePermissions.can_manage_devices.name,
            ]
        )
        url = self.get_associate_encounter_url(device)
        data = {"encounter": str(uuid4())}  # Non-existent encounter ID.
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 404)

    def test_associate_device_encounter_different_facility(self):
        device = self.create_device()
        external_facility = self.create_facility(self.user)
        external_org = self.create_facility_organization(external_facility)
        encounter_diff = self.create_encounter(
            self.patient, external_facility, external_org
        )
        self.add_permissions(
            [
                EncounterPermissions.can_write_encounter.name,
                DevicePermissions.can_manage_devices.name,
            ]
        )
        url = self.get_associate_encounter_url(device)
        data = {"encounter": encounter_diff.external_id}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 400)
        error = response.json()["errors"][0]
        self.assertEqual(error["type"], "validation_error")
        self.assertIn("Encounter is not part of given facility", error["msg"])

    def test_associate_device_encounter_success(self):
        device = self.create_device()
        encounter = self.create_encounter(
            self.patient, self.facility, self.facility.default_internal_organization
        )
        self.add_permissions(
            [
                EncounterPermissions.can_write_encounter.name,
                DevicePermissions.can_manage_device_associations_to_encounters.name,
            ]
        )
        url = self.get_associate_encounter_url(device)
        data = {"encounter": encounter.external_id}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Device.objects.get(external_id=device["id"]).current_encounter, encounter
        )

    def test_associate_device_encounter_duplicate(self):
        device = self.create_device()
        encounter = self.create_encounter(
            self.patient, self.facility, self.facility.default_internal_organization
        )
        self.add_permissions(
            [
                EncounterPermissions.can_write_encounter.name,
                DevicePermissions.can_manage_device_associations_to_encounters.name,
            ]
        )
        url = self.get_associate_encounter_url(device)
        data = {"encounter": encounter.external_id}
        # First association succeeds.
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        # Duplicate association should return a validation error.
        response_dup = self.client.post(url, data=data, format="json")
        self.assertEqual(response_dup.status_code, 400)
        error = response_dup.json()["errors"][0]
        self.assertEqual(error["type"], "validation_error")
        self.assertIn("Encounter already associated", error["msg"])

    def test_disassociate_encounter(self):
        device = self.create_device()
        encounter = self.create_encounter(
            self.patient, self.facility, self.facility.default_internal_organization
        )
        self.add_permissions(
            [
                EncounterPermissions.can_write_encounter.name,
                DevicePermissions.can_manage_device_associations_to_encounters.name,
            ]
        )
        url = self.get_associate_encounter_url(device)
        data = {"encounter": encounter.external_id}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        data = {"encounter": None}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(
            Device.objects.get(external_id=device["id"]).current_encounter
        )

    # ------------- Device Location Association Tests -------------
    def test_associate_device_location_without_permission(self):
        device = self.create_device()
        location = self.create_facility_location()
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        url = self.get_associate_location_url(device)
        data = {"location": location["id"]}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "You do not have permission to associate location to this device",
        )

    def test_associate_device_location_invalid_location(self):
        device = self.create_device()
        self.add_permissions(
            [
                DevicePermissions.can_manage_devices.name,
                FacilityLocationPermissions.can_write_facility_locations.name,
            ]
        )
        url = self.get_associate_location_url(device)
        data = {"location": str(uuid4())}  # Non-existent location.
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 404)

        outer_facility = self.create_facility(user=self.user)
        data = {
            "location": self.create_facility_location(
                facility=outer_facility.external_id
            )["id"]
        }
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 400)
        error = response.json()["errors"][0]
        self.assertEqual(error["type"], "validation_error")
        self.assertIn("Location is not part of given facility", error["msg"])

    def test_associate_device_location_success(self):
        device = self.create_device()
        location = self.create_facility_location()
        self.add_permissions(
            [
                DevicePermissions.can_manage_devices.name,
                FacilityLocationPermissions.can_write_facility_locations.name,
            ]
        )
        url = self.get_associate_location_url(device)
        data = {"location": location["id"]}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        updated_device = Device.objects.get(external_id=device["id"])
        self.assertEqual(
            str(updated_device.current_location.external_id), location["id"]
        )

    def test_associate_device_location_duplicate(self):
        device = self.create_device()
        location = self.create_facility_location()
        self.add_permissions(
            [
                DevicePermissions.can_manage_devices.name,
                FacilityLocationPermissions.can_write_facility_locations.name,
            ]
        )
        url = self.get_associate_location_url(device)
        data = {"location": location["id"]}
        response_first = self.client.post(url, data=data, format="json")
        self.assertEqual(response_first.status_code, 200)
        response_dup = self.client.post(url, data=data, format="json")
        self.assertEqual(response_dup.status_code, 400)
        error = response_dup.json()["errors"][0]
        self.assertEqual(error["type"], "validation_error")
        self.assertIn("Location already associated", error["msg"])

    def test_disassociate_device_location(self):
        device = self.create_device()
        location = self.create_facility_location()
        self.add_permissions(
            [
                DevicePermissions.can_manage_devices.name,
                FacilityLocationPermissions.can_write_facility_locations.name,
            ]
        )
        url = self.get_associate_location_url(device)
        data = {"location": location["id"]}
        # First associate, then disassociate.
        response_associate = self.client.post(url, data=data, format="json")
        self.assertEqual(response_associate.status_code, 200)
        response_clear = self.client.post(url, data={}, format="json")
        self.assertEqual(response_clear.status_code, 200)
        self.assertIsNone(Device.objects.get(external_id=device["id"]).current_location)

    def test_dissociation_device_encounter_after_encounter_status_update(self):
        device = self.create_device()
        encounter = self.create_encounter(
            self.patient,
            self.facility,
            self.facility.default_internal_organization,
            status_history={"history": []},
            encounter_class=ClassChoices.imp.value,
        )
        self.add_permissions(
            [
                EncounterPermissions.can_write_encounter.name,
                DevicePermissions.can_manage_device_associations_to_encounters.name,
            ]
        )
        associate_url = self.get_associate_encounter_url(device)
        data = {"encounter": encounter.external_id}
        response = self.client.post(associate_url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        device_instance = Device.objects.get(external_id=device["id"])
        self.assertEqual(device_instance.current_encounter, encounter)
        self.client.force_authenticate(self.super_user)
        encounter_update_url = reverse(
            "encounter-detail", kwargs={"external_id": encounter.external_id}
        )
        update_data = {
            "status": StatusChoices.completed.value,
            "priority": EncounterPriorityChoices.urgent.value,
            "encounter_class": ClassChoices.imp.value,
        }
        update_response = self.client.put(
            encounter_update_url, data=update_data, format="json"
        )
        self.assertEqual(update_response.status_code, 200)
        device_instance.refresh_from_db()
        self.assertIsNone(device_instance.current_encounter)

    def test_add_managing_organization(self):
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        response = self.client.post(
            self.add_url,
            data={"managing_organization": self.managing_org.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

        self.add_permissions(
            [FacilityOrganizationPermissions.can_manage_facility_organization.name]
        )
        invalid_org = self.create_facility_organization(self.create_facility(self.user))
        response = self.client.post(
            self.add_url,
            data={"managing_organization": invalid_org.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"][0]["msg"],
            "Organization is not part of given facility",
        )

        response = self.client.post(
            self.add_url,
            data={"managing_organization": self.managing_org.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Device.objects.get(external_id=self.device["id"]).managing_organization,
            self.managing_org,
        )
        self.assertIn(
            self.managing_org.id,
            Device.objects.get(
                external_id=self.device["id"]
            ).facility_organization_cache,
        )

        response = self.client.post(
            self.add_url,
            data={"managing_organization": self.managing_org.external_id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"][0]["msg"],
            "Organization is already associated with this device",
        )

    def test_remove_managing_organization(self):
        self.add_permissions(
            [
                DevicePermissions.can_manage_devices.name,
                FacilityOrganizationPermissions.can_manage_facility_organization.name,
            ]
        )
        response = self.client.post(self.remove_url, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"][0]["msg"],
            "No managing organization is associated with this device",
        )

        self.client.post(
            self.add_url,
            data={"managing_organization": self.managing_org.external_id},
            format="json",
        )
        self.assertEqual(
            Device.objects.get(external_id=self.device["id"]).managing_organization,
            self.managing_org,
        )

        response = self.client.post(self.remove_url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(
            Device.objects.get(external_id=self.device["id"]).managing_organization
        )
        self.assertNotIn(
            self.managing_org.id,
            Device.objects.get(
                external_id=self.device["id"]
            ).facility_organization_cache,
        )

    def test_remove_managing_organization_without_permissions(self):
        self.client.force_authenticate(self.super_user)
        self.client.post(
            self.add_url,
            data={"managing_organization": self.managing_org.external_id},
            format="json",
        )
        self.assertEqual(
            Device.objects.get(external_id=self.device["id"]).managing_organization,
            self.managing_org,
        )

        self.client.force_authenticate(self.user)
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        response = self.client.post(self.remove_url, format="json")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "You do not have permission to manage facility organization",
        )

    def test_list_device_with_include_children_filter(self):
        self.add_permissions(
            [
                DevicePermissions.can_list_devices.name,
                DevicePermissions.can_manage_devices.name,
                FacilityLocationPermissions.can_write_facility_locations.name,
            ]
        )

        parent_location = self.create_facility_location(
            name="Parent Location", mode=FacilityLocationModeChoices.kind.value
        )

        child_location = self.create_facility_location(
            name="Child Location", parent=parent_location["id"]
        )

        device_at_parent = self.create_device(registered_name="Device at Parent")
        device_at_child = self.create_device(registered_name="Device at Child")

        parent_obj = FacilityLocation.objects.get(external_id=parent_location["id"])
        child_obj = FacilityLocation.objects.get(external_id=child_location["id"])

        Device.objects.filter(external_id=device_at_parent["id"]).update(
            current_location=parent_obj
        )
        Device.objects.filter(external_id=device_at_child["id"]).update(
            current_location=child_obj
        )

        response = self.client.get(self.base_url + f"?location={parent_location['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

        response = self.client.get(
            self.base_url + f"?location={parent_location['id']}&include_children=false"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

        response = self.client.get(
            self.base_url + f"?location={parent_location['id']}&include_children=true"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)
        results = response.json()["results"]
        device_names = [d["registered_name"] for d in results]
        self.assertIn("Device at Parent", device_names)
        self.assertIn("Device at Child", device_names)

        response = self.client.get(
            self.base_url + f"?location={parent_location['id']}&include_children=TRUE"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)


class TestDeviceLocationHistoryViewSet(DeviceBaseTest):
    def setUp(self):
        super().setUp()
        self.device = self.create_device()
        self.location = self.create_facility_location()
        self.base_url = reverse(
            "device_location_history-list",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
            },
        )

    def associate_location_with_device(self, device, location):
        self.client.force_authenticate(self.super_user)
        url = self.get_associate_location_url(device)
        data = {"location": location["id"]}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(self.user)
        return response.json()

    def test_list_device_location_history(self):
        self.associate_location_with_device(self.device, self.location)
        # Without list permission → 403
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 403)
        self.add_permissions([DevicePermissions.can_list_devices.name])
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_retrieve_device_location_history(self):
        history = self.associate_location_with_device(self.device, self.location)
        url = reverse(
            "device_location_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
                "external_id": history["id"],
            },
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)
        self.add_permissions([DevicePermissions.can_list_devices.name])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], history["id"])

    def test_list_device_with_location(self):
        self.associate_location_with_device(self.device, self.location)
        url = reverse(
            "device-list", kwargs={"facility_external_id": self.facility.external_id}
        )
        response = self.client.get(url + f"?location={uuid.uuid4()}")
        self.assertEqual(response.status_code, 404)
        response = self.client.get(
            url + f"?location={self.create_facility_location()['id']}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 0)
        response = self.client.get(url + f"?location={self.location['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

        url = reverse(
            "device-list",
            kwargs={
                "facility_external_id": self.create_facility(self.user).external_id
            },
        )
        response = self.client.get(url + f"?location={self.location['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 0)
        self.add_permissions([DevicePermissions.can_list_devices.name])
        response = self.client.get(url + f"?location={self.location['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_retrieve_device_location_history_with_mismatched_device(self):
        history = self.associate_location_with_device(self.device, self.location)
        other_device = self.create_device()
        url = reverse(
            "device_location_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": other_device["id"],
                "external_id": history["id"],
            },
        )
        self.add_permissions([DevicePermissions.can_list_devices.name])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"][0]["msg"],
            "device does not match with the device location history",
        )


class TestDeviceEncounterHistoryViewSet(DeviceBaseTest):
    def setUp(self):
        super().setUp()
        self.device = self.create_device()
        self.encounter = self.create_encounter(
            self.patient, self.facility, self.facility.default_internal_organization
        )
        self.base_url = reverse(
            "device_encounter_history-list",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
            },
        )

    def associate_encounter_with_device(self, device, encounter):
        self.client.force_authenticate(self.super_user)
        url = self.get_associate_encounter_url(device)
        data = {"encounter": encounter.external_id}
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(self.user)
        return response.json()

    def test_list_device_encounter_history(self):
        self.associate_encounter_with_device(self.device, self.encounter)
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 403)
        self.add_permissions(
            [
                DevicePermissions.can_list_devices.name,
                EncounterPermissions.can_list_encounter.name,
            ]
        )
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_retrieve_device_encounter_history(self):
        history = self.associate_encounter_with_device(self.device, self.encounter)
        url = reverse(
            "device_encounter_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
                "external_id": history["id"],
            },
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)
        self.add_permissions(
            [
                DevicePermissions.can_list_devices.name,
            ]
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], history["id"])

    def test_retrieve_device_encounter_history_with_mismatched_device(self):
        history = self.associate_encounter_with_device(self.device, self.encounter)
        other_device = self.create_device()
        url = reverse(
            "device_encounter_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": other_device["id"],
                "external_id": history["id"],
            },
        )
        self.add_permissions(
            [
                DevicePermissions.can_list_devices.name,
                EncounterPermissions.can_list_encounter.name,
            ]
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"][0]["msg"],
            "device does not match with the device encounter history",
        )


class TestDeviceServiceHistoryViewSet(DeviceBaseTest):
    def setUp(self):
        super().setUp()
        self.device = self.create_device()
        self.base_url = reverse(
            "device_service_history-list",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
            },
        )

    def generate_data_for_device_service_history(self, **kwargs):
        data = {
            "serviced_on": care_now(),
            "note": self.fake.text(),
        }
        data.update(**kwargs)
        return data

    def create_device_service_history(self, device, **kwargs):
        self.client.force_authenticate(self.super_user)
        url = reverse(
            "device_service_history-list",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": device["id"],
            },
        )
        data = self.generate_data_for_device_service_history(**kwargs)
        response = self.client.post(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(self.user)
        return response.json()

    def test_list_device_service_history(self):
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 403)
        self.add_permissions([DevicePermissions.can_list_devices.name])
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 0)

    def test_create_device_service_history(self):
        data = self.generate_data_for_device_service_history()
        response = self.client.post(self.base_url, data=data, format="json")
        self.assertEqual(response.status_code, 403)
        self.add_permissions([DevicePermissions.can_manage_devices.name])
        response = self.client.post(self.base_url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["note"], data["note"])

    def test_retrieve_device_service_history(self):
        history = self.create_device_service_history(self.device)
        url = reverse(
            "device_service_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
                "external_id": history["id"],
            },
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

        self.add_permissions([DevicePermissions.can_list_devices.name])
        response = self.client.get(url)
        self.assertEqual(response.json()["id"], history["id"])

    def test_update_device_service_history(self):
        history = self.create_device_service_history(self.device)
        url = reverse(
            "device_service_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
                "external_id": history["id"],
            },
        )
        data = self.generate_data_for_device_service_history()
        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 403)

        self.add_permissions(
            [
                DevicePermissions.can_manage_devices.name,
                DevicePermissions.can_list_devices.name,
            ]
        )
        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["note"], data["note"])

        for _ in range(49):
            response = self.client.put(url, data=data, format="json")
            self.assertEqual(response.status_code, 200)

        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 400)
        response_data = response.json()
        self.assertEqual(response_data["errors"][0]["type"], "validation_error")
        self.assertEqual(
            response_data["errors"][0]["msg"], "Cannot Edit instance anymore"
        )

    def test_update_device_service_history_with_mismatched_device_without_permission(
        self,
    ):
        history = self.create_device_service_history(self.device)
        other_device = self.create_device()
        url = reverse(
            "device_service_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": other_device["id"],
                "external_id": history["id"],
            },
        )
        data = self.generate_data_for_device_service_history()
        response = self.client.put(url, data=data, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"], "You do not have permission to access the device"
        )

    def test_delete_device_service_history(self):
        history = self.create_device_service_history(self.device)
        url = reverse(
            "device_service_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": self.device["id"],
                "external_id": history["id"],
            },
        )
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 405)  # delete doesn't exist

    def test_retrieve_device_service_history_with_mismatched_device(self):
        history = self.create_device_service_history(self.device)
        other_device = self.create_device()
        url = reverse(
            "device_service_history-detail",
            kwargs={
                "facility_external_id": self.facility.external_id,
                "device_external_id": other_device["id"],
                "external_id": history["id"],
            },
        )
        self.add_permissions([DevicePermissions.can_list_devices.name])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"][0]["msg"],
            "device does not match with the device service history",
        )
