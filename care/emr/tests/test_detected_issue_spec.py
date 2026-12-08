from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch
from uuid import uuid4

from django.test import SimpleTestCase
from pydantic import ValidationError as PydanticValidationError
from rest_framework.exceptions import ValidationError

from care.emr.api.viewsets.detected_issue import (
    DetectedIssueMitigationViewSet,
    DetectedIssueResourceViewSet,
)
from care.emr.models.condition import Condition
from care.emr.models.consent import Consent
from care.emr.models.detected_issue import DetectedIssue, DetectedIssueMitigation
from care.emr.models.encounter import Encounter
from care.emr.models.file_upload import FileUpload
from care.emr.models.patient import Patient
from care.emr.models.scheduling.booking import TokenBooking
from care.emr.models.service_request import ServiceRequest
from care.emr.models.specimen import Specimen
from care.emr.resources.detected_issue.constants import DetectedIssueCategoryOptions
from care.emr.resources.detected_issue.spec import (
    DETECTED_ISSUE_DETAIL_MAX_LENGTH,
    DetectedIssueCreateSpec,
    DetectedIssueListSpec,
    DetectedIssueMitigationCreateSpec,
    DetectedIssueMitigationReadSpec,
    DetectedIssueMitigationUpdateSpec,
    DetectedIssueResolvedResourceSpec,
    DetectedIssueResourceCreateSpec,
    DetectedIssueResourceReadSpec,
    DetectedIssueRetrieveSpec,
    DetectedIssueUpdateSpec,
)
from care.users.models import User


