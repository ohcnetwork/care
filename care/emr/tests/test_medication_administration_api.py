from datetime import timedelta

from django.urls import reverse
from model_bakery import baker
from rest_framework_simplejwt.tokens import AccessToken

from care.emr.models.medication_administration import MedicationAdministration
from care.emr.models.medication_request import MedicationRequest
from care.emr.models.questionnaire import QuestionnaireResponse
from care.security.permissions.encounter import EncounterPermissions
from care.security.permissions.patient import PatientPermissions
from care.utils.tests.base import CareAPITestBase
from care.utils.time_util import care_now


class TestMedicationAdministrationApi(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.facility = self.create_facility(user=self.user)
        self.organization = self.create_facility_organization(facility=self.facility)
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient, facility=self.facility, organization=self.organization
        )
        self.other_patient = self.create_patient()
        self.other_encounter = self.create_encounter(
            patient=self.other_patient,
            facility=self.facility,
            organization=self.organization,
        )
        self.medication_request = self.create_medication_request(self.encounter)
        self.other_request = self.create_medication_request(self.other_encounter)
        role = self.create_role_with_permissions(
            [
                PatientPermissions.can_view_clinical_data.name,
                EncounterPermissions.can_write_encounter_clinical_data.name,
            ]
        )
        self.attach_role_facility_organization_user(self.organization, self.user, role)
        self.client.force_authenticate(user=self.user)
        kwargs = {"patient_external_id": self.patient.external_id}
        self.url = reverse("medication-administration-list", kwargs=kwargs)
        self.upsert_url = reverse("medication-administration-upsert", kwargs=kwargs)
        self.start = care_now().replace(microsecond=0)
        self.end = self.start + timedelta(minutes=10)
        self.data = {
            "encounter": self.encounter.external_id,
            "status": "completed",
            "occurrence_period_start": self.start,
        }

    def create_medication_request(self, encounter):
        return baker.make(
            MedicationRequest,
            patient=encounter.patient,
            encounter=encounter,
            status="active",
            do_not_perform=False,
        )

    def get_administration_data(self, **kwargs):
        return {
            **self.data,
            "status": "in_progress",
            "request": self.medication_request.external_id,
            **kwargs,
        }

    def get_update_data(self):
        return {
            "status": "completed",
            "note": "Dose administered",
            "occurrence_period_end": self.end,
        }

    def assert_no_administrations(self):
        self.assertFalse(MedicationAdministration.objects.exists())
        self.assertFalse(
            QuestionnaireResponse.objects.filter(
                structured_response_type="medication_administration"
            ).exists()
        )

    def assert_administration_updated(self, administration):
        administration.refresh_from_db()
        self.assertEqual(administration.status, "completed")
        self.assertEqual(administration.note, "Dose administered")
        self.assertEqual(administration.occurrence_period_end, self.end)

    def post_batch(self, *bodies):
        # Batch requests authenticate each subrequest using the forwarded header.
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.user)}"
        )
        return self.client.post(
            reverse("batch-requests-list"),
            {
                "requests": [
                    {
                        "url": self.url,
                        "method": "POST",
                        "reference_id": str(index),
                        "body": body,
                    }
                    for index, body in enumerate(bodies)
                ]
            },
            format="json",
        )

    def test_create_without_request_medication_or_administered_product(self):
        for fields in (
            {},
            {"request": None, "medication": None, "administered_product": None},
        ):
            with self.subTest(fields=fields):
                response = self.client.post(self.url, self.data | fields, format="json")

                self.assertContains(
                    response,
                    "A request, medication or administered product is required",
                    status_code=400,
                )
                self.assertFalse(MedicationAdministration.objects.exists())

    def test_create_with_request_only(self):
        request = baker.make(
            "emr.MedicationRequest",
            patient=self.patient,
            encounter=self.encounter,
            medication={"code": "123"},
        )
        self.data["request"] = request.external_id
        response = self.client.post(self.url, self.data, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["request"], str(request.external_id))

    def test_create_with_medication_only(self):
        self.data["medication"] = {"code": "123", "system": "https://example.com"}
        response = self.client.post(self.url, self.data, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["request"])
        self.assertEqual(response.data["medication"]["code"], "123")

    def test_create_with_administered_product_only(self):
        product = baker.make("emr.ProductKnowledge", slug="i-test-product")
        self.data["administered_product"] = product.external_id
        response = self.client.post(self.url, self.data, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["request"])
        self.assertEqual(
            response.data["administered_product"]["id"], str(product.external_id)
        )

    def test_create_with_request_from_another_encounter_of_same_patient(self):
        encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.organization,
        )
        response = self.client.post(
            self.url,
            self.get_administration_data(encounter=encounter.external_id),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        administration = MedicationAdministration.objects.get()
        self.assertEqual(administration.encounter, encounter)
        self.assertEqual(administration.request, self.medication_request)

    def test_create_with_request_of_another_patient(self):
        response = self.client.post(
            self.url,
            self.get_administration_data(request=self.other_request.external_id),
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["errors"][0]["type"], "validation_error")
        self.assert_no_administrations()

    def test_create_with_encounter_of_another_patient(self):
        response = self.client.post(
            self.url,
            self.get_administration_data(
                encounter=self.other_encounter.external_id,
                request=self.other_request.external_id,
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["errors"][0]["type"], "validation_error")
        self.assert_no_administrations()

    def test_create_without_permission(self):
        self.client.force_authenticate(user=self.create_user())
        for data in (
            self.get_administration_data(),
            self.get_administration_data(request=self.other_request.external_id),
            self.get_administration_data(
                encounter=self.other_encounter.external_id,
                request=self.other_request.external_id,
            ),
        ):
            with self.subTest(data=data):
                response = self.client.post(self.url, data, format="json")
                self.assertEqual(response.status_code, 403, response.data)
                self.assertEqual(
                    response.data["detail"],
                    "You do not have permission to update encounter",
                )
                self.assert_no_administrations()

    def test_update_existing_administration_with_mismatched_request(self):
        administration = baker.make(
            MedicationAdministration,
            patient=self.patient,
            encounter=self.encounter,
            request=self.other_request,
            status="in_progress",
            occurrence_period_start=self.start,
        )
        url = reverse(
            "medication-administration-detail",
            kwargs={
                "patient_external_id": self.patient.external_id,
                "external_id": administration.external_id,
            },
        )
        response = self.client.put(url, self.get_update_data(), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assert_administration_updated(administration)
        self.assertEqual(administration.request, self.other_request)

    def test_upsert_create_and_update(self):
        response = self.client.post(
            self.upsert_url,
            {"datapoints": [self.get_administration_data()]},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        administration = MedicationAdministration.objects.get()
        response = self.client.post(
            self.upsert_url,
            {
                "datapoints": [
                    {"id": str(administration.external_id), **self.get_update_data()}
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assert_administration_updated(administration)
        self.assertEqual(MedicationAdministration.objects.count(), 1)

    def test_upsert_rejects_mismatches_and_rolls_back_valid_create(self):
        response = self.client.post(
            self.upsert_url,
            {
                "datapoints": [
                    self.get_administration_data(),
                    self.get_administration_data(
                        request=self.other_request.external_id
                    ),
                    self.get_administration_data(
                        encounter=self.other_encounter.external_id,
                        request=self.other_request.external_id,
                    ),
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("id", response.data[0])
        self.assertIn("errors", response.data[1])
        self.assertIn("errors", response.data[2])
        self.assert_no_administrations()

    def test_batch_create(self):
        response = self.post_batch(self.get_administration_data())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"][0]["status_code"], 200)
        self.assertEqual(MedicationAdministration.objects.count(), 1)

    def test_batch_rejects_mismatches_and_rolls_back_valid_create(self):
        response = self.post_batch(
            self.get_administration_data(),
            self.get_administration_data(request=self.other_request.external_id),
            self.get_administration_data(
                encounter=self.other_encounter.external_id,
                request=self.other_request.external_id,
            ),
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(
            [result["status_code"] for result in response.data["results"]],
            [200, 400, 400],
        )
        self.assert_no_administrations()
