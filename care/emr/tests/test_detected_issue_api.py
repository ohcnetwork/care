from urllib.parse import urlencode
from uuid import uuid4

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from model_bakery import baker
from rest_framework import status

from care.emr.models.condition import Condition
from care.emr.models.consent import Consent
from care.emr.models.detected_issue import (
    DetectedIssue,
    DetectedIssueMitigation,
    DetectedIssueResource,
)
from care.emr.models.file_upload import FileUpload
from care.emr.models.medication_request import MedicationRequest
from care.emr.models.patient import PatientUser
from care.emr.models.questionnaire import QuestionnaireResponse
from care.emr.models.referral import Referral, ReferralAvailability
from care.emr.resources.encounter.constants import COMPLETED_CHOICES
from care.security.authorization import AuthorizationController
from care.security.permissions.detected_issue import DetectedIssuePermissions
from care.security.permissions.encounter import EncounterPermissions
from care.security.permissions.patient import PatientPermissions
from care.security.permissions.referral import ReferralPermissions
from care.utils.tests.base import CareAPITestBase

READ = DetectedIssuePermissions.can_read_detected_issue.name
WRITE = DetectedIssuePermissions.can_write_detected_issue.name
# Attachments are checked against the source resource's own read policy, which
# for clinical resources and files is patient clinical data (through the user's
# roles on the patient's active encounters) or encounter clinical data.
CLINICAL_READ = (
    PatientPermissions.can_view_clinical_data.name,
    EncounterPermissions.can_read_encounter_clinical_data.name,
)