class DetectedIssueSpecTests(SimpleTestCase):
    def setUp(self):
        self.fields = {"status": "active", "category": "DRG", "severity": "high"}
        self.encounter_external_id = uuid4()
        self.payload = {**self.fields, "encounter": str(self.encounter_external_id)}
        self.encounter = Encounter(id=7, patient_id=1)
        self.encounter_lookup = self.enterContext(
            patch(
                "care.emr.resources.detected_issue.spec.get_object_or_404",
                return_value=self.encounter,
            )
        )

    def test_create_deserializes_valid_issue_and_resolves_its_encounter(self):
        spec = DetectedIssueCreateSpec.model_validate(self.payload)
        issue = spec.de_serialize()
        self.assertEqual(issue.status, "active")
        self.assertEqual(issue.category, "DRG")
        self.assertEqual(issue.severity, "high")
        self.assertEqual(issue.encounter, self.encounter)
        self.encounter_lookup.assert_called_once_with(
            Encounter, external_id=self.encounter_external_id
        )

    def test_create_rejects_missing_or_invalid_encounter(self):
        for encounter in (None, "", "invalid", 1):
            with (
                self.subTest(encounter=encounter),
                self.assertRaises(PydanticValidationError),
            ):
                DetectedIssueCreateSpec.model_validate(
                    {**self.fields, "encounter": encounter}
                )

    def test_update_cannot_move_issue_to_another_encounter(self):
        self.assertNotIn("encounter", DetectedIssueUpdateSpec.model_fields)
        issue = DetectedIssue(**self.fields, encounter=self.encounter)
        DetectedIssueUpdateSpec.model_validate(
            {"encounter": str(uuid4()), "status": "inactive"}
        ).de_serialize(obj=issue)
        self.assertEqual(issue.encounter, self.encounter)
        self.encounter_lookup.assert_not_called()

    def test_create_requires_encounter_and_classification_fields(self):
        for field in ("status", "category", "severity", "encounter"):
            with self.subTest(field=field):
                payload = {
                    key: value for key, value in self.payload.items() if key != field
                }
                with self.assertRaises(PydanticValidationError):
                    DetectedIssueCreateSpec.model_validate(payload)

    def test_create_resources_are_optional_and_use_independent_defaults(self):
        first = DetectedIssueCreateSpec.model_validate(self.payload)
        second = DetectedIssueCreateSpec.model_validate(self.payload)
        self.assertEqual(first.resources, [])
        first.resources.append(
            DetectedIssueResourceCreateSpec(
                resource_type="condition", resource_id=uuid4()
            )
        )
        self.assertEqual(second.resources, [])
        explicit_empty = DetectedIssueCreateSpec.model_validate(
            {**self.payload, "resources": []}
        )
        self.assertEqual(explicit_empty.resources, [])

    def test_create_resources_keep_typed_attachments_out_of_parent_metadata(self):
        resource_id = uuid4()
        payload = {
            **self.payload,
            "resources": [
                {
                    "resource_type": "condition",
                    "resource_id": str(resource_id),
                    "metadata": {"label": "Clinical evidence"},
                },
                {"resource_type": "file_upload", "resource_id": str(uuid4())},
            ],
        }
        spec = DetectedIssueCreateSpec.model_validate(payload)
        issue = spec.de_serialize()
        resources = issue._initial_resources  # noqa: SLF001
        self.assertEqual(len(resources), 2)
        self.assertIsInstance(resources[0], DetectedIssueResourceCreateSpec)
        self.assertEqual(resources[0].resource_id, resource_id)
        self.assertEqual(resources[0].resource_type, "condition")
        self.assertEqual(resources[0].metadata, {"label": "Clinical evidence"})
        self.assertEqual(resources[1].metadata, {})
        self.assertNotIn("resources", issue.__dict__)
        self.assertNotIn("resources", issue.meta)

    def test_create_rejects_invalid_resource_lists_and_references(self):
        valid = {"resource_type": "condition", "resource_id": str(uuid4())}
        for resources in (
            None,
            {},
            "condition",
            [None],
            [{}],
            [{"resource_type": "condition"}],
            [{"resource_id": str(uuid4())}],
            [{**valid, "resource_type": "unsupported"}],
            [{**valid, "resource_id": "invalid"}],
            [{**valid, "metadata": []}],
        ):
            with (
                self.subTest(resources=resources),
                self.assertRaises(PydanticValidationError),
            ):
                DetectedIssueCreateSpec.model_validate(
                    {**self.payload, "resources": resources}
                )

    def test_create_and_update_reject_invalid_field_values(self):
        invalid_fields = (
            {"status": "unknown"},
            {"status": None},
            {"severity": "critical"},
            {"severity": None},
            {"category": None},
            {"category": " "},
            {"category": "clinical"},
            {"category": "drg"},
            {"category": " DRG "},
            {"category": "_InteractionDetectedIssueCode"},
            {"category": 1},
        )
        for fields in invalid_fields:
            with self.subTest(fields=fields):
                with self.assertRaises(PydanticValidationError):
                    DetectedIssueCreateSpec.model_validate({**self.payload, **fields})
                with self.assertRaises(PydanticValidationError):
                    DetectedIssueUpdateSpec.model_validate(fields)

    def test_category_accepts_every_valueset_code_within_the_column_limit(self):
        max_length = DetectedIssue._meta.get_field("category").max_length  # noqa: SLF001
        for category in DetectedIssueCategoryOptions:
            self.assertLessEqual(len(category.value), max_length)
            for spec_class, payload in (
                (DetectedIssueCreateSpec, self.payload),
                (DetectedIssueUpdateSpec, {}),
            ):
                with self.subTest(category=category.value, spec=spec_class.__name__):
                    spec = spec_class.model_validate(
                        {**payload, "category": category.value}
                    )
                    self.assertEqual(spec.category, category)

    def test_sparse_updates_preserve_omitted_values(self):
        issue = DetectedIssue(**self.fields)
        spec = DetectedIssueUpdateSpec.model_validate({"status": "inactive"})
        spec.de_serialize(obj=issue)
        self.assertEqual(issue.status, "inactive")
        self.assertEqual(issue.category, "DRG")
        self.assertEqual(issue.severity, "high")

    def test_detail_is_optional_trimmed_and_bounded(self):
        spec = DetectedIssueCreateSpec.model_validate(self.payload)
        self.assertIsNone(spec.detail)
        self.assertIsNone(spec.de_serialize().detail)
        spec = DetectedIssueCreateSpec.model_validate(
            {**self.payload, "detail": "  Warfarin with aspirin\nraises bleeding risk  "}
        )
        self.assertEqual(
            spec.de_serialize().detail, "Warfarin with aspirin\nraises bleeding risk"
        )
        for detail in ("", "   ", "x" * (DETECTED_ISSUE_DETAIL_MAX_LENGTH + 1), 1):
            with self.subTest(detail=detail):
                with self.assertRaises(PydanticValidationError):
                    DetectedIssueCreateSpec.model_validate(
                        {**self.payload, "detail": detail}
                    )
                with self.assertRaises(PydanticValidationError):
                    DetectedIssueUpdateSpec.model_validate({"detail": detail})

    def test_update_changes_clears_or_keeps_detail(self):
        issue = DetectedIssue(**self.fields, detail="Original detail")
        DetectedIssueUpdateSpec.model_validate({"status": "inactive"}).de_serialize(
            obj=issue
        )
        self.assertEqual(issue.detail, "Original detail")
        DetectedIssueUpdateSpec.model_validate({"detail": "New detail"}).de_serialize(
            obj=issue
        )
        self.assertEqual(issue.detail, "New detail")
        DetectedIssueUpdateSpec.model_validate({"detail": None}).de_serialize(
            obj=issue
        )
        self.assertIsNone(issue.detail)

    def test_issue_create_and_update_ignore_inline_mitigation_changes(self):
        for field in ("mitigation", "mitigations"):
            for value in ({}, [], {"note": "Replace mitigation"}, None):
                for spec_class, payload in (
                    (DetectedIssueCreateSpec, self.payload),
                    (DetectedIssueUpdateSpec, {}),
                ):
                    with self.subTest(
                        field=field, value=value, spec=spec_class.__name__
                    ):
                        spec = spec_class.model_validate({**payload, field: value})
                        self.assertNotIn(field, spec.model_dump())
                        issue = spec.de_serialize()
                        self.assertNotIn(field, issue.__dict__)

    def test_create_ignores_client_patient_creator_and_external_id(self):
        external_id = uuid4()
        spec = DetectedIssueCreateSpec.model_validate(
            {
                **self.payload,
                "patient": str(uuid4()),
                "created_by": str(uuid4()),
                "id": str(external_id),
                "external_id": str(external_id),
            }
        )
        issue = spec.de_serialize()
        self.assertIsNone(issue.patient_id)
        self.assertIsNone(issue.created_by_id)
        self.assertNotEqual(issue.external_id, external_id)

    def test_update_cannot_deserialize_immutable_scope_or_audit_fields(self):
        issue = DetectedIssue(
            **self.fields,
            patient_id=1,
            encounter_id=2,
            created_by_id=4,
            updated_by_id=5,
        )
        external_id = issue.external_id
        spec = DetectedIssueUpdateSpec.model_validate(
            {
                "patient": str(uuid4()),
                "encounter": str(uuid4()),
                "created_by": str(uuid4()),
                "updated_by": str(uuid4()),
                "id": str(uuid4()),
                "external_id": str(uuid4()),
                "status": "inactive",
            }
        )
        spec.de_serialize(obj=issue)
        self.assertEqual(issue.status, "inactive")
        self.assertEqual(issue.patient_id, 1)
        self.assertEqual(issue.encounter_id, 2)
        self.assertEqual(issue.created_by_id, 4)
        self.assertEqual(issue.updated_by_id, 5)
        self.assertEqual(issue.external_id, external_id)

    def test_mitigation_create_deserializes_only_content(self):
        payload = {"note": "Review medication"}
        spec = DetectedIssueMitigationCreateSpec.model_validate(payload)
        mitigation = spec.de_serialize()
        self.assertEqual(mitigation.note, "Review medication")
        self.assertEqual(mitigation.status, "active")
        self.assertIsNone(mitigation.entered_in_error_by_id)
        self.assertIsNone(mitigation.entered_in_error_at)
        self.assertIsNone(mitigation.detected_issue_id)

    def test_mitigation_create_requires_nonempty_note(self):
        for payload in (
            {},
            {"note": ""},
            {"note": " \n\t "},
            {"note": None},
            {"note": 1},
            {"note": ["Review"]},
            {"note": {"action": "Review"}},
            {"data": {"action": "Review"}},
            {"note": "Review", "data": {"action": "Review"}},
        ):
            with (
                self.subTest(payload=payload),
                self.assertRaises(PydanticValidationError),
            ):
                DetectedIssueMitigationCreateSpec.model_validate(payload)

    def test_mitigation_create_rejects_status_scope_and_audit_overrides(self):
        payload = {"note": "Review medication"}
        for field, value in (
            ("id", str(uuid4())),
            ("external_id", str(uuid4())),
            ("status", "entered_in_error"),
            ("detected_issue", str(uuid4())),
            ("created_by", str(uuid4())),
            ("updated_by", str(uuid4())),
            ("entered_in_error_by", str(uuid4())),
            ("entered_in_error_at", "2026-11-30T12:00:00Z"),
        ):
            with self.subTest(field=field), self.assertRaises(PydanticValidationError):
                DetectedIssueMitigationCreateSpec.model_validate(
                    {**payload, field: value}
                )

    def test_mitigation_note_is_trimmed_and_keeps_inner_lines(self):
        spec = DetectedIssueMitigationCreateSpec.model_validate(
            {"note": "\n  Stopped warfarin.\n\nRecheck INR in 3 days.  \n"}
        )
        self.assertEqual(spec.note, "Stopped warfarin.\n\nRecheck INR in 3 days.")

    def test_mitigation_update_accepts_only_entered_in_error_status(self):
        spec = DetectedIssueMitigationUpdateSpec.model_validate(
            {"status": "entered_in_error"}
        )
        self.assertEqual(spec.model_dump(), {"status": "entered_in_error"})

    def test_mitigation_update_requires_entered_in_error_status(self):
        for payload in (
            {},
            {"status": "active"},
            {"status": "inactive"},
            {"status": "unknown"},
            {"status": None},
        ):
            with (
                self.subTest(payload=payload),
                self.assertRaises(PydanticValidationError),
            ):
                DetectedIssueMitigationUpdateSpec.model_validate(payload)

    def test_mitigation_update_rejects_content_scope_and_audit_changes(self):
        for field, value in (
            ("note", "Replace mitigation"),
            ("note", ""),
            ("detected_issue", str(uuid4())),
            ("created_by", str(uuid4())),
            ("updated_by", str(uuid4())),
            ("entered_in_error_by", str(uuid4())),
            ("entered_in_error_at", "2026-11-30T12:00:00Z"),
        ):
            with (
                self.subTest(field=field, value=value),
                self.assertRaises(PydanticValidationError),
            ):
                DetectedIssueMitigationUpdateSpec.model_validate(
                    {"status": "entered_in_error", field: value}
                )

    def test_attachment_spec_restricts_resource_types_and_identifiers(self):
        valid = {"resource_type": "condition", "resource_id": str(uuid4())}
        for fields in (
            {"resource_type": "medication_dispense"},
            {"resource_id": "invalid"},
            {"resource_id": None},
            {"metadata": []},
        ):
            with (
                self.subTest(fields=fields),
                self.assertRaises(PydanticValidationError),
            ):
                DetectedIssueResourceCreateSpec.model_validate({**valid, **fields})
        spec = DetectedIssueResourceCreateSpec.model_validate(valid)
        attachment = spec.de_serialize()
        self.assertEqual(attachment.resource_type, "condition")
        self.assertEqual(str(attachment.resource_id), valid["resource_id"])
        self.assertEqual(attachment.metadata, {})
        for spec_class in (
            DetectedIssueResourceCreateSpec,
            DetectedIssueResourceReadSpec,
        ):
            with self.subTest(spec=spec_class.__name__):
                self.assertNotIn(
                    "attachment_type", spec_class.model_json_schema()["properties"]
                )

    def test_all_public_specs_generate_json_schema(self):
        for spec_class in (
            DetectedIssueCreateSpec,
            DetectedIssueUpdateSpec,
            DetectedIssueListSpec,
            DetectedIssueMitigationCreateSpec,
            DetectedIssueMitigationReadSpec,
            DetectedIssueMitigationUpdateSpec,
            DetectedIssueRetrieveSpec,
            DetectedIssueResourceCreateSpec,
            DetectedIssueResourceReadSpec,
            DetectedIssueResolvedResourceSpec,
        ):
            with self.subTest(spec=spec_class.__name__):
                schema = spec_class.model_json_schema()
                self.assertEqual(schema["type"], "object")
                self.assertTrue(schema["properties"])
        create_schema = DetectedIssueCreateSpec.model_json_schema()
        self.assertCountEqual(
            create_schema["required"], ["status", "category", "severity", "encounter"]
        )
        update_schema = DetectedIssueUpdateSpec.model_json_schema()
        self.assertNotIn("required", update_schema)
        self.assertNotIn("mitigation", create_schema["properties"])
        self.assertNotIn("mitigation", update_schema["properties"])
        list_properties = DetectedIssueListSpec.model_json_schema()["properties"]
        for field in ("mitigation", "resources", "author"):
            self.assertNotIn(field, list_properties)
        self.assertNotIn("author", DetectedIssueRetrieveSpec.model_fields)
        self.assertNotIn("author", [field.name for field in DetectedIssue._meta.fields])  # noqa: SLF001
        retrieve_schema = DetectedIssueRetrieveSpec.model_json_schema()
        self.assertEqual(retrieve_schema["properties"]["mitigation"]["type"], "array")
        mitigation_update_schema = DetectedIssueMitigationUpdateSpec.model_json_schema()
        self.assertEqual(mitigation_update_schema["required"], ["status"])
        self.assertFalse(mitigation_update_schema["additionalProperties"])
        self.assertEqual(
            mitigation_update_schema["properties"]["status"]["const"],
            "entered_in_error",
        )
        self.assertNotIn("note", mitigation_update_schema["properties"])
        mitigation_create_schema = DetectedIssueMitigationCreateSpec.model_json_schema()
        self.assertEqual(mitigation_create_schema["required"], ["note"])
        self.assertEqual(
            mitigation_create_schema["properties"]["note"]["type"], "string"
        )

    def test_only_create_and_retrieve_schemas_expose_resources(self):
        create_schema = DetectedIssueCreateSpec.model_json_schema()
        resources = create_schema["properties"]["resources"]
        self.assertEqual(resources["type"], "array")
        self.assertEqual(
            resources["items"]["$ref"], "#/$defs/DetectedIssueResourceCreateSpec"
        )
        self.assertNotIn("resources", create_schema["required"])
        retrieve_schema = DetectedIssueRetrieveSpec.model_json_schema()
        resources = retrieve_schema["properties"]["resources"]
        self.assertEqual(resources["type"], "array")
        self.assertEqual(
            resources["items"]["$ref"], "#/$defs/DetectedIssueResourceReadSpec"
        )
        for spec_class in (DetectedIssueListSpec, DetectedIssueUpdateSpec):
            with self.subTest(spec=spec_class.__name__):
                self.assertNotIn(
                    "resources", spec_class.model_json_schema()["properties"]
                )


