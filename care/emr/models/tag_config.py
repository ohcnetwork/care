from django.contrib.postgres.fields import ArrayField
from django.db import models, transaction

from care.emr.models import EMRBaseModel


class TagConfig(EMRBaseModel):
    """
    Represents a config for a tag
    """

    facility = models.ForeignKey(
        "facility.Facility",
        on_delete=models.PROTECT,
        default=None,
        null=True,
        blank=True,
    )
    facility_organization = models.ForeignKey(
        "emr.FacilityOrganization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    organization = models.ForeignKey(
        "emr.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=255)
    display = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)
    category = models.CharField(max_length=255)
    priority = models.IntegerField(default=100)
    level_cache = models.IntegerField(default=0)
    parent_cache = ArrayField(models.IntegerField(), default=list)
    cached_parent_json = models.JSONField(default=dict)
    parent = models.ForeignKey(
        "self", related_name="children", on_delete=models.CASCADE, null=True, blank=True
    )
    has_children = models.BooleanField(default=False)
    root_tag_config = models.ForeignKey(
        "self",
        related_name="root",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    expiry_metadata = models.JSONField(default=dict)
    resource = models.CharField(max_length=255)
    metadata = models.JSONField(default=None, null=True, blank=True)

    @transaction.atomic
    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

    def get_parent_json(self):
        return self.cached_parent_json if self.parent_id else {}


class TagDeleteRequest(models.Model):
    resource_type = models.CharField(max_length=255)
    resource_id = models.IntegerField()
    tag_config = models.ForeignKey(TagConfig, on_delete=models.CASCADE)
    trigger_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["resource_type", "resource_id", "tag_config"],
                name="unique_tag_delete_request",
            )
        ]

    def __str__(self):
        return f"{self.resource_type}:{self.resource_id} - {self.tag_config_id}"

    @classmethod
    def create_delete_request(cls, resource_type, resource_id, tag_config, trigger_at):
        return cls.objects.update_or_create(
            resource_type=getattr(resource_type, "value", resource_type),
            resource_id=resource_id,
            tag_config=tag_config,
            defaults={"trigger_at": trigger_at},
        )
