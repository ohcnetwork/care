from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.urls import reverse
from model_bakery import baker

from care.emr.fhir.resources.code_concept import MinimalCodeConcept
from care.emr.models.valueset import (
    RecentViewsManager,
    UserValueSetPreference,
    ValueSet,
)
from care.utils.tests.base import CareAPITestBase


class ValueSetTestBase(CareAPITestBase):
    """
    Base class for ValueSet API tests with common setup.
    """

    def setUp(self):
        super().setUp()
        cache.clear()
        self.user = self.create_super_user()
        self.client.force_authenticate(user=self.user)
        self.valueset = baker.make(
            ValueSet,
            slug="test-valueset",
            name="Test ValueSet",
            description="A test valueset",
            status="active",
            compose={
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "123"}
                        ],
                    }
                ]
            },
            is_system_defined=False,
            created_by=self.user,
            updated_by=self.user,
        )
        self.list_url = reverse("value-set-list")
        self.detail_url = reverse(
            "value-set-detail", kwargs={"external_id": self.valueset.external_id}
        )

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def get_detail_url(self, external_id):
        return reverse("value-set-detail", kwargs={"external_id": external_id})

    def get_action_url(self, action_name, external_id):
        return reverse(f"value-set-{action_name}", kwargs={"external_id": external_id})


class TestValueSetAuthorization(ValueSetTestBase):
    """Instance value sets are readable by authenticated users and writable by superusers."""

    def test_list_as_superuser(self):
        """
        Test that a superuser can list value sets.
        """
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(
            response.json()["results"][0]["id"], str(self.valueset.external_id)
        )
        self.assertEqual(response.json()["results"][0]["slug"], "test-valueset")

    def test_list_as_regular_user(self):
        """
        Test that a regular user can list value sets.
        """

        user = self.create_user()
        self.client.force_authenticate(user=user)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(
            response.json()["results"][0]["id"], str(self.valueset.external_id)
        )
        self.assertEqual(response.json()["results"][0]["slug"], "test-valueset")

    def test_retrieve_as_superuser(self):
        """
        Test that a superuser can retrieve a value set.
        """
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], str(self.valueset.external_id))
        self.assertEqual(response.json()["slug"], "test-valueset")

    def test_retrieve_as_regular_user(self):
        """
        Test that a regular user can retrieve a value set.
        """

        user = self.create_user()
        self.client.force_authenticate(user=user)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], str(self.valueset.external_id))
        self.assertEqual(response.json()["slug"], "test-valueset")

    # Testcases for create valuesets

    def test_create_as_superuser(self):
        payload = {
            "slug": "new-valueset",
            "auth_context": "instance",
            "inherited": False,
            "name": "New ValueSet",
            "description": "desc",
            "status": "active",
            "disable_composition": False,
            "compose": {
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "456"}
                        ],
                    }
                ]
            },
        }
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(ValueSet.objects.filter(slug="new-valueset").exists())

    def test_create_as_regular_user_denied(self):
        """
        Test that a regular user cannot create a value set.
        """
        user = self.create_user()
        self.client.force_authenticate(user=user)
        payload = {
            "slug": "blocked-valueset",
            "auth_context": "instance",
            "inherited": False,
            "name": "Blocked",
            "description": "desc",
            "status": "active",
            "disable_composition": False,
            "compose": {
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "456"}
                        ],
                    }
                ]
            },
        }
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ValueSet.objects.filter(slug="blocked-valueset").exists())
        self.assertEqual(
            response.json()["detail"],
            "You are not authorized to create a value set",
        )

    def test_update_as_superuser(self):
        payload = {
            "slug": "test-valueset",
            "name": "Updated Name",
            "description": "updated",
            "status": "active",
            "disable_composition": False,
            "compose": {
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "123"}
                        ],
                    }
                ]
            },
        }
        response = self.client.put(self.detail_url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.valueset.refresh_from_db()
        self.assertEqual(self.valueset.name, "Updated Name")

    def test_update_as_regular_user_denied(self):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        payload = {
            "slug": "test-valueset",
            "name": "Hacked",
            "description": "hacked",
            "status": "active",
            "disable_composition": False,
            "compose": {
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "123"}
                        ],
                    }
                ]
            },
        }
        response = self.client.put(self.detail_url, payload, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "You are not authorized to create a value set",
        )

    def test_delete_as_superuser(self):
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, 204)

    def test_delete_as_regular_user_denied(self):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "You are not authorized to create a value set",
        )


