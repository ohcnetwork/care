import json
import os
from datetime import date
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from model_bakery import baker

from care.emr.models.medication_request import (
    MedicationRequest,
    MedicationRequestPrescription,
)
from care.emr.resources.medication.request_prescription.spec import (
    MedicationRequestPrescriptionStatus,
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
class OTPMedicationRequestPrescriptionAPITestCase(CareAPITestBase):
    def setUp(self):
        NameIdentifierConfig.CACHED_CONFIG = {}
        PhoneNumberIdentifierConfig.CACHED_CONFIG = {}
        FacilityPatientNameIdentifierConfig.CACHED_CONFIG = {}
        # Isolate tests from any OTP filter config provided via .env
        env_patcher = mock.patch.dict(os.environ)
        env_patcher.start()
        self.ENV_KEY = "OTP_MEDICATION_REQUEST_PRESCRIPTION_FILTERS"
        self.medication_request_env_key = "OTP_MEDICATION_REQUEST_FILTERS"
        os.environ.pop(self.ENV_KEY, None)
        os.environ.pop(self.medication_request_env_key, None)
        self.addCleanup(env_patcher.stop)
        self.patient = self.create_patient(
            name="Test Patient",
            date_of_birth=date(1990, 1, 1),
            gender="M",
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
        token = PatientToken()
        token["phone_number"] = self.patient.phone_number
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token!s}")
        self.url = reverse("otp-medication-prescription-list")
        self.config = [
            {
                "name": "status",
                "properties": {"value": "active"},
            },
        ]

    def get_detail_url(self, prescription_id):
        return reverse(
            "otp-medication-prescription-detail",
            kwargs={
                "external_id": prescription_id,
            },
        )

    def _create_prescription_obj(self, **kwargs):
        data = {
            "encounter": kwargs.get("encounter", self.encounter),
            "patient": kwargs.get("patient", self.patient),
            "status": kwargs.get(
                "status", MedicationRequestPrescriptionStatus.active.value
            ),
            "name": "Test Prescription",
            "prescribed_by": self.superuser,
        }
        data.update(kwargs)
        return baker.make(MedicationRequestPrescription, **data)

    def set_visibility_filters(self, config):
        return mock.patch.dict(os.environ, {self.ENV_KEY: json.dumps(config)})

    def assert_prescription_unavailable(self, prescription):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        self.assertEqual(
            self.client.get(self.get_detail_url(prescription.external_id)).status_code,
            404,
        )

    def test_list_medication_request_prescriptions_applies_visibility_filters(self):
        prescription1 = self._create_prescription_obj(
            status=MedicationRequestPrescriptionStatus.active.value
        )
        self._create_prescription_obj(
            status=MedicationRequestPrescriptionStatus.completed.value
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(self.url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(prescription1.external_id)
        )

    def test_client_status_filter_only_narrows_prescription_visibility(self):
        active = self._create_prescription_obj()
        self._create_prescription_obj(
            status=MedicationRequestPrescriptionStatus.completed.value
        )
        with self.set_visibility_filters(self.config):
            filtered = self.client.get(self.url, {"status": "completed"})
            unfiltered = self.client.get(self.url, {"status": ""})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data["results"], [])
        self.assertEqual(unfiltered.status_code, 200)
        self.assertEqual(
            [prescription["id"] for prescription in unfiltered.data["results"]],
            [str(active.external_id)],
        )

    def test_prescription_visibility_requires_every_configured_rule(self):
        visible = self._create_prescription_obj()
        self._create_prescription_obj(status="draft")
        other_facility = self.create_facility(user=self.superuser)
        other_encounter = self.create_encounter(
            patient=self.patient,
            facility=other_facility,
            organization=self.create_facility_organization(facility=other_facility),
        )
        hidden = self._create_prescription_obj(encounter=other_encounter)
        facility_rule = {
            "name": "encounter__facility__external_id",
            "properties": {"value": str(self.facility.external_id)},
        }
        with self.set_visibility_filters([*self.config, facility_rule]):
            response = self.client.get(self.url)
            hidden_response = self.client.get(self.get_detail_url(hidden.external_id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [prescription["id"] for prescription in response.data["results"]],
            [str(visible.external_id)],
        )
        self.assertEqual(hidden_response.status_code, 404)

    @override_settings(OTP_QUERYSET_ENABLED=False)
    def test_prescriptions_are_unavailable_when_otp_reads_are_disabled(self):
        prescription = self._create_prescription_obj()
        with self.set_visibility_filters(self.config):
            self.assert_prescription_unavailable(prescription)

    def test_unrestricted_filters_preserve_patient_and_encounter_scope(self):
        prescription = self._create_prescription_obj(status="draft")
        other_patient = self.create_patient(phone_number="9999999999")
        other_encounter = self.create_encounter(
            other_patient, self.facility, self.facility_organization
        )
        hidden = self._create_prescription_obj(
            patient=other_patient, encounter=other_encounter, status="draft"
        )
        fields = {
            "prescription": prescription,
            "patient": self.patient,
            "encounter": self.encounter,
            "status": "draft",
            "do_not_perform": False,
        }
        visible = baker.make(MedicationRequest, **fields)
        # Each inconsistent link must independently exclude the medication.
        baker.make(MedicationRequest, **{**fields, "patient": other_patient})
        baker.make(MedicationRequest, **{**fields, "encounter": other_encounter})
        baker.make(MedicationRequest, **{**fields, "prescription": hidden})

        for policy in (None, "", "   ", "[]"):
            env = {}
            if policy is not None:
                env = {self.ENV_KEY: policy, self.medication_request_env_key: policy}
            with self.subTest(policy=policy), mock.patch.dict(os.environ, env):
                listing = self.client.get(self.url)
                detail = self.client.get(self.get_detail_url(prescription.external_id))
                denied = self.client.get(self.get_detail_url(hidden.external_id))
                self.assertEqual(listing.status_code, 200)
                self.assertEqual(
                    [item["id"] for item in listing.data["results"]],
                    [str(prescription.external_id)],
                )
                self.assertEqual(denied.status_code, 404)
                self.assertEqual(detail.status_code, 200)
                self.assertEqual(
                    [item["id"] for item in detail.data["medications"]],
                    [str(visible.external_id)],
                )

    def test_prescriptions_are_unavailable_with_invalid_visibility_filters(self):
        prescription = self._create_prescription_obj()
        invalid_filter = {
            "name": "invalid_filter",
            "properties": {"value": "some_value"},
        }
        with self.set_visibility_filters([*self.config, invalid_filter]):
            self.assert_prescription_unavailable(prescription)

    def test_list_prescriptions_for_a_family_member_with_the_same_phone_number(self):
        family_member = self.create_patient(
            name="Family Member",
            date_of_birth=date(1992, 2, 2),
            gender="female",
            phone_number=self.patient.phone_number,  # Same phone number to simulate family member
        )
        family_member_encounter = self.create_encounter(
            patient=family_member,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self._create_prescription_obj()
        family_prescription = self._create_prescription_obj(
            encounter=family_member_encounter,
            patient=family_member,
            status=MedicationRequestPrescriptionStatus.active.value,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.url, {"patient": str(family_member.external_id)}, format="json"
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], str(family_prescription.external_id)
        )

    def test_list_medication_request_prescriptions_of_another_patient(self):
        """
        Test that the list endpoint does not return prescriptions of other OTP patients."""
        other_patient = self.create_patient(
            name="Other Patient",
            date_of_birth=date(1993, 3, 3),
            gender="male",
            phone_number="9999999999",
        )
        other_encounter = self.create_encounter(
            patient=other_patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self._create_prescription_obj(
            encounter=other_encounter,
            patient=other_patient,
            status=MedicationRequestPrescriptionStatus.active.value,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.url, {"patient": str(other_patient.external_id)}, format="json"
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 0)

    def test_retrieve_prescription_applies_visibility_filters(self):
        visible = self._create_prescription_obj()
        hidden = self._create_prescription_obj(
            status=MedicationRequestPrescriptionStatus.draft.value
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(self.get_detail_url(visible.external_id))
            hidden_response = self.client.get(
                self.get_detail_url(hidden.external_id), {"status": "draft"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(visible.external_id))
        self.assertEqual(hidden_response.status_code, 404)

    def test_detail_preserves_each_medication_intent(self):
        prescription = self._create_prescription_obj()
        expected = {}
        for intent in ("proposal", "order", None):
            medication = baker.make(
                MedicationRequest,
                prescription=prescription,
                patient=self.patient,
                encounter=self.encounter,
                status="active",
                intent=intent,
                do_not_perform=False,
            )
            expected[str(medication.external_id)] = intent

        response = self.client.get(self.get_detail_url(prescription.external_id))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"]: item["intent"] for item in response.data["medications"]},
            expected,
        )

    def test_detail_returns_only_shared_medications_and_patient_fields(self):
        prescription = self._create_prescription_obj(
            note="Internal note", created_by=self.superuser
        )
        product = baker.make(
            "emr.ProductKnowledge", name="Test product", facility=self.facility
        )
        medication_fields = {
            "prescription": prescription,
            "patient": self.patient,
            "encounter": self.encounter,
            "do_not_perform": False,
            "requested_product": product,
            "dosage_instruction": [
                {
                    "patient_instruction": "Take after food",
                    "timing": {
                        "repeat": {
                            "frequency": 1,
                            "period": "0.5",  # Legacy prescriptions allowed fractions.
                            "period_unit": "d",
                            "bounds_duration": {"value": "3", "unit": "d"},
                        },
                    },
                }
            ],
            "requester": self.superuser,
        }
        visible = baker.make(MedicationRequest, status="active", **medication_fields)
        baker.make(MedicationRequest, status="draft", **medication_fields)
        medication_filters = [{"name": "status", "properties": {"value": "active"}}]

        with self.set_visibility_filters(self.config):
            detail_url = self.get_detail_url(prescription.external_id)
            with mock.patch.dict(os.environ, {self.medication_request_env_key: "{"}):
                invalid_child_policy = self.client.get(detail_url)
            with mock.patch.dict(
                os.environ,
                {self.medication_request_env_key: json.dumps(medication_filters)},
            ):
                response = self.client.get(detail_url)

        self.assertEqual(invalid_child_policy.status_code, 200)
        self.assertEqual(invalid_child_policy.data["medications"], [])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["encounter_id"], str(self.encounter.external_id))
        self.assertEqual(response.data["name"], prescription.name)
        self.assertTrue(
            {
                "encounter",
                "patient",
                "note",
                "prescribed_by",
                "created_by",
                "tags",
            }.isdisjoint(response.data)
        )
        self.assertEqual(
            [medication["id"] for medication in response.data["medications"]],
            [str(visible.external_id)],
        )
        medication = response.data["medications"][0]
        self.assertEqual(medication["requested_product"], {"name": product.name})
        dosage = medication["dosage_instruction"][0]
        self.assertEqual(dosage["patient_instruction"], "Take after food")
        self.assertEqual(dosage["timing"]["repeat"]["period"], "0.5")
        self.assertNotIn("note", dosage)
        self.assertNotIn("note", dosage["timing"])
        self.assertNotIn("note", dosage["timing"]["repeat"])
        self.assertTrue({"note", "requester", "patient"}.isdisjoint(medication))

    def test_retrieve_prescription_for_a_family_member_with_the_same_phone_number(self):
        family_member = self.create_patient(
            name="Family Member",
            date_of_birth=date(1992, 2, 2),
            gender="female",
            phone_number=self.patient.phone_number,  # Same phone number to simulate family member
        )
        family_member_encounter = self.create_encounter(
            patient=family_member,
            facility=self.facility,
            organization=self.facility_organization,
        )
        family_prescription = self._create_prescription_obj(
            encounter=family_member_encounter,
            patient=family_member,
            status=MedicationRequestPrescriptionStatus.active.value,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.get_detail_url(family_prescription.external_id)
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(family_prescription.external_id))

    def test_retrieve_medication_request_prescription_of_another_patient(self):
        """
        Test that the retrieve endpoint does not return prescriptions of other OTP patients."""
        other_patient = self.create_patient(
            name="Other Patient",
            date_of_birth=date(1993, 3, 3),
            gender="male",
            phone_number="9999999999",
        )
        other_encounter = self.create_encounter(
            patient=other_patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        other_prescription = self._create_prescription_obj(
            encounter=other_encounter,
            patient=other_patient,
            status=MedicationRequestPrescriptionStatus.active.value,
        )
        with self.set_visibility_filters(self.config):
            response = self.client.get(
                self.get_detail_url(other_prescription.external_id)
            )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["errors"][0]["msg"],
            "No MedicationRequestPrescription matches the given query.",
        )

    def test_detailed_or_listed_prescriptions_require_an_active_patient(self):
        prescription = self._create_prescription_obj()
        self.patient.delete()
        with self.set_visibility_filters(self.config):
            self.assert_prescription_unavailable(prescription)