class DetectedIssueMitigationUpdateTests(SimpleTestCase):
    def setUp(self):
        self.user = User(id=2)
        self.issue = DetectedIssue(patient_id=1)
        self.mitigation = DetectedIssueMitigation(
            detected_issue=self.issue,
            note="Review medication",
            created_by_id=1,
            updated_by_id=1,
        )
        self.request = SimpleNamespace(
            data={"status": "entered_in_error"}, user=self.user
        )
        self.view = DetectedIssueMitigationViewSet()
        self.view.request = self.request
        self.view.kwargs = {"external_id": self.mitigation.external_id}
        # detected_issue is a read-only property on the viewset
        self.enterContext(
            patch.object(
                DetectedIssueMitigationViewSet,
                "detected_issue",
                new_callable=PropertyMock,
                return_value=self.issue,
            )
        )
        self.authorize = self.enterContext(patch.object(self.view, "authorize_issue"))
        self.enterContext(patch.object(self.view, "get_queryset"))
        self.lookup = self.enterContext(
            patch(
                "care.emr.api.viewsets.detected_issue.get_object_or_404",
                return_value=self.mitigation,
            )
        )
        self.enterContext(
            patch(
                "care.emr.api.viewsets.detected_issue.transaction.atomic",
                return_value=nullcontext(),
            )
        )
        self.save = self.enterContext(patch.object(self.mitigation, "save"))
        self.enterContext(
            patch.object(
                self.view,
                "serialize_retrieve",
                side_effect=lambda instance: {
                    "status": instance.status,
                    "note": instance.note,
                },
            )
        )

    def test_update_preserves_content_and_records_server_error_audit(self):
        response = self.view.update(self.request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "entered_in_error")
        self.assertEqual(response.data["note"], "Review medication")
        self.assertEqual(self.mitigation.detected_issue, self.issue)
        self.assertEqual(self.mitigation.created_by_id, 1)
        self.assertEqual(self.mitigation.updated_by, self.user)
        self.assertEqual(self.mitigation.entered_in_error_by, self.user)
        self.assertIsNotNone(self.mitigation.entered_in_error_at)
        self.authorize.assert_called_once_with(self.issue, write=True)
        self.save.assert_called_once()
        self.assertNotIn("note", self.save.call_args.kwargs["update_fields"])

    def test_repeated_update_preserves_first_error_audit(self):
        self.view.update(self.request)
        original_time = self.mitigation.entered_in_error_at
        self.request.user = User(id=3)
        self.save.reset_mock()
        self.view.update(self.request)
        self.assertEqual(self.mitigation.entered_in_error_by, self.user)
        self.assertEqual(self.mitigation.updated_by, self.user)
        self.assertEqual(self.mitigation.entered_in_error_at, original_time)
        self.save.assert_not_called()

    def test_invalid_update_never_changes_stored_mitigation(self):
        self.request.data = {
            "status": "entered_in_error",
            "note": "Overwrite content",
        }
        with self.assertRaises(PydanticValidationError):
            self.view.update(self.request)
        self.assertEqual(self.mitigation.status, "active")
        self.assertEqual(self.mitigation.note, "Review medication")
        self.assertIsNone(self.mitigation.entered_in_error_by)
        self.lookup.assert_not_called()
        self.save.assert_not_called()