class TestValueSetExpand(ValueSetTestBase):
    """Tests for the expand action."""

    @patch.object(ValueSet, "search")
    def test_expand_as_superuser(self, mock_search):
        mock_result = MinimalCodeConcept(
            display="Test Code", system="http://snomed.info/sct", code="123"
        )
        mock_search.return_value = [mock_result]
        url = self.get_action_url("expand", self.valueset.external_id)
        response = self.client.post(url, {"search": "test", "count": 5}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(response.json()["results"][0]["code"], "123")
        mock_search.assert_called_once_with(
            search="test", count=5, display_language="en-gb"
        )

    @patch.object(ValueSet, "search")
    def test_expand_as_regular_user(self, mock_search):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        mock_search.return_value = []
        url = self.get_action_url("expand", self.valueset.external_id)
        response = self.client.post(url, {"search": ""}, format="json")
        self.assertEqual(response.status_code, 200)

    @patch.object(ValueSet, "search")
    def test_expand_default_params(self, mock_search):
        mock_search.return_value = []
        url = self.get_action_url("expand", self.valueset.external_id)
        response = self.client.post(url, {}, format="json")
        self.assertEqual(response.status_code, 200)
        mock_search.assert_called_once_with(
            search="", count=10, display_language="en-gb"
        )


class TestValueSetPreviewSearch(ValueSetTestBase):
    """Tests for the preview_search action."""

    @patch.object(ValueSet, "search")
    def test_preview_search(self, mock_search):
        mock_result = MinimalCodeConcept(
            display="Preview", system="http://snomed.info/sct", code="789"
        )
        mock_search.return_value = [mock_result]
        url = reverse("value-set-preview-search") + "?search=preview&count=5"
        payload = {
            "slug": "preview-test",
            "name": "Preview Test",
            "description": "desc",
            "status": "active",
            "disable_composition": False,
            "compose": {
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "100"}
                        ],
                    }
                ]
            },
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(response.json()["results"][0]["code"], "789")

    @patch.object(ValueSet, "search")
    def test_preview_search_default_params(self, mock_search):
        mock_search.return_value = []
        url = reverse("value-set-preview-search")
        payload = {
            "slug": "preview-default",
            "name": "Preview Default",
            "description": "desc",
            "status": "active",
            "disable_composition": False,
            "compose": {
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "100"}
                        ],
                    }
                ]
            },
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        mock_search.assert_called_once_with(search="", count=10)
        self.assertEqual(len(response.json()["results"]), 0)

    @patch.object(ValueSet, "search")
    def test_preview_search_as_regular_user(self, mock_search):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        mock_search.return_value = []
        url = reverse("value-set-preview-search")
        payload = {
            "slug": "preview-regular",
            "name": "Preview Regular",
            "description": "desc",
            "status": "active",
            "disable_composition": False,
            "compose": {
                "include": [
                    {
                        "system": "http://snomed.info/sct",
                        "filter": [
                            {"property": "concept", "op": "is-a", "value": "100"}
                        ],
                    }
                ]
            },
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        mock_search.assert_called_once_with(search="", count=10)
        self.assertEqual(len(response.json()["results"]), 0)


class TestValueSetValidateCode(ValueSetTestBase):
    """Tests for the validate_code action."""

    @patch.object(ValueSet, "lookup")
    def test_validate_code_found(self, mock_lookup):
        mock_lookup.return_value = True
        url = self.get_action_url("validate-code", self.valueset.external_id)
        payload = {"code": "123", "system": "http://snomed.info/sct"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["result"])

    @patch.object(ValueSet, "lookup")
    def test_validate_code_not_found(self, mock_lookup):
        mock_lookup.return_value = False
        url = self.get_action_url("validate-code", self.valueset.external_id)
        payload = {"code": "999", "system": "http://snomed.info/sct"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["result"])

    @patch.object(ValueSet, "lookup")
    def test_validate_code_as_regular_user(self, mock_lookup):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        mock_lookup.return_value = True
        url = self.get_action_url("validate-code", self.valueset.external_id)
        payload = {"code": "123", "system": "http://snomed.info/sct"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)


class TestValueSetLookupCode(ValueSetTestBase):
    """Tests for the lookup_code action."""

    @patch("care.emr.api.viewsets.valueset.CodeConceptResource")
    def test_lookup_code_found(self, moke_code_concept):
        mock_resource = MagicMock()
        mock_filtered = MagicMock()
        mock_resource.filter.return_value = mock_filtered
        mock_filtered.get.return_value = {
            "code": "123",
            "system": "http://snomed.info/sct",
            "display": "Test",
        }
        moke_code_concept.return_value = mock_resource
        url = reverse("value-set-lookup-code")
        payload = {"code": "123", "system": "http://snomed.info/sct"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], "123")

    @patch("care.emr.api.viewsets.valueset.CodeConceptResource")
    def test_lookup_code_not_found(self, moke_code_concept):
        mock_resource = MagicMock()
        mock_filtered = MagicMock()
        mock_resource.filter.return_value = mock_filtered
        mock_filtered.get.side_effect = ValueError("No results found")
        moke_code_concept.return_value = mock_resource
        url = reverse("value-set-lookup-code")
        payload = {"code": "999", "system": "http://snomed.info/sct"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json()["error"],
            "No results found for the given system and code",
        )

    @patch("care.emr.api.viewsets.valueset.CodeConceptResource")
    def test_lookup_code_as_regular_user(self, moke_code_concept):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        mock_resource = MagicMock()
        mock_filtered = MagicMock()
        mock_resource.filter.return_value = mock_filtered
        mock_filtered.get.return_value = {"code": "123"}
        moke_code_concept.return_value = mock_resource
        url = reverse("value-set-lookup-code")
        payload = {"code": "123", "system": "http://snomed.info/sct"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)

    def test_lookup_code_missing_system(self):
        url = reverse("value-set-lookup-code")
        payload = {"code": "123"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["errors"][0]["msg"], "system is required")

    def test_lookup_code_missing_code(self):
        url = reverse("value-set-lookup-code")
        payload = {"system": "http://snomed.info/sct"}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 400)


