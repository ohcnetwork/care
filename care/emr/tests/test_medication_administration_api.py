import uuid

from django.urls import reverse
from model_bakery import baker

from care.emr.models.medication_administration import MedicationAdministration
from care.security.permissions.encounter import EncounterPermissions
from care.utils.tests.base import CareAPITestBase
from care.utils.time_util import care_now


class TestMedicationAdministrationApi(CareAPITestBase):
    def setUp(self):
        super().setUp()
        user = self.create_user()
        facility = self.create_facility(user=user)
        organization = self.create_facility_organization(facility=facility)
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient, facility=facility, organization=organization
        )
        role = self.create_role_with_permissions(
            [EncounterPermissions.can_write_encounter_clinical_data.name]
        )
        self.attach_role_facility_organization_user(organization, user, role)
        self.client.force_authenticate(user=user)
        self.url = reverse(
            "medication-administration-list",
            kwargs={"patient_external_id": self.patient.external_id},
        )
        self.data = {
            "encounter": self.encounter.external_id,
            "status": "completed",
            "occurrence_period_start": care_now(),
        }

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

    def test_create_with_unknown_administered_product(self):
        self.data["administered_product"] = uuid.uuid4()
        response = self.client.post(self.url, self.data, format="json")

        self.assertContains(response, "Administered product not found", status_code=400)
        self.assertFalse(MedicationAdministration.objects.exists())
