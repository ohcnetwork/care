from django.urls import reverse

from care.emr.models.condition import Condition
from care.emr.resources.condition.spec import CategoryChoices
from care.utils.tests.base import CareAPITestBase


class TestConditionBodySite(CareAPITestBase):
    def test_body_site_round_trip_through_symptom_and_diagnosis_upsert(self):
        user = self.create_super_user()
        self.client.force_authenticate(user=user)
        facility = self.create_facility(user=user)
        organization = self.create_facility_organization(facility=facility)
        patient = self.create_patient()
        encounter = self.create_encounter(patient, facility, organization)
        body_site = {
            "code": "71836000",
            "display": "Nasopharyngeal structure",
            "system": "http://snomed.info/sct",
        }
        changed_site = {
            "code": "82094008",
            "display": "Lower respiratory tract structure",
            "system": "http://snomed.info/sct",
        }

        for resource, category in (
            ("symptom", CategoryChoices.problem_list_item),
            ("diagnosis", CategoryChoices.encounter_diagnosis),
        ):
            with self.subTest(resource=resource):
                patient_kwargs = {"patient_external_id": patient.external_id}
                url = reverse(f"{resource}-upsert", kwargs=patient_kwargs)
                data = {
                    "code": {
                        "code": "49727002",
                        "display": "Cough",
                        "system": "http://snomed.info/sct",
                    },
                    "clinical_status": "active",
                    "verification_status": "confirmed",
                    "severity": "mild",
                    "encounter": encounter.external_id,
                    "category": category.value,
                }
                response = self.client.post(url, {"datapoints": [data]}, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                condition_id = response.json()[0]["id"]
                self.assertIsNone(response.json()[0]["body_site"])
                self.assertEqual(
                    Condition.objects.get(external_id=condition_id).body_site, {}
                )

                detail_url = reverse(
                    f"{resource}-detail",
                    kwargs={**patient_kwargs, "external_id": condition_id},
                )
                for update, expected in (
                    ({"body_site": body_site}, body_site),
                    ({}, body_site),
                    ({"body_site": {}}, body_site),
                    ({"body_site": changed_site}, changed_site),
                    ({"body_site": None}, None),
                ):
                    response = self.client.post(
                        url,
                        {"datapoints": [{**data, "id": condition_id, **update}]},
                        format="json",
                    )
                    self.assertEqual(response.status_code, 200, response.data)
                    self.assertEqual(response.json()[0]["body_site"], expected)
                    response = self.client.get(detail_url)
                    self.assertEqual(response.status_code, 200, response.data)
                    self.assertEqual(response.json()["body_site"], expected)

                response = self.client.post(
                    url,
                    {"datapoints": [{**data, "body_site": body_site}]},
                    format="json",
                )
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.json()[0]["body_site"], body_site)
