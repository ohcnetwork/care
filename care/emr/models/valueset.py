import json

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django_redis import get_redis_connection

from care.emr.fhir.resources.valueset import ValueSetResource
from care.emr.models import EMRBaseModel
from care.emr.models.organization import FacilityOrganization
from care.emr.resources.common.valueset import ValueSetCompose

OTHER_CODE_SYSTEM = "http://ohc.network/codes"
OTHER_CODE = "other"


def is_other_code(code_obj):
    return (
        code_obj.get("system") == OTHER_CODE_SYSTEM
        and code_obj.get("code") == OTHER_CODE
    )


def preference_code_key(code_obj):
    # Other codes share the same code, the display is what the user typed
    if is_other_code(code_obj):
        return OTHER_CODE, " ".join(code_obj.get("display", "").split()).lower()
    return code_obj.get("code")


class ValueSet(EMRBaseModel):
    facility = models.ForeignKey(
        "facility.Facility", on_delete=models.CASCADE, null=True, blank=True
    )
    facility_organization = models.ForeignKey(
        "emr.FacilityOrganization", on_delete=models.CASCADE, null=True, blank=True
    )
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True)
    auth_context = models.CharField(max_length=255, default="instance")
    slug = models.SlugField(max_length=255)
    inherited = models.BooleanField(default=False)
    disable_composition = models.BooleanField(default=False)
    name = models.CharField(max_length=255)
    description = models.TextField(default="")
    compose = models.JSONField(default=dict)
    status = models.CharField(max_length=255)
    is_system_defined = models.BooleanField(default=False)
    internal_organization_cache = ArrayField(models.IntegerField(), default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["slug"],
                condition=models.Q(deleted=False, auth_context="instance"),
                name="unique_valueset_slug_instance",
            ),
            models.UniqueConstraint(
                fields=["slug", "facility", "created_by"],
                condition=models.Q(deleted=False, auth_context="user"),
                name="unique_valueset_slug_user",
            ),
            models.UniqueConstraint(
                fields=["slug", "facility"],
                condition=models.Q(deleted=False, auth_context="facility"),
                name="unique_valueset_slug_facility",
            ),
            models.UniqueConstraint(
                fields=["slug", "facility_organization"],
                condition=models.Q(deleted=False, auth_context="facility_organization"),
                name="unique_valueset_slug_facility_organization",
            ),
        ]

    def create_composition(self, systems=None):
        if systems is None:
            systems = {}
        compose = self.compose
        if type(self.compose) is dict:
            compose = ValueSetCompose(**self.compose)
        for include in compose.include:
            systems.setdefault(include.system, {}).setdefault("include", []).append(
                include.model_dump(exclude_defaults=True)
            )
        for exclude in compose.exclude or []:
            systems.setdefault(exclude.system, {}).setdefault("exclude", []).append(
                exclude.model_dump(exclude_defaults=True)
            )
        if self.disable_composition:
            return systems
        if self.parent:
            self.parent.create_composition(systems)
        return systems

    def search(self, search="", count=10, display_language=None):
        systems = self.create_composition()
        results = []
        for system in systems:
            temp = ValueSetResource().filter(
                search=search, count=count, **systems[system]
            )
            if display_language:
                temp = temp.filter(display_language=display_language)
            results.extend(temp.search())
        return results

    def lookup(self, code):
        systems = self.create_composition()
        results = []
        for system in systems:
            results.append(ValueSetResource().filter(**systems[system]).lookup(code))
        return any(results)

    def sync_facility_org_cache(self):
        value_set_organization_objects = ValueSetFacilityOrganization.objects.filter(
            valueset=self
        )
        cache = []
        for value_set_organization in value_set_organization_objects:
            cache.extend(value_set_organization.organization.parent_cache)
            cache.append(value_set_organization.organization.id)
        cache = list(set(cache))
        self.internal_organization_cache = cache
        self.save(update_fields=["internal_organization_cache"])


class ValueSetFacilityOrganization(EMRBaseModel):
    valueset = models.ForeignKey(ValueSet, on_delete=models.CASCADE)
    organization = models.ForeignKey(FacilityOrganization, on_delete=models.CASCADE)


class UserFacilityValueSetPreference(EMRBaseModel):
    user = models.ForeignKey("users.User", on_delete=models.CASCADE)
    slug = models.SlugField(max_length=255)
    facility = models.ForeignKey("facility.Facility", on_delete=models.CASCADE)
    valueset = models.ForeignKey("emr.ValueSet", on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["slug", "facility", "user"],
                condition=models.Q(deleted=False),
                name="unique_user_facility_valueset_preference",
            ),
        ]


class UserValueSetPreference(EMRBaseModel):
    user = models.ForeignKey("users.User", on_delete=models.CASCADE)
    valueset = models.ForeignKey("emr.ValueSet", on_delete=models.CASCADE)
    favorite_codes = models.JSONField(default=list)

    class Meta:
        unique_together = ("user", "valueset")

    MAX_FAVORITES = getattr(settings, "MAX_FAVORITES_FOR_VALUESET", 50)


class RecentViewsManager:
    _client = None
    MAX_RECENT_VIEW = getattr(settings, "MAX_RECENT_VIEW_FOR_VALUESET", 20)

    @classmethod
    def get_client(cls):
        if cls._client is None:
            cls._client = get_redis_connection("default")
        return cls._client

    @classmethod
    def _remove_by_code(cls, cache_key, code_obj):
        client = cls.get_client()
        current_items = client.lrange(cache_key, 0, -1)
        key = preference_code_key(code_obj)
        for item in current_items:
            try:
                item_dict = json.loads(item)
                if preference_code_key(item_dict) == key:
                    client.lrem(cache_key, 0, item)
            except Exception:  # noqa: S112
                continue

    @classmethod
    def get_recent_views(cls, cache_key):
        client = cls.get_client()
        items = client.lrange(cache_key, 0, -1)
        return [json.loads(item.decode()) for item in items]

    @classmethod
    def add_recent_view(cls, cache_key, code_obj):
        code = code_obj.get("code")
        if not code:
            return

        cls._remove_by_code(cache_key, code_obj)

        client = cls.get_client()
        code_json = json.dumps(code_obj)
        client.lpush(cache_key, code_json)
        client.ltrim(cache_key, 0, cls.MAX_RECENT_VIEW - 1)

    @classmethod
    def remove_recent_view(cls, cache_key, code_obj):
        code = code_obj.get("code")
        if not code:
            return
        cls._remove_by_code(cache_key, code_obj)

    @classmethod
    def clear_recent_views(cls, cache_key):
        client = cls.get_client()
        client.delete(cache_key)