class DetectedIssueResourceScopeTests(SimpleTestCase):
    def setUp(self):
        self.patient = Patient(id=1)
        self.issue = DetectedIssue(patient=self.patient, encounter_id=2)
        self.view = DetectedIssueResourceViewSet()
        patient_property = patch.object(
            DetectedIssueResourceViewSet,
            "patient",
            new_callable=PropertyMock,
            return_value=self.patient,
        )
        patient_property.start()
        self.addCleanup(patient_property.stop)
        # detected_issue is a read-only property on the viewset
        self.enterContext(
            patch.object(
                DetectedIssueResourceViewSet,
                "detected_issue",
                new_callable=PropertyMock,
                return_value=self.issue,
            )
        )
        self.lookup = self.enterContext(
            patch("care.emr.api.viewsets.detected_issue.get_object_or_404")
        )

    def test_same_patient_resources_are_accepted_in_any_scope(self):
        for resource in (
            Condition(patient_id=1),
            Condition(patient_id=1, encounter_id=2),
            Condition(patient_id=1, encounter_id=3),
            TokenBooking(patient_id=1),
            TokenBooking(patient_id=1, associated_encounter_id=3),
            ServiceRequest(patient_id=1, encounter_id=3),
            Specimen(patient_id=1, service_request_id=4),
        ):
            with self.subTest(model=type(resource).__name__):
                self.view.validate_resource_scope(resource)
        self.lookup.assert_not_called()

    def test_another_patients_resource_is_rejected(self):
        for resource in (
            Condition(patient_id=3, encounter_id=2),
            TokenBooking(patient_id=3),
            ServiceRequest(patient_id=3, encounter_id=2),
            Specimen(patient_id=3, service_request_id=4),
        ):
            with (
                self.subTest(model=type(resource).__name__),
                self.assertRaisesMessage(ValidationError, "issue patient"),
            ):
                self.view.validate_resource_scope(resource)

    def test_encounter_and_consent_files_must_belong_to_the_patient(self):
        encounter = Encounter(id=5, patient_id=1)
        consent = Consent(encounter=encounter)
        for file_type, target in (("encounter", encounter), ("consent", consent)):
            with self.subTest(file_type=file_type):
                encounter.patient_id = 1
                self.lookup.return_value = target
                file = FileUpload(
                    file_type=file_type,
                    associating_id=str(uuid4()),
                    upload_completed=True,
                )
                self.view.validate_file(file)
                encounter.patient_id = 3
                with self.assertRaisesMessage(ValidationError, "not an available file"):
                    self.view.validate_file(file)

    def test_patient_files_must_be_available_and_belong_to_the_patient(self):
        valid = {
            "file_type": "patient",
            "associating_id": str(self.patient.external_id),
            "upload_completed": True,
        }
        self.view.validate_file(FileUpload(**valid))
        for overrides in (
            {"upload_completed": False},
            {"is_archived": True},
            {"associating_id": str(uuid4())},
            {"associating_id": "invalid"},
            {"file_type": "unsupported"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                self.view.validate_file(FileUpload(**{**valid, **overrides}))
