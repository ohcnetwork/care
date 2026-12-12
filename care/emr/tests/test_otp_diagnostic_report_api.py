import json
import os
from datetime import date
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from model_bakery import baker

from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.observation import Observation
from care.emr.resources.activity_definition.spec import (
    ActivityDefinitionCategoryOptions,
)
from care.emr.resources.diagnostic_report.spec import DiagnosticReportStatusChoices
from care.emr.resources.service_request.spec import (
    ServiceRequestIntentChoices,
    ServiceRequestPriorityChoices,
    ServiceRequestStatusChoices,
)
from care.emr.signals.patient.facility_name_identifier import (
    FacilityPatientNameIdentifierConfig,
)
from care.emr.signals.patient.name_identifier import NameIdentifierConfig
from care.emr.signals.patient.phone_number_identifier import (
    PhoneNumberIdentifierConfig,
)
from care.utils.tests.base import CareAPITestBase
from config.patient_otp_token import PatientToken


@override_settings(
    OTP_QUERYSET_ENABLED=True,
)
class OTPDiagnosticReportAPITestCase(CareAPITestBase):
    unrestricted_filters = (None, "", "  ", "[]")

    def setUp(self):
        NameIdentifierConfig.CACHED_CONFIG = {}
        PhoneNumberIdentifierConfig.CACHED_CONFIG = {}
        FacilityPatientNameIdentifierConfig.CACHED_CONFIG = {}
        env_patcher = mock.patch.dict(os.environ)
        env_patcher.start()
        self.ENV_KEY = "OTP_DIAGNOSTIC_REPORT_FILTERS"
        self.observation_env_key = "OTP_OBSERVATION_FILTERS"
        os.environ.pop(self.ENV_KEY, None)
        os.environ.pop(self.observation_env_key, None)
        self.addCleanup(env_patcher.stop)
        self.patient = self.create_patient(
            name="Test Patient",
            date_of_birth=date(1990, 1, 1),
            gender="male",
            phone_number="1234567890",
        )
        self.superuser = self.create_super_user()
        self.facility = self.create_facility(user=self.superuser)
        self.facility_organization = self.create_facility_organization(
            facility=self.facility
        )
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.service_request = self.create_service_request(
            title="Test Service Request",
            patient=self.patient,
            facility=self.facility,
            encounter=self.encounter,
            status=ServiceRequestStatusChoices.active.value,
            intent=ServiceRequestIntentChoices.order.value,
            priority=ServiceRequestPriorityChoices.routine.value,
            category=ActivityDefinitionCategoryOptions.laboratory.value,
        )
        token = PatientToken()
        token["phone_number"] = self.patient.phone_number
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token!s}")
        self.url = reverse("otp-diagnostic-report-list")
        self.config = [
            {
                "name": "status",
                "properties": {"value": DiagnosticReportStatusChoices.final.value},
            }
        ]

    def get_detail_url(self, diagnostic_report_id):
        return reverse(
            "otp-diagnostic-report-detail", kwargs={"external_id": diagnostic_report_id}
        )

    def create_diagnostic_report(self, **kwargs):
        data = {
            "status": DiagnosticReportStatusChoices.final.value,
            "category": {
                "display": "Laboratory",
                "code": "LAB",
                "system": "http://terminology.hl7.org/CodeSystem/v2-0074",
            },
            "service_request": kwargs.setdefault(
                "service_request", self.service_request
            ),
            "patient": kwargs.setdefault("patient", self.patient),
            "encounter": kwargs.setdefault("encounter", self.encounter),
            "facility": kwargs.setdefault("facility", self.facility),
        }
        data.update(**kwargs)
        return baker.make(DiagnosticReport, **data)

    def set_visibility_filters(self, config):
        return mock.patch.dict(os.environ, {self.ENV_KEY: json.dumps(config)})

    def assert_report_unavailable(self, report):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        self.assertEqual(
            self.client.get(self.get_detail_url(report.external_id)).status_code, 404
        )

    def test_list_diagnostic_reports_applies_visibility_filters(self):
        diagnostic_report1 = self.create_diagnostic_report(
            status=DiagnosticReportStatusChoices.final.value
        )
        self.create_diagnostic_report(
            status=DiagnosticReportStatusChoices.preliminary.value
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(self.url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(diagnostic_report1.external_id)
        )

    @override_settings(OTP_QUERYSET_ENABLED=False)
    def test_diagnostic_reports_are_unavailable_when_otp_reads_are_disabled(self):
        report = self.create_diagnostic_report()
        with self.set_visibility_filters(self.config):
            self.assert_report_unavailable(report)

    def test_diagnostic_reports_are_unavailable_with_invalid_visibility_filters(self):
        report = self.create_diagnostic_report()
        invalid_filter = {
            "name": "invalid_filter",
            "properties": {"value": "some_value"},
        }
        for config in (
            "invalid JSON",
            "{}",
            json.dumps([*self.config, invalid_filter]),
        ):
            with (
                self.subTest(config=config),
                mock.patch.dict(os.environ, {self.ENV_KEY: config}),
            ):
                self.assert_report_unavailable(report)

    def test_client_status_filter_only_narrows_diagnostic_report_visibility(self):
        final_report = self.create_diagnostic_report()
        self.create_diagnostic_report(
            status=DiagnosticReportStatusChoices.preliminary.value
        )
        with self.set_visibility_filters(self.config):
            filtered = self.client.get(self.url, {"status": "preliminary"})
            unfiltered = self.client.get(self.url, {"status": ""})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data["results"], [])
        self.assertEqual(unfiltered.status_code, 200)
        self.assertEqual(
            [report["id"] for report in unfiltered.data["results"]],
            [str(final_report.external_id)],
        )

    def test_list_diagnostic_reports_of_a_family_member(self):
        """
        Test that a patient can list diagnostic reports of a family member if they have the same phone number.
        """
        family_member = self.create_patient(
            name="Family Member",
            date_of_birth=date(1995, 1, 1),
            gender="female",
            phone_number=self.patient.phone_number,
        )
        family_member_encounter = self.create_encounter(
            patient=family_member,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.create_diagnostic_report(
            patient=self.patient, status=DiagnosticReportStatusChoices.final.value
        )
        family_member_report = self.create_diagnostic_report(
            patient=family_member,
            status=DiagnosticReportStatusChoices.final.value,
            encounter=family_member_encounter,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.url, {"patient": str(family_member.external_id)}, format="json"
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(family_member_report.external_id)
        )

    def test_list_diagnostic_reports_of_another_patient(self):
        """
        Test that a patient cannot list diagnostic reports of another patient with a different phone number.
        """
        another_patient = self.create_patient(
            name="Another Patient",
            date_of_birth=date(1992, 1, 1),
            gender="male",
            phone_number="0987654321",
        )
        another_encounter = self.create_encounter(
            patient=another_patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.create_diagnostic_report(
            patient=another_patient,
            status=DiagnosticReportStatusChoices.final.value,
            encounter=another_encounter,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.url, {"patient": str(another_patient.external_id)}, format="json"
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 0)

    def test_retrieve_diagnostic_report_applies_visibility_filters(self):
        visible = self.create_diagnostic_report()
        hidden = self.create_diagnostic_report(
            status=DiagnosticReportStatusChoices.preliminary.value
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(self.get_detail_url(visible.external_id))
            hidden_response = self.client.get(
                self.get_detail_url(hidden.external_id), {"status": "preliminary"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(visible.external_id))
        self.assertEqual(hidden_response.status_code, 404)

    def test_detail_returns_only_shared_observations_and_patient_fields(self):
        report = self.create_diagnostic_report(
            note="Internal note",
            conclusion="Results reviewed",
            created_by=self.superuser,
        )
        observation_fields = {
            "diagnostic_report": report,
            "patient": self.patient,
            "encounter": self.encounter,
            "subject_type": "encounter",
            "subject_id": self.encounter.external_id,
            "value_type": "integer",
            "value": {"value": "55"},
            "note": "Internal observation note",
            "data_entered_by": self.superuser,
        }
        visible = baker.make(
            Observation,
            status="final",
            interpretation={"code": "H", "display": "High"},
            **observation_fields,
        )
        in_error = baker.make(
            Observation, status="entered_in_error", **observation_fields
        )
        observation_fields["diagnostic_report"] = self.create_diagnostic_report()
        baker.make(Observation, status="final", **observation_fields)
        observation_filters = [{"name": "status", "properties": {"value": "final"}}]

        with self.set_visibility_filters(self.config):
            detail_url = self.get_detail_url(report.external_id)
            for config in self.unrestricted_filters:
                env = {} if config is None else {self.observation_env_key: config}
                with self.subTest(config=config), mock.patch.dict(os.environ, env):
                    response = self.client.get(detail_url)
                    self.assertEqual(response.status_code, 200)
                    self.assertCountEqual(
                        [item["id"] for item in response.data["observations"]],
                        [str(visible.external_id), str(in_error.external_id)],
                    )
            with mock.patch.dict(
                os.environ, {self.observation_env_key: "invalid JSON"}
            ):
                invalid_policy = self.client.get(detail_url)
            with mock.patch.dict(
                os.environ, {self.observation_env_key: json.dumps(observation_filters)}
            ):
                response = self.client.get(detail_url)

        self.assertEqual(invalid_policy.status_code, 200)
        self.assertEqual(invalid_policy.data["observations"], [])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["encounter_id"], str(self.encounter.external_id))
        self.assertEqual(response.data["conclusion"], "Results reviewed")
        self.assertTrue(
            {
                "service_request",
                "encounter",
                "patient",
                "note",
                "created_by",
            }.isdisjoint(response.data)
        )
        self.assertEqual(
            [observation["id"] for observation in response.data["observations"]],
            [str(visible.external_id)],
        )
        observation = response.data["observations"][0]
        self.assertEqual(observation["value"]["value"], "55")
        self.assertEqual(
            observation["interpretation"], {"code": "H", "display": "High"}
        )
        self.assertTrue(
            {"note", "data_entered_by", "subject_id"}.isdisjoint(observation)
        )

    def test_retrieve_diagnostic_report_of_a_family_member(self):
        """
        Test that a patient can retrieve a diagnostic report of a family member if they have the same phone number.
        """
        family_member = self.create_patient(
            name="Family Member",
            date_of_birth=date(1995, 1, 1),
            gender="female",
            phone_number=self.patient.phone_number,
        )

        family_member_encounter = self.create_encounter(
            patient=family_member,
            facility=self.facility,
            organization=self.facility_organization,
        )
        diagnostic_report = self.create_diagnostic_report(
            patient=family_member,
            encounter=family_member_encounter,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.get_detail_url(diagnostic_report.external_id)
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(diagnostic_report.external_id))

    def test_retrieve_diagnostic_report_of_another_patient(self):
        """
        Test that a patient cannot retrieve a diagnostic report of another patient with a different phone number.
        """
        another_patient = self.create_patient(
            name="Another Patient",
            date_of_birth=date(1992, 1, 1),
            gender="male",
            phone_number="0987654321",
        )
        another_encounter = self.create_encounter(
            patient=another_patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        diagnostic_report = self.create_diagnostic_report(
            patient=another_patient,
            encounter=another_encounter,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.get_detail_url(diagnostic_report.external_id)
            )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["errors"][0]["msg"],
            "No DiagnosticReport matches the given query.",
        )

    def test_unrestricted_reports_still_require_active_patients_on_verified_phone(self):
        def create_report(patient):
            encounter = self.create_encounter(
                patient, self.facility, self.facility_organization
            )
            return self.create_diagnostic_report(
                patient=patient,
                encounter=encounter,
                service_request=self.create_service_request(
                    patient, self.facility, encounter
                ),
                status=DiagnosticReportStatusChoices.preliminary.value,
            )

        own = self.create_diagnostic_report()
        family = create_report(
            self.create_patient(phone_number=self.patient.phone_number)
        )
        other = create_report(self.create_patient(phone_number="0987654321"))
        deleted_patient = self.create_patient(phone_number=self.patient.phone_number)
        deleted = create_report(deleted_patient)
        deleted_patient.delete()

        for config in self.unrestricted_filters:
            env = {} if config is None else {self.ENV_KEY: config}
            with self.subTest(config=config), mock.patch.dict(os.environ, env):
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, 200)
                self.assertCountEqual(
                    [item["id"] for item in response.data["results"]],
                    [str(own.external_id), str(family.external_id)],
                )
                for report, expected in (
                    (own, 200),
                    (family, 200),
                    (other, 404),
                    (deleted, 404),
                ):
                    with self.subTest(report=report.external_id):
                        detail = self.client.get(
                            self.get_detail_url(report.external_id)
                        )
                        self.assertEqual(detail.status_code, expected)
