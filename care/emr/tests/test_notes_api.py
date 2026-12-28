from django.urls import reverse
from model_bakery import baker

from care.emr.models.notes import NoteMessage, NoteThread
from care.emr.resources.notes.constants import NoteThreadType
from care.emr.signals.patient.facility_name_identifier import (
    FacilityPatientNameIdentifierConfig,
)
from care.emr.signals.patient.name_identifier import NameIdentifierConfig
from care.emr.signals.patient.phone_number_identifier import PhoneNumberIdentifierConfig
from care.security.permissions.encounter import EncounterPermissions
from care.security.permissions.patient import PatientPermissions
from care.utils.tests.base import CareAPITestBase


class NoteThreadApiTestCase(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.facility_organization = self.create_facility_organization(
            facility=self.facility
        )
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.client.force_authenticate(user=self.user)

    def _get_thread_list_url(self):
        return reverse(
            "thread-list",
            kwargs={"patient_external_id": self.patient.external_id},
        )

    def _get_thread_detail_url(self, thread_external_id):
        return reverse(
            "thread-detail",
            kwargs={
                "patient_external_id": self.patient.external_id,
                "external_id": thread_external_id,
            },
        )

    def _create_thread(self, encounter=None):
        return baker.make(
            NoteThread,
            patient=self.patient,
            encounter=encounter,
            thread_type=NoteThreadType.patient,
            _fill_optional=True,
        )

    def test_list_threads_on_patient(self):
        role = self.create_role_with_permissions(
            permissions=[PatientPermissions.can_view_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        url = self._get_thread_list_url()
        thread = self._create_thread()
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, thread.title, status_code=200)

    def test_list_threads_on_patient_without_permission(self):
        url = self._get_thread_list_url()
        self._create_thread()
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(response, "Permission denied to user", status_code=403)

    def test_list_threads_on_encounter(self):
        role = self.create_role_with_permissions(
            permissions=[
                PatientPermissions.can_view_clinical_data.name,
                EncounterPermissions.can_read_encounter_clinical_data.name,
            ]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        url = f"{self._get_thread_list_url()}?encounter={self.encounter.external_id}"
        thread = self._create_thread(encounter=self.encounter)
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, thread.title, status_code=200)

    def test_create_thread_on_patient(self):
        role = self.create_role_with_permissions(
            permissions=[PatientPermissions.can_write_patient.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        url = self._get_thread_list_url()
        data = {"title": "Test Thread"}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, data["title"], status_code=200)

    def test_create_thread_on_patient_without_permission(self):
        url = self._get_thread_list_url()
        data = {"title": "Test Thread"}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(
            response, "You do not have permission for this action", status_code=403
        )

    def test_thread_type_is_automatically_assigned_and_cannot_be_changed(self):
        self.client.force_authenticate(user=self.create_super_user())
        response = self.client.post(
            self._get_thread_list_url(),
            {"title": "Patient discussion", "thread_type": NoteThreadType.referral},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["thread_type"], NoteThreadType.patient)
        thread = NoteThread.objects.get(external_id=response.data["id"])
        self.assertEqual(thread.thread_type, NoteThreadType.patient)

        for method in (self.client.put, self.client.patch):
            with self.subTest(method=method.__name__):
                response = method(
                    self._get_thread_detail_url(thread.external_id),
                    {"title": "Updated title", "thread_type": NoteThreadType.referral},
                    format="json",
                )
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["thread_type"], NoteThreadType.patient)
                thread.refresh_from_db()
                self.assertEqual(thread.thread_type, NoteThreadType.patient)
                self.assertEqual(thread.title, "Updated title")

    def test_create_thread_on_encounter_with_permission(self):
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_write_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        url = self._get_thread_list_url()
        data = {
            "title": "Test Thread",
            "encounter": self.encounter.external_id,
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, data["title"], status_code=200)

    def test_create_thread_on_encounter_without_permission(self):
        url = self._get_thread_list_url()
        data = {
            "title": "Test Thread",
            "encounter": self.encounter.external_id,
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(
            response, "You do not have permission for this action", status_code=403
        )

    def test_create_thread_on_encounter_with_patient_mismatch(self):
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_write_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        url = self._get_thread_list_url()
        encounter = self.create_encounter(
            patient=self.create_patient(),
            facility=self.facility,
            organization=self.facility_organization,
        )
        data = {
            "title": "Test Thread",
            "encounter": encounter.external_id,
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertContains(response, "Patient Mismatch", status_code=400)

    def test_update_thread(self):
        role = self.create_role_with_permissions(
            permissions=[
                PatientPermissions.can_view_clinical_data.name,
                PatientPermissions.can_write_patient.name,
            ]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread()
        url = self._get_thread_detail_url(thread.external_id)
        data = {
            "title": "Updated Thread",
            "created_date": thread.created_date.isoformat(),
            "modified_date": thread.modified_date.isoformat(),
        }
        response = self.client.put(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        thread.refresh_from_db()
        self.assertEqual(thread.title, data["title"])

    def test_update_thread_without_permission(self):
        thread = self._create_thread()
        url = self._get_thread_detail_url(thread.external_id)
        data = {
            "title": "Updated Thread",
            "created_date": thread.created_date.isoformat(),
            "modified_date": thread.modified_date.isoformat(),
        }
        response = self.client.put(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(response, "Permission denied to user", status_code=403)

    def test_retrieve_thread_with_encounter_permission_only(self):
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_read_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread(encounter=self.encounter)
        url = (
            f"{self._get_thread_detail_url(thread.external_id)}"
            f"?encounter={self.encounter.external_id}"
        )
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, thread.title, status_code=200)

    def test_retrieve_thread_with_cross_patient_encounter_denied(self):
        other_org = self.create_facility_organization(facility=self.facility)
        other_encounter = self.create_encounter(
            patient=self.create_patient(),
            facility=self.facility,
            organization=other_org,
        )
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_read_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(other_org, self.user, role)
        thread = self._create_thread(encounter=self.encounter)
        url = (
            f"{self._get_thread_detail_url(thread.external_id)}"
            f"?encounter={other_encounter.external_id}"
        )
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 403, response.data)

    def test_retrieve_other_encounter_or_patient_thread_denied(self):
        other_org = self.create_facility_organization(facility=self.facility)
        other_encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=other_org,
        )
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_read_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(other_org, self.user, role)
        other_encounter_thread = self._create_thread(encounter=self.encounter)
        patient_level_thread = self._create_thread(encounter=None)
        for thread in (other_encounter_thread, patient_level_thread):
            with self.subTest(thread=thread.external_id):
                url = (
                    f"{self._get_thread_detail_url(thread.external_id)}"
                    f"?encounter={other_encounter.external_id}"
                )
                response = self.client.get(url, format="json")
                self.assertEqual(response.status_code, 404, response.data)


class NoteMessageApiTestCase(CareAPITestBase):
    def setUp(self):
        super().setUp()
        NameIdentifierConfig.CACHED_CONFIG = {}
        PhoneNumberIdentifierConfig.CACHED_CONFIG = {}
        FacilityPatientNameIdentifierConfig.CACHED_CONFIG = {}
        self.user = self.create_user()
        self.superuser = self.create_super_user()
        self.facility = self.create_facility(user=self.user)
        self.facility_organization = self.create_facility_organization(
            facility=self.facility
        )
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.client.force_authenticate(user=self.user)

    def _get_note_list_url(self, thread_external_id):
        return reverse(
            "note-list",
            kwargs={
                "patient_external_id": self.patient.external_id,
                "thread_external_id": thread_external_id,
            },
        )

    def _get_note_detail_url(self, thread_external_id, note_external_id):
        return reverse(
            "note-detail",
            kwargs={
                "patient_external_id": self.patient.external_id,
                "thread_external_id": thread_external_id,
                "external_id": note_external_id,
            },
        )

    def _get_note_list_url_for_patient(self, patient_external_id, thread_external_id):
        return reverse(
            "note-list",
            kwargs={
                "patient_external_id": patient_external_id,
                "thread_external_id": thread_external_id,
            },
        )

    def _get_note_detail_url_for_patient(
        self, patient_external_id, thread_external_id, note_external_id
    ):
        return reverse(
            "note-detail",
            kwargs={
                "patient_external_id": patient_external_id,
                "thread_external_id": thread_external_id,
                "external_id": note_external_id,
            },
        )

    def _create_thread(self, encounter=None):
        return baker.make(
            NoteThread,
            patient=self.patient,
            encounter=encounter,
            thread_type=NoteThreadType.patient,
            _fill_optional=True,
        )

    def _create_note(self, thread):
        return baker.make(
            NoteMessage,
            thread=thread,
            created_by=self.user,
            _fill_optional=True,
        )

    def test_note_writes_cannot_change_the_thread_type(self):
        self.client.force_authenticate(user=self.superuser)
        thread = self._create_thread()
        response = self.client.post(
            self._get_note_list_url(thread.external_id),
            {"message": "Patient note", "thread_type": NoteThreadType.referral},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        thread.refresh_from_db()
        self.assertEqual(thread.thread_type, NoteThreadType.patient)
        note_id = response.data["id"]

        for method in (self.client.put, self.client.patch):
            with self.subTest(method=method.__name__):
                response = method(
                    self._get_note_detail_url(thread.external_id, note_id),
                    {"message": "Updated note", "thread_type": NoteThreadType.referral},
                    format="json",
                )
                self.assertEqual(response.status_code, 200, response.data)
                thread.refresh_from_db()
                self.assertEqual(thread.thread_type, NoteThreadType.patient)

    def test_list_notes_on_thread(self):
        role = self.create_role_with_permissions(
            permissions=[PatientPermissions.can_view_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread()
        note = self._create_note(thread)
        url = self._get_note_list_url(thread.external_id)
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, note.message, status_code=200)

    def test_list_notes_with_patient_thread_mismatch(self):
        self.client.force_authenticate(user=self.superuser)
        thread = self._create_thread()
        other_patient = self.create_patient()
        url = self._get_note_list_url_for_patient(
            other_patient.external_id, thread.external_id
        )
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertContains(
            response, "Thread does not belong to the patient", status_code=400
        )

    def test_list_notes_on_thread_without_permission(self):
        thread = self._create_thread()
        self._create_note(thread)
        url = self._get_note_list_url(thread.external_id)
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(response, "Permission denied to user", status_code=403)

    def test_list_notes_on_encounter(self):
        role = self.create_role_with_permissions(
            permissions=[
                PatientPermissions.can_view_clinical_data.name,
                EncounterPermissions.can_read_encounter_clinical_data.name,
            ]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread(encounter=self.encounter)
        url = f"{self._get_note_list_url(thread.external_id)}?encounter={self.encounter.external_id}"
        note = self._create_note(thread)
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, note.message, status_code=200)

    def test_get_note_details_with_invalid_thread(self):
        self.client.force_authenticate(user=self.superuser)
        thread = self._create_thread()
        note = self._create_note(thread)
        url = reverse(
            "note-detail",
            kwargs={
                "patient_external_id": self.patient.external_id,
                "thread_external_id": self._create_thread().external_id,
                "external_id": note.external_id,
            },
        )
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertContains(
            response, "Message does not belong to the thread", status_code=400
        )

    def test_get_note_details_with_patient_thread_mismatch(self):
        self.client.force_authenticate(user=self.superuser)
        thread = self._create_thread()
        note = self._create_note(thread)
        other_patient = self.create_patient()
        url = self._get_note_detail_url_for_patient(
            other_patient.external_id, thread.external_id, note.external_id
        )
        response = self.client.get(url, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertContains(
            response, "Thread does not belong to the patient", status_code=400
        )

    def test_create_note_on_encounter_with_permission(self):
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_write_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread(encounter=self.encounter)
        url = self._get_note_list_url(thread.external_id)
        data = {"message": "Test Note", "encounter": self.encounter.external_id}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, data["message"], status_code=200)

    def test_create_note_on_encounter_without_permission(self):
        thread = self._create_thread(encounter=self.encounter)
        url = self._get_note_list_url(thread.external_id)
        data = {"message": "Test Note", "encounter": self.encounter.external_id}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(
            response, "You do not have permission for this action", status_code=403
        )

    def test_create_note_on_encounter_with_patient_mismatch(self):
        role = self.create_role_with_permissions(
            permissions=[
                EncounterPermissions.can_write_encounter_clinical_data.name,
                PatientPermissions.can_write_patient.name,
            ]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread()
        encounter = self.create_encounter(
            patient=self.create_patient(),
            facility=self.facility,
            organization=self.facility_organization,
        )
        url = self._get_note_list_url(thread.external_id)
        data = {"message": "Test Note", "encounter": encounter.external_id}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertContains(response, "Patient Mismatch", status_code=400)

    def test_create_note_on_thread(self):
        role = self.create_role_with_permissions(
            permissions=[PatientPermissions.can_write_patient.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread()
        url = self._get_note_list_url(thread.external_id)
        data = {"message": "Test Note"}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertContains(response, data["message"], status_code=200)

    def test_create_note_on_thread_without_permission(self):
        thread = self._create_thread()
        url = self._get_note_list_url(thread.external_id)
        data = {"message": "Test Note"}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(
            response, "You do not have permission for this action", status_code=403
        )

    def test_update_note(self):
        role = self.create_role_with_permissions(
            permissions=[
                PatientPermissions.can_view_clinical_data.name,
                PatientPermissions.can_write_patient.name,
            ]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread()
        note = self._create_note(thread)
        url = self._get_note_detail_url(thread.external_id, note.external_id)
        data = {
            "message": "Updated Note",
            "created_date": note.created_date.isoformat(),
            "modified_date": note.modified_date.isoformat(),
        }
        response = self.client.put(url, data, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        note.refresh_from_db()
        self.assertEqual(note.message, data["message"])

    def test_update_note_without_permission(self):
        thread = self._create_thread()
        note = self._create_note(thread)
        url = self._get_note_detail_url(thread.external_id, note.external_id)
        data = {
            "message": "Updated Note",
            "created_date": note.created_date.isoformat(),
            "modified_date": note.modified_date.isoformat(),
        }
        response = self.client.put(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(response, "Permission denied to user", status_code=403)

    def test_update_note_with_invalid_thread_without_write_permission(self):
        role = self.create_role_with_permissions(
            permissions=[PatientPermissions.can_view_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread()
        other_thread = self._create_thread()
        note = self._create_note(thread)
        url = self._get_note_detail_url(other_thread.external_id, note.external_id)
        data = {
            "message": "Updated Note",
            "created_date": note.created_date.isoformat(),
            "modified_date": note.modified_date.isoformat(),
        }
        response = self.client.put(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertContains(
            response, "You do not have permission for this action", status_code=403
        )

    def test_create_note_after_encounter_complete(self):
        encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        role = self.create_role_with_permissions(
            permissions=[
                EncounterPermissions.can_write_encounter_clinical_data.name,
                PatientPermissions.can_write_patient.name,
            ]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        encounter.status = "completed"
        encounter.save()
        thread = self._create_thread(encounter=encounter)

        url = self._get_note_list_url(thread.external_id)
        data = {"message": "Late Note"}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 403, response.data)

    def test_list_and_retrieve_note_with_encounter_permission_only(self):
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_read_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(
            self.facility_organization, self.user, role
        )
        thread = self._create_thread(encounter=self.encounter)
        note = self._create_note(thread)
        for url in (
            f"{self._get_note_list_url(thread.external_id)}"
            f"?encounter={self.encounter.external_id}",
            f"{self._get_note_detail_url(thread.external_id, note.external_id)}"
            f"?encounter={self.encounter.external_id}",
        ):
            with self.subTest(url=url):
                response = self.client.get(url, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                self.assertContains(response, note.message, status_code=200)

    def test_list_and_retrieve_note_with_cross_patient_encounter_denied(self):
        other_org = self.create_facility_organization(facility=self.facility)
        other_encounter = self.create_encounter(
            patient=self.create_patient(),
            facility=self.facility,
            organization=other_org,
        )
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_read_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(other_org, self.user, role)
        thread = self._create_thread(encounter=self.encounter)
        note = self._create_note(thread)
        for url in (
            f"{self._get_note_list_url(thread.external_id)}"
            f"?encounter={other_encounter.external_id}",
            f"{self._get_note_detail_url(thread.external_id, note.external_id)}"
            f"?encounter={other_encounter.external_id}",
        ):
            with self.subTest(url=url):
                response = self.client.get(url, format="json")
                self.assertEqual(response.status_code, 403, response.data)

    def test_list_and_retrieve_other_encounter_or_patient_note_denied(self):
        other_org = self.create_facility_organization(facility=self.facility)
        other_encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=other_org,
        )
        role = self.create_role_with_permissions(
            permissions=[EncounterPermissions.can_read_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(other_org, self.user, role)
        other_encounter_thread = self._create_thread(encounter=self.encounter)
        patient_level_thread = self._create_thread(encounter=None)
        for thread in (other_encounter_thread, patient_level_thread):
            note = self._create_note(thread)
            with self.subTest(action="list", thread=thread.external_id):
                url = (
                    f"{self._get_note_list_url(thread.external_id)}"
                    f"?encounter={other_encounter.external_id}"
                )
                response = self.client.get(url, format="json")
                self.assertEqual(response.status_code, 403, response.data)
            with self.subTest(action="retrieve", thread=thread.external_id):
                url = (
                    f"{self._get_note_detail_url(thread.external_id, note.external_id)}"
                    f"?encounter={other_encounter.external_id}"
                )
                response = self.client.get(url, format="json")
                self.assertEqual(response.status_code, 404, response.data)
