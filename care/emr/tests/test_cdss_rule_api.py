from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from care.emr.models.cdss import CDSSRule, CDSSRuleDependency


class CDSSRuleAPITests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(
            user=get_user_model()(username="cdss-admin", is_superuser=True)
        )
        self.list_url = reverse("cdss-rule-list")
        self.detail_url = reverse("cdss-rule-detail", kwargs={"slug": "test-rule"})
        self.coding = {"system": "https://example.com/cdss-test", "code": "test-code"}
        self.definition = {
            "slug": "test-rule",
            "name": "Test CDSS rule",
            "category": "OBSA",
            "severity": "low",
            "condition": {"type": "active_medication", "coding": self.coding},
        }
        self.refresh_index = self.enterContext(
            patch("care.emr.cdss.rules.rebuild_rule_index")
        )

    def test_create_list_retrieve_and_update_rule(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.list_url, self.definition, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(response.data["enabled"])
        self.refresh_index.assert_called_once()
        rule = CDSSRule.objects.get(slug="test-rule")

        response = self.client.get(
            self.list_url, {"search_text": "CDSS", "enabled": "false", "limit": 1}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertNotIn("condition", response.data["results"][0])

        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["condition"], self.definition["condition"])

        condition = {
            "type": "and",
            "conditions": [
                {
                    "type": "observation_quantity",
                    "coding": {**self.coding, "code": "updated-code"},
                    "operator": "gte",
                    "threshold": "12.50",
                    "unit": {"system": "http://unitsofmeasure.org", "code": "mg"},
                }
            ],
        }
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.put(
                self.detail_url,
                {**self.definition, "enabled": True, "condition": condition},
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["enabled"])
        self.assertEqual(response.data["condition"], condition)
        self.assertEqual(self.refresh_index.call_count, 2)
        self.assertEqual(
            list(
                CDSSRuleDependency.objects.filter(rule=rule).values_list(
                    "resource_type", "code"
                )
            ),
            [("observation", "updated-code")],
        )
        response = self.client.get(self.list_url, {"enabled": "false"})
        self.assertEqual(response.data["count"], 0)

    def test_non_superusers_cannot_read_or_write_rules(self):
        self.client.force_authenticate(
            user=get_user_model()(username="staff-user", is_staff=True)
        )
        for method, url in (
            ("get", self.list_url),
            ("get", self.detail_url),
            ("post", self.list_url),
            ("put", self.detail_url),
        ):
            with self.subTest(method=method, url=url):
                self.assertEqual(
                    getattr(self.client, method)(url).status_code,
                    status.HTTP_403_FORBIDDEN,
                )

    def test_invalid_condition_does_not_save(self):
        response = self.client.post(
            self.list_url,
            {**self.definition, "condition": {"type": "and", "conditions": []}},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("conditions", response.data["detail"])
        self.assertFalse(CDSSRule.objects.exists())

    def test_duplicate_create_cannot_replace_a_rule(self):
        self.client.post(self.list_url, self.definition, format="json")
        response = self.client.post(
            self.list_url, {**self.definition, "enabled": True}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(CDSSRule.objects.get(slug="test-rule").enabled)

    def test_update_cannot_rename_or_create_a_rule(self):
        response = self.client.put(self.detail_url, self.definition, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        response = self.client.put(
            self.detail_url, {**self.definition, "slug": "other-rule"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(CDSSRule.objects.exists())