class DetectedIssueAPITestCase(CareAPITestBase):
    def setUp(self):
        super().setUp()
        # The facility creator gets a role on the facility root organization,
        # which is part of every encounter's organization cache. Keep that user
        # separate so no test depends on how that role is configured.
        self.facility_admin = self.create_user()
        self.user = self.create_user()
        self.outsider = self.create_user()
        self.patient = self.create_patient()
        self.facility = self.create_facility(user=self.facility_admin)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.organization,
        )
        self.grant(READ, WRITE, *CLINICAL_READ)
        self.client.force_authenticate(user=self.user)

    def grant(self, *permissions, user=None, organization=None):
        role = self.create_role_with_permissions(permissions=list(permissions))
        return self.attach_role_facility_organization_user(
            organization or self.organization, user or self.user, role
        )

    def grant_patient_user(self, *permissions, user=None):
        role = self.create_role_with_permissions(permissions=list(permissions))
        return PatientUser.objects.create(
            patient=self.patient, user=user or self.outsider, role=role
        )

    def create_other_encounter(
        self, *, patient=None, facility=None, organization=None, **kwargs
    ):
        facility = facility or self.facility
        if organization is None:
            organization = (
                self.organization
                if facility == self.facility
                else self.create_facility_organization(facility=facility)
            )
        return self.create_encounter(
            patient=patient or self.patient,
            facility=facility,
            organization=organization,
            **kwargs,
        )

    def issue_url(self, issue=None, *, patient=None):
        kwargs = {"patient_external_id": (patient or self.patient).external_id}
        if issue:
            kwargs["external_id"] = issue.external_id
        return reverse(f"detected-issue-{'detail' if issue else 'list'}", kwargs=kwargs)

    def resource_url(self, issue, resource=None, *, action=None, patient=None):
        kwargs = {
            "patient_external_id": (patient or self.patient).external_id,
            "detected_issue_external_id": issue.external_id,
        }
        if resource:
            kwargs["external_id"] = resource.external_id
        return reverse(
            f"detected-issue-resource-{action or ('detail' if resource else 'list')}",
            kwargs=kwargs,
        )

    def mitigation_url(self, issue, mitigation=None, *, patient=None):
        kwargs = {
            "patient_external_id": (patient or self.patient).external_id,
            "detected_issue_external_id": issue.external_id,
        }
        if mitigation:
            kwargs["external_id"] = mitigation.external_id
        return reverse(
            f"detected-issue-mitigation-{'detail' if mitigation else 'list'}",
            kwargs=kwargs,
        )

    def payload(self, **overrides):
        return {
            "encounter": str(self.encounter.external_id),
            "status": "active",
            "category": "DRG",
            "severity": "high",
            **overrides,
        }

    def list_issues(self, encounter=None, *, patient=None, **params):
        return self.client.get(
            self.issue_url(patient=patient),
            {"encounter": str((encounter or self.encounter).external_id), **params},
        )

    def append_mitigation(self, issue, note=None, **overrides):
        return self.client.post(
            self.mitigation_url(issue),
            {"note": note or "Review medication", **overrides},
            format="json",
        )

    def create_issue(self, **overrides):
        return DetectedIssue.objects.create(
            **{
                "patient": self.patient,
                "encounter": self.encounter,
                "created_by": self.user,
                "updated_by": self.user,
                "status": "active",
                "category": "DRG",
                "severity": "high",
                **overrides,
            }
        )

    def create_condition(self, **overrides):
        return baker.make(
            Condition,
            **{
                "patient": self.patient,
                "encounter": self.encounter,
                "code": {"code": "test", "display": "Test condition"},
                **overrides,
            },
        )

    def attach(self, issue, resource, *, resource_type="condition", **overrides):
        return self.client.post(
            self.resource_url(issue),
            {
                "resource_type": resource_type,
                "resource_id": str(resource.external_id),
                **overrides,
            },
            format="json",
        )

    def create_file(self, **overrides):
        return baker.make(
            FileUpload,
            **{
                "name": "Clinical document",
                "internal_name": "document.pdf",
                "file_type": "patient",
                "file_category": "unspecified",
                "associating_id": str(self.patient.external_id),
                "upload_completed": True,
                "meta": {"mime_type": "application/pdf"},
                **overrides,
            },
        )

    def complete_encounter(self, status="completed"):
        self.encounter.status = status
        self.encounter.save(update_fields=["status"])

    def create_issue_with_history(self):
        issue = self.create_issue()
        condition = self.create_condition()
        attachment = DetectedIssueResource.objects.create(
            detected_issue=issue,
            resource_type="condition",
            resource_id=condition.external_id,
        )
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue, note="Review medication"
        )
        return issue, condition, attachment, mitigation

    def assert_no_access(self, issue, attachment, mitigation):
        condition = self.create_condition()
        requests = {
            "list": lambda: self.list_issues(),
            "retrieve": lambda: self.client.get(self.issue_url(issue)),
            "create": lambda: self.client.post(
                self.issue_url(), self.payload(), format="json"
            ),
            "update": lambda: self.client.patch(
                self.issue_url(issue), {"status": "inactive"}, format="json"
            ),
            "delete": lambda: self.client.delete(self.issue_url(issue)),
            "mitigation list": lambda: self.client.get(self.mitigation_url(issue)),
            "mitigation retrieve": lambda: self.client.get(
                self.mitigation_url(issue, mitigation)
            ),
            "mitigation append": lambda: self.append_mitigation(issue),
            "mitigation mark": lambda: self.client.patch(
                self.mitigation_url(issue, mitigation),
                {"status": "entered_in_error"},
                format="json",
            ),
            "resource list": lambda: self.client.get(self.resource_url(issue)),
            "resource retrieve": lambda: self.client.get(
                self.resource_url(issue, attachment)
            ),
            "resource resolve": lambda: self.client.get(
                self.resource_url(issue, attachment, action="resolve")
            ),
            "resource attach": lambda: self.attach(issue, condition),
            "resource delete": lambda: self.client.delete(
                self.resource_url(issue, attachment)
            ),
        }
        for name, request in requests.items():
            with self.subTest(endpoint=name):
                response = request()
                self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(DetectedIssue.objects.count(), 1)
        issue.refresh_from_db()
        self.assertEqual(issue.status, "active")
        self.assertEqual(issue.resources.count(), 1)
        self.assertEqual(issue.mitigation.count(), 1)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "active")

    # Create

    def test_create_issue_assigns_patient_encounter_and_audit_users(self):
        response = self.client.post(
            self.issue_url(),
            self.payload(created_by=str(self.outsider.external_id)),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        issue = DetectedIssue.objects.get(external_id=response.data["id"])
        self.assertEqual(issue.status, "active")
        self.assertEqual(issue.category, "DRG")
        self.assertEqual(issue.severity, "high")
        self.assertEqual(response.data["category"], "DRG")
        self.assertEqual(issue.patient, self.patient)
        self.assertEqual(issue.encounter, self.encounter)
        self.assertEqual(issue.created_by, self.user)
        self.assertEqual(issue.updated_by, self.user)
        self.assertEqual(
            str(response.data["created_by"]["id"]), str(self.user.external_id)
        )
        self.assertNotIn("author", response.data)
        self.assertFalse(issue.mitigation.exists())
        self.assertEqual(response.data["mitigation"], [])
        self.assertEqual(response.data["resources"], [])
        self.assertEqual(response.data["patient"], str(self.patient.external_id))
        self.assertEqual(response.data["encounter"], str(self.encounter.external_id))

    def test_create_requires_an_encounter(self):
        payload = self.payload()
        del payload["encounter"]
        for invalid_payload, expected_status in (
            (payload, 400),
            (self.payload(encounter=None), 400),
            (self.payload(encounter="invalid"), 400),
            (self.payload(encounter=str(uuid4())), 404),
        ):
            with self.subTest(encounter=invalid_payload.get("encounter", "missing")):
                response = self.client.post(
                    self.issue_url(), invalid_payload, format="json"
                )
                self.assertEqual(response.status_code, expected_status, response.data)
        self.assertFalse(DetectedIssue._base_manager.exists())  # noqa: SLF001

    def test_create_rejects_another_patients_encounter(self):
        other_patient = self.create_patient()
        # The user can write to this encounter, so only the patient check stops it.
        other_encounter = self.create_other_encounter(patient=other_patient)
        for url, encounter in (
            (self.issue_url(), other_encounter),
            (self.issue_url(patient=other_patient), self.encounter),
        ):
            with self.subTest(url=url, encounter=encounter.external_id):
                response = self.client.post(
                    url,
                    self.payload(encounter=str(encounter.external_id)),
                    format="json",
                )
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(DetectedIssue._base_manager.exists())  # noqa: SLF001

    def test_create_issue_with_resources_returns_attached_references(self):
        condition = self.create_condition()
        file = self.create_file()
        response = self.client.post(
            self.issue_url(),
            self.payload(
                resources=[
                    {
                        "resource_type": "condition",
                        "resource_id": str(condition.external_id),
                        "metadata": {"label": "Clinical evidence"},
                    },
                    {
                        "resource_type": "file_upload",
                        "resource_id": str(file.external_id),
                    },
                ]
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        issue = DetectedIssue.objects.get(external_id=response.data["id"])
        self.assertEqual(issue.resources.count(), 2)
        resources = {
            entry["resource_id"]: entry for entry in response.data["resources"]
        }
        self.assertCountEqual(
            resources, [str(condition.external_id), str(file.external_id)]
        )
        self.assertEqual(
            resources[str(condition.external_id)]["metadata"],
            {"label": "Clinical evidence"},
        )
        for attachment in issue.resources.all():
            self.assertEqual(attachment.created_by, self.user)
            self.assertEqual(attachment.updated_by, self.user)
            self.assertEqual(
                resources[str(attachment.resource_id)]["detected_issue"],
                str(issue.external_id),
            )
        retrieved = self.client.get(self.issue_url(issue))
        self.assertEqual(retrieved.status_code, 200, retrieved.data)
        self.assertCountEqual(
            [entry["id"] for entry in retrieved.data["resources"]],
            [entry["id"] for entry in response.data["resources"]],
        )
        listed = self.list_issues()
        self.assertEqual(listed.status_code, 200, listed.data)
        self.assertNotIn("resources", listed.data["results"][0])

    def test_create_issue_with_explicitly_empty_resources(self):
        response = self.client.post(
            self.issue_url(), self.payload(resources=[]), format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["resources"], [])
        self.assertEqual(DetectedIssue.objects.count(), 1)
        self.assertFalse(DetectedIssueResource.objects.exists())

    def test_create_issue_accepts_resources_from_any_encounter_of_the_patient(self):
        other_facility = self.create_facility(user=self.facility_admin)
        other_encounter = self.create_other_encounter(facility=other_facility)
        conditions = [
            self.create_condition(),
            self.create_condition(encounter=None),
            self.create_condition(encounter=other_encounter),
        ]
        response = self.client.post(
            self.issue_url(),
            self.payload(
                resources=[
                    {
                        "resource_type": "condition",
                        "resource_id": str(condition.external_id),
                    }
                    for condition in conditions
                ],
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        issue = DetectedIssue.objects.get(external_id=response.data["id"])
        self.assertEqual(issue.encounter, self.encounter)
        self.assertCountEqual(
            [entry["resource_id"] for entry in response.data["resources"]],
            [str(condition.external_id) for condition in conditions],
        )

    def test_issue_and_all_resources_roll_back_when_later_attachment_fails(self):
        condition = self.create_condition()
        valid_reference = {
            "resource_type": "condition",
            "resource_id": str(condition.external_id),
        }
        wrong_patient = self.create_condition(
            patient=self.create_patient(), encounter=None
        )
        deleted_condition = self.create_condition(deleted=True)
        unreadable = baker.make(
            QuestionnaireResponse,
            patient=self.patient,
            encounter=None,
            subject_id=self.patient.external_id,
        )
        unavailable_file = self.create_file(upload_completed=False)
        failures = (
            (
                {
                    "resource_type": "condition",
                    "resource_id": str(wrong_patient.external_id),
                },
                400,
            ),
            ({"resource_type": "condition", "resource_id": str(uuid4())}, 404),
            (
                {
                    "resource_type": "condition",
                    "resource_id": str(deleted_condition.external_id),
                },
                404,
            ),
            (
                {
                    "resource_type": "questionnaire_response",
                    "resource_id": str(unreadable.external_id),
                },
                403,
            ),
            (
                {
                    "resource_type": "file_upload",
                    "resource_id": str(unavailable_file.external_id),
                },
                400,
            ),
            (valid_reference, 400),
            (
                {"resource_type": "medication_dispense", "resource_id": str(uuid4())},
                400,
            ),
        )
        for invalid_reference, expected_status in failures:
            with self.subTest(resource=invalid_reference):
                response = self.client.post(
                    self.issue_url(),
                    self.payload(resources=[valid_reference, invalid_reference]),
                    format="json",
                )
                self.assertEqual(response.status_code, expected_status, response.data)
                self.assertFalse(DetectedIssue._base_manager.exists())  # noqa: SLF001
                self.assertFalse(DetectedIssueResource._base_manager.exists())  # noqa: SLF001
        self.assertTrue(Condition.objects.filter(pk=condition.pk).exists())

    def test_create_rejects_invalid_fields(self):
        invalid_values = (
            {"status": "unknown"},
            {"severity": "critical"},
            {"category": " "},
            {"category": "clinical"},
            {"category": "drg"},
            {"category": "_InteractionDetectedIssueCode"},
        )
        for overrides in invalid_values:
            with self.subTest(overrides=overrides):
                response = self.client.post(
                    self.issue_url(), self.payload(**overrides), format="json"
                )
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(DetectedIssue.objects.exists())

    def test_create_issue_ignores_inline_mitigation_fields(self):
        for field in ("mitigation", "mitigations"):
            with self.subTest(field=field):
                response = self.client.post(
                    self.issue_url(),
                    self.payload(**{field: [{"note": "Review medication"}]}),
                    format="json",
                )
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["mitigation"], [])
        self.assertEqual(DetectedIssue.objects.count(), 2)
        self.assertFalse(DetectedIssueMitigation.objects.exists())

    # Update and delete

    def test_update_changes_only_the_given_fields(self):
        issue = self.create_issue()
        response = self.client.patch(
            self.issue_url(issue), {"category": "ALGY"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["category"], "ALGY")
        response = self.client.patch(
            self.issue_url(issue), {"severity": "low"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        issue.refresh_from_db()
        self.assertEqual(issue.category, "ALGY")
        self.assertEqual(issue.severity, "low")
        self.assertEqual(issue.status, "active")
        self.assertEqual(issue.encounter, self.encounter)
        for invalid in (
            {"status": "unknown"},
            {"severity": "critical"},
            {"category": "drg"},
        ):
            with self.subTest(payload=invalid):
                response = self.client.patch(
                    self.issue_url(issue), invalid, format="json"
                )
                self.assertEqual(response.status_code, 400, response.data)
        issue.refresh_from_db()
        self.assertEqual(issue.category, "ALGY")
        self.assertEqual(issue.severity, "low")
        self.assertEqual(issue.status, "active")

    def test_sparse_updates_preserve_other_fields_and_mitigation_history(self):
        issue = self.create_issue()
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue,
            note="Review medication",
            created_by=self.user,
            updated_by=self.user,
        )
        original_modified_date = mitigation.modified_date
        response = self.client.patch(
            self.issue_url(issue), {"status": "inactive"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        issue.refresh_from_db()
        self.assertEqual(issue.status, "inactive")
        self.assertEqual(issue.severity, "high")
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.note, "Review medication")
        self.assertEqual(
            response.data["mitigation"][0]["id"], str(mitigation.external_id)
        )
        for field in ("mitigation", "mitigations"):
            for replacement in (
                {},
                [],
                None,
                [{"note": "Replace history"}],
            ):
                with self.subTest(field=field, replacement=replacement):
                    response = self.client.patch(
                        self.issue_url(issue),
                        {"status": "inactive", field: replacement},
                        format="json",
                    )
                    self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(issue.mitigation.count(), 1)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.note, "Review medication")
        self.assertEqual(mitigation.status, "active")
        self.assertEqual(mitigation.created_by, self.user)
        self.assertEqual(mitigation.updated_by, self.user)
        self.assertEqual(mitigation.modified_date, original_modified_date)
        self.assertIsNone(mitigation.entered_in_error_by)
        self.assertIsNone(mitigation.entered_in_error_at)

    def test_detail_is_saved_returned_and_updated(self):
        response = self.client.post(
            self.issue_url(),
            self.payload(detail="Warfarin with aspirin raises bleeding risk."),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["detail"], "Warfarin with aspirin raises bleeding risk."
        )
        issue = DetectedIssue.objects.get(external_id=response.data["id"])
        self.assertEqual(issue.detail, "Warfarin with aspirin raises bleeding risk.")
        response = self.list_issues()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["results"][0]["detail"],
            "Warfarin with aspirin raises bleeding risk.",
        )
        response = self.client.patch(
            self.issue_url(issue), {"detail": "Reviewed: INR monitored."}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        issue.refresh_from_db()
        self.assertEqual(issue.detail, "Reviewed: INR monitored.")
        self.assertEqual(issue.category, "DRG")

    def test_update_cannot_change_patient_encounter_or_creator(self):
        issue = self.create_issue()
        other_encounter = self.create_other_encounter()
        response = self.client.patch(
            self.issue_url(issue),
            {
                "patient": str(self.create_patient().external_id),
                "encounter": str(other_encounter.external_id),
                "created_by": str(self.outsider.external_id),
                "status": "inactive",
            },
            format="json",
        )
        self.assertIn(response.status_code, (200, 400), response.data)
        issue.refresh_from_db()
        self.assertEqual(issue.patient, self.patient)
        self.assertEqual(issue.encounter, self.encounter)
        self.assertEqual(issue.created_by, self.user)

    def test_delete_soft_deletes_issue_and_hides_its_resources(self):
        issue = self.create_issue()
        response = self.attach(issue, self.create_condition())
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.delete(self.issue_url(issue))
        self.assertEqual(response.status_code, 204, response.data)
        issue.refresh_from_db()
        self.assertTrue(issue.deleted)
        self.assertFalse(DetectedIssue.objects.filter(pk=issue.pk).exists())
        response = self.client.get(self.resource_url(issue))
        self.assertEqual(response.status_code, 404, response.data)
        response = self.list_issues()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 0)

    # List

    def test_list_requires_encounter(self):
        for params in ({}, {"encounter": ""}, {"encounter": "invalid"}):
            with self.subTest(params=params):
                response = self.client.get(self.issue_url(), params)
                self.assertEqual(response.status_code, 400, response.data)

    def test_list_filters_within_the_encounter(self):
        active = self.create_issue()
        self.create_issue(status="inactive", severity="low")
        self.create_issue(category="ALGY")
        self.create_issue(encounter=self.create_other_encounter())
        other_patient = self.create_patient()
        self.create_issue(
            patient=other_patient,
            encounter=self.create_other_encounter(patient=other_patient),
        )
        response = self.list_issues(status="active", severity="high", category="DRG")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(active.external_id))
        self.assertEqual(
            response.data["results"][0]["encounter"], str(self.encounter.external_id)
        )

    def test_list_filters_by_multiple_statuses(self):
        active = self.create_issue()
        inactive = self.create_issue(status="inactive")
        self.create_issue(status="draft")

        response = self.list_issues(status="active,inactive")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertCountEqual(
            [issue["id"] for issue in response.data["results"]],
            [str(active.external_id), str(inactive.external_id)],
        )

    def test_only_retrieve_returns_mitigation_and_resources(self):
        issue = self.create_issue()
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue,
            note="Review medication",
            created_by=self.user,
            updated_by=self.user,
        )
        response = self.attach(issue, self.create_condition())
        self.assertEqual(response.status_code, 200, response.data)

        response = self.list_issues()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        listed = response.data["results"][0]
        self.assertEqual(listed["id"], str(issue.external_id))
        for field in ("mitigation", "resources", "author"):
            with self.subTest(field=field):
                self.assertNotIn(field, listed)

        response = self.client.get(self.issue_url(issue))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [entry["id"] for entry in response.data["mitigation"]],
            [str(mitigation.external_id)],
        )
        self.assertEqual(response.data["mitigation"][0]["note"], "Review medication")
        self.assertEqual(len(response.data["resources"]), 1)
        self.assertNotIn("author", response.data)

    def test_list_only_returns_issues_of_the_given_encounter(self):
        other_encounter = self.create_other_encounter()
        first = self.create_issue()
        second = self.create_issue(encounter=other_encounter)
        for encounter, expected in (
            (self.encounter, first),
            (other_encounter, second),
        ):
            with self.subTest(encounter=encounter.external_id):
                response = self.list_issues(encounter)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["count"], 1)
                self.assertEqual(
                    response.data["results"][0]["id"], str(expected.external_id)
                )
                self.assertEqual(
                    response.data["results"][0]["encounter"],
                    str(encounter.external_id),
                )

    def test_repeated_encounter_param_cannot_list_unreadable_issues(self):
        unrelated_organization = self.create_facility_organization(
            facility=self.facility
        )
        unreadable = self.create_other_encounter(organization=unrelated_organization)
        readable_issue = self.create_issue()
        self.create_issue(encounter=unreadable)
        for first, second in (
            (self.encounter, unreadable),
            (unreadable, self.encounter),
        ):
            with self.subTest(first=first.external_id, second=second.external_id):
                response = self.client.get(
                    f"{self.issue_url()}?encounter={first.external_id}"
                    f"&encounter={second.external_id}"
                )
                self.assertIn(response.status_code, (200, 403), response.data)
                if response.status_code == status.HTTP_200_OK:
                    self.assertEqual(
                        [entry["id"] for entry in response.data["results"]],
                        [str(readable_issue.external_id)],
                    )

    def test_list_rejects_another_patients_encounter(self):
        other_patient = self.create_patient()
        # The user can read this encounter; it just belongs to someone else.
        other_encounter = self.create_other_encounter(patient=other_patient)
        self.create_issue(patient=other_patient, encounter=other_encounter)
        response = self.list_issues(other_encounter)
        self.assertEqual(response.status_code, 404, response.data)
        response = self.client.get(self.issue_url(), {"encounter": str(uuid4())})
        self.assertEqual(response.status_code, 404, response.data)

    def test_list_requires_read_access_on_the_encounter(self):
        unrelated_organization = self.create_facility_organization(
            facility=self.facility
        )
        unreadable = self.create_other_encounter(organization=unrelated_organization)
        self.create_issue(encounter=unreadable)
        response = self.list_issues(unreadable)
        self.assertEqual(response.status_code, 403, response.data)

    # Lookup by resources

    def lookup_url(self, *, patient=None):
        return reverse(
            "detected-issue-by-resources",
            kwargs={"patient_external_id": (patient or self.patient).external_id},
        )

    def lookup(self, resources, *, resource_type="condition", encounter=None, **params):
        url = self.lookup_url()
        if params:
            url = f"{url}?{urlencode(params)}"
        return self.client.post(
            url,
            {
                "encounter": str((encounter or self.encounter).external_id),
                "resource_type": resource_type,
                "resource_ids": [str(resource.external_id) for resource in resources],
            },
            format="json",
        )

    def link(self, issue, resource, *, resource_type="condition"):
        return DetectedIssueResource.objects.create(
            detected_issue=issue,
            resource_type=resource_type,
            resource_id=resource.external_id,
            created_by=self.user,
            updated_by=self.user,
        )

    def lookup_ids(self, response):
        self.assertEqual(response.status_code, 200, response.data)
        return {entry["id"] for entry in response.data["results"]}

    def test_lookup_returns_retrieve_view_of_issues_referencing_the_resources(self):
        first, second, unrelated = (self.create_condition() for _ in range(3))
        only_first = self.create_issue()
        self.link(only_first, first)
        DetectedIssueMitigation.objects.create(
            detected_issue=only_first,
            note="Review medication",
            created_by=self.user,
            updated_by=self.user,
        )
        # An issue referencing two of the resources is returned once.
        both = self.create_issue(category="ALGY")
        self.link(both, first)
        self.link(both, second)
        self.link(both, unrelated)
        self.link(self.create_issue(), unrelated)
        self.create_issue()

        response = self.lookup([first, second])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["results"]), 2)
        results = {entry["id"]: entry for entry in response.data["results"]}
        for issue in (only_first, both):
            with self.subTest(issue=issue.category):
                retrieved = self.client.get(self.issue_url(issue))
                self.assertEqual(retrieved.status_code, 200, retrieved.data)
                self.assertEqual(results[str(issue.external_id)], retrieved.data)
        self.assertEqual(
            results[str(only_first.external_id)]["mitigation"][0]["note"],
            "Review medication",
        )
        self.assertEqual(len(results[str(both.external_id)]["resources"]), 3)

    def test_lookup_matches_resource_type_and_id_together(self):
        condition = self.create_condition()
        medication_request = baker.make(
            MedicationRequest,
            patient=self.patient,
            encounter=self.encounter,
            do_not_perform=False,
            requester=None,
            requested_product=None,
            prescription=None,
        )
        condition_issue = self.create_issue()
        self.link(condition_issue, condition)
        medication_issue = self.create_issue()
        self.link(
            medication_issue, medication_request, resource_type="medication_request"
        )
        # The same id under another type is a different resource.
        self.link(self.create_issue(), condition, resource_type="observation")

        self.assertEqual(
            self.lookup_ids(self.lookup([condition])),
            {str(condition_issue.external_id)},
        )
        self.assertEqual(
            self.lookup_ids(
                self.lookup([medication_request], resource_type="medication_request")
            ),
            {str(medication_issue.external_id)},
        )
        self.assertEqual(
            self.lookup_ids(
                self.lookup([condition], resource_type="medication_request")
            ),
            set(),
        )

    def test_lookup_only_returns_issues_of_the_given_encounter(self):
        condition = self.create_condition()
        other_encounter = self.create_other_encounter()
        here = self.create_issue()
        self.link(here, condition)
        # Issues accept resources from any encounter of the patient.
        there = self.create_issue(encounter=other_encounter)
        self.link(there, condition)
        for encounter, expected in ((self.encounter, here), (other_encounter, there)):
            with self.subTest(encounter=encounter.external_id):
                self.assertEqual(
                    self.lookup_ids(self.lookup([condition], encounter=encounter)),
                    {str(expected.external_id)},
                )

    def test_lookup_skips_removed_resources_and_deleted_issues(self):
        condition = self.create_condition()
        detached = self.create_issue()
        attachment = self.link(detached, condition)
        response = self.client.delete(self.resource_url(detached, attachment))
        self.assertEqual(response.status_code, 204, response.data)
        deleted = self.create_issue()
        self.link(deleted, condition)
        response = self.client.delete(self.issue_url(deleted))
        self.assertEqual(response.status_code, 204, response.data)
        current = self.create_issue()
        self.link(current, condition)

        response = self.lookup([condition])
        self.assertEqual(self.lookup_ids(response), {str(current.external_id)})
        self.assertEqual(len(response.data["results"][0]["resources"]), 1)

    def test_lookup_applies_list_filters(self):
        condition = self.create_condition()
        active = self.create_issue()
        self.link(active, condition)
        inactive = self.create_issue(status="inactive", severity="low")
        self.link(inactive, condition)
        self.assertEqual(
            self.lookup_ids(self.lookup([condition], status="active")),
            {str(active.external_id)},
        )
        self.assertEqual(
            self.lookup_ids(self.lookup([condition], status="active,draft")),
            {str(active.external_id)},
        )
        self.assertEqual(
            self.lookup_ids(self.lookup([condition], severity="low")),
            {str(inactive.external_id)},
        )
        self.assertEqual(
            self.lookup_ids(self.lookup([condition])),
            {str(active.external_id), str(inactive.external_id)},
        )

    def test_lookup_returns_empty_results_when_nothing_matches(self):
        self.link(self.create_issue(), self.create_condition())
        response = self.lookup([self.create_condition()])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"results": []})

    def test_lookup_rejects_invalid_requests(self):
        valid = {
            "encounter": str(self.encounter.external_id),
            "resource_type": "condition",
            "resource_ids": [str(uuid4())],
        }
        invalid_requests = {
            "missing encounter": {**valid, "encounter": None},
            "invalid encounter": {**valid, "encounter": "invalid"},
            "missing type": {
                key: value for key, value in valid.items() if key != "resource_type"
            },
            "unsupported type": {**valid, "resource_type": "medication_dispense"},
            "missing ids": {
                key: value for key, value in valid.items() if key != "resource_ids"
            },
            "empty ids": {**valid, "resource_ids": []},
            "too many ids": {
                **valid,
                "resource_ids": [str(uuid4()) for _ in range(101)],
            },
            "invalid id": {**valid, "resource_ids": ["invalid"]},
            "unknown field": {**valid, "patient": str(self.patient.external_id)},
        }
        for name, payload in invalid_requests.items():
            with self.subTest(name):
                response = self.client.post(self.lookup_url(), payload, format="json")
                self.assertEqual(response.status_code, 400, response.data)
        response = self.client.post(
            self.lookup_url(),
            {**valid, "resource_ids": [str(uuid4()) for _ in range(100)]},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_lookup_requires_an_encounter_of_the_patient(self):
        condition = self.create_condition()
        other_patient = self.create_patient()
        # The user can read this encounter; it just belongs to someone else.
        other_encounter = self.create_other_encounter(patient=other_patient)
        self.link(
            self.create_issue(patient=other_patient, encounter=other_encounter),
            condition,
        )
        response = self.lookup([condition], encounter=other_encounter)
        self.assertEqual(response.status_code, 404, response.data)
        response = self.client.post(
            self.lookup_url(patient=other_patient),
            {
                "encounter": str(self.encounter.external_id),
                "resource_type": "condition",
                "resource_ids": [str(condition.external_id)],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 404, response.data)

    def test_lookup_requires_read_access_on_the_encounter(self):
        condition = self.create_condition()
        unrelated_organization = self.create_facility_organization(
            facility=self.facility
        )
        unreadable = self.create_other_encounter(organization=unrelated_organization)
        self.link(self.create_issue(encounter=unreadable), condition)
        response = self.lookup([condition], encounter=unreadable)
        self.assertEqual(response.status_code, 403, response.data)

        self.link(self.create_issue(), condition)
        write_only = self.create_user()
        self.grant(WRITE, *CLINICAL_READ, user=write_only)
        self.grant_patient_user(READ, user=write_only)
        for user in (self.outsider, write_only):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user=user)
                response = self.lookup([condition])
                self.assertEqual(response.status_code, 403, response.data)

    def test_lookup_query_count_does_not_grow_with_matching_issues(self):
        condition = self.create_condition()

        def add_issue():
            issue = self.create_issue()
            self.link(issue, condition)
            self.link(issue, self.create_condition())
            DetectedIssueMitigation.objects.create(
                detected_issue=issue,
                note="Review medication",
                created_by=self.user,
                updated_by=self.user,
            )

        add_issue()
        # Warm the user cache used to render audit users.
        self.assertEqual(len(self.lookup([condition]).data["results"]), 1)
        with CaptureQueriesContext(connection) as single:
            self.assertEqual(len(self.lookup([condition]).data["results"]), 1)
        for _ in range(3):
            add_issue()
        with CaptureQueriesContext(connection) as several:
            self.assertEqual(len(self.lookup([condition]).data["results"]), 4)
        self.assertEqual(len(several), len(single))

    def test_issue_cannot_be_accessed_through_another_patient(self):
        issue = self.create_issue()
        other_patient = self.create_patient()
        for method in (self.client.get, self.client.delete):
            with self.subTest(method=method.__name__):
                response = method(self.issue_url(issue, patient=other_patient))
                self.assertEqual(response.status_code, 404, response.data)
        response = self.client.patch(
            self.issue_url(issue, patient=other_patient),
            {"status": "inactive"},
            format="json",
        )
        self.assertEqual(response.status_code, 404, response.data)
        issue.refresh_from_db()
        self.assertEqual(issue.status, "active")
        self.assertFalse(issue.deleted)

    # Encounter-level authorization

    def test_outsider_cannot_read_or_write_issues(self):
        issue, _, attachment, mitigation = self.create_issue_with_history()
        self.client.force_authenticate(user=self.outsider)
        self.assert_no_access(issue, attachment, mitigation)

    def test_patient_level_grants_do_not_apply(self):
        issue, _, attachment, mitigation = self.create_issue_with_history()
        self.grant_patient_user(READ, WRITE, *CLINICAL_READ, user=self.outsider)
        # The patient-level role is live (it grants patient clinical data) ...
        self.assertTrue(
            AuthorizationController.call(
                "can_view_clinical_data", self.outsider, self.patient
            )
        )
        # ... but detected issues are authorized against the encounter only.
        self.client.force_authenticate(user=self.outsider)
        self.assert_no_access(issue, attachment, mitigation)

    def test_role_on_unrelated_organization_of_the_facility_grants_nothing(self):
        issue, _, attachment, mitigation = self.create_issue_with_history()
        unrelated_organization = self.create_facility_organization(
            facility=self.facility
        )
        self.grant(
            READ,
            WRITE,
            *CLINICAL_READ,
            user=self.outsider,
            organization=unrelated_organization,
        )
        self.client.force_authenticate(user=self.outsider)
        self.assert_no_access(issue, attachment, mitigation)

    def test_role_on_another_facility_grants_nothing(self):
        issue, _, attachment, mitigation = self.create_issue_with_history()
        other_facility = self.create_facility(user=self.facility_admin)
        self.grant(
            READ,
            WRITE,
            *CLINICAL_READ,
            user=self.outsider,
            organization=other_facility.default_internal_organization,
        )
        self.client.force_authenticate(user=self.outsider)
        self.assert_no_access(issue, attachment, mitigation)

    def test_facility_root_organization_grants_access(self):
        issue, _, attachment, mitigation = self.create_issue_with_history()
        self.grant(
            READ,
            WRITE,
            *CLINICAL_READ,
            user=self.outsider,
            organization=self.facility.default_internal_organization,
        )
        self.client.force_authenticate(user=self.outsider)
        response = self.list_issues()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        for url in (
            self.issue_url(issue),
            self.mitigation_url(issue),
            self.mitigation_url(issue, mitigation),
            self.resource_url(issue),
            self.resource_url(issue, attachment),
            self.resource_url(issue, attachment, action="resolve"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, response.data)
        response = self.client.post(self.issue_url(), self.payload(), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.patch(
            self.issue_url(issue), {"status": "inactive"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        response = self.append_mitigation(issue)
        self.assertEqual(response.status_code, 200, response.data)
        response = self.attach(issue, self.create_condition())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(DetectedIssue.objects.count(), 2)
        self.assertEqual(issue.resources.count(), 2)
        self.assertEqual(issue.mitigation.count(), 2)

    def test_read_only_user_cannot_change_issue_or_resources(self):
        issue, condition, attachment, mitigation = self.create_issue_with_history()
        self.grant(READ, *CLINICAL_READ, user=self.outsider)
        self.client.force_authenticate(user=self.outsider)
        response = self.list_issues()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        for url in (
            self.issue_url(issue),
            self.resource_url(issue),
            self.resource_url(issue, attachment, action="resolve"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, response.data)
        for response in (
            self.client.post(self.issue_url(), self.payload(), format="json"),
            self.client.patch(
                self.issue_url(issue), {"status": "inactive"}, format="json"
            ),
            self.client.delete(self.issue_url(issue)),
            self.attach(issue, self.create_condition()),
            self.client.delete(self.resource_url(issue, attachment)),
        ):
            self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(DetectedIssue.objects.count(), 1)
        issue.refresh_from_db()
        self.assertEqual(issue.status, "active")
        self.assertEqual(issue.resources.count(), 1)
        self.assertEqual(attachment.resource_id, condition.external_id)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "active")

    def test_completed_encounter_allows_reads_but_blocks_writes(self):
        issue, _, attachment, mitigation = self.create_issue_with_history()
        self.complete_encounter()
        response = self.list_issues()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        for url in (
            self.issue_url(issue),
            self.mitigation_url(issue),
            self.mitigation_url(issue, mitigation),
            self.resource_url(issue),
            self.resource_url(issue, attachment),
            self.resource_url(issue, attachment, action="resolve"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, response.data)
        writes = {
            "create": lambda: self.client.post(
                self.issue_url(), self.payload(), format="json"
            ),
            "update": lambda: self.client.patch(
                self.issue_url(issue), {"status": "inactive"}, format="json"
            ),
            "delete": lambda: self.client.delete(self.issue_url(issue)),
            "attach": lambda: self.attach(issue, self.create_condition()),
            "detach": lambda: self.client.delete(self.resource_url(issue, attachment)),
            "mitigation append": lambda: self.append_mitigation(issue),
            "mitigation mark": lambda: self.client.patch(
                self.mitigation_url(issue, mitigation),
                {"status": "entered_in_error"},
                format="json",
            ),
        }
        for name, request in writes.items():
            with self.subTest(write=name):
                response = request()
                self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(DetectedIssue.objects.count(), 1)
        issue.refresh_from_db()
        self.assertEqual(issue.status, "active")
        self.assertEqual(issue.resources.count(), 1)
        self.assertEqual(issue.mitigation.count(), 1)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "active")

    def test_every_closed_encounter_status_blocks_writes(self):
        issue = self.create_issue()
        for closed_status in COMPLETED_CHOICES:
            with self.subTest(status=closed_status):
                self.complete_encounter(closed_status)
                response = self.client.patch(
                    self.issue_url(issue), {"status": "inactive"}, format="json"
                )
                self.assertEqual(response.status_code, 403, response.data)
                response = self.append_mitigation(issue)
                self.assertEqual(response.status_code, 403, response.data)
                response = self.client.get(self.issue_url(issue))
                self.assertEqual(response.status_code, 200, response.data)
        issue.refresh_from_db()
        self.assertEqual(issue.status, "active")
        self.assertFalse(issue.mitigation.exists())

    # Resources

    def test_attach_and_resolve_medication_request(self):
        issue = self.create_issue()
        medication_request = baker.make(
            MedicationRequest,
            patient=self.patient,
            encounter=self.encounter,
            do_not_perform=False,
            requester=None,
            requested_product=None,
            prescription=None,
        )
        response = self.attach(
            issue, medication_request, resource_type="medication_request"
        )
        self.assertEqual(response.status_code, 200, response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        response = self.client.get(
            self.resource_url(issue, attachment, action="resolve")
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["resource_type"], "medication_request")
        self.assertEqual(
            response.data["resource"]["id"], str(medication_request.external_id)
        )

        other_patient = self.create_patient()
        other_request = baker.make(
            MedicationRequest,
            patient=other_patient,
            encounter=self.create_other_encounter(patient=other_patient),
            do_not_perform=False,
            requester=None,
            requested_product=None,
            prescription=None,
        )
        response = self.attach(issue, other_request, resource_type="medication_request")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(issue.resources.count(), 1)

    def test_attach_and_resolve_resource(self):
        issue = self.create_issue()
        condition = self.create_condition()
        response = self.attach(issue, condition, metadata={"label": "Evidence"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("attachment_type", response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        self.assertEqual(attachment.metadata, {"label": "Evidence"})
        self.assertEqual(attachment.resource_id, condition.external_id)
        response = self.client.get(self.resource_url(issue))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        self.assertNotIn("attachment_type", response.data["results"][0])
        response = self.client.get(
            self.resource_url(issue, attachment, action="resolve")
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["resource_type"], "condition")
        self.assertEqual(response.data["resource"]["id"], str(condition.external_id))

    def test_issue_accepts_resources_from_any_encounter_of_the_patient(self):
        issue = self.create_issue()
        other_facility = self.create_facility(user=self.facility_admin)
        for condition in (
            self.create_condition(),
            self.create_condition(encounter=None),
            self.create_condition(encounter=self.create_other_encounter()),
            self.create_condition(
                encounter=self.create_other_encounter(facility=other_facility)
            ),
        ):
            with self.subTest(encounter=condition.encounter_id):
                response = self.attach(issue, condition)
                self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(issue.resources.count(), 4)

    def test_attachment_rejects_wrong_patient_missing_and_deleted_resources(self):
        issue = self.create_issue()
        other_patient = self.create_patient()
        other_encounter = self.create_other_encounter(patient=other_patient)
        wrong_patient = self.create_condition(patient=other_patient, encounter=None)
        wrong_patient_encounter = self.create_condition(
            patient=other_patient, encounter=other_encounter
        )
        deleted = self.create_condition(deleted=True)
        for resource, expected in (
            (wrong_patient, 400),
            (wrong_patient_encounter, 400),
            (deleted, 404),
        ):
            with self.subTest(resource=resource.external_id):
                response = self.attach(issue, resource)
                self.assertEqual(response.status_code, expected, response.data)
        response = self.client.post(
            self.resource_url(issue),
            {"resource_type": "condition", "resource_id": str(uuid4())},
            format="json",
        )
        self.assertEqual(response.status_code, 404, response.data)
        self.assertFalse(DetectedIssueResource.objects.exists())

    def test_attachment_requires_source_read_permission(self):
        issue = self.create_issue()
        self.grant(WRITE, user=self.outsider)
        self.client.force_authenticate(user=self.outsider)
        for condition in (
            self.create_condition(),
            self.create_condition(encounter=None),
        ):
            with self.subTest(encounter=condition.encounter_id):
                response = self.attach(issue, condition)
                self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(DetectedIssueResource.objects.exists())

    def test_attachment_rejects_unsupported_types_and_invalid_references(self):
        issue = self.create_issue()
        for payload in (
            {"resource_type": "medication_dispense", "resource_id": str(uuid4())},
            {"resource_type": "condition", "resource_id": "invalid"},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.resource_url(issue), payload, format="json"
                )
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(DetectedIssueResource.objects.exists())

    def test_resources_can_be_filtered_by_resource_type(self):
        issue = self.create_issue()
        condition = self.create_condition()
        response = self.attach(issue, condition)
        self.assertEqual(response.status_code, 200, response.data)
        response = self.attach(
            issue,
            self.create_file(),
            resource_type="file_upload",
        )
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.get(
            self.resource_url(issue),
            {"resource_type": "condition"},
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["resource_id"], str(condition.external_id)
        )

    def test_resolve_requires_current_source_access(self):
        issue = self.create_issue()
        condition = self.create_condition()
        response = self.attach(issue, condition)
        self.assertEqual(response.status_code, 200, response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        self.grant(READ, user=self.outsider)
        self.client.force_authenticate(user=self.outsider)
        response = self.client.get(self.resource_url(issue, attachment))
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.get(
            self.resource_url(issue, attachment, action="resolve")
        )
        self.assertEqual(response.status_code, 403, response.data)

    def test_resolve_revalidates_patient_scope(self):
        issue = self.create_issue()
        condition = self.create_condition()
        response = self.attach(issue, condition)
        self.assertEqual(response.status_code, 200, response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        # Moving the source to another encounter of the same patient is fine.
        condition.encounter = self.create_other_encounter()
        condition.save(update_fields=["encounter"])
        url = self.resource_url(issue, attachment, action="resolve")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.data)
        # Moving it to another patient is not.
        other_patient = self.create_patient()
        condition.patient = other_patient
        condition.encounter = self.create_other_encounter(patient=other_patient)
        condition.save(update_fields=["patient", "encounter"])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400, response.data)

    def test_duplicate_is_rejected_but_removed_resource_can_be_reattached(self):
        issue = self.create_issue()
        condition = self.create_condition()
        response = self.attach(issue, condition)
        self.assertEqual(response.status_code, 200, response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        response = self.attach(issue, condition)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(DetectedIssueResource.objects.count(), 1)
        response = self.client.delete(self.resource_url(issue, attachment))
        self.assertEqual(response.status_code, 204, response.data)
        self.assertTrue(Condition.objects.filter(pk=condition.pk).exists())
        response = self.attach(issue, condition)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(DetectedIssueResource.objects.count(), 1)

    def test_attachment_is_immutable_and_scoped_to_parent(self):
        issue = self.create_issue()
        other_issue = self.create_issue()
        response = self.attach(issue, self.create_condition())
        self.assertEqual(response.status_code, 200, response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        for method in (self.client.put, self.client.patch):
            response = method(
                self.resource_url(issue, attachment),
                {"metadata": {"label": "Changed"}},
                format="json",
            )
            self.assertEqual(response.status_code, 405, response.data)
        for response in (
            self.client.get(self.resource_url(other_issue, attachment)),
            self.client.delete(self.resource_url(other_issue, attachment)),
            self.client.get(
                self.resource_url(other_issue, attachment, action="resolve")
            ),
        ):
            self.assertEqual(response.status_code, 404, response.data)
        attachment.refresh_from_db()
        self.assertEqual(attachment.metadata, {})
        self.assertFalse(attachment.deleted)

    # Files

    def test_patient_encounter_and_consent_files_of_the_patient_are_allowed(self):
        issue = self.create_issue()
        other_facility = self.create_facility(user=self.facility_admin)
        consent = baker.make(Consent, encounter=self.encounter)
        files = {
            "patient": self.create_file(),
            "issue encounter": self.create_file(
                file_type="encounter", associating_id=str(self.encounter.external_id)
            ),
            "other encounter": self.create_file(
                file_type="encounter",
                associating_id=str(
                    self.create_other_encounter(facility=other_facility).external_id
                ),
            ),
            "consent": self.create_file(
                file_type="consent", associating_id=str(consent.external_id)
            ),
        }
        for name, file in files.items():
            with self.subTest(file=name):
                response = self.attach(issue, file, resource_type="file_upload")
                self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(issue.resources.count(), len(files))

    def test_files_of_another_patient_are_rejected(self):
        issue = self.create_issue()
        other_patient = self.create_patient()
        other_encounter = self.create_other_encounter(patient=other_patient)
        consent = baker.make(Consent, encounter=other_encounter)
        for overrides in (
            {"associating_id": str(other_patient.external_id)},
            {
                "file_type": "encounter",
                "associating_id": str(other_encounter.external_id),
            },
            {"file_type": "consent", "associating_id": str(consent.external_id)},
        ):
            with self.subTest(overrides=overrides):
                response = self.attach(
                    issue, self.create_file(**overrides), resource_type="file_upload"
                )
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(DetectedIssueResource.objects.exists())

    def test_unavailable_or_invalid_files_are_rejected(self):
        issue = self.create_issue()
        for overrides in (
            {"upload_completed": False},
            {"is_archived": True},
            {"associating_id": "invalid"},
        ):
            with self.subTest(overrides=overrides):
                response = self.attach(
                    issue, self.create_file(**overrides), resource_type="file_upload"
                )
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(DetectedIssueResource.objects.exists())

    def test_file_resolve_revalidates_availability(self):
        issue = self.create_issue()
        file = self.create_file()
        response = self.attach(issue, file, resource_type="file_upload")
        self.assertEqual(response.status_code, 200, response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        file.is_archived = True
        file.save(update_fields=["is_archived"])
        response = self.client.get(
            self.resource_url(issue, attachment, action="resolve")
        )
        self.assertEqual(response.status_code, 400, response.data)

    def test_referral_file_must_belong_to_the_issue_patient(self):
        issue = self.create_issue()
        self.grant(ReferralPermissions.can_read_referral.name)
        availability = baker.make(
            ReferralAvailability, entity_type="external", status="active"
        )
        referral = baker.make(
            Referral,
            patient=self.patient,
            encounter=self.encounter,
            availability=availability,
        )
        file = self.create_file(
            file_type="referral", associating_id=str(referral.external_id)
        )
        response = self.attach(issue, file, resource_type="file_upload")
        self.assertEqual(response.status_code, 200, response.data)
        attachment = DetectedIssueResource.objects.get(external_id=response.data["id"])
        other_patient = self.create_patient()
        referral.patient = other_patient
        referral.encounter = self.create_other_encounter(patient=other_patient)
        referral.save(update_fields=["patient", "encounter"])
        response = self.client.get(
            self.resource_url(issue, attachment, action="resolve")
        )
        self.assertEqual(response.status_code, 400, response.data)
        another_file = self.create_file(
            file_type="referral", associating_id=str(referral.external_id)
        )
        response = self.attach(issue, another_file, resource_type="file_upload")
        self.assertEqual(response.status_code, 400, response.data)

    # Mitigations

    def test_append_mitigations_preserves_content_and_assigns_audit_users(self):
        issue = self.create_issue()
        first_note = "Review medication.\n\nDiscussed with patient."
        first = self.append_mitigation(issue, first_note)
        self.assertEqual(first.status_code, 200, first.data)
        second = self.append_mitigation(issue, "Repeat blood test")
        self.assertEqual(second.status_code, 200, second.data)
        self.assertNotEqual(first.data["id"], second.data["id"])
        mitigation = DetectedIssueMitigation.objects.get(external_id=first.data["id"])
        self.assertEqual(mitigation.detected_issue, issue)
        self.assertEqual(mitigation.note, first_note)
        self.assertEqual(mitigation.status, "active")
        self.assertEqual(mitigation.created_by, self.user)
        self.assertEqual(mitigation.updated_by, self.user)
        self.assertIsNone(mitigation.entered_in_error_by)
        self.assertIsNone(mitigation.entered_in_error_at)
        response = self.client.get(self.mitigation_url(issue))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 2)
        self.assertCountEqual(
            [entry["id"] for entry in response.data["results"]],
            [first.data["id"], second.data["id"]],
        )
        response = self.client.get(self.mitigation_url(issue, mitigation))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["note"], first_note)
        response = self.client.get(self.issue_url(issue))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["mitigation"]), 2)

    def test_mitigation_creation_rejects_empty_or_forged_record_fields(self):
        issue = self.create_issue()
        for payload in (
            {},
            {"note": ""},
            {"note": "   "},
            {"note": None},
            {"note": {"action": "Review medication"}},
            {"data": {"action": "Review medication"}},
            {"note": "Review medication", "status": "entered_in_error"},
            {"note": "Review medication", "id": str(uuid4())},
            {"note": "Review medication", "detected_issue": str(uuid4())},
            {
                "note": "Review medication",
                "created_by": str(self.outsider.external_id),
            },
            {
                "note": "Review medication",
                "entered_in_error_by": str(self.outsider.external_id),
            },
            {
                "note": "Review medication",
                "entered_in_error_at": "2026-01-01T00:00:00Z",
            },
        ):
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.mitigation_url(issue), payload, format="json"
                )
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(DetectedIssueMitigation.objects.exists())

    def test_mitigation_content_cannot_be_updated_or_deleted(self):
        issue = self.create_issue()
        created = self.append_mitigation(issue)
        self.assertEqual(created.status_code, 200, created.data)
        mitigation = DetectedIssueMitigation.objects.get(external_id=created.data["id"])
        for method in (self.client.put, self.client.patch):
            response = method(
                self.mitigation_url(issue, mitigation),
                {"note": "Overwrite action", "status": "entered_in_error"},
                format="json",
            )
            self.assertEqual(response.status_code, 400, response.data)
        response = self.client.delete(self.mitigation_url(issue, mitigation))
        self.assertEqual(response.status_code, 405, response.data)
        mitigation.refresh_from_db()
        self.assertFalse(mitigation.deleted)
        self.assertEqual(mitigation.note, "Review medication")
        self.assertEqual(mitigation.status, "active")

    def test_mark_mitigation_entered_in_error_preserves_original_entry(self):
        issue = self.create_issue()
        first = self.append_mitigation(issue)
        second = self.append_mitigation(issue, "Repeat blood test")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        mitigation = DetectedIssueMitigation.objects.get(external_id=first.data["id"])
        original_created_date = mitigation.created_date
        original_note = mitigation.note
        response = self.client.patch(
            self.mitigation_url(issue, mitigation),
            {"status": "entered_in_error"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["id"], first.data["id"])
        self.assertEqual(response.data["status"], "entered_in_error")
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.note, original_note)
        self.assertEqual(mitigation.created_by, self.user)
        self.assertEqual(mitigation.created_date, original_created_date)
        self.assertEqual(mitigation.updated_by, self.user)
        self.assertEqual(mitigation.entered_in_error_by, self.user)
        self.assertIsNotNone(mitigation.entered_in_error_at)
        self.assertFalse(mitigation.deleted)
        remaining = DetectedIssueMitigation.objects.get(external_id=second.data["id"])
        self.assertEqual(remaining.status, "active")
        response = self.client.get(self.mitigation_url(issue))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 2)
        entry = next(
            entry
            for entry in response.data["results"]
            if entry["id"] == first.data["id"]
        )
        self.assertEqual(entry["note"], original_note)
        self.assertEqual(entry["status"], "entered_in_error")
        response = self.client.get(self.issue_url(issue))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["mitigation"]), 2)

    def test_repeated_error_marking_preserves_original_actor_and_time(self):
        issue = self.create_issue()
        created = self.append_mitigation(issue)
        self.assertEqual(created.status_code, 200, created.data)
        mitigation = DetectedIssueMitigation.objects.get(external_id=created.data["id"])
        url = self.mitigation_url(issue, mitigation)
        response = self.client.patch(url, {"status": "entered_in_error"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        mitigation.refresh_from_db()
        original_time = mitigation.entered_in_error_at
        original_modified_date = mitigation.modified_date
        self.grant(READ, WRITE, user=self.outsider)
        self.client.force_authenticate(user=self.outsider)
        response = self.client.patch(url, {"status": "entered_in_error"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.entered_in_error_by, self.user)
        self.assertEqual(mitigation.updated_by, self.user)
        self.assertEqual(mitigation.entered_in_error_at, original_time)
        self.assertEqual(mitigation.modified_date, original_modified_date)

    def test_mitigation_can_be_marked_entered_in_error_with_put(self):
        issue = self.create_issue()
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue,
            note="Review medication",
            created_by=self.user,
        )
        response = self.client.put(
            self.mitigation_url(issue, mitigation),
            {"status": "entered_in_error"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "entered_in_error")
        self.assertEqual(mitigation.note, "Review medication")
        self.assertEqual(mitigation.entered_in_error_by, self.user)

    def test_mitigation_update_rejects_other_statuses_and_forged_audit(self):
        issue = self.create_issue()
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue, note="Review medication"
        )
        url = self.mitigation_url(issue, mitigation)
        for payload in (
            {},
            {"status": "active"},
            {"status": "inactive"},
            {"status": None},
            {
                "status": "entered_in_error",
                "note": "Overwrite action",
            },
            {
                "status": "entered_in_error",
                "detected_issue": str(uuid4()),
            },
            {
                "status": "entered_in_error",
                "entered_in_error_by": str(self.outsider.external_id),
            },
            {
                "status": "entered_in_error",
                "entered_in_error_at": "2026-01-01T00:00:00Z",
            },
        ):
            with self.subTest(payload=payload):
                response = self.client.patch(url, payload, format="json")
                self.assertEqual(response.status_code, 400, response.data)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "active")
        self.assertEqual(mitigation.note, "Review medication")
        self.assertIsNone(mitigation.entered_in_error_by)
        self.assertIsNone(mitigation.entered_in_error_at)
        response = self.client.patch(url, {"status": "entered_in_error"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.patch(url, {"status": "active"}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "entered_in_error")

    def test_write_only_user_can_mark_mitigation_entered_in_error(self):
        issue = self.create_issue()
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue,
            note="Review medication",
            created_by=self.user,
        )
        self.grant(WRITE, user=self.outsider)
        self.client.force_authenticate(user=self.outsider)
        response = self.client.patch(
            self.mitigation_url(issue, mitigation),
            {"status": "entered_in_error"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.entered_in_error_by, self.outsider)
        self.assertEqual(mitigation.created_by, self.user)

    def test_read_only_user_can_view_mitigations_but_cannot_append_or_mark_error(self):
        issue = self.create_issue()
        created = self.append_mitigation(issue)
        self.assertEqual(created.status_code, 200, created.data)
        mitigation = DetectedIssueMitigation.objects.get(external_id=created.data["id"])
        self.grant(READ, user=self.outsider)
        self.client.force_authenticate(user=self.outsider)
        for url in (self.mitigation_url(issue), self.mitigation_url(issue, mitigation)):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, response.data)
        for response in (
            self.append_mitigation(issue),
            self.client.patch(
                self.mitigation_url(issue, mitigation),
                {"status": "entered_in_error"},
                format="json",
            ),
        ):
            self.assertEqual(response.status_code, 403, response.data)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "active")
        self.assertEqual(issue.mitigation.count(), 1)

    def test_mitigations_are_scoped_to_their_issue_and_patient(self):
        issue = self.create_issue()
        other_issue = self.create_issue()
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue, note="Review medication"
        )
        other_patient = self.create_patient()
        for url in (
            self.mitigation_url(other_issue, mitigation),
            self.mitigation_url(issue, mitigation, patient=other_patient),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404, response.data)
        for url in (
            self.mitigation_url(other_issue, mitigation),
            self.mitigation_url(issue, mitigation, patient=other_patient),
        ):
            response = self.client.patch(
                url, {"status": "entered_in_error"}, format="json"
            )
            self.assertEqual(response.status_code, 404, response.data)
        response = self.client.post(
            self.mitigation_url(issue, patient=other_patient),
            {"note": "Review medication"},
            format="json",
        )
        self.assertEqual(response.status_code, 404, response.data)
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.status, "active")

    def test_stale_issue_save_cannot_erase_appended_mitigations(self):
        issue = self.create_issue()
        stale_issue = DetectedIssue.objects.get(pk=issue.pk)
        response = self.append_mitigation(issue)
        self.assertEqual(response.status_code, 200, response.data)
        mitigation = DetectedIssueMitigation.objects.get(
            external_id=response.data["id"]
        )
        stale_issue.status = "inactive"
        stale_issue.save()
        mitigation.refresh_from_db()
        self.assertEqual(mitigation.note, "Review medication")
        self.assertEqual(issue.mitigation.count(), 1)

    def test_deleted_issue_hides_mitigation_history_and_rejects_new_entries(self):
        issue = self.create_issue()
        mitigation = DetectedIssueMitigation.objects.create(
            detected_issue=issue, note="Review medication"
        )
        response = self.client.delete(self.issue_url(issue))
        self.assertEqual(response.status_code, 204, response.data)
        for response in (
            self.client.get(self.mitigation_url(issue)),
            self.client.get(self.mitigation_url(issue, mitigation)),
            self.append_mitigation(issue),
            self.client.patch(
                self.mitigation_url(issue, mitigation),
                {"status": "entered_in_error"},
                format="json",
            ),
        ):
            self.assertEqual(response.status_code, 404, response.data)
        self.assertTrue(
            DetectedIssueMitigation.objects.filter(pk=mitigation.pk).exists()
        )