class TestValueSetFavourites(ValueSetTestBase):
    """Tests for favourites, add_favourite, remove_favourite, clear_favourites actions."""

    def test_favourites_empty(self):
        url = self.get_action_url("favourites", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_favourites_from_db_when_cache_empty(self):
        UserValueSetPreference.objects.create(
            user=self.user,
            valueset=self.valueset,
            favorite_codes=[
                {"code": "123", "display": "Test", "system": "http://snomed.info/sct"}
            ],
        )
        url = self.get_action_url("favourites", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["code"], "123")

    def test_favourites_from_cache(self):
        cache_key = f"user_valueset_code_prefs:{self.valueset.external_id}:{self.user.external_id}:favourites"
        cached_favs = [
            {"code": "456", "display": "Cached", "system": "http://snomed.info/sct"}
        ]
        cache.set(cache_key, cached_favs)
        url = self.get_action_url("favourites", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["code"], "456")

    def test_favourites_as_regular_user(self):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("favourites", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    @patch.object(ValueSet, "lookup", return_value=True)
    def test_add_favourite(self, mock_lookup):
        url = self.get_action_url("add-favourite", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test Code",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("added to favourites", response.json()["message"])
        pref = UserValueSetPreference.objects.get(
            user=self.user, valueset=self.valueset
        )
        self.assertEqual(len(pref.favorite_codes), 1)

    @patch.object(ValueSet, "lookup", return_value=True)
    def test_add_favourite_duplicate(self, mock_lookup):
        UserValueSetPreference.objects.create(
            user=self.user,
            valueset=self.valueset,
            favorite_codes=[
                {"code": "123", "display": "Test", "system": "http://snomed.info/sct"}
            ],
        )
        url = self.get_action_url("add-favourite", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test Code",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("already exists", response.json()["message"])

    @patch.object(ValueSet, "lookup", return_value=False)
    def test_add_favourite_invalid_code(self, mock_lookup):
        url = self.get_action_url("add-favourite", self.valueset.external_id)
        payload = {
            "code": "invalid",
            "display": "Invalid",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 400)

    @patch.object(ValueSet, "lookup", return_value=True)
    def test_add_favourite_as_regular_user(self, mock_lookup):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("add-favourite", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)

    def test_remove_favourite_existing(self):
        UserValueSetPreference.objects.create(
            user=self.user,
            valueset=self.valueset,
            favorite_codes=[
                {"code": "123", "display": "Test", "system": "http://snomed.info/sct"}
            ],
        )
        url = self.get_action_url("remove-favourite", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("removed from favourites", response.json()["message"])
        pref = UserValueSetPreference.objects.get(
            user=self.user, valueset=self.valueset
        )
        self.assertEqual(len(pref.favorite_codes), 0)

    def test_remove_favourite_no_preference_exists(self):
        url = self.get_action_url("remove-favourite", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("No favourites found", response.json()["message"])

    def test_remove_favourite_as_regular_user(self):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("remove-favourite", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)

    @patch.object(ValueSet, "lookup", return_value=False)
    def test_add_favourite_other_code(self, mock_lookup):
        url = self.get_action_url("add-favourite", self.valueset.external_id)
        for display in ["Headache", "Fever"]:
            payload = {
                "code": "other",
                "display": display,
                "system": "http://ohc.network/codes",
            }
            response = self.client.post(url, payload, format="json")
            self.assertEqual(response.status_code, 200)
        mock_lookup.assert_not_called()
        pref = UserValueSetPreference.objects.get(
            user=self.user, valueset=self.valueset
        )
        self.assertEqual(
            [fav["display"] for fav in pref.favorite_codes], ["Headache", "Fever"]
        )

    def test_add_favourite_other_code_duplicate_display(self):
        UserValueSetPreference.objects.create(
            user=self.user,
            valueset=self.valueset,
            favorite_codes=[
                {
                    "code": "other",
                    "display": "Headache",
                    "system": "http://ohc.network/codes",
                }
            ],
        )
        url = self.get_action_url("add-favourite", self.valueset.external_id)
        payload = {
            "code": "other",
            "display": " headache ",
            "system": "http://ohc.network/codes",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("already exists", response.json()["message"])

    def test_remove_favourite_other_code_keeps_other_displays(self):
        UserValueSetPreference.objects.create(
            user=self.user,
            valueset=self.valueset,
            favorite_codes=[
                {
                    "code": "other",
                    "display": "Headache",
                    "system": "http://ohc.network/codes",
                },
                {
                    "code": "other",
                    "display": "Fever",
                    "system": "http://ohc.network/codes",
                },
            ],
        )
        url = self.get_action_url("remove-favourite", self.valueset.external_id)
        payload = {
            "code": "other",
            "display": "Headache",
            "system": "http://ohc.network/codes",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        pref = UserValueSetPreference.objects.get(
            user=self.user, valueset=self.valueset
        )
        self.assertEqual([fav["display"] for fav in pref.favorite_codes], ["Fever"])

    def test_clear_favourites_existing(self):
        UserValueSetPreference.objects.create(
            user=self.user,
            valueset=self.valueset,
            favorite_codes=[
                {"code": "123", "display": "Test", "system": "http://snomed.info/sct"}
            ],
        )
        url = self.get_action_url("clear-favourites", self.valueset.external_id)
        response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("All favourites cleared", response.json()["message"])
        pref = UserValueSetPreference.objects.get(
            user=self.user, valueset=self.valueset
        )
        self.assertEqual(pref.favorite_codes, [])

    def test_clear_favourites_no_preference_exists(self):
        url = self.get_action_url("clear-favourites", self.valueset.external_id)
        response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("No favourites found", response.json()["message"])

    def test_clear_favourites_as_regular_user(self):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("clear-favourites", self.valueset.external_id)
        response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, 200)


class TestValueSetRecentViews(ValueSetTestBase):
    @patch.object(ValueSet, "lookup", return_value=True)
    def test_add_recent_view(self, mock_lookup):
        url = self.get_action_url("add-recent-view", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("added to recent views", response.json()["message"])

    @patch.object(ValueSet, "lookup", return_value=False)
    def test_add_recent_view_invalid_code(self, mock_lookup):
        url = self.get_action_url("add-recent-view", self.valueset.external_id)
        payload = {
            "code": "invalid",
            "display": "Invalid",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Invalid code value", str(response.json()))

    @patch.object(ValueSet, "lookup", return_value=True)
    def test_add_recent_view_as_regular_user(self, mock_lookup):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("add-recent-view", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)

    @patch.object(ValueSet, "lookup", return_value=False)
    def test_add_recent_view_other_code(self, mock_lookup):
        url = self.get_action_url("add-recent-view", self.valueset.external_id)
        for display in ["Headache", "Fever"]:
            payload = {
                "code": "other",
                "display": display,
                "system": "http://ohc.network/codes",
            }
            response = self.client.post(url, payload, format="json")
            self.assertEqual(response.status_code, 200)
        mock_lookup.assert_not_called()
        url = self.get_action_url("recent-views", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(
            [item["display"] for item in response.json()], ["Fever", "Headache"]
        )

    def test_remove_recent_view(self):
        url = self.get_action_url("remove-recent-view", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("removed from recent views", response.json()["message"])

    def test_remove_recent_view_as_regular_user(self):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("remove-recent-view", self.valueset.external_id)
        payload = {
            "code": "123",
            "display": "Test",
            "system": "http://snomed.info/sct",
        }
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)

    @patch.object(RecentViewsManager, "get_recent_views", return_value=[])
    def test_recent_views_empty(self, mock_get):
        url = self.get_action_url("recent-views", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    @patch.object(
        RecentViewsManager,
        "get_recent_views",
        return_value=[
            {"code": "123", "display": "Test", "system": "http://snomed.info/sct"}
        ],
    )
    def test_recent_views_with_data(self, mock_get):
        url = self.get_action_url("recent-views", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["code"], "123")

    @patch.object(RecentViewsManager, "get_recent_views", return_value=[])
    def test_recent_views_as_regular_user(self, mock_get):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("recent-views", self.valueset.external_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    @patch.object(RecentViewsManager, "clear_recent_views")
    def test_clear_recent_views(self, mock_clear):
        url = self.get_action_url("clear-recent-views", self.valueset.external_id)
        response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("All recent views cleared", response.json()["message"])
        mock_clear.assert_called_once()

    @patch.object(RecentViewsManager, "clear_recent_views")
    def test_clear_recent_views_as_regular_user(self, mock_clear):
        user = self.create_user()
        self.client.force_authenticate(user=user)
        url = self.get_action_url("clear-recent-views", self.valueset.external_id)
        response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, 200)
